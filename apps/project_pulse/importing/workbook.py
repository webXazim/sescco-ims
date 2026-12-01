"""Bounded XLSX normalization shared by project and future global import flows."""
import hashlib
import io
import re
import unicodedata
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from defusedxml.ElementTree import fromstring
from openpyxl.utils.cell import range_boundaries, coordinate_to_tuple
from .security import WorkImportError, read_xlsx
from .provenance import json_percent

def slugify(value, allow_unicode=True):
    value = unicodedata.normalize("NFKC", str(value))
    value = re.sub(r"[^\w\s-]", "", value.lower())
    return re.sub(r"[-\s]+", "-", value).strip("-_")

MAX_WORKS = 2500
MAX_SHEET_ROWS = 15000
PREVIEW_LIFETIME = timedelta(hours=1)
_EXPECTED_HEADER = ("sn", "description", "unit", "quantity", "% completion")
_HEADER_ALIASES = ({"sn", "s/n", "serial no", "serial number"},
                   {"description", "work", "works"},
                   {"unit", "uom"}, {"quantity", "qty"},
                   {"% completion", "completion %", "completion", "progress %", "% progress"})
_REPORT_HEADER_ALIASES = (
    {"work category", "category"},
    {"works", "work", "description"},
    {"completion (%)", "completion %", "% completion", "completion", "progress %"},
    {"issues", "issue"},
    {"remarks", "remark", "notes"},
)
_REPORT_WORK_PATTERN = re.compile(r"^(.+?)\s+[-–—]\s+(.+)$")


def _text(value):
    if value is None:
        return ""
    return " ".join(str(value).split())


def _multiline_text(value):
    if value is None:
        return ""
    return "\n".join(
        " ".join(line.split())
        for line in str(value).splitlines()
        if line.strip()
    )


def _is_empty(cell):
    return cell.value is None or (isinstance(cell.value, str) and not cell.value.strip())


def _validate_text_cell(cell, *, line, column, errors):
    if cell.data_type == "f":
        errors.append(f"Row {line}, column {column}: formulas are not accepted; paste the actual value.")
        return False
    if cell.data_type == "e":
        errors.append(f"Row {line}, column {column}: Excel error value is not accepted.")
        return False
    if isinstance(cell.value, (datetime, date, bool)):
        errors.append(f"Row {line}, column {column}: enter text or a number, not a date/boolean.")
        return False
    return True


def _decimal(cell, *, line, field, errors, blank_allowed=True):
    if _is_empty(cell):
        return None if blank_allowed else Decimal(0)
    value = cell.value
    if isinstance(value, bool) or isinstance(value, (date, datetime)):
        errors.append(f"Row {line}: {field} must be numeric.")
        return None
    text = str(value).strip()
    if isinstance(value, str):
        if re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", text):
            text = text.replace(",", "")
        elif not re.fullmatch(r"[+-]?(?:\d+)(?:\.\d+)?", text):
            errors.append(f"Row {line}: {field} must be numeric.")
            return None
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        errors.append(f"Row {line}: {field} must be numeric.")
        return None
    if not number.is_finite():
        errors.append(f"Row {line}: {field} must be finite.")
        return None
    return number


def _completion(cell, line, errors):
    """Missing completion is ALWAYS 0%; Excel-formatted percentages use fractions."""
    if _is_empty(cell):
        return 0, True
    value = cell.value
    number_format = re.sub(r'"[^"]*"', "", cell.number_format or "")
    number_format = re.sub(r"\\.", "", number_format)
    is_percent_format = "%" in number_format and not isinstance(value, str)
    if isinstance(value, str) and value.strip().endswith("%"):
        value = value.strip()[:-1].strip()
    # Copy value to an isolated object to keep _decimal's strict validation.
    class Value:
        pass
    parsed_cell = Value()
    parsed_cell.value = value
    number = _decimal(parsed_cell, line=line, field="Completion", errors=errors, blank_allowed=False)
    if number is None:
        return None, False
    if is_percent_format:
        number *= 100
    try:
        return json_percent(number), False
    except ValueError:
        errors.append(f"Row {line}: Completion must be between 0 and 100 with up to two decimal places.")
        return None, False


