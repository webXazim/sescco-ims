"""Atomic inline edits; scope, version checks and history use the existing service."""
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from apps.projects.models import Project
from .execution_policy import selected_ids, measurement, edit_status
from .importing.provenance import quantity_percent
from .models import PulseTask
from .progress_services import can_update_task_progress, record_progress, status_for_percentage

SALT = 'pulse.execution.row.v1'


def row_token(actor, task):
    return signing.dumps([str(actor.pk), str(task.category.project_id), task.pk, task.updated_at.isoformat()], salt=SALT)


def decorate_rows(request, project, rows, context):
    allowed = context['pulse_can_view_progress'] and context['pulse_can_update_progress'] and project.status == Project.Status.ACTIVE and not project.archived_at and not project.deleted_at
    for task in rows:
        task.pulse_can_update = bool(allowed and not task.archived_at and not task.category.archived_at and can_update_task_progress(request.company_membership, task))
        if task.pulse_can_update:
            task.pulse_edit_token = row_token(request.company_membership, task)
    return rows


@transaction.atomic
def apply_execution_edits(*, actor, project_id, data, request=None):
    try:
        ids = selected_ids(data.getlist('selected'))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    project = get_object_or_404(Project.objects.select_for_update().filter(pk=project_id, company_id=actor.company_id, deleted_at__isnull=True))
    if project.status != Project.Status.ACTIVE or project.archived_at:
        raise ValidationError('Project is read-only.')
    rows = {t.pk: t for t in PulseTask.objects.select_for_update().select_related('category__project').filter(pk__in=ids, category__project=project).order_by('pk')}
    if len(rows) != len(ids):
        raise PermissionDenied('Invalid work selection for this project.')
    edits = []
    for pk in ids:
        task = rows[pk]
        if not can_update_task_progress(actor, task):
            raise PermissionDenied('Progress update is not permitted.')
        if task.archived_at or task.category.archived_at:
            raise ValidationError('Archived works cannot be edited.')
        try:
            token = signing.loads(data.get(f'token_{pk}', ''), salt=SALT, max_age=3600)
        except signing.BadSignature as exc:
            raise ValidationError('The edit page has expired. Reload and review changes.') from exc
        if token != [str(actor.pk), str(project.pk), pk, task.updated_at.isoformat()]:
            raise ValidationError('A selected work changed since this page loaded. Reload and review changes.')
        raw = data.get(f'value_{pk}', '')
        try:
            value = measurement(raw, task.tracking_method)
            completion = value if task.tracking_method == 'percentage' else quantity_percent(task.quantity, value)
            status = edit_status(task.status, data.get(f'status_{pk}', 'keep'), completion)
        except ValueError as exc:
            raise ValidationError(f'{task.title}: {exc}') from exc
        issues, remarks = data.get(f'issues_{pk}'), data.get(f'remarks_{pk}')
        if any(v is not None and len(v) > 5000 for v in (issues, remarks)):
            raise ValidationError('Issues and remarks must be 5,000 characters or fewer.')
        # Preserve unchanged rows, including exceptional status and unknown progress.
        old_value = task.progress_percent if task.tracking_method == 'percentage' else task.completed_quantity
        effective_status = status if status != 'auto' else (status_for_percentage(completion) if completion is not None else ('in_progress' if value else 'not_started'))
        if value == old_value and effective_status == task.status and (issues is None or issues.strip() == task.issues) and (remarks is None or remarks.strip() == task.remarks):
            continue
        edits.append((task, value, status, issues, remarks))
    for task, value, status, issues, remarks in edits:
        record_progress(actor=actor, project_id=project.pk, task_id=task.pk,
                        progress_percent=value if task.tracking_method == 'percentage' else None,
                        tracking_method=task.tracking_method,
                        completed_quantity=value if task.tracking_method == 'quantity' else None,
                        status=status, issues=issues, remarks=remarks, request=request)
    return len(edits)
