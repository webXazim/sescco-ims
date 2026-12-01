# Project Pulse — contextual animated navigation

Based on SESCCO IMS 1.0.144 and the previous compact-navigation update. No database, migration, permission-catalog or shared module selector changes.

## Navigation
- Workspace mode: Overview, Projects, My works, Company financials, Approvals, Reports, subject to the original permissions.
- Project mode: All projects back link, scoped project switcher, Overview, Execution (Work Categories, All Works), Financials (Financial Overview, Contracts & Forecasts, Budgets, Commitments, Billing & Payments), Expenses (All Expenses, Expense Categories, Expense Approvals), Team and Reports. Only permitted links are rendered. The current route opens its section and selects its active leaf. Project search opens the selected project's overview, as before.
- The workspace links and project selector/menus are mutually exclusive. Branding, account menu, module selector, shell width/resizing and original module switching are preserved.
- Native accessible disclosure groups with single-group expansion, smooth height/opacity transitions on supporting browsers, opening-fade fallback, rotating chevrons, hover transitions, mobile drawer and reduced-motion support. Clicking a group in the collapsed rail expands the sidebar. No animation library is required.
- Import Works remains available in the Work Categories and All Works page actions (when authorized and editable); the import workflow retains its navigation tabs. Redundant execution and financial section tabs are no longer displayed on the main pages.

## Global importer retirement (retained from previous update)
All former `/app/project-pulse/imports/…` endpoints return HTTP 410 without accessing or changing import records. Historical records, worksheet aliases, old permission identifiers and expiry cleanup are retained. Project-specific import, preview, apply, revert and blank/current template downloads are unchanged.

## Verification
- 82 offline Project Pulse tests; U10 Python AST, route/template, permission, security/financial and real XLSX/PDF checks; release consistency; JavaScript syntax; 8 offline Chromium fixture checks for navigation, accordion, keyboard, project-switcher disclosure, icon rail, mobile drawer and reduced motion.
- Added/updated Django regression assertions for mutually exclusive modes, module selector preservation, active project groups, project-specific imports and scoped permissions. Full Django/database tests could not run here because Django is unavailable. The older U5 standalone parser harness already fails on the unchanged baseline because it expects the pre-refactor parse_workbook definition; the current offline test suite passes. The original HTTP-based browser fixture cannot navigate to localhost in this environment; the new offline fixture uses actual CSS/JS with local synthetic markup and stubbed search. It does not certify live Django rendering or live project search.

## Before deployment
Back up the database and configuration; preserve `.env`, persistent volumes and production settings. Apply source changes using the existing deployment procedure in `deploy.md`, including collecting static assets and restarting the app. No new migration is included.

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps.project_pulse
python -m unittest discover -s apps/project_pulse/tests -p 'test_*offline.py'
python scripts/project_pulse_u10_offline_checks.py
python scripts/verify-current-release.py
```

Optional browser fixture (requires Playwright and Chromium): `python scripts/verify_pulse_context_navigation.py`.