def _normalized_header(value):
    return _text(value).casefold().replace("_", " ")


def _report_header_row(sheet):
    for line, row in enumerate(
        sheet.iter_rows(min_row=1, max_row=min(sheet.max_row or 1, 30), max_col=5),
        start=1,
    ):
        values = [_normalized_header(cell.value) for cell in row]
        if all(
            not values[index] or values[index] in _REPORT_HEADER_ALIASES[index]
            for index in range(5)
        ) and all(values[index] in _REPORT_HEADER_ALIASES[index] for index in range(3)):
            return line
    return None


def _select_worksheet(workbook, project, aliases=()):
    visible = [s for s in workbook.worksheets if s.sheet_state == "visible"]
    if project is not None:
        bound = [s for s in visible if _exchange_header(s) and _exchange_project(s) == getattr(project, "pk", None)]
        if len(bound) == 1: return bound[0], None
        if len(bound) > 1: raise WorkImportError("More than one template worksheet matches this project. Use the global import center.")
    if len(workbook.worksheets) == 1:
        sheet = workbook.worksheets[0]
        if sheet.sheet_state != "visible":
            raise WorkImportError("Hidden worksheets cannot be imported.")
        return sheet, _report_header_row(sheet)
    if project is None:
        raise WorkImportError("Upload exactly one worksheet for one selected project.")

    project_keys = {
        slugify(project.code, allow_unicode=True),
        slugify(project.name, allow_unicode=True),
    }
    report_sheets = [
        (sheet, _report_header_row(sheet))
        for sheet in visible
    ]
    report_matches = [
        (sheet, header_row)
        for sheet, header_row in report_sheets
        if not _exchange_header(sheet) and _layout(sheet) in ("work_progress_report", "canonical_template")
        and (slugify(sheet.title, allow_unicode=True) in project_keys or sheet.title.casefold() in aliases)
    ]
    if len(report_matches) == 1:
        return report_matches[0]

    report_sheet_names = [
        sheet.title
        for sheet, header_row in report_sheets
        if header_row is not None
    ]
    if report_sheet_names:
        available = ", ".join(report_sheet_names[:12])
        raise WorkImportError(
            f"No report worksheet matches project {project.code} · {project.name}. "
            f"Rename the correct sheet to the project code or name. Available report sheets: {available}."
        )
    raise WorkImportError("Upload exactly one worksheet for one selected project.")


