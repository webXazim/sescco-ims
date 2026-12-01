"""Audited percentage-based operational progress and equal-category rollups."""
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.accounts.access_catalog import AccessPermission
from apps.accounts.access_policy import membership_allows_project, membership_has_permission
from apps.core.models import AuditArea
from apps.core.services.audit import record_audit_event
from apps.projects.models import Project

from .importing.provenance import percent, quantity_percent, manual_changes
from .work_services import _task_snapshot
from .models import PulseProgressUpdate, PulseProjectTeamMember, PulseTask, PulseWorkCategory


_ZERO = Decimal("0")
_TENTH = Decimal("0.1")


def can_update_task_progress(actor, task):
    """Scheduled work belongs to the project, not to an individual assignee.

    The Project Pulse progress-update permission plus project scope grants
    update authority; a personal task assignment must not be required.
    """
    if actor is None or not all(membership_has_permission(actor, p) for p in (
        AccessPermission.PULSE_OVERVIEW_VIEW, AccessPermission.PULSE_PROJECTS_VIEW,
        AccessPermission.PULSE_TASKS_VIEW, AccessPermission.PULSE_PROGRESS_VIEW,
        AccessPermission.PULSE_PROGRESS_UPDATE,
    )):
        return False
    return bool(actor.company_id == task.category.project.company_id
                and membership_allows_project(actor, task.category.project))


def _percent(numerator, denominator):
    if not denominator:
        return Decimal("0.0")
    return ((numerator / denominator).quantize(_TENTH, rounding=ROUND_HALF_UP))


def calculate_progress(project_ids, *, today=None):
    """Equal-weight progress of eligible works and nonempty categories.

    Each work contributes its actual 0–100 percent, regardless of its weight or
    quantity; each nonempty active category contributes equally to its project.
    Archived/cancelled works and archived categories never contribute. Preserve
    full decimal precision until the display-level, half-up 0.1% rounding.
    Counts remain available separately for the dashboard.
    """
    ids = list(dict.fromkeys(project_ids))
    if not ids:
        return {}, {}
    today = today or timezone.localdate()
    rows = list(PulseWorkCategory.objects.filter(
        project_id__in=ids, archived_at__isnull=True,
    ).values("id", "project_id"))
    projects = {pk: {
        "percent": Decimal("0.0"), "has_work": False,
        "task_count": 0, "completed_count": 0, "overdue_count": 0,
        "category_count": 0, "measured_categories": 0, "unknown_works": 0,
        "_category_percent_sum": _ZERO,
    } for pk in ids}
    cats = {}
    for cat in rows:
        cats[cat["id"]] = {
            "id": cat["id"], "project_id": cat["project_id"],
            "percent": Decimal("0.0"), "has_work": False,
            "task_count": 0, "completed_count": 0, "overdue_count": 0,
            "_work_percent_sum": _ZERO, "measured_works": 0,
        }
        projects[cat["project_id"]]["category_count"] += 1
    if cats:
        for task in PulseTask.objects.filter(
            category_id__in=cats, archived_at__isnull=True,
        ).exclude(status=PulseTask.Status.CANCELLED).values(
            "category_id", "status", "progress_percent", "progress_known", "due_date"
        ):
            category = cats[task["category_id"]]
            completed = task["status"] == PulseTask.Status.COMPLETED
            category["task_count"] += 1
            if task["progress_known"]:
                category["_work_percent_sum"] += Decimal(task["progress_percent"])
                category["measured_works"] += 1
            if completed:
                category["completed_count"] += 1
            if task["due_date"] and task["due_date"] < today and not completed:
                category["overdue_count"] += 1
    for category in cats.values():
        project = projects[category["project_id"]]
        count = category["measured_works"]
        category["has_work"] = count > 0
        if count:
            raw_percent = category.pop("_work_percent_sum") / Decimal(count)
            category["percent"] = raw_percent.quantize(_TENTH, rounding=ROUND_HALF_UP)
            project["_category_percent_sum"] += raw_percent
            project["measured_categories"] += 1
        else:
            category.pop("_work_percent_sum")
        project["unknown_works"] += category["task_count"] - count
        project["task_count"] += category["task_count"]
        project["completed_count"] += category["completed_count"]
        project["overdue_count"] += category["overdue_count"]
    for project in projects.values():
        project["has_work"] = project["measured_categories"] > 0
        project["percent"] = _percent(
            project.pop("_category_percent_sum"), Decimal(project["measured_categories"])
        )
    return projects, cats


def status_for_percentage(progress_percent):
    """Normal execution status, unless an operator explicitly chooses an exception."""
    if progress_percent == 100:
        return PulseTask.Status.COMPLETED
    if progress_percent == 0:
        return PulseTask.Status.NOT_STARTED
    return PulseTask.Status.IN_PROGRESS


