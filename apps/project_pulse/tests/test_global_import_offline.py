import unittest
from unittest.mock import patch
from apps.project_pulse.importing.global_policy import (suggested_project, importable, group_sheets, combine_sheets, choose_mode, check_stage)
from apps.project_pulse.importing.security import WorkImportError


def sheet(name='Alpha', serial='1', section=''):
    return {'worksheet':name,'filename':'test.xlsx','sha256':'a'*64,'sheet_state':'visible','layout':'work_progress_report','count':1,'errors':[], 'categories':[{'code':'foundation','name':'Foundation','section':section,'works':[{'index':1,'serial':serial,'row':3}]}]}


class GlobalPolicyTests(unittest.TestCase):
    def test_normalized_code_priority(self):
        self.assertEqual(suggested_project('RCC Electrical',[{'id':1,'code':'RCC-ELECTRICAL','name':'Other'},{'id':2,'code':'OTHER','name':'RCC Electrical'}]),1)
    def test_ambiguous_match_not_suggested(self):
        self.assertIsNone(suggested_project('Alpha',[{'id':1,'code':'A','name':'Alpha'},{'id':2,'code':'B','name':'Alpha'}]))
    def test_unmatched(self):
        self.assertIsNone(suggested_project('Unknown',[]))
    def test_skip_unselected_sheets(self):
        self.assertEqual(list(group_sheets([sheet(),sheet('B')],{'0':'5'},{'5':object()})),['5'])
    def test_mapping_tampering(self):
        for mapping in ({'0':'999'},{'4':'5'},{}):
            with self.assertRaises(WorkImportError): group_sheets([sheet()],mapping,{'5':object()})
    def test_blocked_layout(self):
        for changed in ({'sheet_state':'hidden'},{'layout':'quantity_history'},{'errors':['bad']},{'count':0}):
            s={**sheet(),**changed}; self.assertFalse(importable(s))
            with self.assertRaises(WorkImportError): group_sheets([s],{'0':'5'},{'5':object()})
    def test_multiple_sheets_with_source_identity(self):
        out=combine_sheets([sheet('A','1'),sheet('B','2')]); rows=out['categories'][0]['works']
        self.assertEqual(out['count'],2); self.assertEqual([r['index'] for r in rows],[1,2]); self.assertEqual([r['source_sheet'] for r in rows],['A','B'])
    def test_duplicates_cross_sheet(self):
        with self.assertRaises(WorkImportError): combine_sheets([sheet('A','a'),sheet('B','A')])
    def test_conflicting_sections(self):
        with self.assertRaises(WorkImportError): combine_sheets([sheet('A','1','Part A'),sheet('B','2','Part B')])
    def test_modes_only_when_protected(self):
        self.assertEqual(choose_mode({'protected_count':0},None),'smart')
        with self.assertRaises(WorkImportError): choose_mode({'protected_count':0},'replace')
        with self.assertRaises(WorkImportError): choose_mode({'protected_count':1},None)
        self.assertEqual(choose_mode({'protected_count':1},'new_only'),'new_only')
    def test_limits(self):
        with patch('apps.project_pulse.importing.global_policy.MAX_STAGE_BYTES', 2):
            with self.assertRaises(WorkImportError): check_stage({'a':1})
        with patch('apps.project_pulse.importing.global_policy.MAX_WORKS',1):
            with self.assertRaises(WorkImportError): combine_sheets([sheet('A','1'),sheet('B','2')])