def _parse_progress_report(sheet, header_row):
    errors = []
    ordered = []
    categories = {}
    current = None
    if sheet.max_column > 5:
        for cells in sheet.iter_rows(min_col=6, max_col=sheet.max_column):
            if any(not _is_empty(c) for c in cells):
                errors.append(f"Row {cells[0].row}: extra data after column E is not supported.")
    section = ""
    total_works = 0
    headings = []
    for line, cells in enumerate(sheet.iter_rows(min_row=header_row + 1, max_col=5), start=header_row + 1):
        if any(not _is_empty(c) for c in cells):
            headings.append((line, bool(_text(cells[0].value) and not any(_text(c.value) for c in cells[1:]))))
    section_rows = {line for (line, heading), (_, next_heading) in zip(headings, headings[1:]) if heading and next_heading}
    shared_notes = {}
    for merged in sheet.merged_cells.ranges:
        if merged.min_col == merged.max_col and merged.min_col in (4, 5) and merged.max_row > merged.min_row:
            anchor = sheet.cell(merged.min_row, merged.min_col)
            if not _is_empty(anchor):
                for r in range(merged.min_row, merged.max_row + 1):
                    shared_notes[(r, merged.min_col)] = anchor

    for line, excel_row in enumerate(
        sheet.iter_rows(min_row=header_row + 1, max_col=5),
        start=header_row + 1,
    ):
        if all(_is_empty(cell) for cell in excel_row):
            continue
        for cell in excel_row:
            if not _is_empty(cell):
                _validate_text_cell(
                    cell,
                    line=line,
                    column=cell.column_letter,
                    errors=errors,
                )
        first = [_text(cell.value) for cell in excel_row]
        normalized = [_normalized_header(cell.value) for cell in excel_row]
        if all(
            not normalized[index]
            or normalized[index] in _REPORT_HEADER_ALIASES[index]
            for index in range(5)
        ) and all(
            normalized[index] in _REPORT_HEADER_ALIASES[index]
            for index in range(3)
        ):
            continue

        if first[0] and not any(first[1:]):
            if line in section_rows:
                if len(first[0]) > 500:
                    errors.append(f"Row {line}: Section name exceeds 500 characters.")
                section = first[0]
                current = None
                continue
            if len(first[0]) > 500:
                errors.append(f"Row {line}: Work Category name exceeds 500 characters.")
                current = None
                continue
            key = slugify(first[0], allow_unicode=True)[:120]
            if not key:
                errors.append(f"Row {line}: Work Category must contain letters or numbers.")
                current = None
                continue
            if key not in categories:
                categories[key] = {
                    "name": first[0],
                    "section": section,
                    "code": key,
                    "row": line,
                    "works": [],
                }
                ordered.append(categories[key])
            elif categories[key]["name"].casefold() != first[0].casefold() or categories[key].get("section", "") != section:
                errors.append(
                    f"Row {line}: Work Category '{first[0]}' conflicts with "
                    f"'{categories[key]['name']}' on row {categories[key]['row']}. "
                    "Give these categories distinct names."
                )
            current = categories[key]
            continue

        if not first[1]:
            errors.append(
                f"Row {line}: expected a Work Category in column A or a work in column B."
            )
            continue
        if current is None:
            errors.append(f"Row {line}: work row is missing a preceding Work Category heading.")
            continue
        if first[0]:
            # Some reports use a separate alphabetic/numeric serial in column A.
            if not re.fullmatch(r"[A-Za-z]|[0-9]+(?:[.\-][0-9]+)*", first[0]):
                errors.append(f"Row {line}: column A must be blank or contain a valid separate SN.")
                continue
            serial, title = first[0], first[1]
        else:
            match = _REPORT_WORK_PATTERN.match(first[1])
            if not match:
                errors.append(f"Row {line}: Works must begin with an SN followed by ' - ', for example '1.1 - Excavation'.")
                continue
            serial, title = (_text(value) for value in match.groups())
        if len(serial) > 48:
            errors.append(f"Row {line}: SN exceeds 48 characters.")
        if len(title) > 1000:
            errors.append(f"Row {line}: Description exceeds 1,000 characters.")
        percent, was_blank = _completion(excel_row[2], line, errors)
        issue_cell = shared_notes.get((line, 4), excel_row[3])
        remark_cell = shared_notes.get((line, 5), excel_row[4])
        if isinstance(issue_cell.value, (int, float, Decimal)) and not isinstance(issue_cell.value, bool):
            errors.append(f"Row {line}: numeric Issues value {issue_cell.value} may be a quantity; confirm and move it to the correct field before importing.")
        issues = _multiline_text(issue_cell.value)
        remarks = _multiline_text(remark_cell.value)
        description_parts = []
        if issues:
            description_parts.append(f"Issues:\n{issues}")
        if remarks:
            description_parts.append(f"Remarks:\n{remarks}")
        description = "\n\n".join(description_parts)
        if len(description) > 5000:
            errors.append(f"Row {line}: Issues and Remarks exceed 5,000 characters.")
        if serial and title:
            current["works"].append({
                "index": total_works,
                "row": line,
                "serial": serial,
                "title": title,
                "description": description,
                "description_provided": False,
                "issues": issues, "remarks": remarks, "notes_provided": True,
                "issues_provided": bool(issues), "remarks_provided": bool(remarks),
                "note_source_rows": {"issues": issue_cell.row, "remarks": remark_cell.row},
                "unit": None,
                "unit_provided": False,
                "quantity": None,
                "quantity_provided": False,
                "progress": percent,
                "blank_percent": was_blank,
                "category_code": current["code"],
                "category_name": current["name"], "section": current.get("section", ""),
            })
            total_works += 1
        if total_works > MAX_WORKS:
            raise WorkImportError(
                f"More than {MAX_WORKS:,} works detected. Split into smaller project imports."
            )

    if not ordered or total_works == 0:
        errors.append("No valid Work Category and Works rows were found in the project sheet.")
    for category in ordered:
        if not category["works"]:
            errors.append(
                f"Row {category['row']}: Work Category '{category['name']}' has no works."
            )
        seen = {}
        for row in category["works"]:
            key = row["serial"].casefold()
            if key in seen:
                errors.append(
                    f"Row {row['row']}: duplicate SN '{row['serial']}' in "
                    f"'{category['name']}' (first used on row {seen[key]})."
                )
            else:
                seen[key] = row["row"]
    return ordered, total_works, errors


