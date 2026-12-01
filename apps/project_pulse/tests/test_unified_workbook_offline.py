import io
import unittest
from openpyxl import Workbook
from apps.project_pulse.importing.workbook import inspect_workbook, parse_workbook
from apps.project_pulse.importing.security import WorkImportError
from apps.project_pulse.importing.comparison import compare_fields, selected_fields
from apps.project_pulse.importing.decisions import resolve_decisions


def upload(book):
    f = io.BytesIO()
    book.save(f)
    f.seek(0)
    f.name = 'progress.xlsx'
    return f


def report():
    b = Workbook(); s = b.active
    s.append(['Work Category','Works','Completion (%)','Issues','Remarks'])
    s.append(['Part A']); s.append(['Foundation'])
    s.append([None, '1.1 - Excavation', 54.8, 'Inspection', 'Note'])
    s['C4'].number_format = '0"%"'
    s.append(['a','Extra casting', .5]); s['C5'].number_format = '0%'
    s.merge_cells('D4:D5'); s.merge_cells('E4:E5')
    return b


class WorkbookTests(unittest.TestCase):
    def test_report_section_serial_percent_and_merges(self):
        parsed = parse_workbook(upload(report()))
        self.assertEqual(parsed['errors'], [])
        self.assertEqual(parsed['count'], 2)
        c = parsed['categories'][0]
        self.assertEqual(c['section'], 'Part A')
        self.assertEqual([w['serial'] for w in c['works']], ['1.1','a'])
        self.assertEqual([w['progress'] for w in c['works']], [54.8,50])
        self.assertEqual(c['works'][1]['issues'], 'Inspection')
        self.assertEqual(c['works'][1]['note_source_rows']['remarks'], 4)

    def test_invalid_numeric_issues_and_over_100(self):
        b = report(); b.active['C4'] = 161; b.active['D4'] = 338.44
        result = parse_workbook(upload(b))
        self.assertEqual(result['count'], 2)
        self.assertTrue(any('between 0 and 100' in e for e in result['errors']))
        self.assertTrue(any('numeric Issues' in e for e in result['errors']))

    def test_empty_and_quantity_history(self):
        b = report(); b.create_sheet('Empty'); s = b.create_sheet('Diriyah')
        s.append(['Work Category','Works','Total Quantity Completed','Total remaining for invoicing','Remarks'])
        s.append([1, 'Plaster', 100, 25, 'Note']); s.append([None,None,110,35])
        result = inspect_workbook(upload(b))
        self.assertEqual([s['layout'] for s in result['sheets']], ['work_progress_report','empty','quantity_history'])
        self.assertEqual(len(result['sheets'][2]['measurement_rows']), 2)
        self.assertTrue(result['sheets'][2]['errors'])

    def test_formula_extra_columns_and_duplicate_serial(self):
        b = report(); b.active['C4'] = '=5+5'; b.active['F4'] = 'extra'; b.active['A5'] = '1.1'
        errors = parse_workbook(upload(b))['errors']
        for expected in ['formulas are not accepted','extra data','duplicate SN']:
            self.assertTrue(any(expected in e for e in errors), errors)

    def test_large_grid_rejected_before_load(self):
        b = report(); b.active['XFD1048576'] = 'out of bounds'
        with self.assertRaises(WorkImportError):
            inspect_workbook(upload(b))

    def test_hidden_sheet_blocked(self):
        b = report(); b.create_sheet('Hidden').sheet_state = 'hidden'
        self.assertTrue(inspect_workbook(upload(b))['sheets'][1]['errors'])

    def test_blank_notes_preserved_and_blank_progress(self):
        b = report(); b.active.unmerge_cells('D4:D5'); b.active.unmerge_cells('E4:E5'); b.active['C5'] = None
        w = parse_workbook(upload(b))['categories'][0]['works'][1]
        self.assertTrue(w['blank_percent']); self.assertFalse(w['issues_provided']); self.assertFalse(w['remarks_provided'])


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.base = {'imported': {'progress_percent': {'value':20}, 'title': {'value':'A'}, 'issues': {'value':'Open'}}, 'manual': {'progress_percent': {'value':65}, 'issues': {'value':'Closed'}}}
        self.comparison = compare_fields(self.base, {'progress_percent':65,'title':'A','issues':'Closed'}, {'progress':40,'title':'B','issues':'Open'})
        self.item = {'index':0,'row':4,'kind':'changed','changes':['progress','title','issues'],'field_comparison':self.comparison}

    def test_three_way(self):
        self.assertEqual([f['state'] for f in self.comparison], ['conflict','excel_update','in_app_edit'])
        self.assertEqual(selected_fields(self.item, 'smart'), {'title'})

    def test_explicit_fields_and_tampering(self):
        self.assertEqual(selected_fields(self.item, 'fields:progress'), {'progress'})
        for choice in ('fields:status','fields:title,title','fields:', 'fields:company_id'):
            with self.assertRaises(WorkImportError):
                resolve_decisions([self.item], {'0':choice})

    def test_new_only_ignores_override(self):
        self.assertEqual(resolve_decisions([self.item], {'0':'fields:progress'}, 'new_only'), {'0':'keep'})
        self.assertEqual(resolve_decisions([self.item], {}, 'smart'), {'0':'smart'})

    def test_unknown_and_blank_and_quantity(self):
        self.assertEqual(compare_fields({}, {'title':'A'}, {'title':'B'})[0]['state'], 'legacy_unknown')
        self.assertEqual(selected_fields({**self.item,'blank_percent':True}, 'all'), {'title','issues'})
        self.assertEqual(selected_fields({**self.item,'before':{'tracking_method':'quantity'}}, 'all'), {'title','issues'})

    def test_status_protection(self):
        p = {'imported': {'progress_percent':{'value':20}}, 'manual':{'status':{'value':'blocked'}}}
        self.assertTrue(compare_fields(p, {'progress_percent':20,'status':'blocked'}, {'progress':30})[0]['protected'])
