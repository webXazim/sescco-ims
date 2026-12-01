from importlib import import_module
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone

common_fields = import_module('apps.project_pulse.migrations.0007_commercial_forecasts').common_fields
PROTECT = django.db.models.deletion.PROTECT


class Migration(migrations.Migration):
    dependencies = [('project_pulse','0014_cost_commitments'), ('accounts','0027_pulse_billing_authority')]
    operations = [
        migrations.CreateModel(name='PulseClientInvoice', fields=common_fields()+[
            ('kind', models.CharField(max_length=10, choices=[('work','Work invoice / IPC'),('release','Retention release')], default='work')),
            ('reference', models.CharField(max_length=120)), ('invoice_date',models.DateField(default=django.utils.timezone.localdate)),
            ('period_start',models.DateField(null=True,blank=True)), ('period_end',models.DateField(null=True,blank=True)),
            ('certified_amount',models.DecimalField(max_digits=14,decimal_places=2,null=True,blank=True)),
            ('vat',models.DecimalField(max_digits=14,decimal_places=2,default=0)), ('retention',models.DecimalField(max_digits=14,decimal_places=2,default=0)),
            ('advance_recovery',models.DecimalField(max_digits=14,decimal_places=2,default=0)),
            ('certified_on',models.DateField(null=True,blank=True)), ('due_date',models.DateField(null=True,blank=True)),
            ('certificate_reference',models.CharField(max_length=120,blank=True)),
        ], options={'ordering':('-submitted_at','-pk'),'constraints':[
            models.UniqueConstraint(fields=('project','reference'),condition=models.Q(status__in=('pending','approved')),name='pulse_invoice_active_ref'),
            models.CheckConstraint(condition=models.Q(amount__gt=0),name='pulse_invoice_positive')]}),
        migrations.CreateModel(name='PulseClientReceipt', fields=common_fields()+[
            ('invoice',models.ForeignKey(to='project_pulse.pulseclientinvoice',on_delete=PROTECT,null=True,blank=True,related_name='client_receipts')),
            ('reverses',models.ForeignKey(to='project_pulse.pulseclientreceipt',on_delete=PROTECT,null=True,blank=True,related_name='reversals')),
            ('reference',models.CharField(max_length=120)), ('received_on',models.DateField(default=django.utils.timezone.localdate)),
        ], options={'ordering':('-submitted_at','-pk'),'constraints':[
            models.UniqueConstraint(fields=('project','reference'),condition=models.Q(status__in=('pending','approved')),name='pulse_receipt_active_ref'),
            models.UniqueConstraint(fields=('reverses',),condition=models.Q(status__in=('pending','approved'),reverses__isnull=False),name='pulse_receipt_one_reverse'),
            models.CheckConstraint(condition=models.Q(amount__gt=0),name='pulse_receipt_positive')]}),
    ]
