import unittest
from decimal import Decimal
from apps.project_pulse.execution_policy import selected_ids, measurement, edit_status
from apps.project_pulse.importing.provenance import manual_changes, protected_fields


class ExecutionPolicyTests(unittest.TestCase):
    def test_selection_order(self):
        self.assertEqual(selected_ids(['3', '1']), [3, 1])

    def test_selection_bounds_and_duplicate(self):
        for ids in ([], ['1'] * 51, ['1', '01'], ['0'], ['-2'], ['x'], ['١'], ['9'*19]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                selected_ids(ids)

    def test_percentage_precision(self):
        self.assertEqual(measurement('54.80', 'percentage'), Decimal('54.80'))
        for v in ('100.01', 'NaN', 'Infinity', '-1', '0.001', ''):
            with self.subTest(v=v), self.assertRaises(ValueError):
                measurement(v, 'percentage')

    def test_quantity_precision(self):
        self.assertEqual(measurement('12.1234', 'quantity'), Decimal('12.1234'))
        for v in ('-1', '0.00001', 'NaN', 'Infinity', '100000000000000', ''):
            with self.subTest(v=v), self.assertRaises(ValueError):
                measurement(v, 'quantity')

    def test_keep_exception_status(self):
        self.assertEqual(edit_status('blocked', 'keep', 100), 'blocked')
        self.assertEqual(edit_status('cancelled', 'keep', 0), 'cancelled')
        self.assertEqual(edit_status('in_progress', 'keep', 100), 'auto')
        self.assertEqual(edit_status('blocked', 'auto', 100), 'auto')
        with self.assertRaises(ValueError):
            edit_status('in_progress', 'bogus', 20)

    def test_notes_remain_protected(self):
        old = {'issues': 'Pending', 'remarks': '', 'progress_percent': 20}
        new = {'issues': 'Resolved', 'remarks': 'Inspected', 'progress_percent': 54.8}
        provenance = manual_changes({}, old, new, 'actor', 'now')
        self.assertEqual(set(protected_fields(provenance, new, old)), set(new))
