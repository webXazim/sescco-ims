#!/usr/bin/env python3
"""Current-release source and authorization checks for SESCCO IMS v1.0.144.

Historical merge/release verifier scripts and manifests are immutable baseline
artifacts for 1.0.117. This verifier checks the actual upgrade in its current
state, rather than falsely requiring the historical version and 97 permissions.
Must be combined with verify-merge-baseline.sh and Django runtime checks.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.0.144"
HISTORIC = "1.0.117"


def fail(message: str) -> None:
    raise SystemExit(f"CURRENT RELEASE ERROR: {message}")


def read(path: str) -> str:
    file = ROOT / path
    if not file.is_file():
        fail(f"missing required file: {path}")
    return file.read_text(encoding="utf-8")


def check() -> None:
    if read("VERSION").strip() != VERSION:
        fail(
            f"VERSION must match current release {VERSION}. "
            "If a Git update was blocked, follow 'Recover a blocked Git update' "
            "in deploy.md on origin/main."
        )
    if f"APP_VERSION={VERSION}" not in read(".env.production.example"):
        fail("Production environment template has a mismatched application version")
    # Preserve historical release-candidate identity, not overwrite its release
    # or frozen hashes whenever a new application module is added.
    prior = json.loads(read("merge/release-candidate.json"))
    if prior.get("release") != HISTORIC or prior.get("feature_freeze") is not True:
        fail("Legacy 1.0.117 release-candidate provenance changed")
    if prior.get("deployment_entrypoint") != "scripts/deploy-production.sh":
        fail("Canonical deployment entrypoint changed")
    for script in (
        "scripts/verify-release-candidate.py",
        "scripts/verify-granular-access-authority.py",
        "scripts/verify-single-access-authority.py",
    ):
        if HISTORIC not in read(script):
            fail(f"Historical baseline verifier unexpectedly modified: {script}")
    # The active catalog must agree exactly with the latest DB check constraint,
    # including all new Project Pulse grants. No role can silently gain grants
    # that the database/access-profile authority does not know about.
    c = ast.parse(read("apps/accounts/access_catalog.py"))
    enum = next((n for n in c.body if isinstance(n, ast.ClassDef) and n.name == "AccessPermission"), None)
    if enum is None:
        fail("Missing AccessPermission enum")
    codes = [n.value.value for n in enum.body if isinstance(n, ast.Assign)
             and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)]
    if len(codes) != len(set(codes)) or len(codes) != 128:
        fail(f"Access catalog must contain 128 unique v1.0.144 permissions, found {len(codes)}")
    pulse = {x for x in codes if x.startswith("pulse.")}
    if len(pulse) != 31:
        fail(f"Project Pulse requires 31 explicit permissions, found {len(pulse)}")
    essential = {
        "access.profiles.manage", "inventory.stock.approve",
        "pulse.projects.view", "pulse.team.manage", "pulse.tasks.manage",
        "pulse.progress.update", "pulse.expenses.view", "pulse.expenses.approve",
        "pulse.budgets.view", "pulse.budgets.approve",
        "pulse.financials.view", "pulse.reports.export",
        "pulse.global_import.manage", "pulse.billing.view", "pulse.billing.manage", "pulse.billing.approve",
    }
    if essential - set(codes):
        fail(f"Critical permissions missing: {sorted(essential-set(codes))}")
    m = ast.parse(read("apps/accounts/migrations/0026_pulse_global_import_authority.py"))
    assignments = [n.value for n in m.body if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "ALL_PERMISSIONS" for t in n.targets)]
    if len(assignments) != 1:
        fail("Missing frozen global-import permission catalog")
    old = ast.literal_eval(assignments[0])
    billing = ast.parse(read("apps/accounts/migrations/0027_pulse_billing_authority.py"))
    new = [n.value for n in billing.body if isinstance(n, ast.Assign)
           and any(isinstance(t, ast.Name) and t.id == "NEW" for t in n.targets)]
    if len(new) != 1 or ast.literal_eval(new[0]) != ("pulse.billing.view", "pulse.billing.manage", "pulse.billing.approve"):
        fail("Billing permission migration is inconsistent")
    expected_old = ast.parse("import_module('apps.accounts.migrations.0026_pulse_global_import_authority').ALL_PERMISSIONS", mode="eval").body
    old_expr = [n.value for n in billing.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "OLD" for t in n.targets)]
    if len(old_expr) != 1 or ast.dump(old_expr[0]) != ast.dump(expected_old):
        fail("Billing permission migration predecessor changed")
    expected_expr = ast.parse("list(OLD[:OLD.index('pulse.global_import.manage')]+NEW+OLD[OLD.index('pulse.global_import.manage'):])", mode="eval").body
    constraints = [kw.value for n in ast.walk(billing) if isinstance(n, ast.Call)
                   for kw in n.keywords if kw.arg == "permission__in" and isinstance(kw.value, ast.Call)]
    if len(constraints) != 1 or ast.dump(constraints[0]) != ast.dump(expected_expr):
        fail("Billing database constraint expression changed")
    i = old.index("pulse.global_import.manage")
    expected = old[:i] + ast.literal_eval(new[0]) + old[i:]
    if list(expected) != codes:
        fail("Active permission catalog does not match latest database constraint migration")
    # Project Managers can be assigned All or Selected projects by an authorized
    # administrator. None is disallowed, and Inventory remains limited by
    # company/project/location scope plus its independent approval assignee.
    users = read("apps/accounts/user_management.py")
    inventory_access = read("apps/inventory/access.py")
    for marker in ('scope_assignment.project_mode == ScopeMode.NONE',
                   'target.project_scope_mode == ScopeMode.NONE'):
        if marker not in users:
            fail(f"Project Manager scope validation missing: {marker}")
    for marker in ('project_mode == "all"', 'mode == "all"',
                   'company_id=membership.company_id'):
        if marker not in inventory_access:
            fail(f"Project Manager Inventory scope handling missing: {marker}")
    # Protect independently-scoped project records, receipt privacy, and the
    # deployment's actual service/data boundaries.
    for file, must_contain in {
        "config/settings/base.py": ["apps.project_pulse.apps.ProjectPulseConfig", 'AUTH_USER_MODEL = "accounts.User"'],
        "config/urls.py": ['"app/project-pulse/"'],
        "apps/accounts/modules.py": ['PROJECT_PULSE = "project_pulse"'],
        "docker-compose.yml": ["name: ims_pulse_private_data", "- ims_pulse_private_data:/app/private_uploads"],
        "scripts/backup.sh": ["pulse_private"],
        "scripts/restore.sh": ["pulse_private"],
        "scripts/deploy-production.sh": ["scripts/verify-production-freeze.sh", "scripts/release-tasks.sh"],
        "scripts/release-tasks.sh": ["run_manage test apps.project_pulse --noinput", "merge_access_report --fail-on-errors", "migrate --check"],
        "nginx/default.conf": ["location /media/", "return 404;"],
    }.items():
        content = read(file)
        for needle in must_contain:
            if needle not in content:
                fail(f"{file} missing required gate/marker: {needle}")
    # Do not permit accidental removal of Project Pulse schema or access migrations.
    for number in range(1, 17):
        if not list((ROOT / "apps/project_pulse/migrations").glob(f"{number:04d}_*.py")):
            fail(f"Missing Project Pulse migration {number:04d}")
    for number in range(17, 28):
        if not list((ROOT / "apps/accounts/migrations").glob(f"{number:04d}_*.py")):
            fail(f"Missing access authority migration {number:04d}")
    for file in (ROOT / "apps/project_pulse").rglob("*.py"):
        ast.parse(file.read_text(encoding="utf-8-sig"), filename=str(file))
    for file in (ROOT / "apps/accounts").rglob("*.py"):
        ast.parse(file.read_text(encoding="utf-8-sig"), filename=str(file))
    # The global number-wheel safety guard must load in every interactive module.
    # Enforce a single server policy in stock forms, services, import previews,
    # models and migrations, not just an HTML number-input step attribute.
    for file, markers in {
        "apps/inventory/quantity_policy.py": ["COUNTABLE_UNIT_ALIASES", "def allows_fractional", "def is_whole"],
        "apps/inventory/models.py": ["def permits_fractional_quantity", "is_named_countable", "unchanged_legacy"],
        "apps/inventory/services/stock.py": ["not allows_fractional(unit)", "not is_whole(new_balance)"],
        "apps/inventory/forms.py": ["enforce_whole_unit_quantity", "permits_fractional_quantity"],
        "apps/data_exchange/services/importing.py": ["not allows_fractional(unit)", "is_whole(cleaned"],
        "apps/inventory/migrations/0020_enforce_countable_units.py": ["RunPython(enforce_countable", "StockItem quantities"],
    }.items():
        content = read(file)
        for marker in markers:
            if marker not in content:
                fail(f"Countable quantity policy missing: {file}: {marker}")
    wheel_guard = read("static/platform/js/prevent-wheel-value-changes.js")
    if 'event.preventDefault()' not in wheel_guard or 'passive: false' not in wheel_guard:
        fail("Numeric mouse-wheel input guard is not active")
    for template in ("templates/base.html", "templates/payroll/app.html",
                     "templates/project_pulse/base.html", "templates/sourcing/base.html",
                     "templates/accounts/administration.html",
                     "templates/registration/login.html", "templates/registration/change_password.html"):
        if "platform/js/prevent-wheel-value-changes.js" not in read(template):
            fail(f"{template} missing numeric wheel guard")
    # Fail closed if the canonical UI reintroduces old cache tags.
    payroll = read("templates/payroll/app.html")
    for asset in ("payroll-controls.css", "payroll/js/app.js"):
        if f"{asset}' %}}?v={VERSION}" not in payroll:
            fail(f"Current-version cache tag missing for {asset}")
    print(f"Current SESCCO release {VERSION} validated: {len(codes)} permissions, "
          f"{len(pulse)} Project Pulse permissions, migrated authority, deployment boundaries.")


if __name__ == "__main__":
    check()
