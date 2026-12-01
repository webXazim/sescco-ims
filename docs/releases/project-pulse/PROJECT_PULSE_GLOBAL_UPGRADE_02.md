# Project Pulse global upgrade 02/12 — v1.0.133

Baseline v1.0.132. This is a staging candidate, not production-certified.

## Changes
- Decimal(5,2) completion and append-only progress history; existing equal-category aggregation retained (dashboard still rounded to one decimal).
- Separate issues and remarks for new formatted report imports and work editor. Legacy combined descriptions are retained verbatim; no inferred data migration.
- Optional section label and category name capacity of 500 characters. Category code/identity remains the existing 120-character slug; full section-aware matching/grouping is deferred.
- Quantity progress mode: current planned quantity, completed quantity, known/unknown state, quantity history, explicit recalculation; zero or missing planned total is unknown and excluded from measured averages. Planned-quantity edits require work management in addition to progress update authority. Quantity-tracked work cannot be overwritten by a percentage-only import.
- Field provenance stores last imported values with batch and source row, and most recent manual changes with actor/time. Existing records without a known baseline are treated conservatively. Existing primary keys are preserved. New-only remains the default on changed rows; blank completion preserves existing values in all modes; explicit zero can be used to reset. Field-level conflict labels are present, but smart merge and per-field resolution remain future work.
- Schema migration 0010 expands data fields and invalidates pending previews from the old schema. Applied import batches and existing records remain.

## Verification
18 offline unit tests passed (13 intake/decision, 5 progress/provenance). Real Work Progress report.xlsx package validated. Python compile and JavaScript syntax checks passed. Full Django tests, template rendering, PostgreSQL migration and production browser testing are unverified because Django is unavailable in this environment. The workbook is not yet importable globally; merged cells, hierarchy parsing, quantity layout detection, global mapping and detailed benchmark remain U03–U05. Existing report pages may still need additional unknown-measurement indicators during UI/report phases.

## Deployment checklist (on staging first)
1. Back up the production database and files; retain previous release.
2. With project dependencies installed, run `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `python manage.py migrate --plan`.
3. Run `python manage.py migrate` against staging; `python manage.py test apps.project_pulse`; resolve regressions before deployment. Run broader IMS suite as available.
4. Run `python manage.py collectstatic --noinput` and restart application using existing deployment method. Verify old work records, decimal progress, quantity mode, import preview, expense links, permissions and audit events.
5. Deploy only after acceptance. Roll back using the backed-up database and previous release rather than reversing decimal fields after fractional data is entered.
