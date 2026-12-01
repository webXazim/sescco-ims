from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('project_pulse', '0013_expense_allocations_overhead')]
    operations = [
        migrations.CreateModel(name='PulseCostCommitment', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('description', models.CharField(max_length=240)), ('supplier_name', models.CharField(blank=True, max_length=160)),
            ('reference', models.CharField(blank=True, max_length=120)), ('amount', models.DecimalField(max_digits=14, decimal_places=2)),
            ('created_at', models.DateTimeField(auto_now_add=True)), ('closed_at', models.DateTimeField(blank=True, null=True)),
            ('close_reason', models.CharField(blank=True, max_length=500)),
            ('project', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='pulse_commitments', to='projects.project')),
            ('category', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='cost_commitments', to='project_pulse.pulseworkcategory')),
            ('recorded_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='pulse_commitments_recorded', to='accounts.companymembership')),
            ('closed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='pulse_commitments_closed', to='accounts.companymembership')),
        ], options={'ordering': ('-created_at', '-pk'), 'constraints': [models.CheckConstraint(condition=models.Q(amount__gt=0), name='pulse_commitment_amount_positive')]}),
        migrations.AddField(model_name='pulseexpenseentry', name='commitment', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='incurred_expenses', to='project_pulse.pulsecostcommitment')),
    ]
