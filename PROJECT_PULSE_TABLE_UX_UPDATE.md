# Project Pulse — table scrolling and execution UX update

Baseline: the supplied `apps.zip` (SESCCO IMS 1.0.144, contextual navigation update). This is a UI-only revision to 1.0.144, not a new database release. All production release version checks remain aligned. Global importer retirement and project-specific imports are unchanged.

## Changes
- Removed vertical overscroll containment on all Pulse table wrappers. Short tables allow native document scrolling, and long desktop tables scroll internally with sticky headings and chain to the document at their limits. Mobile and expanded category tables use page scrolling without a nested vertical viewport. Horizontal scrolling is retained.
- The platform input wheel safety guard still prevents numeric, date, time and select value changes. On Pulse only, protected wheel gestures are forwarded through the scrollable ancestors and to the page; other modules retain their existing behavior. Ctrl/Meta-wheel browser zoom is not intercepted on Pulse.
- Scrollable table regions can be focused and operated by keyboard. Responsive table padding, wrapping, filter checkbox sizing and action spacing were improved across work, financial, expense, approval and report pages.
- Quick edit: show selected and edited counts, highlight selected rows and omitted edited rows, validate selected fields before submitting, disable empty selection actions, apply bulk percentage only to percentage-based selected works, and provide a floating Save selected action when the main toolbar is offscreen. Warn before leaving unsaved inline edits, and explicitly warn when saving while other edited rows are unselected. Existing signed row tokens, server-side permissions, validation and atomic write service are unchanged. Unsaved changes are not auto-saved or persisted across a rejected server submission.
- Updated the existing offline route verifier to explicitly recognize the four inactive global-import templates and verify the HTTP 410 retirement handler; all live template route references are still checked.
- Cache tags for changed Pulse CSS/JS were updated. No models, migrations, permission grants, URLs, accounting or import services changed.

## Verification performed
- 82 Project Pulse offline tests passed.
- 10 new Chromium wheel, overflow, keyboard-focus and inline editing checks passed using actual CSS/JS with synthetic fixture HTML.
- 8 existing Chromium contextual navigation checks passed.
- U10 source checks: 795 Python files, 74 route names, 128 permissions, financial/privacy guards, real XLSX and multipage PDF export checks passed.
- Complete production source verification passed.
- Full Django/PostgreSQL tests, actual rendered Django pages and real mobile/touch testing remain pending; Django is not installed in the review environment.

## Deployment
Use the normal source update workflow. Backup the live database and runtime configuration first. Do not overwrite `.env.production`, `.secrets/`, database/media volumes, or local database files. The clean full source archive intentionally omits `db.sqlite3` (empty in the supplied archive), bytecode, `__pycache__` and runtime directories. The optional patch archive contains only changed files, and should be applied only to this exact baseline.

Before deploying:

```bash
bash scripts/verify-production-freeze.sh
python manage.py check
python manage.py test apps.project_pulse
```

Optional browser regression checks (requires Playwright and Chromium):

```bash
python scripts/verify_pulse_context_navigation.py
python scripts/verify_pulse_table_ux.py
```

Use the existing `scripts/deploy-production.sh` procedure to rebuild/collect static files. No new migration is required by this update. Refresh the browser after deployment if stale assets remain.
