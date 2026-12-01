from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [('project_pulse','0011_global_work_import')]
    operations = [migrations.CreateModel(name='PulseWorksheetAlias',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('sheet_key',models.CharField(max_length=100)),('updated_at',models.DateTimeField(auto_now=True)),
        ('membership',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='accounts.companymembership')),
        ('project',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to='projects.project')),
    ],options={'constraints':[models.UniqueConstraint(fields=('membership','sheet_key'),name='pulse_sheet_alias_actor_key')]})]
