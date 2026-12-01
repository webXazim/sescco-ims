#!/usr/bin/env bash
# Run against a disposable staging environment, NOT production credentials.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python -m unittest discover -s apps/project_pulse/tests -p '*offline.py'
python -m unittest apps.project_pulse.tests.test_import_intake_policy
python scripts/project_pulse_u10_offline_checks.py
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
python manage.py test apps.project_pulse apps.accounts
printf '\nAutomated gate passed. PostgreSQL concurrency, migration rehearsal, browser and backup/restore acceptance still required.\n'
