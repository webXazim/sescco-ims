from django.db import migrations, models
import django.db.models.deletion


def populate_projects(apps, schema_editor):
    Revision = apps.get_model('project_pulse', 'PulseBudgetRevision')
    for row in Revision.objects.select_related('category').iterator(chunk_size=1000):
        Revision.objects.filter(pk=row.pk).update(project_id=row.category.project_id)


class Migration(migrations.Migration):
    dependencies = [('project_pulse', '0012_worksheet_alias')]
    operations = [
        migrations.AlterField(model_name='pulseexpenseentry', name='task', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='expense_entries', to='project_pulse.pulsetask')),
        migrations.AddField(model_name='pulseexpenseentry', name='work_category', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='direct_expense_entries', to='project_pulse.pulseworkcategory')),
        migrations.AddConstraint(model_name='pulseexpenseentry', constraint=models.CheckConstraint(condition=models.Q(task__isnull=True) | models.Q(work_category__isnull=True), name='pulse_exp_one_scope')),
        migrations.AddField(model_name='pulsebudgetrevision', name='project', field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='pulse_budget_revisions', to='projects.project')),
        migrations.RunPython(populate_projects, migrations.RunPython.noop),
        migrations.AlterField(model_name='pulsebudgetrevision', name='project', field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='pulse_budget_revisions', to='projects.project')),
        migrations.AlterField(model_name='pulsebudgetrevision', name='category', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='budget_revisions', to='project_pulse.pulseworkcategory')),
        migrations.AddConstraint(model_name='pulsebudgetrevision', constraint=models.UniqueConstraint(fields=('project','revision_number'), condition=models.Q(category__isnull=True), name='pulse_budget_overhead_rev_unique')),
        migrations.AddConstraint(model_name='pulsebudgetrevision', constraint=models.UniqueConstraint(fields=('project',), condition=models.Q(category__isnull=True,status='pending'), name='pulse_budget_overhead_pending')),
    ]
