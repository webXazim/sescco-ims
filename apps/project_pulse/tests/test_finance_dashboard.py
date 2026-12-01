"""Staging integration checks for scoped dashboard queries and ledger parity."""
from decimal import Decimal as D
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import CompanyMembership, AccessProfile, AccessProfilePermission, ScopeMode
from apps.accounts.roles import AccessRole
from apps.accounts.access_catalog import AccessPermission as P
from apps.core.models import Company
from apps.projects.models import Project
from apps.project_pulse import billing_services as billing, commercial_services as commercial
from apps.project_pulse.budget_services import budget_rollups
from apps.project_pulse.expense_services import expense_rollups
from apps.project_pulse.dashboard_services import authorized_dashboard


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class FinanceDashboardTests(TestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Dashboard Co',slug='dashboard-co')
        self.user=get_user_model().objects.create_user(username='dash-owner',password='Dashboard!1234')
        self.actor=CompanyMembership.objects.create(company=self.company,user=self.user,role=AccessRole.OWNER)
        self.project=Project.objects.create(company=self.company,name='Dashboard project',code='DASH')
        self.second=Project.objects.create(company=self.company,name='Second project',code='SECOND')
        other=Company.objects.create(name='Foreign Dashboard',slug='foreign-dash')
        self.foreign=Project.objects.create(company=other,name='Foreign',code='FOREIGN')
        self.today=timezone.localdate()

    def request(self, actor=None):
        r=RequestFactory().get('/');r.company_membership=actor or self.actor;r.company=self.company
        return r

    def member(self, *, finance=True,bill=False,selected=False):
        user=get_user_model().objects.create_user(username='dash-limited',password='Dashboard!1234')
        profile=AccessProfile.objects.create(company=self.company,key='dash-limited',name='Limited')
        permissions=[P.PULSE_OVERVIEW_VIEW,P.PULSE_PROJECTS_VIEW,P.PULSE_TASKS_VIEW,P.PULSE_EXPENSES_VIEW,P.PULSE_BUDGETS_VIEW]
        if finance:permissions.append(P.PULSE_FINANCIALS_VIEW)
        if bill:permissions.append(P.PULSE_BILLING_VIEW)
        for p in permissions:AccessProfilePermission.objects.create(profile=profile,permission=p)
        m=CompanyMembership.objects.create(company=self.company,user=user,role=AccessRole.CUSTOM,access_profile=profile,project_scope_mode=ScopeMode.SELECTED if selected else ScopeMode.ALL)
        if selected:m.project_scopes.create(project=self.project)
        return m

    def test_scope_and_missing_values(self):
        rows,totals,visible=authorized_dashboard(self.request())
        self.assertTrue(visible)
        self.assertEqual({r['project'].pk for r in rows},{self.project.pk,self.second.pk})
        self.assertIsNone(totals['contract']);self.assertIsNone(totals['forecast_profit'])
        self.assertEqual(totals['budget_coverage'],0)

    def test_financial_and_billing_permissions(self):
        actor=self.member(selected=True)
        rows,totals,visible=authorized_dashboard(self.request(actor))
        self.assertFalse(visible);self.assertEqual(len(rows),1)
        self.assertNotIn('receivables',rows[0]);self.assertNotIn('cash_received',totals)
        self.client.force_login(actor.user)
        response=self.client.get(reverse('project_pulse:finance_portfolio'))
        self.assertEqual(response.status_code,200);self.assertNotContains(response,'Outstanding receivables')
        self.assertNotContains(response,'Second project')
        self.assertEqual(self.client.get(reverse('project_pulse:finance_dashboard',args=[self.second.code])).status_code,404)

    def test_no_finance_access(self):
        actor=self.member(finance=False)
        self.client.force_login(actor.user)
        self.assertEqual(self.client.get(reverse('project_pulse:finance_portfolio')).status_code,403)
        self.assertEqual(self.client.get(reverse('project_pulse:finance_dashboard',args=[self.project.code])).status_code,403)

    def test_billing_parity_and_overdue(self):
        date=self.today-timedelta(days=2)
        obj=billing.submit_invoice(actor=self.actor,project_id=self.project.pk,data=dict(kind='work',reference='IPC-1',amount='1000',reason='Submitted',invoice_date=date))
        billing.review_invoice(actor=self.actor,project_id=self.project.pk,record_id=obj.pk,approve=True,data=dict(certified_amount='900',vat='135',retention='90',advance_recovery='0',certified_on=date,due_date=date,certificate_reference='CERT-1'))
        receipt=billing.submit_receipt(actor=self.actor,project_id=self.project.pk,data=dict(invoice=obj.pk,amount='300',reference='R1',received_on=self.today,reason='Receipt'))
        billing.review_receipt(actor=self.actor,project_id=self.project.pk,record_id=receipt.pk,approve=True)
        row=authorized_dashboard(self.request(),code=self.project.code)[0][0]
        expected=billing.billing_summary(self.project)
        for key in ('certified','receivables','cash_received','retention_balance','advance_balance'):
            self.assertEqual(row[key],expected[key])
        self.assertEqual(row['overdue'],D('645'))
        self.assertEqual(row['invoice_payable'],expected['payable'])

    def test_existing_rollup_parity(self):
        base=commercial.propose_contract(actor=self.actor,project_id=self.project.pk,amount='1000',reason='Contract')
        commercial.review_contract(actor=self.actor,project_id=self.project.pk,record_id=base.pk,approve=True)
        forecast=commercial.propose_forecast(actor=self.actor,project_id=self.project.pk,remaining_cost='250',as_of_date=self.today,reason='Forecast')
        commercial.review_forecast(actor=self.actor,project_id=self.project.pk,record_id=forecast.pk,approve=True)
        row=authorized_dashboard(self.request(),code=self.project.code)[0][0]
        b=budget_rollups(self.project);c=commercial.commercial_summary(self.project);e=expense_rollups(self.project)
        self.assertEqual(row['available'],b['available_after_commitments'])
        self.assertEqual(row['budget_complete'],b['is_complete'])
        self.assertEqual(row['paid'],e['paid_total'])
        self.assertEqual(row['forecast_profit'],c['forecast_final_profit'])
        self.assertEqual(row['forecast_final_cost'],c['estimated_final_cost'])
        self.client.force_login(self.user)
        response=self.client.get(reverse('project_pulse:finance_dashboard',args=[self.project.code]))
        self.assertContains(response,'Financial overview')
        self.assertIn('no-store',response['Cache-Control'])

    def test_filters_and_pagination_totals(self):
        for i in range(25):Project.objects.create(company=self.company,name='Bulk',code=f'BULK-{i}')
        self.client.force_login(self.user)
        response=self.client.get(reverse('project_pulse:finance_portfolio'),{'page':2})
        self.assertEqual(response.context['totals']['count'],27)
        self.assertEqual(len(response.context['rows']),2)
        response=self.client.get(reverse('project_pulse:finance_portfolio'),{'q':'BULK'})
        self.assertEqual(response.context['totals']['count'],25)

    def test_cost_commitment_and_budget_parity(self):
        from apps.project_pulse.work_services import save_category
        from apps.project_pulse.budget_services import propose_budget, review_budget
        from apps.project_pulse.commitment_services import record_commitment
        from apps.project_pulse.expense_services import save_expense_category, save_expense, submit_expense, review_expense, record_expense_payment
        actor=self.actor;pid=self.project.pk
        cat=save_category(actor=actor,project_id=pid,data={'name':'Civil'})
        ec=save_expense_category(actor=actor,project_id=pid,data={'name':'Materials'})
        for key,amount in ((cat.pk,'700'),(0,'100')):
            rev=propose_budget(actor=actor,project_id=pid,category_id=key,amount=amount,reason='Initial allocation')
            review_budget(actor=actor,project_id=pid,revision_id=rev.pk,approve=True)
        c=record_commitment(actor=actor,project_id=pid,data={'category':cat.pk,'description':'Supplier order','amount':'500'})
        entry=save_expense(actor=actor,project_id=pid,task_id=0,data={'expense_category':ec,'description':'Material','amount':D('100'),'work_category':cat,'commitment':c})
        submit_expense(actor=actor,project_id=pid,task_id=0,expense_id=entry.pk)
        review_expense(actor=actor,project_id=pid,task_id=0,expense_id=entry.pk,approve=True)
        record_expense_payment(actor=actor,project_id=pid,task_id=0,expense_id=entry.pk,data={'amount':'40','reference':'P1'})
        row=authorized_dashboard(self.request(),code=self.project.code)[0][0]
        self.assertEqual(row['budget'],D('800'));self.assertEqual(row['actual'],D('100'))
        self.assertEqual(row['commitments'],D('400'));self.assertEqual(row['available'],D('300'))
        self.assertEqual(row['supplier_payable'],D('60'));self.assertTrue(row['budget_complete'])
        self.assertEqual(row['available'],budget_rollups(self.project)['available_after_commitments'])
