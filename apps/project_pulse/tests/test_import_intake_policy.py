"""Foundation tests runnable with or without Django installed."""
import io
import unittest
import warnings
import zipfile
from unittest.mock import patch

from openpyxl import Workbook

from apps.project_pulse.importing.decisions import resolve_decisions
from apps.project_pulse.importing.security import WorkImportError, read_xlsx, validate_package


def workbook_bytes():
    out = io.BytesIO()
    Workbook().save(out)
    return out.getvalue()


def changed_package(extra, replacements=None):
    out = io.BytesIO()
    replacements = replacements or {}
    with zipfile.ZipFile(io.BytesIO(workbook_bytes())) as source, zipfile.ZipFile(out, 'w') as dest:
        for name in source.namelist():
            dest.writestr(name, replacements.get(name, source.read(name)))
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            for name, value in extra:
                dest.writestr(name, value)
    return out.getvalue()


class IntakeTests(unittest.TestCase):
    def test_valid_workbook(self):
        raw = workbook_bytes()
        stream = io.BytesIO(raw)
        stream.name = r'C:\example\works.xlsx'
        self.assertEqual(read_xlsx(stream), ('works.xlsx', raw))

    def test_non_excel_zip(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as z:
            z.writestr('hello.txt', 'hello')
        with self.assertRaises(WorkImportError):
            validate_package(out.getvalue())

    def test_unsafe_and_duplicate_paths(self):
        for name in ('../bad.xml', '/bad.xml', 'XL/WORKBOOK.XML', 'xl/workbook.xml'):
            with self.subTest(name=name), self.assertRaises(WorkImportError):
                validate_package(changed_package([(name, b'<x/>')]))

    def test_active_content(self):
        for name in ('xl/vbaProject.bin', 'xl/embeddings/object.xml', 'xl/externalLinks/link.xml'):
            with self.subTest(name=name), self.assertRaises(WorkImportError):
                validate_package(changed_package([(name, b'<x/>')]))

    def test_external_relationship(self):
        rel = b'<Relationships><Relationship TargetMode="External" Target="https://example.com"/></Relationships>'
        with self.assertRaises(WorkImportError):
            validate_package(changed_package([], {'_rels/.rels': rel}))

    def test_dtd_and_entities(self):
        with self.assertRaises(WorkImportError):
            validate_package(changed_package([('custom.xml', b'<!DOCTYPE x [<!ENTITY a "abc">]><x>&a;</x>')]))

    def test_expanded_limit(self):
        with patch('apps.project_pulse.importing.security.MAX_UNCOMPRESSED_BYTES', 100):
            with self.assertRaises(WorkImportError):
                validate_package(workbook_bytes())

    def test_wrong_extension(self):
        stream = io.BytesIO(workbook_bytes())
        stream.name = 'works.xlsm'
        with self.assertRaises(WorkImportError):
            read_xlsx(stream)


class DecisionTests(unittest.TestCase):
    items = [dict(index=0, row=3, kind='new'), dict(index=1, row=4, kind='changed'),
             dict(index=2, row=5, kind='changed', blank_percent=True),
             dict(index=3, row=6, kind='unchanged')]

    def test_default_is_safe(self):
        self.assertEqual(resolve_decisions(self.items, {}), {'0':'create','1':'keep','2':'keep','3':'keep'})

    def test_new_only_never_overwrites(self):
        self.assertEqual(resolve_decisions(self.items, {'1':'all','2':'details'}, 'new_only'),
                         {'0':'create','1':'keep','2':'keep','3':'keep'})

    def test_replace_preserves_blank_progress(self):
        self.assertEqual(resolve_decisions(self.items, {}, 'replace'),
                         {'0':'create','1':'all','2':'details','3':'keep'})

    def test_review_legacy_choices(self):
        self.assertEqual(resolve_decisions(self.items, {'0':'skip','2':'all'}),
                         {'0':'skip','1':'keep','2':'all','3':'keep'})

    def test_tampered_choices_rejected(self):
        for choices in ({'99':'all'}, {'0':'all'}, {'3':'all'}):
            with self.subTest(choices=choices), self.assertRaises(WorkImportError):
                resolve_decisions(self.items, choices, 'new_only')
        with self.assertRaises(WorkImportError):
            resolve_decisions(self.items, {}, 'unknown')
