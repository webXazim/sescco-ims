"""Conservative owner-only reversal of an unchanged, update-only single-project import."""
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.accounts.models import CompanyMembership
from apps.accounts.roles import AccessRole
from apps.accounts.access_catalog import AccessPermission as P
from apps.accounts.access_policy import membership_has_permission, effective_access_for_membership
from .models import PulseTask, PulseWorkImportBatch as Batch, PulseProgressUpdate
from .work_services import _checked_project, _task_snapshot, _audit
from .import_services import undo_state
from .importing.undo_policy import validate_entry
from .importing.security import WorkImportError


def can_undo(actor):
    access = effective_access_for_membership(actor)
    return bool(access and access.profile_is_system and access.profile_key == "role-owner" and actor.role == AccessRole.OWNER) and all(membership_has_permission(actor, p) for p in (
        P.PULSE_OVERVIEW_VIEW, P.PULSE_PROJECTS_VIEW, P.PULSE_CATEGORIES_VIEW,
        P.PULSE_CATEGORIES_MANAGE, P.PULSE_TASKS_VIEW, P.PULSE_TASKS_MANAGE,
        P.PULSE_PROGRESS_VIEW, P.PULSE_PROGRESS_UPDATE))


def purge_project_staging():
    now = timezone.now()
    previews = Batch.objects.filter(status=Batch.Status.PREVIEW).filter(Q(preview_expires_at__lte=now) | Q(preview_expires_at__isnull=True)).exclude(preview_data={}).update(preview_data={})
    journals = Batch.objects.filter(undo_expires_at__lte=now).exclude(undo_journal={}).update(undo_journal={})
    return previews, journals


@transaction.atomic
def revert_import(*, actor, project_id, batch_id, request=None):
    actor = CompanyMembership.objects.get(pk=actor.pk)
    if not can_undo(actor):
        raise PermissionDenied('Only a company owner with work and progress management authority may reverse an import.')
    project = _checked_project(actor, project_id, P.PULSE_CATEGORIES_MANAGE)
    batch = get_object_or_404(Batch.objects.select_for_update(), pk=batch_id, project=project)
    journal = batch.undo_journal
    if (batch.status != Batch.Status.APPLIED or batch.created_count or batch.reverted_at or
            not batch.undo_expires_at or batch.undo_expires_at <= timezone.now() or journal.get('version') != 1):
        raise WorkImportError('This import has no eligible reversal journal or its reversal period has ended.')
    entries = journal.get('entries', [])
    ids = [e['task_id'] for e in entries]
    if not entries or len(set(ids)) != len(entries) or len(entries) != batch.updated_count:
        raise WorkImportError('The reversal journal is incomplete.')
    # Refuse if a subsequent import occurred, even if it only added new work.
    if Batch.objects.filter(project=project, status=Batch.Status.APPLIED, applied_at__gt=batch.applied_at).exists():
        raise WorkImportError('A later import exists for this project. Automatic reversal is unsafe.')
    tasks = {t.pk:t for t in PulseTask.objects.select_for_update().filter(category__project=project, pk__in=ids).order_by('pk')}
    if len(tasks) != len(ids):
        raise WorkImportError('An affected work is missing or no longer belongs to this project.')
    # Validate ALL rows before writing ANY row. Check complete post-import state and version.
    plan = []
    for entry in entries:
        task = tasks[entry['task_id']]
        if task.archived_at or task.category.archived_at or task.last_import_batch_id != batch.pk:
            raise WorkImportError('An affected work is archived or has a different import history.')
        restore = validate_entry(entry, undo_state(task))
        plan.append((task, restore))
    for task, restore in plan:
        before = _task_snapshot(task)
        old_percent, old_status = task.progress_percent, task.status
        for field, value in restore.items():
            if field in ('quantity', 'progress_percent') and value is not None:
                value = Decimal(str(value))
            setattr(task, field, value)
        task.save()
        if (old_percent, old_status) != (task.progress_percent, task.status):
            PulseProgressUpdate.objects.create(task=task, previous_percent=old_percent,
                new_percent=task.progress_percent, previous_status=old_status, new_status=task.status,
                previous_known=task.progress_known, new_known=task.progress_known,
                previous_quantity=task.completed_quantity, new_quantity=task.completed_quantity,
                note=f'Owner reversed Excel import batch {batch.pk}.', updated_by=actor)
        _audit(project, actor, 'pulse.task.import_reverted', task, before, _task_snapshot(task), request)
    batch.reverted_at = timezone.now()
    batch.undo_journal = {}
    batch.save(update_fields=['reverted_at','undo_journal'])
    _audit(project, actor, 'pulse.work_import.reverted', batch, None, {'restored_count':len(plan)}, request)
    return len(plan)
