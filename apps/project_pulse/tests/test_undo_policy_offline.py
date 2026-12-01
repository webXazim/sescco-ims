import unittest
from unittest.mock import patch
from apps.project_pulse.importing.undo_policy import fingerprint, make_journal, validate_entry, RESTORE_FIELDS
from apps.project_pulse.importing.security import WorkImportError


class UndoPolicyTests(unittest.TestCase):
    def setUp(self):
        self.current = {'progress': 65.5, 'updated_at': '2026-12-01', 'provenance': {'manual': {}}}
        self.entry = {'task_id': 1, 'before': dict.fromkeys(RESTORE_FIELDS), 'after': fingerprint(self.current)}

    def test_update_only_journal(self):
        self.assertEqual(make_journal([self.entry], created=0, global_child=False)['version'], 1)
        self.assertEqual(validate_entry(self.entry, self.current), self.entry['before'])

    def test_no_creation_or_global_rollback(self):
        for created, child in [(1,False),(0,True),(1,True)]:
            self.assertEqual(make_journal([self.entry],created=created,global_child=child),{})

    def test_no_empty_journal(self):
        self.assertEqual(make_journal([],created=0,global_child=False),{})

    def test_stale_work(self):
        for key,value in [('progress',66),('updated_at','later'),('provenance',{'manual': {'issues':'edited'}})]:
            with self.subTest(key=key), self.assertRaises(WorkImportError):
                validate_entry(self.entry,{**self.current,key:value})

    def test_no_arbitrary_fields(self):
        with self.assertRaises(WorkImportError):
            validate_entry({**self.entry,'before':{**self.entry['before'],'category_id':2}},self.current)

    def test_journal_size_bound(self):
        with patch('apps.project_pulse.importing.undo_policy.MAX_UNDO_BYTES',1):
            self.assertEqual(make_journal([self.entry],created=0,global_child=False),{})

    def test_fingerprint_order_independent(self):
        self.assertEqual(fingerprint(self.current),fingerprint(dict(reversed(list(self.current.items())))))

    def test_hidden_single_sheet_rejected(self):
        from openpyxl import Workbook
        from apps.project_pulse.importing.workbook import _select_worksheet
        workbook = Workbook()
        workbook.active.sheet_state = 'hidden'
        with self.assertRaises(WorkImportError):
            _select_worksheet(workbook, None)
        workbook.close()
