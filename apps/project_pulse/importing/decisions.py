"""Shared import decision policy; the server's saved preview is authoritative."""
from .security import WorkImportError
from .comparison import selected_fields

MODES = frozenset({'new_only', 'replace', 'review', 'smart'})


def resolve_decisions(items, decisions, mode='review'):
    if mode not in MODES:
        raise WorkImportError('Invalid import mode.')
    keys = {str(item['index']) for item in items}
    if len(keys) != len(items) or not set(decisions).issubset(keys):
        raise WorkImportError('Invalid work import choices. Upload the workbook again.')
    result = {}
    for item in items:
        key = str(item['index'])
        kind = item['kind']
        if kind == 'new':
            allowed, default = {'create', 'skip'}, 'create'
        elif kind == 'changed':
            allowed, default = {'keep', 'details', 'all', 'smart'}, 'keep'
        elif kind == 'unchanged':
            allowed, default = {'keep'}, 'keep'
        else:
            raise WorkImportError('Invalid saved import preview.')
        supplied = decisions.get(key, default)
        if kind == 'changed' and isinstance(supplied, str) and supplied.startswith('fields:'):
            selected_fields(item, supplied)
        elif supplied not in allowed:
            raise WorkImportError(f"Invalid selection on Excel row {item['row']}.")
        if kind == 'changed' and mode == 'new_only':
            supplied = 'keep'
        elif kind == 'changed' and mode == 'replace':
            # A blank completion is not an instruction to erase in-app progress.
            supplied = 'details' if item.get('blank_percent') else 'all'
        elif kind == 'changed' and mode == 'smart':
            supplied = 'smart'
        result[key] = supplied
    return result
