"""Project-scoped template and formatted Work Progress Excel importer.

The workbook is never persisted: only validated, normalized preview rows are
kept temporarily in a project-scoped import batch. No prices, expenses, stock
or contracts are created by this service.
"""
from decimal import Decimal
from datetime import timedelta
from apps.accounts.models import CompanyMembership
from .importing.global_policy import check_stage
from .importing.undo_policy import make_journal, fingerprint, RESTORE_FIELDS

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.accounts.access_catalog import AccessPermission
from apps.accounts.access_policy import membership_has_permission
from apps.core.models import AuditArea
from apps.core.services.audit import record_audit_event

from .models import PulseProgressUpdate, PulseTask, PulseWorkCategory, PulseWorkImportBatch
from .progress_services import status_for_percentage
from .work_services import _audit, _category_snapshot, _checked_project, _task_snapshot

from .importing.security import WorkImportError
from .importing.decisions import resolve_decisions
from .importing.provenance import json_percent, imported_changes

from .importing.comparison import compare_fields, selected_fields, selectable_fields
from .importing.workbook import parse_workbook, inspect_workbook, PREVIEW_LIFETIME


def _task_values(task):
    return {"title": task.title, "description": task.description, "unit": task.unit,
            "quantity": format(Decimal(str(task.quantity)), ".4f") if task.quantity is not None else None,
            "progress": json_percent(task.progress_percent), "status": task.status,
            "issues": task.issues, "remarks": task.remarks,
            "tracking_method": task.tracking_method, "progress_known": task.progress_known,
            "completed_quantity": format(Decimal(str(task.completed_quantity)), ".4f") if task.completed_quantity is not None else None,
            "provenance": task.import_provenance,
            "archived": bool(task.archived_at), "category_id": task.category_id,
            "serial": task.serial_number, "import_batch_id": task.last_import_batch_id}


