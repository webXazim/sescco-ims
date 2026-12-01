"""Legacy multi-project import services retained for historical compatibility.

No web routes expose these services after retirement. Expiry cleanup remains
active for previously staged workbooks; applied imports and aliases are retained.
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.accounts.access_catalog import AccessPermission as P
from apps.accounts.access_policy import membership_has_permission, restrict_projects
from apps.accounts.models import CompanyMembership
from apps.projects.models import Project
from apps.core.models import AuditArea
from apps.core.services.audit import record_audit_event
from .models import PulseGlobalImportBatch as Batch, PulseWorksheetAlias
from .import_services import build_import_preview, create_preview_batch, apply_work_import
from .importing.workbook import inspect_workbook, PREVIEW_LIFETIME
from .importing.security import WorkImportError
from .importing.global_policy import MAX_GLOBAL_WORKS, check_stage, group_sheets, combine_sheets, choose_mode
from .importing.decisions import resolve_decisions

REQUIRED = (P.PULSE_OVERVIEW_VIEW, P.PULSE_PROJECTS_VIEW, P.PULSE_GLOBAL_IMPORT_MANAGE,
            P.PULSE_CATEGORIES_VIEW, P.PULSE_CATEGORIES_MANAGE, P.PULSE_TASKS_VIEW,
            P.PULSE_TASKS_MANAGE, P.PULSE_PROGRESS_VIEW, P.PULSE_PROGRESS_UPDATE)


def can_global_import(actor):
    return all(membership_has_permission(actor, p) for p in REQUIRED)


def authorize(actor):
    if not can_global_import(actor):
        raise PermissionDenied('Global import and work/progress management permissions are required.')


def eligible_projects(actor):
    authorize(actor)
    return restrict_projects(Project.objects.filter(company_id=actor.company_id, status=Project.Status.ACTIVE,
                              deleted_at__isnull=True, archived_at__isnull=True), actor)


def expire_batches():
    return Batch.objects.filter(status__in=[Batch.Status.MAPPING, Batch.Status.REVIEW], expires_at__lte=timezone.now()).update(status=Batch.Status.EXPIRED, staging={})


def actor_batches(actor):
    authorize(actor)
    return Batch.objects.filter(company_id=actor.company_id, uploaded_by=actor)


def stage_upload(actor, upload):
    authorize(actor)
    data = inspect_workbook(upload)
    if sum(s['count'] for s in data['sheets']) > MAX_GLOBAL_WORKS:
        raise WorkImportError(f'Import at most {MAX_GLOBAL_WORKS:,} works per workbook.')
    check_stage(data)
    with transaction.atomic():
        # One live staging batch per importer. Prevent repeated uploads accumulating sensitive data.
        actor = CompanyMembership.objects.select_for_update().get(pk=actor.pk)
        authorize(actor)
        expire_batches()
        actor_batches(actor).filter(status__in=[Batch.Status.MAPPING, Batch.Status.REVIEW]).update(status=Batch.Status.CANCELLED, staging={})
        return Batch.objects.create(company_id=actor.company_id, uploaded_by=actor, filename=data['filename'],
                                    sha256=data['sha256'], staging={'sheets': data['sheets']}, expires_at=timezone.now()+PREVIEW_LIFETIME)


def require_live(batch, status):
    if batch.status != status or batch.expires_at <= timezone.now() or not batch.staging:
        raise WorkImportError('This import is expired, cancelled, or already completed. Upload the workbook again.')


@transaction.atomic
def map_batch(actor, batch_id, mapping, remember=False):
    authorize(actor)
    batch = get_object_or_404(actor_batches(actor).select_for_update(), pk=batch_id)
    require_live(batch, Batch.Status.MAPPING)
    projects = {str(p.pk): p for p in eligible_projects(actor)}
    sheets = batch.staging['sheets']
    groups = group_sheets(sheets, mapping, projects)
    previews = []
    for key in sorted(groups, key=int):
        parsed = combine_sheets(groups[key])
        preview = build_import_preview(projects[key], parsed)
        previews.append({'project_id': key, 'preview': preview})
    batch.staging = check_stage({'aliases': [{'project_id': mapping[str(i)], 'key': s['worksheet'].casefold()} for i,s in enumerate(sheets) if remember and mapping.get(str(i)) and 'project_id' not in s], 'projects': previews, 'excluded': [s['worksheet'] for i,s in enumerate(sheets) if not mapping.get(str(i))]})
    batch.status = Batch.Status.REVIEW
    batch.save(update_fields=['staging','status'])
    return batch


def review_projects(actor, batch):
    require_live(batch, Batch.Status.REVIEW)
    ids = [p['project_id'] for p in batch.staging['projects']]
    projects = {str(p.pk): p for p in eligible_projects(actor).filter(pk__in=ids)}
    if set(ids) != set(projects):
        raise PermissionDenied('A mapped project is no longer available in your project scope.')
    return [(projects[row['project_id']], row['preview']) for row in batch.staging['projects']]


@transaction.atomic
def commit_batch(actor, batch_id, choices, request=None):
    # Refresh permission and scope snapshot rather than trusting cached request access.
    actor = CompanyMembership.objects.get(pk=actor.pk)
    authorize(actor)
    batch = get_object_or_404(actor_batches(actor).select_for_update(), pk=batch_id)
    review = review_projects(actor, batch)
    expected = {str(p.pk) for p, _ in review}
    if not isinstance(choices, dict) or set(choices) != expected:
        raise WorkImportError('Invalid project choices. Review the complete import again.')
    plans = []
    for project, preview in review:
        choice = choices[str(project.pk)]
        if not isinstance(choice, dict) or set(choice) - {'mode','decisions','include'} or not isinstance(choice.get('include'), bool):
            raise WorkImportError('Invalid project selection.')
        if not choice['include']:
            continue
        if preview['errors']:
            raise WorkImportError('Exclude projects with validation errors or correct and reupload the workbook.')
        mode = choose_mode(preview, choice.get('mode'))
        decisions = choice.get('decisions', {})
        if not isinstance(decisions, dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in decisions.items()):
            raise WorkImportError('Invalid individual field selections.')
        if mode != 'review' and decisions:
            raise WorkImportError('Individual decisions require review mode.')
        resolve_decisions(preview['items'], decisions, mode)
        plans.append((project, preview, mode, decisions))
    if not plans:
        raise WorkImportError('Select at least one valid project to import.')
    # All project locks acquired in stable order before any writes; underlying service revalidates snapshots.
    locked = list(eligible_projects(actor).filter(pk__in=[p.pk for p,_,_,_ in plans]).order_by('pk').select_for_update())
    if len(locked) != len(plans):
        raise PermissionDenied('A selected project is no longer available.')
    results = []
    for project, preview, mode, decisions in sorted(plans, key=lambda p:p[0].pk):
        child = create_preview_batch(project=project, actor=actor, preview=preview)
        counters = apply_work_import(actor=actor, project_id=project.pk, batch_id=child.pk, decisions=decisions, request=request, mode=mode, global_child=True)
        results.append({'project_id': str(project.pk), 'project_code': project.code, 'batch_id': child.pk,
                        'worksheets': preview['worksheet'], 'mode': mode, **counters})
    summary = {'projects': results, 'excluded': batch.staging['excluded'] + [v['worksheet'] for p,v in review if not choices[str(p.pk)]['include']]}
    included_ids = {str(p.pk) for p,_,_,_ in plans}
    for alias in batch.staging.get('aliases', []):
        if alias['project_id'] in included_ids:
            PulseWorksheetAlias.objects.update_or_create(membership=actor, sheet_key=alias['key'], defaults={'project_id':alias['project_id']})
    batch.summary = summary
    batch.staging = {}
    batch.status = Batch.Status.APPLIED
    batch.applied_at = timezone.now()
    batch.save(update_fields=['summary','staging','status','applied_at'])
    record_audit_event(company=actor.company, area=AuditArea.PROJECTS, action='pulse.global_import.applied',
                       object_type='project_pulse.PulseGlobalImportBatch', object_id=batch.pk,
                       actor_membership=actor, object_label=batch.filename, after={'sha256':batch.sha256, **summary}, request=request)
    return batch


@transaction.atomic
def cancel_batch(actor, batch_id):
    batch = get_object_or_404(actor_batches(actor).select_for_update(), pk=batch_id)
    if batch.status in (Batch.Status.MAPPING, Batch.Status.REVIEW):
        batch.status = Batch.Status.CANCELLED
        batch.staging = {}
        batch.save(update_fields=['status','staging'])
