import unittest
from decimal import Decimal
from apps.project_pulse.importing.provenance import percent, json_percent, quantity_percent, manual_changes, imported_changes, protected_fields


class ProvenanceTests(unittest.TestCase):
    def test_decimal_percentage(self):
        self.assertEqual(percent('54.80'), Decimal('54.80'))
        self.assertEqual(json_percent('54.8'), 54.8)
        self.assertEqual(json_percent('100.00'), 100)

    def test_invalid_values(self):
        for value in ('161', '-1', '0.001', 'NaN', 'Infinity', '', True, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                percent(value)

    def test_quantity(self):
        self.assertEqual(quantity_percent('300', '100'), Decimal('33.33'))
        self.assertEqual(quantity_percent('100000', '99999'), Decimal('99.99'))
        self.assertEqual(quantity_percent('2', '2'), Decimal('100'))
        self.assertIsNone(quantity_percent(None, '10'))
        self.assertIsNone(quantity_percent(0, 10))
        for total, done in ((10, 11), (10, -1), (10, None), (10, 'NaN')):
            with self.subTest(total=total, done=done), self.assertRaises(ValueError):
                quantity_percent(total, done)

    def test_manual_conflict_and_selective_reset(self):
        source = imported_changes({}, {'progress_percent': 20, 'issues': 'Open'}, 1, 8)
        updated = manual_changes(source, {'progress_percent': 20, 'issues': 'Open'}, {'progress_percent': 65.5, 'issues': 'Closed'}, 5, '2026-11-30')
        self.assertEqual(protected_fields(updated, {'progress_percent': 65.5, 'issues': 'Closed'}, {'progress_percent': 40, 'issues': 'Open'}), ['progress_percent', 'issues'])
        confirmed = imported_changes(updated, {'progress_percent': 40}, 2, 8)
        self.assertNotIn('progress_percent', confirmed['manual'])
        self.assertIn('issues', confirmed['manual'])
        self.assertEqual(confirmed['imported']['progress_percent']['batch'], 2)
        self.assertIn('progress_percent', updated['manual'])

    def test_legacy_protected_and_unchanged_skipped(self):
        self.assertEqual(protected_fields({}, {'title': 'A'}, {'title': 'B'}), ['title'])
        self.assertEqual(protected_fields({}, {'title': 'A'}, {'title': 'A'}), [])
        self.assertEqual(protected_fields(imported_changes({}, {'title': 'A'}, 1, 1), {'title': 'A'}, {'title': 'B'}), [])
