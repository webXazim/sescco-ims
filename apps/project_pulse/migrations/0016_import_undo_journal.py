from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('project_pulse', '0015_client_billing')]
    operations = [
        migrations.AddField(model_name='pulseworkimportbatch', name='undo_journal', field=models.JSONField(default=dict, blank=True)),
        migrations.AddField(model_name='pulseworkimportbatch', name='undo_expires_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='pulseworkimportbatch', name='reverted_at', field=models.DateTimeField(blank=True, null=True)),
    ]