def parse_workbook(upload, project=None, aliases=()):
    """Return normalized categories + lines, with explicit validation errors.

    Canonical single-sheet templates retain their original strict contract.
    Multi-sheet Work Progress reports select the sheet matching the project
    code/name and map their Category/Works/Completion/Issues/Remarks columns.
    The source Excel file is never modified.
    """
    from openpyxl import load_workbook

    filename, raw = read_xlsx(upload)
    try:
        _check_grid_limits(raw)
        workbook = load_workbook(io.BytesIO(raw), read_only=False, data_only=False, keep_links=False)
    except WorkImportError:
        raise
    except Exception as exc:
        raise WorkImportError("The workbook cannot be read. Save a new, valid .xlsx file and retry.") from exc
    try:
        sheet, report_header = _select_worksheet(workbook, project, aliases)
        parsed = parse_sheet(sheet, filename, hashlib.sha256(raw).hexdigest())
        if project is not None and "project_id" in parsed and parsed["project_id"] != getattr(project,"pk",None):
            raise WorkImportError("This template belongs to a different project. Select the correct project.")
        return parsed
    finally:
        workbook.close()


def _exchange_header(sheet):
    from .exchange import MARKER
    return sheet.cell(1, 1).value == MARKER


def _exchange_project(sheet):
    value = str(sheet.cell(1, 2).value or '')
    return int(value) if re.fullmatch(r'[1-9][0-9]{0,17}', value) else None


