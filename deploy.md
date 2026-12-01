# Supplier Timesheet Pack v3 Supplier Delivery Cutover — Upgrade 12/14

This package makes the v3 **Supplier Monthly Timesheet Pack** the primary outbound supplier timesheet without changing Payroll or financial authority. There is **no database migration** and no historical document rewrite. Supplier Invoice Received remains an inbound SESCCO record and is not available for outbound supplier issue.

After deployment, smoke-test one finalized v3 Timesheet Pack through **Documents → Delivery**: confirm supplier master contact defaults, the suggested `SESCCO_<supplier>_<project>_<period>_Supplier-Timesheet-Pack_<STP-number>.pdf` filename, the secure **Open Full Pack** link, and that acknowledgement records receipt only. Also confirm a legacy Supplier Timesheet Statement still appears for a period/source where no v3 replacement exists.

Production certification additionally runs `apps.documents.tests.test_v3_supplier_delivery_cutover` and `scripts/verify-payroll-document-v3-supplier-delivery-cutover.py` together with all earlier document-v3 gates.

# Supplier Timesheet Pack v3 Financial Document Reconciliation — Upgrade 11/14

This package reconciles the three Rental supplier-finance documents on top of the Upgrade 10 Documents workspace: **Supplier Settlement Statement**, **Supplier Invoice Received**, and **Supplier Payment Advice**. It introduces **no migration**, does not rewrite historical documents, and does not change Rental settlement, invoice-payable, payment, or accounting formulas.

Newly finalized Settlement/Invoice documents freeze the approved Supplier Settlement revision/fingerprint and the Locked Rental Timesheet revision used by that settlement. Supplier Invoice Received explicitly matches its subtotal to the approved settlement net and remains a record of an invoice **received from the supplier**. Payment Advice now proves that all frozen allocations add exactly to the Paid supplier-payment amount and includes each allocation's settlement net, source-timesheet revision, and supplier-invoice reference when one exists.

Historical v2 financial documents remain valid even though they predate the new optional reconciliation contract. Supplier settlement/payment financial authority remains independent of whether a Supplier Timesheet Pack has been generated.

After deployment, `python manage.py showmigrations documents` should still end at `0003_supplier_timesheet_pack_type`. Production certification additionally runs `apps.documents.tests.test_v3_financial_document_reconciliation` and `scripts/verify-payroll-document-v3-financial-reconciliation.py` together with all earlier v3 suites.

> Release 1.0.117 is a production static-manifest deployment hotfix over 1.0.116. It keeps production ManifestStaticFilesStorage and HTTPS enforcement unchanged, makes Sourcing HTTP tests independent of the not-yet-collected production manifest, and adds a post-collectstatic manifest check for every Sourcing CSS/JS asset before live cutover. No database, permission, Payroll, Inventory, Sourcing business-rule or production security-setting change is introduced.


The merged IMS + Payroll platform is isolated from SESCCO and keeps the existing IMS deployment identity:

- SESCCO: `127.0.0.1:8081`
- IMS: `127.0.0.1:8087`
- Separate PostgreSQL database and volume
- Separate media/static volumes and Docker networks
- Host Nginx owns public ports `80/443`
- Standard inventory units seed automatically
- Projects, users, and inventory start empty

Replace `YOUR_REAL_EMAIL` below.

## 1. Create the Cloudflare DNS record

In Cloudflare for `sescco.com`, add:

```text
Type: A
Name: ms
IPv4: 31.70.114.86
Proxy status: DNS only
TTL: Auto
```

Keep it DNS-only until the TLS certificate is installed.

Verify:

```sh
dig +short ms.sescco.com
```

Expected:

```text
31.70.114.86
```

## 2. Verify the project location

Connect:

```sh
ssh deploy@31.70.114.86
```

Check:

```sh
cd /opt/sites/ims
pwd
ls -la
```

You must see:

```text
docker-compose.yml
Dockerfile
manage.py
scripts/
deploy/
nginx/
```

Confirm the root is correct:

```sh
test -f docker-compose.yml && echo "IMS project root is correct"
```

If this message does not appear, the archive may have created a nested directory. Locate it:

```sh
find /opt/sites/ims -maxdepth 2 -name docker-compose.yml -print
```

Then `cd` to the directory containing `docker-compose.yml`.

## 3. Set ownership

```sh
sudo chown -R deploy:deploy /opt/sites/ims
cd /opt/sites/ims
```

## 4. Check that port 8087 is available

```sh
sudo ss -lntp | grep ':8087' || echo "Port 8087 is available"
```

If it reports only “available,” continue.

Check existing Docker projects:

```sh
sudo docker compose ls
```

## 5. Create the production environment

```sh
cd /opt/sites/ims
bash scripts/create-production-env.sh
```

