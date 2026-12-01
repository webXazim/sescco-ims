"""Pure mapping rules shared by global import staging and offline tests."""
import copy
import json
import unicodedata
from .security import WorkImportError
from .workbook import MAX_WORKS

MAX_GLOBAL_WORKS = 10000
MAX_STAGE_BYTES = 12 * 1024 * 1024


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(value)).casefold() if c.isalnum())


def suggested_project(sheet, projects):
    key = normalized(sheet)
    if not key:
        return None
    for field in ('code', 'name'):
        matches = [p['id'] for p in projects if normalized(p[field]) == key]
        if matches:
            return matches[0] if len(matches) == 1 else None
    return None


def importable(sheet):
    return sheet.get('sheet_state') == 'visible' and sheet.get('layout') in ('canonical_template','work_progress_report','pulse_exchange_v2') and sheet.get('count', 0) > 0 and not sheet.get('errors')


def check_stage(data):
    if len(json.dumps(data, ensure_ascii=False).encode('utf-8')) > MAX_STAGE_BYTES:
        raise WorkImportError('The normalized workbook or review exceeds the staging limit. Split the workbook.')
    return data


def group_sheets(sheets, mapping, allowed):
    """Explicit mapping only; unmapped sheets are excluded; combine disjoint works."""
    valid_keys = {str(i) for i in range(len(sheets))}
    if not set(mapping) <= valid_keys:
        raise WorkImportError('Invalid worksheet selection.')
    groups = {}
    for i, sheet in enumerate(sheets):
        target = mapping.get(str(i), '')
        if not target:
            continue
        if target not in allowed or not importable(sheet):
            raise WorkImportError('A worksheet or target project is not eligible for import.')
        if 'project_id' in sheet and str(sheet['project_id']) != target:
            raise WorkImportError('A generated template is bound to a different project.')
        group = groups.setdefault(target, [])
        group.append(sheet)
    if not groups:
        raise WorkImportError('Select at least one valid worksheet and project.')
    return groups


def combine_sheets(sheets):
    """Keep source-sheet identity; disallow overlapping category/SN in a project."""
    first = sheets[0]
    result = {'filename': first['filename'], 'sha256': first['sha256'], 'worksheet': ', '.join(s['worksheet'] for s in sheets), 'layout': 'global_workbook', 'categories': [], 'errors': [], 'count': 0}
    result['project_refs'] = [s['project_id'] for s in sheets if 'project_id' in s]
    categories, keys, ids = {}, set(), set()
    for sheet in sheets:
        for source in sheet['categories']:
            code = source['code']
            cat = categories.get(code)
            if cat is None:
                cat = {**source, 'works': []}
                categories[code] = cat
                result['categories'].append(cat)
            elif (cat['name'].casefold(), cat.get('section','')) != (source['name'].casefold(), source.get('section','')):
                raise WorkImportError(f"Category {source['name']} is inconsistent across selected sheets.")
            for original in source['works']:
                key = (code, original['serial'].casefold())
                work_id = original.get('work_id')
                if (original['serial'] and key in keys) or (work_id and work_id in ids):
                    raise WorkImportError(f"Duplicate work SN {original['serial']} in category {source['name']} across selected sheets. Correct the workbook or map separately.")
                if original['serial']: keys.add(key)
                if work_id: ids.add(work_id)
                result['count'] += 1
                if result['count'] > MAX_WORKS:
                    raise WorkImportError(f'A project can import at most {MAX_WORKS} works in one batch.')
                row = copy.deepcopy(original)
                row.update(index=result['count'], source_sheet=sheet['worksheet'])
                cat['works'].append(row)
    return result


def choose_mode(preview, requested):
    if not preview['protected_count']:
        if requested not in (None, '', 'smart'):
            raise WorkImportError('Only ordinary non-conflicting updates are available for this project.')
        return 'smart'
    if requested not in ('new_only','replace','smart','review'):
        raise WorkImportError('Choose how to handle protected in-app changes for every affected project.')
    return requested