def _parse_exchange(sheet, filename, digest):
    from .exchange import HEADERS
    errors, categories, identities, serials = [], {}, set(), set()
    project_id = _exchange_project(sheet)
    if project_id is None:
        errors.append('Invalid project identifier in the template header.')
    if tuple(sheet.cell(3, i).value for i in range(1, len(HEADERS)+1)) != HEADERS:
        errors.append('Template columns have changed. Download a fresh template.')
    count = 0
    for line, cells in enumerate(sheet.iter_rows(min_row=4, max_col=max(len(HEADERS),sheet.max_column)),4):
        if all(_is_empty(c) for c in cells): continue
        if any(not _is_empty(c) for c in cells[len(HEADERS):]):
            errors.append(f'Row {line}: Unexpected extra columns.')
        cells = cells[:len(HEADERS)]
        if not all(_validate_text_cell(c,line=line,column=c.column_letter,errors=errors) for c in cells if not _is_empty(c)): continue
        name,title,_,_,_,serial,section,unit = [_text(c.value) for c in cells[:8]]
        notes = [str(c.value) if not _is_empty(c) else '' for c in (cells[3],cells[4],cells[9])]
        ids = []
        for c in cells[12:14]:
            value = _text(c.value)
            if value and not re.fullmatch(r'[1-9][0-9]{0,17}',value): errors.append(f'Row {line}: Invalid internal identifier.')
            ids.append(int(value) if re.fullmatch(r'[1-9][0-9]{0,17}',value) else None)
        work_id, category_id = ids
        if not name or not title or (not serial and not work_id) or (work_id and not category_id):
            errors.append(f'Row {line}: Category, work and SN are required for new works; keep both IDs for existing works.'); continue
        if any(len(v)>n for v,n in zip([name,title,serial,section,unit,*notes],[500,1000,48,500,32,5000,5000,32767])):
            errors.append(f'Row {line}: Text exceeds field limits.'); continue
        code = slugify(name,allow_unicode=True)[:120]
        if not code:
            errors.append(f'Row {line}: Category name must contain letters or numbers.'); continue
        key = (code,serial.casefold())
        if (work_id and work_id in identities) or (serial and key in serials):
            errors.append(f'Row {line}: Duplicate work identifier or SN.'); continue
        if work_id: identities.add(work_id)
        if serial: serials.add(key)
        cat = categories.setdefault(code, {'name':name,'code':code,'section':section,'row':line,'works':[]})
        if cat['name'].casefold()!=name.casefold() or cat['section']!=section:
            errors.append(f'Row {line}: Inconsistent category or section.'); continue
        qty = _decimal(cells[8],line=line,field='Planned quantity',errors=errors)
        if qty is not None and (qty<0 or qty.as_tuple().exponent < -4 or (qty>0 and qty.adjusted()+1>14)):
            errors.append(f'Row {line}: Planned quantity must be nonnegative, up to 4 decimals and 14 whole digits.')
        progress,blank = _completion(cells[2],line,errors)
        method = _text(cells[10].value).casefold()
        if method not in ('','percentage','quantity') or (not work_id and (method=='quantity' or not _is_empty(cells[11]))):
            errors.append(f'Row {line}: Create or update quantity-based measurements inside Project Pulse.')
        completed = _decimal(cells[11],line=line,field='Completed quantity (reference)',errors=errors)
        cat['works'].append({'index':count,'row':line,'serial':serial,'title':title,'description':notes[2],'description_provided':not _is_empty(cells[9]),'issues':notes[0],'remarks':notes[1],'notes_provided':True,'issues_provided':not _is_empty(cells[3]),'remarks_provided':not _is_empty(cells[4]),'unit':unit,'unit_provided':bool(unit),'quantity':str(qty) if qty is not None else None,'quantity_provided':qty is not None,'progress':progress,'blank_percent':blank,'category_code':code,'category_name':name,'section':section,'work_id':work_id,'category_id':category_id,'reference_method':method,'reference_completed':str(completed) if completed is not None else None})
        count+=1
        if count>MAX_WORKS: raise WorkImportError(f'More than {MAX_WORKS:,} works detected.')
    if not count: errors.append('No work rows found. Fill the template before importing.')
    return {'filename':filename,'sha256':digest,'worksheet':sheet.title,'layout':'pulse_exchange_v2','project_id':project_id,'categories':list(categories.values()),'count':count,'errors':errors[:150]}


