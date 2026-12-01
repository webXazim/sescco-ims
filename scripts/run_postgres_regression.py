import json
import subprocess
import sys
import time
import uuid

import psycopg


scenario = r'''
import logging, os, sys
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.development'
os.environ['DATABASE_URL'] = 'postgres://postgres@127.0.0.1:' + sys.argv[1] + '/regression'
import django
django.setup()
from django.conf import settings
settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
logging.disable(logging.CRITICAL)
from django.core.management import call_command
call_command('test', *sys.argv[2:], verbosity=1, interactive=False)
'''

name = 'sescco-sourcing-regression-' + uuid.uuid4().hex[:10]
created = False
try:
    subprocess.run(
        ['docker', 'run', '--rm', '-d', '--name', name, '-e', 'POSTGRES_HOST_AUTH_METHOD=trust',
         '-e', 'POSTGRES_DB=regression', '-p', '127.0.0.1::5432', 'postgres:16-alpine'],
        check=True, capture_output=True, text=True,
    )
    created = True
    details = json.loads(subprocess.check_output(['docker', 'inspect', name], text=True))[0]
    port = details['NetworkSettings']['Ports']['5432/tcp'][0]['HostPort']
    for attempt in range(30):
        try:
            with psycopg.connect(host='127.0.0.1', port=port, user='postgres', dbname='regression', connect_timeout=2) as connection:
                connection.execute('SELECT 1')
            break
        except psycopg.OperationalError:
            time.sleep(1)
    else:
        raise RuntimeError('Isolated test database failed to start')
    result = subprocess.run([sys.executable, '-X', 'utf8', '-c', scenario, port, *sys.argv[1:]], capture_output=True, text=True, timeout=240)
    print(result.stdout, end='', flush=True)
    print(result.stderr, end='', flush=True)
    if result.returncode:
        raise SystemExit(result.returncode)
finally:
    if created:
        subprocess.run(['docker', 'stop', name], capture_output=True, check=True, timeout=30)
        print('Isolated PostgreSQL regression container removed.', flush=True)
