from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from apps.accounts.models import CompanyMembership,AccessProfile,AccessProfilePermission,ScopeMode
from apps.accounts.roles import AccessRole
from apps.accounts.access_catalog import AccessPermission as P
from apps.core.models import Company
from apps.projects.models import Project
from apps.project_pulse.commercial_services import propose_contract,review_contract
from apps.project_pulse.billing_services import submit_invoice
from apps.project_pulse.approval_center import queues,navigation_count
from apps.project_pulse.report_center import build

@override_settings(SECURE_SSL_REDIRECT=False,STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class CenterTests(TestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Center Co',slug='center-co')
        self.user=get_user_model().objects.create_user(username='center-owner',password='SecureCenter123!')
        self.actor=CompanyMembership.objects.create(company=self.company,user=self.user,role=AccessRole.OWNER)
        self.project=Project.objects.create(company=self.company,code='CENTER',name='Center project')
        self.second=Project.objects.create(company=self.company,code='OTHER',name='Other project')
        self.contract=propose_contract(actor=self.actor,project_id=self.project.pk,amount='1000',reason='Contract')
    def request(self,actor=None):
        r=RequestFactory().get('/');r.company=self.company;r.company_membership=actor or self.actor;return r
    def limited(self,extra=()):
        user=get_user_model().objects.create_user(username='center-limited',password='SecureCenter123!')
        profile=AccessProfile.objects.create(company=self.company,key='center-limited',name='Limited')
        for p in (P.PULSE_OVERVIEW_VIEW,P.PULSE_PROJECTS_VIEW,P.PULSE_REPORTS_VIEW,P.PULSE_TASKS_VIEW,P.PULSE_PROGRESS_VIEW,*extra):
            AccessProfilePermission.objects.create(profile=profile,permission=p)
        member=CompanyMembership.objects.create(company=self.company,user=user,role=AccessRole.CUSTOM,access_profile=profile,project_scope_mode=ScopeMode.SELECTED)
        member.project_scopes.create(project=self.project)
        return member
    def test_owner_pending_count_and_resolution(self):
        self.assertEqual(navigation_count(self.request()),(True,1))
        review_contract(actor=self.actor,project_id=self.project.pk,record_id=self.contract.pk,approve=True)
        self.assertEqual(navigation_count(self.request()),(True,0))
    def test_unprivileged_no_queue(self):
        actor=self.limited();self.assertEqual(queues(self.request(actor)),{})
        self.client.force_login(actor.user)
        self.assertEqual(self.client.get(reverse('project_pulse:approval_center')).status_code,403)
    def test_billing_and_export_permission(self):
        actor=self.limited()
        with self.assertRaises(PermissionDenied): build(self.request(actor),'invoices')
        with self.assertRaises(PermissionDenied): build(self.request(actor),'progress',export=True)
    def test_report_scope(self):
        actor=self.limited((P.PULSE_EXPENSES_VIEW,P.PULSE_BUDGETS_VIEW,P.PULSE_FINANCIALS_VIEW))
        report=build(self.request(actor),'finance')
        self.assertEqual([r[0] for r in report.rows],['CENTER'])
        self.assertNotIn('Receivables',report.headers)
    def test_billing_pending_invoice(self):
        submit_invoice(actor=self.actor,project_id=self.project.pk,data=dict(kind='work',reference='IPC-1',amount='100',reason='Submitted',invoice_date=timezone.localdate()))
        report=build(self.request(),'invoices')
        self.assertEqual(len(report.rows),1)
        self.assertIsNone(report.rows[0][12])
    def test_owner_pages(self):
        self.client.force_login(self.user)
        for name in ('approval_center','report_center'):
            response=self.client.get(reverse('project_pulse:'+name))
            self.assertEqual(response.status_code,200)
            self.assertIn('no-store',response['Cache-Control'])