def parse_sheet(sheet, filename, digest):
    if sheet.sheet_state != "visible":
        raise WorkImportError("Hidden worksheet requires explicit review; unhide it before importing.")
    if _exchange_header(sheet):
        return _parse_exchange(sheet, filename, digest)
    report_header = _report_header_row(sheet)
    layout = _layout(sheet)
    if layout in ("empty", "quantity_history", "unsupported"):
        return {"filename": filename, "sha256": digest, "worksheet": sheet.title,
                "layout": layout, "categories": [], "count": 0,
                "errors": ["Quantity and invoicing history requires separate measurement review; no progress or financial records will be imported." if layout == "quantity_history" else "No supported work rows found in this worksheet."]}
    if (sheet.max_row or 0) > MAX_SHEET_ROWS:
        raise WorkImportError(f"The worksheet exceeds {MAX_SHEET_ROWS:,} rows. Remove unused rows.")
    if (sheet.max_column or 0) > 200:
        raise WorkImportError("The worksheet contains too many columns.")
    if report_header is not None:
        ordered, total_works, errors = _parse_progress_report(sheet, report_header)
        if len(errors) > 150:
            errors = errors[:150] + [
                "Additional validation errors omitted; correct the workbook and try again."
            ]
        return {
            "filename": filename[:255],
            "sha256": digest,
            "worksheet": sheet.title,
            "layout": "work_progress_report",
            "categories": ordered,
            "count": total_works,
            "errors": errors,
        }
    errors = []
    ordered = []
    categories = {}
    current = None
    has_header = False
    seen_header = False
    total_works = 0
    for line, excel_row in enumerate(sheet.iter_rows(min_row=1, max_col=max(5, sheet.max_column or 5)), start=1):
        if all(_is_empty(c) for c in excel_row):
            continue
        for c in excel_row:
            if not _is_empty(c):
                _validate_text_cell(c, line=line, column=c.column_letter, errors=errors)
        if any(not _is_empty(c) for c in excel_row[5:]):
            errors.append(f"Row {line}: extra data after column E is not supported.")
            continue
        first = [_text(c.value) for c in excel_row[:5]]
        canonical = [x.lower().replace("_", " ") for x in first]
        if all(canonical[i] in _HEADER_ALIASES[i] for i in range(5)):
            seen_header = True
            if current is None:
                errors.append(f"Row {line}: a Work Category heading must appear before the column header.")
            else:
                has_header = True
            continue
        if first[0] and not any(first[1:]):
            if len(first[0]) > 500:
                errors.append(f"Row {line}: Work Category name exceeds 500 characters.")
                current = None
                has_header = False
                continue
            key = slugify(first[0], allow_unicode=True)[:120]
            if not key:
                errors.append(f"Row {line}: Work Category must contain letters or numbers.")
                current = None
                has_header = False
                continue
            if key not in categories:
                categories[key] = {"name": first[0], "code": key, "row": line, "works": []}
                ordered.append(categories[key])
            elif categories[key]["name"].casefold() != first[0].casefold():
                # Slugification can discard symbols: "Civil & Steel" and
                # "Civil Steel" must not silently become one work category.
                errors.append(
                    f"Row {line}: Work Category '{first[0]}' conflicts with "
                    f"'{categories[key]['name']}' on row {categories[key]['row']}. "
                    "Give these categories distinct names."
                )
            current = categories[key]
            has_header = False
            continue
        if current is None:
            errors.append(f"Row {line}: work row is missing a preceding Work Category heading.")
            continue
        if not has_header:
            errors.append(f"Row {line}: add the five-column header after the category heading.")
            continue
        serial = first[0]
        title = first[1]
        if not serial:
            errors.append(f"Row {line}: SN is required for every work.")
        if not title:
            errors.append(f"Row {line}: Description is required for every work.")
        if len(serial) > 48:
            errors.append(f"Row {line}: SN exceeds 48 characters.")
        if len(title) > 1000:
            errors.append(f"Row {line}: Description exceeds 1,000 characters.")
        if len(first[2]) > 32:
            errors.append(f"Row {line}: Unit exceeds 32 characters.")
        qty = _decimal(excel_row[3], line=line, field="Quantity", errors=errors)
        if qty is not None and (qty < 0 or qty.as_tuple().exponent < -4 or (qty > 0 and qty.adjusted() + 1 > 14)):
            errors.append(f"Row {line}: Quantity must be nonnegative, with up to 4 decimals and 14 whole digits.")
        percent, was_blank = _completion(excel_row[4], line, errors)
        if serial and title:
            current["works"].append({
                "index": total_works, "row": line, "serial": serial, "title": title,
                "description": None, "description_provided": False,
                "unit": first[2], "unit_provided": True,
                "quantity": str(qty) if qty is not None else None,
                "quantity_provided": True,
                "progress": percent, "blank_percent": was_blank,
                "category_code": current["code"], "category_name": current["name"], "section": current.get("section", ""),
            })
            total_works += 1
        if total_works > MAX_WORKS:
            raise WorkImportError(f"More than {MAX_WORKS:,} works detected. Split into smaller project imports.")
    if not seen_header or not ordered or total_works == 0:
        errors.append("No valid Work Category and Works sections were found.")
    for category in ordered:
        if not category["works"]:
            errors.append(f"Row {category['row']}: Work Category '{category['name']}' has no works.")
        seen = {}
        for row in category["works"]:
            if row["serial"].casefold() in seen:
                errors.append(f"Row {row['row']}: duplicate SN '{row['serial']}' in '{category['name']}' (first used on row {seen[row['serial'].casefold()]}).")
            else:
                seen[row["serial"].casefold()] = row["row"]
    return {
        "filename": filename[:255], "sha256": digest,
        "worksheet": sheet.title, "layout": "canonical_template",
        "categories": ordered, "count": total_works, "errors": errors[:150],
    }


