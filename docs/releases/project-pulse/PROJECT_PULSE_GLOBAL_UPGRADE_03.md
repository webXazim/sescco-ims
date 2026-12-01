# Project Pulse global upgrade 03/12 — v1.0.134

Baseline: v1.0.133. Shared workbook parser and three-way comparison engine. No new migration; migration 0010 from U02 is still required.

## Changes
- `importing/workbook.py`: standalone workbook inventory and normalization, used by the existing project importer; global import UI not yet built. Validates package and bounded XML grids before loading; detects report, canonical, blank, quantity-history and unsupported layouts; tracks source row; supports explicit alphabetic serials, inferred sections from consecutive headings, merged vertical notes, quoted literal percent vs Excel fractional percent. Section inference is conservative and visible in preview; existing categories with conflicting sections are blocked rather than moved.
- Numeric Issues values and invalid percentages block affected sheets rather than invent measurements. Blank notes and blank progress preserve existing values. Quantity history is identified and retained as diagnostic rows only; no measurement or financial transactions are created. Original input is never changed.
- `importing/comparison.py`: previous imported vs current vs incoming values; protect manual and legacy values, including manual status when progress would change it. Smart merge only applies known nonconflicting changed fields. Explicit per-field review is server-validated. Replacement cannot modify quantity-tracked progress/planned quantities, does not delete records, and does not reset provenance for unrelated fields. Work matching remains category code + case-insensitive serial, with existing stale-preview and authorization checks. Renames and cross-category matching still require review, not fuzzy matching.
- Project import UI: protected conflicts default to import-new-only, with replace, smart merge and individual review. No-conflict updates use smart merge after confirmation. No new global permissions or financial changes yet.

## Benchmark
See U03_WORKBOOK_BENCHMARK.json. Eight sheets, 878 progress works, 110 categories and three inferred sections. Four progress sheets (771 works) pass parser validation; two RCC civil sheets (107 works) require correction. Empty RCC Finishing is detected. Diriyah's five measurement-history rows are detected but blocked from ordinary import. These are parser counts, not production database imports or project mapping results.

## Verification
Offline (30 tests passed in authoring environment):
```
python -m unittest apps.project_pulse.tests.test_import_intake_policy apps.project_pulse.tests.test_progress_provenance_offline apps.project_pulse.tests.test_unified_workbook_offline
```
Python and modified JS syntax checked. Django integration tests added but not executed because Django is unavailable in authoring environment. Before production: backup, apply U02 migration if pending, run `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `python manage.py migrate`, `python manage.py test apps.project_pulse`, collect static files, and verify import UI and role isolation on staging. Reupload any previews generated on older versions. No claim of runtime or production acceptance.

Next U04: secure global import center, explicit project mapping, cross-project transaction and import history.
