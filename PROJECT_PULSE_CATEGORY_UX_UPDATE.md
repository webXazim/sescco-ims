# Project Pulse UX2 — category work register

Baseline: `SESCCO-IMS-v1.0.144-Pulse-UX1.zip`. Application version remains 1.0.144. No migration or permission change. The global importer remains retired.

- Replaced the category-detail Quick Edit column with a selection checkbox at the start of each editable row and a combined completion/measurement cell. Saved completion stays visibly separate from unsaved input. Quantity-based progress retains its own input and is excluded from bulk percentage filling.
- Added a native notes/status dialog. Apply stages only the changed fields and selects the work; Cancel and Escape restore the last staged values. Notes remain part of the existing signed, form-associated execution payload and are saved only via Save selected works. A preview identifies unsaved notes; text is inserted without HTML interpretation. If dialogs/JavaScript are unavailable, use the existing History/progress page for notes edits.
- Removed the category-detail table's internal vertical scroll viewport. Horizontal overflow remains accessible, and the earlier wheel guard remains active. The page uses the existing floating Save action and unsaved-edit warnings. Other work tables retain their current editing structure, with consistent input styling.
- Added category-scoped search (title, SN, unit, description, issues and remarks), status filtering and result counts. Filters are preserved across pagination and existing save redirects. Category-wide summary totals remain independent of the filter. Cancelled/archived works remain excluded as before.
- Reduced duplicate headings and made the progress/budget/expense summary compact. Financial information follows the existing permissions; action links, work IDs, data, audit, concurrency tokens and reimport protection are preserved.

## Verification
- 82 offline Project Pulse policy tests and 13 import intake tests passed.
- 9 category register browser fixture tests passed with production CSS/JS and the actual notes template populated with sample data.
- Source-level checks and full production source verification passed. See the browser and offline scripts for reproducibility.
- Two additional Django integration tests cover scoped filtering, whole-category metrics and the existing save endpoint. Django is not installed in this environment, so live template rendering, database transactions and actual deployment remain to be verified. Browser tests use synthetic table/form markup, not a connected Django server.

## Deployment
Apply the full source archive or overlay the patch on UX1 only. Keep production environment files, secrets, database/media volumes and backups intact. The application release version remains 1.0.144; CSS and execution.js asset tags are bumped to `pulse-ux2`.

```bash
bash scripts/verify-production-freeze.sh
python manage.py check
python manage.py test apps.project_pulse
```

Optional (Chromium + Playwright):

```bash
python scripts/verify_pulse_category_ux.py
python scripts/verify_pulse_table_ux.py
python scripts/verify_pulse_context_navigation.py
```

Use the normal deployment procedure only after a successful Git update and staging checks. No new database migration is required. Unsaved edits are not persisted across a rejected server submission; existing authorization and transaction behavior is unchanged.