def build_import_preview(project, parsed):
    """Compare only within selected project; use category+SN as stable identity."""
    errors = list(parsed["errors"])
    if any(ref != project.pk for ref in parsed.get("project_refs", [parsed["project_id"]] if "project_id" in parsed else [])):
        raise WorkImportError("This template belongs to a different project. Select the correct project.")
    category_index = {c.code: c for c in PulseWorkCategory.objects.filter(project=project)}
    active_tasks = list(PulseTask.objects.filter(category__project=project).select_related("category"))
    by_sn = {}
    ambiguous_sn = set()
    for task in active_tasks:
        if not task.serial_number:
            continue
        key = (task.category.code, task.serial_number.casefold())
        if key in by_sn:
            ambiguous_sn.add(key)
        else:
            by_sn[key] = task
    legacy_by_title = {(t.category.code, t.title.casefold()): t for t in active_tasks if not t.serial_number}
    by_id = {t.pk: t for t in active_tasks}
    seen_ids = set()
    work_items = []
    counts = {"new": 0, "changed": 0, "unchanged": 0}
    for category in parsed["categories"]:
        existing_cat = category_index.get(category["code"])
        if existing_cat and existing_cat.name.casefold() != category["name"].casefold():
            errors.append(
                f"Category '{category['name']}' conflicts with existing Work Category "
                f"'{existing_cat.name}'. Rename the heading or correct the existing category first."
            )
        if existing_cat and category.get("section") and existing_cat.section != category["section"]:
            errors.append(f"Category '{category['name']}' has a different section in Project Pulse. Review its section before importing.")
        if existing_cat and existing_cat.archived_at:
            errors.append(f"Category '{category['name']}' is archived. Restore it before importing.")
        for row in category["works"]:
            match_key = (category["code"], row["serial"].casefold())
            if match_key in ambiguous_sn:
                errors.append(
                    f"Row {row['row']}: more than one existing work in '{category['name']}' "
                    f"matches SN '{row['serial']}' when case is ignored. "
                    "Resolve the duplicate serial numbers before importing."
                )
            task = by_sn.get(match_key) if row["serial"] else None
            if row.get("category_id") and (not existing_cat or existing_cat.pk != row["category_id"]):
                errors.append(f"Row {row['row']}: category identity no longer matches this project. Export a fresh workbook.")
                continue
            if row.get("work_id"):
                task = by_id.get(row["work_id"])
                if not task or not existing_cat or task.category_id != existing_cat.pk or task.serial_number != row["serial"]:
                    errors.append(f"Row {row['row']}: work identity, category or SN does not match this project. Export a fresh workbook.")
                    continue
            if task:
                if task.pk in seen_ids:
                    errors.append(f"Row {row['row']}: the same existing work appears more than once.")
                    continue
                seen_ids.add(task.pk)
            if not task and (category["code"], row["title"].casefold()) in legacy_by_title:
                errors.append(f"Row {row['row']}: an existing work with this description has no SN. Assign its SN manually before reimporting to prevent a duplicate.")
            if task and task.archived_at:
                errors.append(f"Row {row['row']}: matching work SN {row['serial']} is archived. Restore it before importing.")
            current = _task_values(task) if task else None
            changes = []
            if current:
                if row.get("reference_method") and row["reference_method"] != current["tracking_method"]:
                    errors.append(f"Row {row['row']}: tracking method changed. Export a fresh workbook; update measurements in Project Pulse.")
                # Quantity-based work is read-only for measurement fields, even on replacement.
                if row.get("work_id") and current["tracking_method"] == "quantity":
                    row = {**row, "blank_percent": True, "quantity_provided": False}
                for field in ("title", "progress"):
                    if field == "progress" and row.get("blank_percent"):
                        continue
                    if current[field] != row[field]:
                        changes.append(field)
                if row.get("notes_provided"):
                    for field in ("issues", "remarks"):
                        if row.get(field + "_provided", True) and current[field] != row[field]:
                            changes.append(field)
                if row.get("unit_provided", True) and current["unit"] != row["unit"]:
                    changes.append("unit")
                if row.get("quantity_provided", True) and (
                    Decimal(current["quantity"]) if current["quantity"] is not None else None
                ) != (
                    Decimal(row["quantity"]) if row["quantity"] is not None else None
                ):
                    changes.append("quantity")
                if row.get("description_provided", False) and (
                    current["description"] != row["description"]
                ):
                    changes.append("description")
            kind = "new" if not task else "changed" if changes else "unchanged"
            counts[kind] += 1
            incoming = {field: row[field] for field in changes}
            if incoming.get("quantity") is not None:
                incoming["quantity"] = format(Decimal(str(incoming["quantity"])), ".4f")
            current_fields = _task_snapshot(task) if task else {}
            comparison = compare_fields(task.import_provenance, current_fields, incoming) if task else []
            protected = [("progress_percent" if f["field"] == "progress" else f["field"]) for f in comparison if f["protected"]]
            candidate = {"changes": changes, "before": current, "blank_percent": row.get("blank_percent")}
            selectable = selectable_fields(candidate)
            for f in comparison:
                f["selectable"] = f["field"] in selectable
            work_items.append({**row, "kind": kind, "existing_id": task.pk if task else None,
                               "before": current, "changes": changes, "protected_fields": protected, "field_comparison": comparison})
    if len(errors) > 150:
        errors = errors[:150] + ["Additional validation errors omitted; correct the workbook and try again."]
    return {"filename": parsed["filename"], "sha256": parsed["sha256"],
            "worksheet": parsed.get("worksheet", ""), "layout": parsed.get("layout", "canonical_template"),
            "category_count": len(parsed["categories"]),
            "category_names": [{"name": c["name"], "code": c["code"], "section": c.get("section", ""), "before_section": category_index[c["code"]].section if c["code"] in category_index else None} for c in parsed["categories"]],
            "items": work_items, "counts": counts, "errors": errors,
            "protected_count": sum(bool(i["protected_fields"]) for i in work_items)}


def create_preview_batch(*, project, actor, preview):
    check_stage(preview)
    if preview["errors"]:
        raise WorkImportError("Correct the displayed Excel validation errors before importing.")
    # Discard expired staging descriptions for this project. Applied batches
    # are cleared immediately; rejected previews are cleared on the next upload.
    PulseWorkImportBatch.objects.filter(
        project=project, status=PulseWorkImportBatch.Status.PREVIEW,
        preview_expires_at__lt=timezone.now(),
    ).update(preview_data={})
    return PulseWorkImportBatch.objects.create(
        project=project, uploaded_by=actor, filename=preview["filename"],
        sha256=preview["sha256"], status=PulseWorkImportBatch.Status.PREVIEW,
        category_count=preview["category_count"],
        preview_data=preview, preview_expires_at=timezone.now() + PREVIEW_LIFETIME,
    )


def _has_progress_authority(actor):
    return all(membership_has_permission(actor, p) for p in (
        AccessPermission.PULSE_PROGRESS_VIEW, AccessPermission.PULSE_PROGRESS_UPDATE,
    ))


