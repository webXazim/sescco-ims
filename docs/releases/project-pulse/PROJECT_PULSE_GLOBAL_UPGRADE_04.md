# Project Pulse global upgrade 04/12 — v1.0.135

## Changes
- Import Center in Projects and workspace navigation. Whole workbook staged as normalized JSON, not retained as a file.
- Global permission `pulse.global_import.manage` granted only to built-in owner profiles by migration. Custom profiles require an explicit grant plus project, category, work and progress permissions. Access is checked again at commit. Existing custom profiles do not gain the permission automatically.
- Exact normalized code/name suggestions; ambiguous mappings are not suggested. Existing active authorized projects only; no project creation. Explicit mapping confirmation. Several sheets can be combined into a single project only if category/serial identities are disjoint and category/section definitions agree.
- Sheets with parsing errors, hidden sheets, empty sheets and measurement history are excluded. Correct source data and reupload. Existing-data comparison errors block that mapped project; other projects can be selected.
- Ordinary updates use smart mode with no replacement prompt. Projects with protected fields (including unknown legacy baselines) require new-only, replace, smart, or individual review choice. Individual field checkboxes require JavaScript; without JS review mode keeps existing fields.
- Outer database transaction commits all selected projects, each using the existing locked single-project service. Checks stale state and repeated submissions. One live batch per uploader, 1-hour expiry; completion/cancellation clears staging. Batch history is personal and company-scoped. Result access rechecks project scope. Batch audit includes worksheet/row identities. No finance mutations.

## Real workbook offline benchmark
8 worksheets, 878 parsed works, 771 in four valid sheets; 107 in two sheets with validation errors. RCC Finishing empty and Diriyah quantity history excluded. No production project matching or database commit performed here.

## Deployment and verification
Back up before migration. Apply with the established deployment process (`python manage.py migrate` in configured environment). New migrations `accounts.0026_pulse_global_import_authority`, `project_pulse.0011_global_work_import` plus existing U02 migration if not installed. Grant custom users permission explicitly through Access Profiles. Run `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `python manage.py test apps.project_pulse apps.accounts` on staging. Schedule `python manage.py expire_pulse_imports` hourly (also runs on global upload/history access). Test real browser upload/mapping/review, cross-company isolation and rollback before production.

41 offline tests passed (30 existing + 11 global mapping policy tests). Python AST and JS syntax verified. Added database tests for commit/replay, rollback, cross-company isolation, revoked permissions and expiration. Django is not installed in this review environment, so DB migration, ORM, and browser tests are not executed or certified. Alias persistence, apply-to-all convenience controls, editable parser exception resolution and final template redesign remain future work. The supplied workbook is not bundled to avoid retaining project data.
