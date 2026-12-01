"""Versioned, round-trip work progress workbook format (no financial columns)."""
import io
import re
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from .security import WorkImportError, MAX_UPLOAD_BYTES, validate_package

MARKER = 'Project Pulse Work Progress v2'
HEADERS = ('Work Category', 'Work', 'Completion (%)', 'Issues', 'Remarks', 'SN', 'Section', 'Unit', 'Planned Quantity', 'Description', 'Tracking Method (reference)', 'Completed Quantity (reference)', 'Work ID', 'Category ID')


def _write(sheet, row, values):
    for col, value in enumerate(values, 1):
        if value is None:
            continue
        if isinstance(value, str) and len(value) > 32767:
            raise WorkImportError('A work field is too long for Excel. Shorten it before exporting.')
        cell = sheet.cell(row, col, value)
        if isinstance(value, str):
            cell.data_type = 's'  # Literal user text, never a formula.


def make_workbook(projects):
    """projects: list of {id, code, rows}. Rows use HEADERS order."""
    if not projects or len(projects) > 100:
        raise WorkImportError('Select between 1 and 100 projects.')
    if sum(len(p['rows']) for p in projects) > 10000 or any(len(p['rows']) > 2500 for p in projects):
        raise WorkImportError('Export at most 2,500 works per project and 10,000 per workbook.')
    book = Workbook(); book.remove(book.active)
    used = set()
    for project in projects:
        base = re.sub(r'[\\/*?:\[\]]', '-', project['code']).strip(" '\t") or 'Project'
        name = base[:31]; suffix = 1
        while name.casefold() in used:
            suffix += 1; tail = f' ({suffix})'; name = base[:31-len(tail)] + tail
        used.add(name.casefold()); sheet = book.create_sheet(name)
        _write(sheet, 1, [MARKER, str(project['id']), project['code']])
        _write(sheet, 2, ['Add new rows with a category, work and SN. Keep hidden IDs intact. Blank completion/notes preserve existing values. Quantity-tracked measurements are reference only; update them in Project Pulse.'])
        sheet.merge_cells('A2:L2'); sheet['A2'].alignment = Alignment(wrap_text=True, vertical='center'); sheet.row_dimensions[2].height = 33
        _write(sheet, 3, HEADERS)
        for cell in sheet[3]:
            cell.font = Font(bold=True, color='FFFFFF'); cell.fill = PatternFill('solid', fgColor='24476A'); cell.alignment = Alignment(wrap_text=True, vertical='center')
        sheet.row_dimensions[3].height = 32
        for i, row in enumerate(project['rows'], 4):
            _write(sheet, i, row)
            sheet.cell(i, 3).number_format = '0.00"%"'
            for col in (1,2,4,5,7,10): sheet.cell(i,col).alignment = Alignment(wrap_text=True, vertical='top')
        for i, width in enumerate((32,46,15,32,32,14,28,12,19,38,23,23,15,15),1):
            sheet.column_dimensions[get_column_letter(i)].width = width
        sheet.column_dimensions['M'].hidden = True; sheet.column_dimensions['N'].hidden = True
        sheet.column_dimensions['F'].number_format = '@'
        sheet.column_dimensions['M'].number_format = '@'; sheet.column_dimensions['N'].number_format = '@'
        sheet.freeze_panes = 'C4'; sheet.auto_filter.ref = f'A3:L{max(4,sheet.max_row)}'
        validation = DataValidation(type='decimal', operator='between', formula1=0, formula2=100, allow_blank=True)
        validation.showErrorMessage = True; validation.error = 'Enter a value from 0 to 100.'
        sheet.add_data_validation(validation); validation.add('C4:C2503')
    out = io.BytesIO(); book.save(out); book.close(); raw = out.getvalue()
    if len(raw) > MAX_UPLOAD_BYTES: raise WorkImportError('Workbook exceeds the 8 MB import limit. Export fewer projects.')
    validate_package(raw)
    return raw
