import unittest
from decimal import Decimal as D
from apps.project_pulse.report_center_policy import net_approved_receipts,receipt_cash_effect,invoice_balance,pdf_export_allowed

class ReportCenterPolicyTests(unittest.TestCase):
    def test_net_receipts(self):
        self.assertEqual(net_approved_receipts(D('100.10'),D('25.05')),D('75.05'))
    def test_empty_ledger(self):
        self.assertEqual(net_approved_receipts(None,None),D('0.00'))
    def test_pending_receipt_not_cash(self):
        self.assertIsNone(receipt_cash_effect(D('50'),approved=False,reversal=False))
    def test_reversal_negative(self):
        self.assertEqual(receipt_cash_effect(D('50'),approved=True,reversal=True),D('-50'))
    def test_unapproved_invoice_no_balance(self):
        self.assertIsNone(invoice_balance(None,D('0'),approved=False))
        self.assertEqual(invoice_balance(D('100'),D('25'),approved=True),D('75'))
    def test_pdf_bounds(self):
        self.assertTrue(pdf_export_allowed([('a',)]*1000))
        self.assertFalse(pdf_export_allowed([('a',)]*1001))
        self.assertFalse(pdf_export_allowed([('a'*1001,)]))
