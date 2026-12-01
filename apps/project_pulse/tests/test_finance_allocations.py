from decimal import Decimal
from django.core.exceptions import ValidationError
from django.http import Http404
from django.test import TestCase
from django.contrib.auth import get_user_model
from apps.accounts.models import CompanyMembership
from apps.accounts.roles import AccessRole
from apps.core.models import Company
from apps.projects.models import Project
from apps.project_pulse.work_services import save_category
from apps.project_pulse.expense_services import save_expense_category, save_expense, submit_expense, review_expense, expense_rollups
from apps.project_pulse.budget_services import propose_budget, propose_budgets_bulk, review_budget, budget_rollups
from apps.project_pulse.commitment_services import record_commitment, close_commitment, commitment_rows
from apps.project_pulse.models import PulseBudgetRevision

class FinanceAllocationTests(TestCase):
    def setUp(self):
        c = Company.objects.create(name='Finance test', slug='finance-allocation-test')
        self.actor = CompanyMembership.objects.create(company=c, user=get_user_model().objects.create_user(username='finance-u08'), role=AccessRole.OWNER)
        self.p = Project.objects.create(company=c, name='Main', code='FIN-MAIN')
        self.other = Project.objects.create(company=c, name='Other', code='FIN-OTHER')
        self.cat = save_category(actor=self.actor, project_id=self.p.pk, data={'name':'Civil'})
        self.ec = save_expense_category(actor=self.actor, project_id=self.p.pk, data={'name':'Materials'})
    def expense(self, category=None, commitment=None):
        data = {'expense_category':self.ec,'description':'Materials','amount':Decimal('100.00'),'work_category':category}
        if commitment: data['commitment'] = commitment
        e = save_expense(actor=self.actor, project_id=self.p.pk, task_id=0, data=data)
        submit_expense(actor=self.actor, project_id=self.p.pk, task_id=0, expense_id=e.pk)
        review_expense(actor=self.actor, project_id=self.p.pk, task_id=0, expense_id=e.pk, approve=True)
        return e
    def test_overhead_and_direct_category_cost(self):
        self.expense(); self.expense(self.cat)
        roll = expense_rollups(self.p)
        self.assertEqual(roll['approved_total'], Decimal('200'))
        self.assertEqual(roll['overhead_approved'], Decimal('100'))
        self.assertEqual(roll['approved_by_work_category'][self.cat.pk], Decimal('100'))
    def test_overhead_budget(self):
        self.expense()
        r = propose_budget(actor=self.actor, project_id=self.p.pk, category_id=0, amount='500', reason='Initial')
        review_budget(actor=self.actor, project_id=self.p.pk, revision_id=r.pk, approve=True)
        self.assertEqual(budget_rollups(self.p)['remaining_total'], Decimal('400'))
    def test_bulk_rollback(self):
        with self.assertRaises(ValidationError):
            propose_budgets_bulk(actor=self.actor, project_id=self.p.pk, proposals=[(0,'100'),(self.cat.pk,'-1')], reason='Initial')
        self.assertFalse(PulseBudgetRevision.objects.filter(project=self.p).exists())
    def test_commitment_incurred_and_close(self):
        c = record_commitment(actor=self.actor, project_id=self.p.pk, data={'category':self.cat.pk,'description':'Supplier order','amount':'500'})
        self.expense(self.cat,c)
        self.assertEqual(list(commitment_rows(self.p))[0].outstanding, Decimal('400'))
        self.assertEqual(budget_rollups(self.p)['outstanding_commitments'], Decimal('400'))
        close_commitment(actor=self.actor, project_id=self.p.pk, commitment_id=c.pk, reason='Order complete')
        self.assertEqual(list(commitment_rows(self.p))[0].outstanding, Decimal('0'))
    def test_non_task_expense_scope(self):
        e = self.expense()
        with self.assertRaises(Http404):
            review_expense(actor=self.actor, project_id=self.other.pk, task_id=0, expense_id=e.pk, approve=True)
