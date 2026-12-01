import unittest
from decimal import Decimal as D
from apps.project_pulse.billing_policy import invoice_payable, money, available_advance


class BillingPolicyTests(unittest.TestCase):
    def test_certified_net_payable(self):
        self.assertEqual(invoice_payable('1000','900','135','90','100'), D('845'))

    def test_decimal_precision(self):
        self.assertEqual(invoice_payable('100.25','100.25','15.04','10.02','0.01'),D('105.26'))

    def test_release(self):
        self.assertEqual(invoice_payable('90','90','0','0','0',release=True),D('90'))
        with self.assertRaises(ValueError):
            invoice_payable('90','90','0','1','0',release=True)

    def test_reject_excess_certification(self):
        for v in ['0','101','-1']:
            with self.subTest(v=v), self.assertRaises(ValueError):
                invoice_payable('100',v,'0','0','0')

    def test_reject_excess_deduction(self):
        with self.assertRaises(ValueError):
            invoice_payable('100','100','15','80','21')

    def test_invalid_money(self):
        for v in ['NaN','Infinity','1.001','-0.01','1000000000000.00','bad']:
            with self.subTest(v=v), self.assertRaises(ValueError):
                money(v)

    def test_advance_balance(self):
        self.assertEqual(available_advance('500','100'),D('400'))
        with self.assertRaises(ValueError):
            available_advance('99','100')

    def test_cash_not_double_counted(self):
        payable=invoice_payable('1000','1000','150','100','200')
        receipt=D('500')
        advance=D('300')
        self.assertEqual(payable-receipt,D('350'))
        self.assertEqual(receipt+advance,D('800'))
