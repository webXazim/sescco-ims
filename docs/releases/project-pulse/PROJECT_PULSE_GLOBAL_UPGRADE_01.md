# Project Pulse global upgrade 01/12 — v1.0.132

Baseline: uploaded v1.0.131. This is a foundation release, not the global importer.

## Changes
- Shared `importing/security.py` validates XLSX archives before the existing parser: upload/expanded limits, member and worksheet caps, path/duplicate validation, encrypted/active/embedded content rejection, external relationships and unsafe XML rejection. Ordinary external hyperlinks are also rejected by design.
- Shared `importing/decisions.py` resolves decisions using only the saved preview. Existing project-specific import screen offers new only (default), replace matched + new, or individual review whenever changed records exist. Bulk replace preserves blank progress for existing records. Individual explicit reset remains compatible with old behavior. Existing permissions, row identities, stale preview checks, atomic writes and audit records are retained. Audit includes selected mode.
- Existing schema, URLs, permission catalog and migrations unchanged. No database migration required in this release.
- Conservative detection: any changed existing record triggers the choice, whether edited in-app or changed in Excel. Exact three-way provenance and field-level conflicts are later upgrades. Full global multi-project import, decimal progress, finance and navigation remain pending.

## Verification
- 13 offline unit tests passed (XLSX package checks and decisions).
- Supplied Work Progress report.xlsx passes intake validation; no claim of successful full import.
- Python compilation and JS syntax checked. Django not installed; package installation unavailable. Django integration tests added but NOT run. Run on staging before production.

```sh
python -m pip install -r requirements/development.txt
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps.project_pulse.tests
python manage.py test
python manage.py collectstatic --noinput
```

Use your existing deployment process; back up the database first. Keep deployment .env, database, media and existing Git repository. Source ZIP intentionally excludes Git metadata, caches, local SQLite, backups and secrets. Next: Upgrade 02 — work data model and persistent import provenance.