The command above copies the complete template, generates independent Django,
Payroll, and PostgreSQL secrets, and applies mode `600`. To generate values
manually instead, use:

```sh
DJANGO_SECRET=$(openssl rand -hex 64)
DATABASE_PASSWORD=$(openssl rand -hex 48)
PAYROLL_KEY=$(openssl rand -base64 32 | tr "+/" "-_" | tr -d "\n")

sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=${DJANGO_SECRET}|" .env.production
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${DATABASE_PASSWORD}|" .env.production
sed -i "s|^PAYROLL_FIELD_ENCRYPTION_KEY=.*|PAYROLL_FIELD_ENCRYPTION_KEY=${PAYROLL_KEY}|" .env.production

unset DJANGO_SECRET
unset DATABASE_PASSWORD
unset PAYROLL_KEY
```

Confirm no placeholders remain:

```sh
if grep -nE 'replace-with|development-only|changeme|example-password' .env.production; then
    echo "ERROR: Placeholder values remain"
else
    echo "Production secrets are configured"
fi
```

Review the non-secret deployment values:

```sh
grep -E '^(COMPOSE_PROJECT_NAME|IMS_HTTP_PORT|IMS_USE_SHARED_PROXY|DJANGO_ALLOWED_HOSTS|DJANGO_CSRF_TRUSTED_ORIGINS|POSTGRES_DB|POSTGRES_USER)=' .env.production
```

Expected:

```env
COMPOSE_PROJECT_NAME=ims
IMS_HTTP_PORT=8087
IMS_USE_SHARED_PROXY=0
IMS_PUBLIC_DOMAIN=ms.sescco.com
DJANGO_ALLOWED_HOSTS=ms.sescco.com,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://ms.sescco.com
DJANGO_TRUSTED_PROXY_IPS=127.0.0.1,::1,172.20.0.0/16
POSTGRES_DB=ims_inventory
POSTGRES_USER=ims_inventory
```

## 6. Make scripts executable

```sh
chmod +x scripts/*.sh
chmod +x scripts/lib/*.sh
```

## 7. Run the preflight validation

```sh
sudo ./scripts/preflight.sh
```

Expected final message:

```text
Preflight passed
```

## 7A. Final Sourcing browser rehearsal gate

On the benchmark rehearsal deployment, after seeding and before production cutover, run the live Chromium Sourcing journey with a Sourcing edit-capable benchmark account:

```sh
export IMS_SOURCING_BROWSER_PASSWORD='REDACTED'
python scripts/certify-sourcing-browser-e2e.py \
  --base-url https://<rehearsal-host> \
  --username <sourcing-benchmark-user> \
  --password-env IMS_SOURCING_BROWSER_PASSWORD
```

Keep the generated `sourcing-browser-certification.json` with the release evidence.

## 8. Deploy IMS

```sh
sudo ./scripts/deploy-production.sh
```

This will:

- Build the IMS image
- Start its isolated PostgreSQL
- Create a pre-deployment database/media backup
- Run Django deployment/schema checks against the new image
- Apply migrations and all merge reconciliation commands
- Collect static files without clearing previous release assets
- Start Gunicorn and the IMS gateway
- Run production checks
- Test the local health endpoint

It will not restart, stop, or modify SESCCO.

## 9. Check IMS containers

```sh
sudo docker compose --env-file .env.production ps
```

Expected services:

```text
ims-db
ims-web
ims-gateway
```

They should all be running and healthy.

Check both projects:

```sh
sudo docker compose ls
```

Check IMS logs:

```sh
sudo docker compose --env-file .env.production logs --tail=100 ims_db
sudo docker compose --env-file .env.production logs --tail=100 ims_web
sudo docker compose --env-file .env.production logs --tail=100 ims_gateway
```

## 10. Test IMS internally

```sh
curl -i \
  -H "Host: ms.sescco.com" \
  -H "X-Forwarded-Proto: https" \
  http://127.0.0.1:8087/app/health/ready/
```

Expected:

```json
{"status":"ok","service":"ims-platform","version":"1.0.1","database":"ready","migrations":"ready"}
```

Confirm the port is loopback-only:

```sh
sudo ss -lntp | grep ':8087'
```

Expected binding:

```text
127.0.0.1:8087
```

## 11. Install the temporary Nginx configuration

```sh
cd /opt/sites/ims

sudo mkdir -p /var/www/certbot

sudo cp \
  deploy/host-nginx/ms.sescco.com.bootstrap.conf \
  /etc/nginx/sites-available/ms.sescco.com

sudo ln -sfn \
  /etc/nginx/sites-available/ms.sescco.com \
  /etc/nginx/sites-enabled/ms.sescco.com
```

Validate and reload:

```sh
sudo nginx -t
sudo systemctl reload nginx
sudo systemctl status nginx --no-pager
```