@transaction.atomic
def apply_work_import(*, actor, project_id, batch_id, decisions, request=None, mode="review", global_child=False):
    """Apply only explicit preview decisions, on the locked project, once.

    Only selected, validated changed fields are written. Blank completion
    and existing quantity-based measurements are never overwritten here.
    """
    actor = CompanyMembership.objects.get(pk=actor.pk)
    project = _checked_project(actor, project_id, AccessPermission.PULSE_CATEGORIES_MANAGE)
    # This is a separate permission, not implicitly granted by category management.
    required = (AccessPermission.PULSE_TASKS_VIEW, AccessPermission.PULSE_TASKS_MANAGE)
    if not all(membership_has_permission(actor, perm) for perm in required):
        raise PermissionDenied("Work management permission is required to import works.")
    batch = get_object_or_404(PulseWorkImportBatch.objects.select_for_update(),
                              pk=batch_id, project=project, uploaded_by=actor)
    if batch.status != PulseWorkImportBatch.Status.PREVIEW:
        raise ValidationError("This import has already been applied or is no longer available.")
    if not batch.preview_expires_at or batch.preview_expires_at <= timezone.now():
        raise ValidationError("The import preview has expired. Upload the file again.")
    preview = batch.preview_data
    if not preview or preview.get("errors") or preview.get("sha256") != batch.sha256:
        raise ValidationError("The saved import preview is not valid. Upload the file again.")
    decisions = resolve_decisions(preview["items"], decisions, mode)
    actions = []
    progress_change = False
    for item in preview["items"]:
        key = str(item["index"])
        choice = decisions[key]
        fields = selected_fields(item, choice) if item["kind"] == "changed" else set()
        if item["kind"] == "changed" and not fields:
            choice = "keep"
        actions.append((item, choice, fields))
        if (choice == "create" and item["progress"] != 0) or "progress" in fields:
            progress_change = True
    if progress_change and not _has_progress_authority(actor):
        raise PermissionDenied("Progress update permission is required to import nonzero or changed percentages.")

    # Validate stale source assumptions BEFORE any new categories or works exist.
    existing_categories = {c.code: c for c in PulseWorkCategory.objects.select_for_update().filter(project=project)}
    for saved in preview["category_names"]:
        cat = existing_categories.get(saved["code"])
        if "before_section" in saved and saved["before_section"] != (cat.section if cat else None):
            raise ValidationError("Category section changed since preview. Upload the file again.")
    for item, choice, fields in actions:
        cat = existing_categories.get(item["category_code"])
        if cat and cat.name.casefold() != item["category_name"].casefold():
            raise ValidationError(
                f"Category '{cat.name}' no longer matches the Excel heading on row "
                f"{item['row']}. Upload the workbook again."
            )
        if cat and cat.archived_at:
            raise ValidationError(f"Category '{cat.name}' was archived after the preview. Reupload the workbook.")
        candidates = PulseTask.objects.select_for_update().filter(category__project=project, category__code=item["category_code"])
        if item.get("work_id"):
            candidates = candidates.filter(pk=item["work_id"])
        else:
            candidates = candidates.filter(serial_number__iexact=item["serial"])
        matches = list(candidates[:2])
        if len(matches) > 1:
            raise ValidationError(
                f"Work SN '{item['serial']}' on Excel row {item['row']} is ambiguous. "
                "Resolve duplicate serial numbers and upload again."
            )
        existing = matches[0] if matches else None
        if item["existing_id"]:
            current_values = _task_values(existing) if existing else {}
            if not existing or existing.pk != item["existing_id"] or any(
                current_values.get(key) != value
                for key, value in item["before"].items()
            ):
                raise ValidationError(f"Work on Excel row {item['row']} changed since preview. Upload the file again.")
        elif existing is not None:
            raise ValidationError(f"Work on Excel row {item['row']} now exists. Upload the file again.")
        if choice == "create" and PulseTask.objects.filter(
            category__project=project, category__code=item["category_code"],
            serial_number="", title__iexact=item["title"],
        ).exists():
            raise ValidationError(f"Existing unnumbered work conflicts with Excel row {item['row']}.")

    next_sort = (PulseWorkCategory.objects.filter(project=project).aggregate(Max("sort_order"))["sort_order__max"] or 0) + 1
    created_categories = {}
    for category in preview["category_names"]:
        cat = existing_categories.get(category["code"])
        if cat is None and any(choice == "create" and row["category_code"] == category["code"] for row, choice, fields in actions):
            cat = PulseWorkCategory(project=project, name=category["name"], section=category.get("section", ""),
                                    sort_order=next_sort, created_by=actor)
            cat.save()
            _audit(project, actor, "pulse.category.created", cat, None, _category_snapshot(cat), request)
            existing_categories[category["code"]] = cat
            created_categories[category["code"]] = cat
            next_sort += 1

    undo_entries = []
    counters = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    for item, choice, fields in actions:
        if choice in ("skip", "keep"):
            counters["skipped" if choice == "skip" else "unchanged"] += 1
            continue
        category = existing_categories[item["category_code"]]
        if choice == "create":
            task = PulseTask(
                category=category, serial_number=item["serial"], title=item["title"],
                description=(item.get("description") or "") if item.get("description_provided") else "",
                issues=item.get("issues") or "", remarks=item.get("remarks") or "",
                unit=item.get("unit") or "",
                quantity=Decimal(item["quantity"]) if item.get("quantity") is not None else None,
                status=status_for_percentage(item["progress"]),
                progress_percent=Decimal(str(item["progress"])), sort_order=item["index"],
                created_by=actor, last_import_batch=batch, import_row_number=item["row"],
            )
            fields = {"title", "progress_percent", "status"}
            if item.get("notes_provided"): fields.update(("issues", "remarks"))
            for field in ("description", "unit", "quantity"):
                if item.get(field + "_provided", field != "description"): fields.add(field)
            task.import_provenance = imported_changes({}, {k: v for k, v in _task_snapshot(task).items() if k in fields}, batch.pk, item["row"])
            task.save()
            _audit(project, actor, "pulse.task.imported", task, None, _task_snapshot(task), request)
            if task.progress_percent:
                PulseProgressUpdate.objects.create(
                    task=task, previous_percent=0, new_percent=task.progress_percent,
                    previous_status=PulseTask.Status.NOT_STARTED, new_status=task.status,
                    note=f"Initial completion imported from {batch.filename} / {item.get('source_sheet', preview.get('worksheet', ''))} row {item['row']}.", updated_by=actor,
                )
            counters["created"] += 1
        else:
            task = PulseTask.objects.select_for_update().get(pk=item["existing_id"], category=category)
            before = _task_snapshot(task)
            restore = {k: v for k, v in {**before, "import_provenance": task.import_provenance}.items() if k in RESTORE_FIELDS}
            old_status, old_percent = task.status, task.progress_percent
            for field in fields - {"progress", "quantity"}:
                setattr(task, field, item.get(field) or "")
            if "quantity" in fields:
                task.quantity = Decimal(item["quantity"]) if item.get("quantity") is not None else None
            if "progress" in fields:
                task.progress_percent = Decimal(str(item["progress"]))
                task.status = status_for_percentage(item["progress"])
            task.last_import_batch = batch
            task.import_row_number = item["row"]
            provenance_fields = fields - {"progress"}
            if "progress" in fields:
                provenance_fields.update(("progress_percent", "status"))
            task.import_provenance = imported_changes(task.import_provenance, {k: v for k, v in _task_snapshot(task).items() if k in provenance_fields}, batch.pk, item["row"])
            task.save()
            if (old_status, old_percent) != (task.status, task.progress_percent):
                PulseProgressUpdate.objects.create(
                    task=task, previous_percent=old_percent, new_percent=task.progress_percent,
                    previous_status=old_status, new_status=task.status,
                    note=f"Confirmed Excel reimport from {batch.filename} / {item.get('source_sheet', preview.get('worksheet', ''))} row {item['row']}.", updated_by=actor,
                )
            _audit(project, actor, "pulse.task.import_updated", task, before, _task_snapshot(task), request)
            counters["updated"] += 1
            if not global_child:
                undo_entries.append({"task_id": task.pk, "before": restore, "after": fingerprint(undo_state(task))})
    batch.status = PulseWorkImportBatch.Status.APPLIED
    batch.created_count = counters["created"]
    batch.updated_count = counters["updated"]
    batch.unchanged_count = counters["unchanged"] + counters["skipped"]
    batch.applied_at = timezone.now()
    batch.undo_journal = make_journal(undo_entries, created=counters["created"], global_child=global_child)
    batch.undo_expires_at = timezone.now() + timedelta(days=7) if batch.undo_journal else None
    batch.preview_data = {}  # Do not retain historical work descriptions in staging JSON.
    batch.save(update_fields=["status", "created_count", "updated_count", "unchanged_count", "applied_at", "preview_data", "undo_journal", "undo_expires_at"])
    record_audit_event(
        company=project.company, area=AuditArea.PROJECTS, action="pulse.work_import.applied",
        object_type="project_pulse.PulseWorkImportBatch", object_id=batch.pk,
        object_label=f"{project.code} · {batch.filename}", actor_membership=actor,
        before={}, after={
            "sha256": batch.sha256,
            "worksheet": preview.get("worksheet", ""),
            "layout": preview.get("layout", "canonical_template"),
            "categories_created": len(created_categories),
            "import_mode": mode,
            "source_rows": [{"sheet": row.get("source_sheet", preview.get("worksheet", "")), "row": row["row"], "serial": row["serial"], "category": row["category_code"], "action": choice, "fields": sorted(fields)} for row, choice, fields in actions if choice not in ("skip", "keep")],
            **counters,
        },
        request=request,
    )
    return counters


def undo_state(task):
    return {**_task_snapshot(task), "import_provenance": task.import_provenance,
            "updated_at": task.updated_at.isoformat(),
            "category_updated_at": task.category.updated_at.isoformat()}