def _check_grid_limits(raw):
    """Cap physical cells and rectangular/merged ranges before openpyxl loads them."""
    total = 0
    grid_total = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for name in archive.namelist():
            if not name.lower().endswith(".xml"):
                continue
            root = fromstring(archive.read(name), forbid_dtd=True, forbid_entities=True, forbid_external=True)
            if root.tag.rsplit("}", 1)[-1] != "worksheet":
                continue
            max_r = max_c = 1
            merged_area = 0
            for element in root.iter():
                tag = element.tag.rsplit("}", 1)[-1]
                if tag == "row" and "r" in element.attrib:
                    max_r = max(max_r, int(element.attrib["r"]))
                if tag == "c" and "r" not in element.attrib:
                    raise WorkImportError("Worksheet contains cells without explicit coordinates.")
                if tag == "c" and "r" in element.attrib:
                    r, c = coordinate_to_tuple(element.attrib["r"])
                    max_r, max_c = max(max_r, r), max(max_c, c)
                    total += 1
                elif tag == "mergeCell":
                    c1, r1, c2, r2 = range_boundaries(element.attrib["ref"])
                    max_r, max_c = max(max_r, r2), max(max_c, c2)
                    merged_area += (c2-c1+1)*(r2-r1+1)
                if max_r > MAX_SHEET_ROWS or max_c > 200 or total > 250000 or merged_area > 100000:
                    raise WorkImportError("Workbook grid or merged ranges exceed import safety limits.")
            grid_total += max_r * max_c
            if max_r * max_c > 500000 or grid_total > 1500000:
                raise WorkImportError("Worksheet grid exceeds import safety limits. Remove unused formatted rows or columns.")


def _layout(sheet):
    if _exchange_header(sheet):
        return "pulse_exchange_v2"
    if _report_header_row(sheet) is not None:
        return "work_progress_report"
    for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 30), max_col=5):
        values = [_normalized_header(c.value) for c in row]
        if values[2:4] == ["total quantity completed", "total remaining for invoicing"]:
            return "quantity_history"
        if all(values[i] in _HEADER_ALIASES[i] for i in range(5)):
            return "canonical_template"
    if not any(c.value is not None for row in sheet.iter_rows() for c in row):
        return "empty"
    return "unsupported"


def inspect_workbook(upload):
    """Return every sheet, including unsupported/empty sheets; never writes to DB."""
    from openpyxl import load_workbook
    filename, raw = read_xlsx(upload)
    try:
        _check_grid_limits(raw)
        book = load_workbook(io.BytesIO(raw), read_only=False, data_only=False, keep_links=False)
    except WorkImportError:
        raise
    except Exception as exc:
        raise WorkImportError("The workbook cannot be read. Save a new, valid .xlsx file and retry.") from exc
    digest = hashlib.sha256(raw).hexdigest()
    try:
        sheets = []
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                parsed = {"filename": filename, "sha256": digest, "worksheet": sheet.title, "layout": _layout(sheet), "categories": [], "count": 0, "errors": []}
            else:
                try:
                    parsed = parse_sheet(sheet, filename, digest)
                except WorkImportError as exc:
                    parsed = {"filename": filename, "sha256": digest, "worksheet": sheet.title, "layout": _layout(sheet), "categories": [], "count": 0, "errors": [str(exc)]}
            parsed["sheet_state"] = sheet.sheet_state
            if sheet.sheet_state != "visible":
                parsed["errors"].append("Hidden worksheet requires explicit review; unhide it before importing.")
            if parsed["layout"] == "quantity_history":
                parsed["measurement_rows"] = [{"row": row[0].row, "values": [str(c.value) if c.value is not None else None for c in row]} for row in sheet.iter_rows(min_row=2, max_col=5) if any(not _is_empty(c) for c in row)]
            sheets.append(parsed)
        return {"filename": filename, "sha256": digest, "sheets": sheets}
    finally:
        book.close()
