from decimal import Decimal
from django.db import migrations, models
from django.db.models import Q


def expire_previews(apps, schema_editor):
    apps.get_model('project_pulse', 'PulseWorkImportBatch').objects.filter(status='preview').update(status='failed', preview_data={}, preview_expires_at=None)


class Migration(migrations.Migration):
    dependencies = [('project_pulse', '0009_work_import_preview')]
    operations = [
        migrations.AlterField(model_name='pulseworkcategory', name='name', field=models.CharField(max_length=500)),
        migrations.AddField(model_name='pulseworkcategory', name='section', field=models.CharField(max_length=500, blank=True)),
        migrations.AlterField(model_name='pulsetask', name='progress_percent', field=models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'))),
        migrations.AddField(model_name='pulsetask', name='issues', field=models.TextField(blank=True, max_length=5000)),
        migrations.AddField(model_name='pulsetask', name='remarks', field=models.TextField(blank=True, max_length=5000)),
        migrations.AddField(model_name='pulsetask', name='tracking_method', field=models.CharField(max_length=12, choices=[('percentage','Percentage'),('quantity','Quantity')], default='percentage')),
        migrations.AddField(model_name='pulsetask', name='completed_quantity', field=models.DecimalField(max_digits=18, decimal_places=4, blank=True, null=True)),
        migrations.AddField(model_name='pulsetask', name='progress_known', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='pulsetask', name='import_provenance', field=models.JSONField(default=dict, blank=True)),
        migrations.AddConstraint(model_name='pulsetask', constraint=models.CheckConstraint(condition=Q(completed_quantity__gte=0)|Q(completed_quantity__isnull=True), name='pulse_task_completed_qty_nonneg')),
        migrations.AddConstraint(model_name='pulsetask', constraint=models.CheckConstraint(condition=Q(progress_known=True)|Q(tracking_method='quantity', progress_percent=0), name='pulse_task_unknown_progress')),
        migrations.AlterField(model_name='pulseprogressupdate', name='previous_percent', field=models.DecimalField(max_digits=5, decimal_places=2)),
        migrations.AlterField(model_name='pulseprogressupdate', name='new_percent', field=models.DecimalField(max_digits=5, decimal_places=2)),
        migrations.AddField(model_name='pulseprogressupdate', name='previous_known', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='pulseprogressupdate', name='new_known', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='pulseprogressupdate', name='previous_quantity', field=models.DecimalField(max_digits=18, decimal_places=4, blank=True, null=True)),
        migrations.AddField(model_name='pulseprogressupdate', name='new_quantity', field=models.DecimalField(max_digits=18, decimal_places=4, blank=True, null=True)),
        migrations.RunPython(expire_previews, migrations.RunPython.noop),
    ]
