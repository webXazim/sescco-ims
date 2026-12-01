from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('project_pulse', '0010_decimal_progress_provenance'), ('accounts', '0026_pulse_global_import_authority')]
    operations = [migrations.CreateModel(
        name='PulseGlobalImportBatch',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('filename', models.CharField(max_length=255)),
            ('sha256', models.CharField(max_length=64)),
            ('status', models.CharField(max_length=12, choices=[('mapping','Mapping'),('review','Review'),('applied','Applied'),('expired','Expired'),('cancelled','Cancelled')], default='mapping')),
            ('staging', models.JSONField(default=dict, blank=True)),
            ('summary', models.JSONField(default=dict, blank=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('expires_at', models.DateTimeField()),
            ('applied_at', models.DateTimeField(null=True, blank=True)),
            ('company', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='core.company')),
            ('uploaded_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='accounts.companymembership')),
        ], options={'ordering': ('-created_at','-pk'), 'indexes': [models.Index(fields=['company','uploaded_by','status'], name='pulse_global_actor_state_idx'), models.Index(fields=['status','expires_at'], name='pulse_global_expiry_idx')]},
    )]
