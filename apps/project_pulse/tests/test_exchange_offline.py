import io
import unittest
from types import SimpleNamespace
from openpyxl import load_workbook, Workbook
from apps.project_pulse.importing.exchange import make_workbook, HEADERS
from apps.project_pulse.importing.workbook import inspect_workbook, parse_workbook
from apps.project_pulse.importing.global_policy import group_sheets, combine_sheets, importable
from apps.project_pulse.importing.security import WorkImportError


def upload(raw):
    f=io.BytesIO(raw); f.name='progress.xlsx'; return f


def row(sn='1', work='21', category='7', progress=54.8):
    return ['Civil','Foundation',progress,'=literal issue','Two\nlines',sn,'Phase 1','m3','123.4567','A description','percentage',None,work,category]


def build(rows=None):
    return make_workbook([{'id':10,'code':'SITE-A','rows':[row()] if rows is None else rows}])


def alter(raw, fn):
    wb=load_workbook(io.BytesIO(raw)); fn(wb.active); b=io.BytesIO(); wb.save(b); wb.close(); return b.getvalue()


class ExchangeTests(unittest.TestCase):
    def test_roundtrip(self):
        raw=build(); wb=load_workbook(io.BytesIO(raw)); self.assertTrue(wb.active.column_dimensions['M'].hidden); self.assertEqual(wb.active['D4'].data_type,'s'); wb.close()
        sheet=inspect_workbook(upload(raw))['sheets'][0]; self.assertTrue(importable(sheet),sheet['errors']); self.assertEqual(sheet['project_id'],10)
        work=sheet['categories'][0]['works'][0]; self.assertEqual((work['progress'],work['quantity'],work['work_id'],work['category_id']),(54.8,'123.4567',21,7)); self.assertEqual(work['issues'],'=literal issue'); self.assertEqual(work['remarks'],'Two\nlines')
    def test_unnumbered_existing(self):
        sheet=inspect_workbook(upload(build([row(sn=''),row(sn='',work='22')])))['sheets'][0]; self.assertTrue(importable(sheet),sheet['errors']); self.assertEqual(sheet['count'],2)
    def test_new_rows_require_sn(self):
        sheet=inspect_workbook(upload(build([row(sn='',work=None,category=None)])))['sheets'][0]; self.assertFalse(importable(sheet))
    def test_blank_fields(self):
        raw=alter(build(),lambda s: [setattr(s[c],'value',None) for c in ['C4','D4','E4','H4','I4','J4']]); work=inspect_workbook(upload(raw))['sheets'][0]['categories'][0]['works'][0]
        self.assertTrue(work['blank_percent']); self.assertFalse(any(work[f] for f in ('issues_provided','remarks_provided','unit_provided','quantity_provided','description_provided')))
    def test_bound_multi_project_select(self):
        raw=make_workbook([{'id':10,'code':'long-code'*6,'rows':[row()]},{'id':20,'code':'long-code'*6+'B','rows':[row(work='22')]}]); wb=load_workbook(io.BytesIO(raw)); self.assertNotEqual(wb.sheetnames[0],wb.sheetnames[1]); wb.close()
        p=parse_workbook(upload(raw),SimpleNamespace(pk=20,code='new-name',name='new-name')); self.assertEqual(p['project_id'],20)
    def test_wrong_project_single_sheet(self):
        with self.assertRaises(WorkImportError): parse_workbook(upload(build()),SimpleNamespace(pk=11,code="OTHER",name="Other"))
    def test_mapping_rejects_wrong_project(self):
        sheet=inspect_workbook(upload(build()))['sheets'][0]
        with self.assertRaises(WorkImportError): group_sheets([sheet],{'0':'11'},{'11':object()})
        self.assertEqual(combine_sheets([sheet])['project_refs'],[10])
    def test_duplicate_ids(self):
        sheet=inspect_workbook(upload(build([row(),row(sn='2')])))['sheets'][0]; self.assertFalse(importable(sheet))
    def test_blank_template_and_new_row(self):
        raw=build([]); self.assertFalse(importable(inspect_workbook(upload(raw))['sheets'][0]))
        raw=alter(raw,lambda s:s.append(['Civil','New work',None,None,None,'1'])); sheet=inspect_workbook(upload(raw))['sheets'][0]; self.assertTrue(importable(sheet),sheet['errors']); self.assertEqual(sheet['categories'][0]['works'][0]['progress'],0)
    def test_formula_rejected(self):
        raw=alter(build(),lambda s:setattr(s['C4'],'value','=1+1')); self.assertFalse(importable(inspect_workbook(upload(raw))['sheets'][0]))
    def test_legacy_alias(self):
        wb=Workbook(); s=wb.active; s.title='Remembered'; s.append(['Civil']); s.append(['SN','Description','Unit','Quantity','% Completion']); s.append(['1','New','m',2,10]); wb.create_sheet('Other'); b=io.BytesIO(); wb.save(b); wb.close()
        p=parse_workbook(upload(b.getvalue()),SimpleNamespace(pk=10,code='A',name='Other Name'),aliases=['remembered']); self.assertEqual(p['count'],1)
    def test_quantity_reference_cannot_create_measurement(self):
        raw=alter(build([row(work=None,category=None)]),lambda s:setattr(s['K4'],'value','quantity')); self.assertFalse(importable(inspect_workbook(upload(raw))['sheets'][0]))
    def test_cross_sheet_duplicate_id(self):
        a=inspect_workbook(upload(build()))['sheets'][0]; b=inspect_workbook(upload(build([row(sn='2')])) )['sheets'][0]
        with self.assertRaises(WorkImportError): combine_sheets([a,b])