Test HTTP:

```sh
curl -I http://ms.sescco.com/login/
```

A redirect to HTTPS is acceptable.

## 12. Obtain the TLS certificate

Cloudflare must still be DNS-only.

```sh
sudo certbot certonly \
  --webroot \
  -w /var/www/certbot \
  -d ms.sescco.com \
  --agree-tos \
  --email YOUR_REAL_EMAIL \
  --no-eff-email
```

Confirm the certificate:

```sh
sudo certbot certificates
```

## 13. Install the final HTTPS configuration

```sh
cd /opt/sites/ims

sudo cp \
  deploy/host-nginx/ms.sescco.com.conf \
  /etc/nginx/sites-available/ms.sescco.com

sudo nginx -t
sudo systemctl reload nginx
```

Confirm Nginx is listening:

```sh
sudo ss -lntp | grep -E ':(80|443)\b'
```

## 14. Test IMS publicly

```sh
curl -I https://ms.sescco.com/login/
curl -fsS https://ms.sescco.com/app/health/ready/
```

Expected health result:

```json
{"status":"ok","service":"ims-platform","version":"1.0.1","database":"ready","migrations":"ready"}
```

Open:

```text
https://ms.sescco.com/login/
```

Test certificate renewal:

```sh
sudo certbot renew --dry-run
```

## 15. Enable Cloudflare proxy

After direct HTTPS works:

1. Change `ms.sescco.com` to **Proxied**—orange cloud.
2. Click Save.
3. Ensure Cloudflare SSL/TLS mode is **Full (strict)**.
4. Wait several minutes.

