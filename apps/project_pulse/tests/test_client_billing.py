from decimal import Decimal as D
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import CompanyMembership, AccessProfile, AccessProfilePermission
from apps.accounts.roles import AccessRole
from apps.accounts.access_catalog import AccessPermission as P
from apps.core.models import Company
from apps.projects.models import Project
from apps.project_pulse import billing_services as s


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class ClientBillingTests(TestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Billing Co',slug='billing-co')
        self.user=get_user_model().objects.create_user(username='billing-owner',password='Billing!12345')
        self.actor=CompanyMembership.objects.create(company=self.company,user=self.user,role=AccessRole.OWNER)
        self.project=Project.objects.create(company=self.company,name='Billing works',code='BILLING')
        self.today=timezone.localdate()

    def invoice(self,ref='IPC-1',kind='work',amount='1000'):
        return s.submit_invoice(actor=self.actor,project_id=self.project.pk,data=dict(kind=kind,reference=ref,amount=amount,reason='Client submission',invoice_date=self.today))

    def certify(self,obj,amount='900',vat='135',retention='90',recovery='0'):
        return s.review_invoice(actor=self.actor,project_id=self.project.pk,record_id=obj.pk,approve=True,data=dict(certified_amount=amount,vat=vat,retention=retention,advance_recovery=recovery,certified_on=self.today,due_date=self.today,certificate_reference='CERT-'+obj.reference))

    def receipt(self,ref,amount,invoice=None,reverses=None,approve=True):
        obj=s.submit_receipt(actor=self.actor,project_id=self.project.pk,data=dict(reference=ref,amount=amount,invoice=invoice,reverses=reverses,received_on=self.today,reason='Bank evidence'))
        if approve:
            s.review_receipt(actor=self.actor,project_id=self.project.pk,record_id=obj.pk,approve=True)
        return obj

    def test_invoice_certification_and_collection(self):
        obj=self.invoice()
        self.assertEqual(s.billing_summary(self.project)['receivables'],0)
        self.receipt('ADV-1','200')
        self.certify(obj,recovery='100')
        self.receipt('REC-1','300',obj.pk)
        result=s.billing_summary(self.project)
        self.assertEqual(result['certified'],D('900'))
        self.assertEqual(result['receivables'],D('545'))
        self.assertEqual(result['cash_received'],D('500'))
        self.assertEqual(result['advance_balance'],D('100'))

    def test_retention_release_not_new_work(self):
        self.certify(self.invoice())
        self.certify(self.invoice('REL-1','release','90'),amount='90',vat='0',retention='0')
        self.assertEqual(s.billing_summary(self.project)['certified'],D('900'))
        self.assertEqual(s.billing_summary(self.project)['retention_balance'],0)
        with self.assertRaises(ValidationError):
            self.certify(self.invoice('REL-2','release','1'),amount='1',vat='0',retention='0')

    def test_duplicate_reference_and_oversettlement(self):
        obj=self.invoice()
        with self.assertRaises(ValidationError):
            self.invoice('ipc-1')
        self.certify(obj)
        first=self.receipt('R1','500',obj.pk,approve=False)
        second=self.receipt('R2','500',obj.pk,approve=False)
        s.review_receipt(actor=self.actor,project_id=self.project.pk,record_id=first.pk,approve=True)
        with self.assertRaises(ValidationError):
            s.review_receipt(actor=self.actor,project_id=self.project.pk,record_id=second.pk,approve=True)

    def test_reversal_and_advance_recovery_guard(self):
        advance=self.receipt('A1','200')
        obj=self.invoice()
        self.certify(obj,recovery='100')
        with self.assertRaises(ValidationError):
            self.receipt('REV-A1','200',reverses=advance.pk)
        pay=self.receipt('P1','300',obj.pk)
        self.receipt('REV-P1','300',reverses=pay.pk)
        self.assertEqual(s.billing_summary(self.project)['invoice_collected'],0)
        with self.assertRaises(ValidationError):
            self.receipt('REV-P1-2','300',reverses=pay.pk)

    def test_cross_company_and_missing_permission(self):
        other=Company.objects.create(name='Other Billing',slug='other-billing')
        foreign=Project.objects.create(company=other,name='Foreign',code='FOREIGN')
        with self.assertRaises(Http404):
            s.authorize(self.actor,foreign.pk)
        user=get_user_model().objects.create_user(username='billing-limited',password='Billing!12345')
        profile=AccessProfile.objects.create(company=self.company,key='billing-limited',name='Limited')
        for permission in (P.PULSE_OVERVIEW_VIEW,P.PULSE_PROJECTS_VIEW,P.PULSE_TASKS_VIEW,P.PULSE_EXPENSES_VIEW,P.PULSE_BUDGETS_VIEW,P.PULSE_FINANCIALS_VIEW):
            AccessProfilePermission.objects.create(profile=profile,permission=permission)
        member=CompanyMembership.objects.create(company=self.company,user=user,role=AccessRole.CUSTOM,access_profile=profile)
        with self.assertRaises(PermissionDenied):
            s.authorize(member,self.project.pk)
        self.client.force_login(user)
        response=self.client.get(reverse('project_pulse:billing',args=[self.project.code]))
        self.assertEqual(response.status_code,403)

    def test_ledger_get(self):
        self.client.force_login(self.user)
        self.invoice()
        response=self.client.get(reverse('project_pulse:billing',args=[self.project.code]))
        self.assertContains(response,'IPC-1')
        self.assertContains(response,'Client billing')
