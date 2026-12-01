from importlib import import_module
from django.db import migrations, models

OLD = import_module('apps.accounts.migrations.0026_pulse_global_import_authority').ALL_PERMISSIONS
NEW = ('pulse.billing.view', 'pulse.billing.manage', 'pulse.billing.approve')


def grant(apps, schema_editor):
    Profile = apps.get_model('accounts', 'AccessProfile')
    Grant = apps.get_model('accounts', 'AccessProfilePermission')
    db = schema_editor.connection.alias
    for profile in Profile.objects.using(db).filter(key='role-owner', is_system=True).iterator():
        for permission in NEW:
            Grant.objects.using(db).get_or_create(profile_id=profile.pk, permission=permission)


def revoke(apps, schema_editor):
    apps.get_model('accounts', 'AccessProfilePermission').objects.using(schema_editor.connection.alias).filter(permission__in=NEW).delete()


class Migration(migrations.Migration):
    dependencies = [('accounts','0026_pulse_global_import_authority')]
    operations = [migrations.RemoveConstraint(model_name='accessprofilepermission', name='accounts_profile_permission_valid'),
                  migrations.AddConstraint(model_name='accessprofilepermission', constraint=models.CheckConstraint(condition=models.Q(permission__in=list(OLD[:OLD.index('pulse.global_import.manage')]+NEW+OLD[OLD.index('pulse.global_import.manage'):])), name='accounts_profile_permission_valid')),
                  migrations.RunPython(grant, revoke)]
