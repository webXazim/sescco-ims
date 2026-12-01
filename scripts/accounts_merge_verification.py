import json
import subprocess
import sys
import time
import uuid

import psycopg
from psycopg import sql


scenario = r'''
import os, sys
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.development'
os.environ['DATABASE_URL'] = 'postgres://postgres@127.0.0.1:' + sys.argv[3] + '/' + sys.argv[2]
import django
django.setup()
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
assert connection.vendor == 'postgresql', connection.vendor
common = ('accounts', '0012_sourcing_access_control_authority')
latest = ('accounts', '0015_merge_subcontractor_authority')
executor = MigrationExecutor(connection)
executor.migrate([common])
apps = executor.loader.project_state([common]).apps
Company = apps.get_model('core', 'Company')
Profile = apps.get_model('accounts', 'AccessProfile')
Grant = apps.get_model('accounts', 'AccessProfilePermission')
User = apps.get_model('accounts', 'User')
company = Company.objects.create(name='Migration preservation company', slug='migration-preservation')
user = User.objects.create(username='preserved-migration-user')
profiles = {
    key: Profile.objects.create(company_id=company.pk, key=key, name=key, is_system=system, is_active=True)
    for key, system in [('role-owner', True), ('role-inventory-manager', True), ('role-storekeeper', True), ('legacy-custom', False)]
}
for profile in profiles.values():
    Grant.objects.create(profile_id=profile.pk, permission='inventory.dashboard.view')
ids = {key: value.pk for key, value in profiles.items()}
profile_rows = list(Profile.objects.order_by('pk').values('pk', 'company_id', 'key', 'name', 'is_system', 'is_active'))
start = sys.argv[1]
if start != 'common':
    executor = MigrationExecutor(connection)
    executor.migrate([('accounts', start)])
executor = MigrationExecutor(connection)
executor.migrate([latest])
apps = executor.loader.project_state([latest]).apps
Profile = apps.get_model('accounts', 'AccessProfile')
Grant = apps.get_model('accounts', 'AccessProfilePermission')
assert list(Profile.objects.order_by('pk').values('pk', 'company_id', 'key', 'name', 'is_system', 'is_active')) == profile_rows
assert dict(Profile.objects.filter(company_id=company.pk).values_list('key', 'pk')) == ids
assert apps.get_model('core', 'Company').objects.get(pk=company.pk).name == 'Migration preservation company'
assert apps.get_model('accounts', 'User').objects.get(pk=user.pk).username == 'preserved-migration-user'
for key, profile_id in ids.items():
    permissions = set(Grant.objects.filter(profile_id=profile_id).values_list('permission', flat=True))
    assert 'inventory.dashboard.view' in permissions
    assert ('inventory.import.execute' in permissions) == (key == 'role-inventory-manager')
    new_permissions = {'sourcing.subcontractors.view', 'sourcing.subcontractors.manage'}
    assert new_permissions <= permissions if key == 'role-owner' else not permissions.intersection(new_permissions)
with connection.cursor() as cursor:
    indexes = connection.introspection.get_constraints(cursor, Profile._meta.db_table)
assert 'acct_prof_company_active_idx' in indexes
assert 'acct_profile_company_active_idx' not in indexes
assert not executor.loader.detect_conflicts()
print('PASS:', start, '-> merged leaf on PostgreSQL; users, company, profiles and original grants preserved; both permission migrations and index rename applied.')
'''

name = 'sescco-accounts-merge-check-' + uuid.uuid4().hex[:10]
created = False
try:
    subprocess.run(
        ['docker', 'run', '--rm', '-d', '--name', name, '-e', 'POSTGRES_HOST_AUTH_METHOD=trust',
         '-e', 'POSTGRES_DB=migrationcheck', '-p', '127.0.0.1::5432', 'postgres:16-alpine'],
        check=True, capture_output=True, text=True,
    )
    created = True
    details = json.loads(subprocess.check_output(['docker', 'inspect', name], text=True))[0]
    port = details['NetworkSettings']['Ports']['5432/tcp'][0]['HostPort']
    for attempt in range(30):
        try:
            with psycopg.connect(host='127.0.0.1', port=port, user='postgres', dbname='migrationcheck', connect_timeout=2) as ready_connection:
                ready_connection.execute('SELECT 1')
            break
        except psycopg.OperationalError:
            time.sleep(1)
    else:
        raise RuntimeError('Isolated test database failed to start')
    for index, branch in enumerate(['common', '0014_inventory_manager_import_permission', '0013_subcontractor_sourcing_authority']):
        dbname = 'mergecheck' + str(index)
        with psycopg.connect(host='127.0.0.1', port=port, user='postgres', dbname='migrationcheck', autocommit=True) as connection:
            connection.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))
        result = subprocess.run([sys.executable, '-X', 'utf8', '-c', scenario, branch, dbname, port], capture_output=True, text=True, timeout=180)
        print(result.stdout, end='', flush=True)
        if result.returncode:
            print(result.stderr, flush=True)
            raise SystemExit(result.returncode)
finally:
    if created:
        subprocess.run(['docker', 'stop', name], capture_output=True, check=True, timeout=30)
        print('Isolated PostgreSQL test container removed.', flush=True)
