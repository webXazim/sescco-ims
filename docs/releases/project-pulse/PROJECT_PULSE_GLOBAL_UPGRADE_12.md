# Project Pulse U12 — v1.0.143 release candidate

Baseline: complete v1.0.142 U11 package. The 12 planned phases have reached the final release-candidate stage; production certification is NOT complete.

## Changes
- Update-only single-project imports now retain a bounded (12 MiB), versioned seven-day undo journal. Only an active built-in company owner with all work/progress permissions and project access can reverse the latest eligible batch using the Import Works page and explicit POST confirmation.
- Reversal checks the entire post-import work snapshot, task timestamp, provenance, category timestamp, import identity, project scope and later imports, before restoring any row. Restores existing records in a transaction, never deletes or recreates tasks, leaves financial records untouched, appends progress history and audit events. Old journals are consumed on success.
- Legacy batches, global child batches, batches creating any work, oversized/empty journals, expired journals and any modified affected work cannot be automatically reversed. No batch undo for global imports is claimed.
- Expired project preview content and undo journals are purged by `python manage.py expire_pulse_imports`; run this hourly via the deployment scheduler. Global preview expiry is still supported. Expired project previews cannot be opened. Import responses have no-store cache controls. Single-project preview size is bounded, actor permissions refreshed at commit and hidden single sheets rejected.
- Import history shows reversal date. Original workbook remains unmodified.

## Required migration
`project_pulse.0016_import_undo_journal` (additive fields). Earlier migrations through accounts 0027 and project_pulse 0015 remain required if upgrading from an earlier release.

## Verified locally
95 offline tests (82 discovery + 13 intake), Python AST, 79 route references, 128 permission catalog entries, source security checks and real XLSX/PDF generation. Original workbook: 8 sheets, 878 progress rows; 771 in four eligible sheets, 107 in two sheets with source exceptions (34 and 12 validation messages respectively); empty RCC finishing and unsupported Diriyah quantity history excluded. No actual DB writes were tested. New reversal integration tests are provided but unexecuted. Django not installed; manage.py check fails on import. This is not a production-ready certification.

## Staging and deployment gate
1. Back up the production database and private uploaded evidence and preserve current deployment source/configuration. Verify backups and restore a copy into an isolated staging database with production-equivalent PostgreSQL. Do not execute tests using production credentials.
2. Install the pinned dependencies from requirements/production.txt. Run `bash scripts/verify-project-pulse-u12.sh` against staging. Resolve any failure, including unrelated migrations; do not fake migrations or discard history.
3. Rehearse `python manage.py migrate` against the restored copy, then compare project/category/task, expense/payment, budget, contract, billing and other module record counts and sampled values before/after. Confirm `python manage.py check` and `python manage.py makemigrations --check --dry-run`.
4. Browser-test desktop and mobile navigation, project switcher, scoped searches, inline/bulk edits, financial overview and report exports with owner and restricted manager accounts. Test cross-company access via direct URLs and revoked permissions on existing import previews. Review global workbook mapping, invalid-sheet exclusion, duplicate reimport, manual edit protection for new-only/replace/smart/review, stale concurrent edits, and failed multi-project commit rollback. Test on PostgreSQL with concurrent sessions; SQLite does not certify row locking.
5. Test approved budgets/expenses, commitments, invoice certification, retention, advance recovery, receipts/reversal and confidential financial permissions, plus expense/payroll/inventory cross-module regression. Validate update-only rollback, subsequent changes blocking rollback, forbidden global/creation rollback, expiry and report history. Test restoration of backup separately.
6. Schedule `python manage.py expire_pulse_imports` hourly; verify retention cleanup. Deploy only after all checks pass and the owner approves maintenance. Follow existing deployment scripts and release backup guidance. For production rollback, coordinate code and DB restoration; never blindly reverse schema if newer financial/work data exists.

## Remaining boundaries
No automatic global or creation rollback; no legacy undo reconstruction. RCC source exceptions require workbook correction, and Diriyah quantity history needs an explicitly designed measurement import. Quantity measurements are app-managed, not writable via Excel exchange. Full runtime/browser/ORM/migration/security certification is pending. Billing credit notes/cancellations, partial receipt reversals, and billing evidence uploads remain future work; no ZATCA tax invoice generation. Existing work-progress import and financial ledgers remain independent of Payroll and Inventory.