@transaction.atomic
def record_progress(*, actor, project_id, task_id, progress_percent, status="auto", note="", request=None, tracking_method=None, completed_quantity=None, planned_quantity=None, issues=None, remarks=None):
    """Atomic progress edit; project lock serializes against task edits/archives."""
    required = (AccessPermission.PULSE_OVERVIEW_VIEW, AccessPermission.PULSE_PROJECTS_VIEW,
                AccessPermission.PULSE_TASKS_VIEW, AccessPermission.PULSE_PROGRESS_VIEW,
                AccessPermission.PULSE_PROGRESS_UPDATE)
    if not all(membership_has_permission(actor, p) for p in required):
        raise PermissionDenied("Progress update permission is required.")
    project = get_object_or_404(Project.objects.select_for_update().filter(
        pk=project_id, company_id=actor.company_id, deleted_at__isnull=True,
    ))
    if not membership_allows_project(actor, project):
        raise PermissionDenied("Project is outside your assigned scope.")
    if project.status != Project.Status.ACTIVE or project.archived_at is not None:
        raise ValidationError("Progress changes are disabled unless the project is active.")
    task = get_object_or_404(PulseTask.objects.select_for_update().select_related(
        "category__project"
    ), pk=task_id, category__project=project)
    if task.archived_at is not None or task.category.archived_at is not None:
        raise ValidationError("Archived tasks cannot be updated.")
    if not can_update_task_progress(actor, task):
        raise PermissionDenied("You are not authorized to update works in this project.")
    before = _task_snapshot(task)
    method = tracking_method or task.tracking_method
    if method not in ("percentage", "quantity"):
        raise ValidationError("Invalid progress tracking method.")
    try:
        if method == "quantity":
            if tracking_method is None:
                raise ValueError("Use Update Progress to change quantity-based completion.")
            if planned_quantity is not None and planned_quantity != task.quantity:
                if not membership_has_permission(actor, AccessPermission.PULSE_TASKS_MANAGE):
                    raise PermissionDenied("Work management permission is required to change the planned quantity.")
                task.quantity = planned_quantity
            measured = quantity_percent(task.quantity, completed_quantity)
            known = measured is not None
            percentage = measured if known else Decimal("0.00")
        else:
            percentage = percent(progress_percent)
            known = True
            completed_quantity = None
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    if status in (None, "", "auto"):
        status = status_for_percentage(percentage) if known else (PulseTask.Status.IN_PROGRESS if completed_quantity else PulseTask.Status.NOT_STARTED)
    elif status not in PulseTask.Status.values:
        raise ValidationError({"status": "Invalid work status."})
    # A completed work must have exactly 100%, and a not-started work must
    # have 0%; Blocked/On Hold/Cancelled may preserve any partial value <100%.
    # Keep explicit invalid combinations as errors, never silently rewrite them.
    if status == PulseTask.Status.COMPLETED and percentage != 100:
        raise ValidationError({"progress_percent": "Completed works must have 100% progress."})
    if status != PulseTask.Status.COMPLETED and percentage == 100:
        raise ValidationError({"status": "100% progress must have Completed status."})
    if status == PulseTask.Status.NOT_STARTED and percentage != 0:
        raise ValidationError({"status": "Not-started works must have 0% progress."})
    note = (note or "").strip()
    if len(note) > 2000:
        raise ValidationError({"note": "Progress note must be 2,000 characters or fewer."})
    before_status, before_percent = task.status, task.progress_percent
    old_known, old_quantity = task.progress_known, task.completed_quantity
    task.status, task.progress_percent = status, percentage
    task.tracking_method, task.progress_known = method, known
    task.completed_quantity = completed_quantity
    if issues is not None:
        task.issues = issues.strip()
    if remarks is not None:
        task.remarks = remarks.strip()
    task.full_clean()
    after = _task_snapshot(task)
    if before == after and not note:
        raise ValidationError("Provide a progress change or a note before saving.")
    changed_notes = [field.capitalize() for field in ("issues", "remarks") if before[field] != after[field]]
    if changed_notes and not note:
        note = "Updated " + " and ".join(changed_notes).lower() + ". See audit history for values."
    task.import_provenance = manual_changes(task.import_provenance, before, after, actor.pk, timezone.now().isoformat())
    task.save(update_fields=["status", "progress_percent", "tracking_method", "progress_known", "completed_quantity", "quantity", "issues", "remarks", "import_provenance", "updated_at"])
    update = PulseProgressUpdate.objects.create(
        task=task, previous_percent=before_percent, new_percent=percentage,
        previous_known=old_known, new_known=known, previous_quantity=old_quantity, new_quantity=completed_quantity,
        previous_status=before_status, new_status=status, note=note, updated_by=actor,
    )
    record_audit_event(
        company=project.company, area=AuditArea.PROJECTS, action="pulse.task.progress_updated",
        object_type="project_pulse.PulseTask", object_id=task.pk,
        object_label=f"{project.code} · {task.title}", actor_membership=actor,
        before=before,
        after={**after, "note": note, "progress_update_id": update.pk},
        request=request,
    )
    return update
