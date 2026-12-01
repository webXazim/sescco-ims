import unittest
from decimal import Decimal as D
from apps.project_pulse.dashboard_policy import cost_position, forecast_position, billing_position, portfolio_totals


def row(contract='1000', actual='200', baseline='200', remaining='300', budget='700', outstanding='100', paid='50', complete=True, changed=False):
    vals = dict(base=D(contract) if contract is not None else None, variations=D('0'))
    vals.update(cost_position(budget=D(budget), actual=D(actual), paid=D(paid), outstanding=D(outstanding), complete=complete))
    vals.update(forecast_position(contract=vals['base'],actual=D(actual),baseline=D(baseline) if baseline is not None else None,remaining=D(remaining) if remaining is not None else None,changed=changed,outstanding=D(outstanding)))
    return vals


class DashboardPolicyTests(unittest.TestCase):
    def test_available_and_payable(self):
        r=row()
        self.assertEqual(r['available'],D('400'))
        self.assertEqual(r['supplier_payable'],D('150'))
        self.assertEqual(r['budget_balance'],D('500'))

    def test_commitments_not_double_counted_in_forecast(self):
        r=row()
        self.assertEqual(r['forecast_final_cost'],D('500'))
        self.assertEqual(r['forecast_profit'],D('500'))

    def test_stale_baseline_and_changed_contract(self):
        for r in (row(actual='220'),row(changed=True)):
            self.assertTrue(r['forecast_stale'])
            self.assertIsNone(r['forecast_profit'])
            self.assertEqual(r['forecast_final_cost'],D('500'))

    def test_commitment_shortfall_excluded(self):
        r=row(outstanding='400')
        self.assertTrue(r['forecast_commitment_shortfall'])
        self.assertFalse(r['current_forecast'])

    def test_missing_forecast_and_contract(self):
        self.assertFalse(row(contract=None)['current_forecast'])
        self.assertIsNone(row(baseline=None,remaining=None)['forecast_final_cost'])
        self.assertIsNone(portfolio_totals([row(contract=None)],billing=False)['contract'])

    def test_coverage_and_weighted_margin(self):
        rows=[row(),row(contract='3000',remaining='2200'),row(contract=None,complete=False),row(actual='250')]
        totals=portfolio_totals(rows,billing=False)
        self.assertEqual(totals['count'],4)
        self.assertEqual(totals['budget_coverage'],3)
        self.assertEqual(totals['contract_coverage'],3)
        self.assertEqual(totals['forecast_coverage'],2)
        self.assertEqual(totals['forecast_profit'],D('1100'))
        self.assertEqual(totals['forecast_margin'],D('27.50'))
        self.assertNotIn('receivables',totals)

    def test_recorded_cash_and_retention_release(self):
        r=billing_position(submitted=D('1000'),certified=D('900'),released=D('50'),vat=D('135'),retained=D('90'),recovered=D('100'),advances=D('200'),collected=D('300'),paid=D('150'),overdue=D('200'))
        self.assertEqual(r['certified'],D('900'))
        self.assertEqual(r['receivables'],D('595'))
        self.assertEqual(r['recorded_cash_position'],D('350'))
        self.assertEqual(r['advance_balance'],D('100'))
        self.assertEqual(r['retention_balance'],D('40'))
        record=row();record.update(r)
        self.assertEqual(portfolio_totals([record],billing=True)['cash_received'],D('500'))

    def test_zero_contract_and_empty_portfolio(self):
        self.assertIsNone(row(contract='0')['forecast_margin'])
        total=portfolio_totals([],billing=True)
        self.assertEqual(total['actual'],0)
        self.assertIsNone(total['forecast_profit'])
        self.assertIsNone(total['contract'])
