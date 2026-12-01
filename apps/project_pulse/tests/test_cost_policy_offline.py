import unittest
from decimal import Decimal as D
from apps.project_pulse.cost_policy import commitment_balance


class CostPolicyTests(unittest.TestCase):
    def test_unincurred_balance(self):
        self.assertEqual(commitment_balance(D('500.25'), D('100.10')), (D('400.15'), D('0')))
    def test_no_double_count(self):
        actual = D('300')
        remaining, _ = commitment_balance(D('500'), actual)
        self.assertEqual(D('1000') - actual - remaining, D('500'))
    def test_overrun(self):
        self.assertEqual(commitment_balance(D('500'), D('600')), (D('0'), D('100')))
    def test_closed(self):
        self.assertEqual(commitment_balance(D('500'), D('200'), True), (D('0'), D('0')))
    def test_invalid(self):
        for a, b in [('NaN','0'), ('0','0'), ('1','-1'), ('1','Infinity')]:
            with self.subTest(a=a,b=b), self.assertRaises(ValueError):
                commitment_balance(D(a), D(b))