Cloudflare recommends proxying web records and using Full (strict) when the origin has a valid certificate. [Cloudflare proxy documentation](https://developers.cloudflare.com/dns/proxy-status/), [Full (strict) documentation](https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/full-strict/)

Test again:

```sh
curl -I https://ms.sescco.com/login/
curl -fsS https://ms.sescco.com/app/health/ready/
```

## 16. Create the IMS administrator

```sh
cd /opt/sites/ims
sudo ./scripts/create-admin.sh
```

Enter the administrator username, email, and password.

Then sign in:

```text
https://ms.sescco.com/admin/
```

Operational users can subsequently be created with the `Storekeeper` role.

## 17. Create and verify the first backup

Follow [the production backup runbook](docs/PRODUCTION_BACKUPS.md) to configure
seven recent local recovery sets plus 90 days in encrypted Google Drive storage.
A complete set includes the database, media, private Project Pulse evidence,
source bundle, protected production configuration, manifest and checksums.

```sh
cd /opt/sites/ims
bash scripts/backup.sh
```

## 18. Add an automatic daily backup

Use the supplied `ims-backup.service` and `ims-backup.timer` after the manual
Drive upload, downloaded-copy verification, restore rehearsal and monitoring
setup in [the runbook](docs/PRODUCTION_BACKUPS.md). The timer uses 02:20 Asia/Riyadh
with up to 20 minutes of jitter. Remove any old IMS backup cron entry to prevent
duplicate jobs. The recommended consistent capture briefly stops the web writer.

## 19. Routine updates

For a Git checkout on the production `main` branch, update the source and
deploy from `/opt/sites/ims`:

```bash
cd /opt/sites/ims &&
git fetch origin main &&
git merge --ff-only --no-overwrite-ignore FETCH_HEAD &&
sudo bash ./scripts/deploy-production.sh
```

For archive-based installations, preserve `.env.production`, `.secrets/`, and
the configured backup directory when installing a release. Use the same
deployment script once the release files are in place.

### Recover a blocked Git update

If Git reports that local files would be overwritten, the checkout stays at its
old commit. A release archive unpacked over that checkout can leave `VERSION`
and the source verifier from different releases. Run the block below as the
`deploy` user before trying the deployment again. It stashes tracked edits and
saves untracked files that the release would overwrite in a private directory.

```bash
(
  set -e
  cd /opt/sites/ims
  if [ "$(git branch --show-current)" != main ]; then
    echo 'Expected the production main branch. Check git status before continuing.' >&2
    exit 1
  fi
  git fetch origin main
  release_commit=$(git rev-parse FETCH_HEAD)
  if ! git merge-base --is-ancestor HEAD "$release_commit"; then
    echo 'The deployment branch cannot fast-forward to origin/main.' >&2
    exit 1
  fi

  recovery_dir=$(mktemp -d "$HOME/ims-recovery.XXXXXX")
  printf 'Recovery directory: %s\n' "$recovery_dir"
  # Some older commits tracked the local SQLite file.
  if [ -f db.sqlite3 ] && git ls-files --error-unmatch -- db.sqlite3 >/dev/null 2>&1; then
    cp -p -- db.sqlite3 "$recovery_dir/db.sqlite3"
    trap 'cp -p -- "$recovery_dir/db.sqlite3" db.sqlite3' EXIT
  fi

  git stash push --message 'IMS source before release update'
  git diff --no-renames --diff-filter=A --name-only -z HEAD "$release_commit" > "$recovery_dir/incoming-files"
  while IFS= read -r -d '' path; do
    case "$path" in
      .env|.env.local|.env.production|.secrets/*|backups/*|db.sqlite3|media/*|private_uploads/*|staticfiles/*|rehearsal-evidence/*) continue ;;
    esac
    if [ -f "$path" ] || [ -L "$path" ]; then
      mkdir -p -- "$recovery_dir/source/$(dirname -- "$path")"
      mv -- "$path" "$recovery_dir/source/$path"
    fi
  done < "$recovery_dir/incoming-files"
  git merge --ff-only --no-overwrite-ignore "$release_commit"
  python3 scripts/verify-current-release.py
)
```

Review tracked edits with `git stash list` and `git stash show --patch`. Review any
saved files under `source/` in the printed recovery directory. Reapply any
required site-specific changes individually, then run
`sudo bash ./scripts/deploy-production.sh`.

## 20. Useful IMS commands

```sh
cd /opt/sites/ims

# Status
sudo docker compose --env-file .env.production ps

# Follow logs
sudo docker compose --env-file .env.production logs -f --tail=150 ims_web ims_gateway

# Django checks
sudo ./scripts/manage.sh check
sudo ./scripts/manage.sh showmigrations

# Supplier Timesheet Pack production-scale check against the largest Locked supplier source
sudo docker compose --env-file .env.production exec -T ims_web \
  python manage.py supplier_timesheet_pack_scale_report --fail-on-limits

# Create another administrator
sudo ./scripts/create-admin.sh

# Backup
sudo ./scripts/backup.sh

# Restart only IMS application services
sudo docker compose --env-file .env.production restart ims_web ims_gateway

# Local readiness test
curl -H "Host: ms.sescco.com" \
     -H "X-Forwarded-Proto: https" \
     http://127.0.0.1:8087/app/health/ready/
```

Never run:

```sh
docker compose down -v
docker system prune --volumes
```

Those commands could destroy persistent data.
## Complete DEMO test seed

Use `./scripts/deploy-production.sh --seed` when this installation is intended to contain test records. The default `functional` seed is idempotent and creates DEMO/RDEMO Internal Payroll and Rental Manpower data for attendance/timesheets, overtime, adjustments, payroll runs, supplier settlements, WPS export + result reconciliation, payments, reports, finalized output documents, transfer/rate changes, and lifecycle Stop/Termination/Archive/Delete scenarios.

For load testing, `./scripts/deploy-production.sh --seed --seed-profile realistic` creates 250 Internal employees and 750 Rental workers over six scale-history months. `--seed-profile benchmark` expands the same restart-safe population to 2,000 Internal employees and 5,000 Rental workers over 12 months, with daily attendance/timesheet rows plus payroll/WPS and supplier-settlement/payment history. `IMS_SEED_BATCH_SIZE` may tune the default 5,000-row bulk insert chunks. Large profiles are allowed only on a DEMO-only tenant; the command refuses to mix them with non-DEMO Internal or Rental worker masters.

The functional finalized synthetic payroll uses a collision-safe historical month that excludes non-DEMO employment. If no safe month can be proven, deployment stops at the seed step instead of inserting real employees into a DEMO payroll run. Do not use any seed option on an installation where visible DEMO test records are not wanted. See `docs/PAYROLL_SCALE_SEED.md` for scale-profile behavior and restart rules.
## Rental Timesheet working-hours / OT policy migration

This release adds `rental_manpower/0011_timesheet_working_hours_overtime_policy.py`. Deploy through the normal production pipeline so `migrate` runs before cutover. The migration preserves the pre-upgrade meaning of submitted/approved/locked historical timesheets by leaving automatic OT disabled on those existing period snapshots; existing Draft periods adopt the new 10-hour default and can be adjusted in Timesheet Settings. No manual SQL or hand-created follow-up migration is required.
## Rental Timesheet calculated-result display follow-on

The projected calculated-result/adjustment preview and stronger weekly-off highlighting add **no new migration**. They use the existing Rental Timesheet project settings and working-hours/OT migrations (`0010` and `0011`). Deploy through the normal pipeline so static assets and server code are rebuilt together. Adjustment + / − visibility and the calculated-result board preference are browser-local; the result itself is server-fed from the current period adjustment ledger. Draft/Review adjustments affect only the live projected timesheet result until approved, while Supplier Settlement continues to snapshot Approved adjustments only. No manual SQL or data backfill is required.

