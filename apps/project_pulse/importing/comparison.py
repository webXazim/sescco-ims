"""Three-way comparisons, based solely on validated server-side preview data."""
from .security import WorkImportError

FIELDS = frozenset({'title', 'description', 'unit', 'quantity', 'progress', 'issues', 'remarks'})


def provenance_key(field):
    return 'progress_percent' if field == 'progress' else field


def compare_fields(provenance, current, incoming):
    provenance = provenance or {}
    baseline = provenance.get('imported', {})
    manual = provenance.get('manual', {})
    result = []
    for field, value in incoming.items():
        if field not in FIELDS:
            raise WorkImportError('Unexpected import field.')
        key = provenance_key(field)
        old = current.get(key)
        if old == value:
            continue
        known = key in baseline
        previous = baseline.get(key, {}).get('value')
        if not known:
            state = 'legacy_unknown'
        elif key in manual or old != previous:
            state = 'in_app_edit' if previous == value else 'conflict'
        else:
            state = 'excel_update'
        # Replacing a percentage also derives a new status; protect a manual status.
        if field == 'progress' and ('status' in manual or ('status' in baseline and current.get('status') != baseline['status']['value'])):
            state = 'conflict'
        result.append({'field': field, 'previous': previous, 'baseline_known': known,
                       'current': old, 'incoming': value, 'state': state,
                       'protected': state != 'excel_update'})
    return result


def selectable_fields(item):
    fields = set(item.get('changes', [])) & FIELDS
    if item.get('blank_percent'):
        fields.discard('progress')
    if (item.get('before') or {}).get('tracking_method') == 'quantity':
        fields -= {'quantity', 'progress'}
    return fields


def selected_fields(item, choice):
    allowed = selectable_fields(item)
    if choice == 'keep':
        return set()
    if choice == 'details':
        return allowed - {'progress'}
    if choice == 'all':
        return allowed
    if choice == 'smart':
        # Unknown baselines (including old previews) never imply permission to overwrite.
        return allowed & {f['field'] for f in item.get('field_comparison', []) if f['state'] == 'excel_update'}
    if choice.startswith('fields:'):
        values = choice[7:].split(',')
        if not values or len(values) != len(set(values)) or not set(values) <= allowed:
            raise WorkImportError(f"Invalid field selection on Excel row {item['row']}.")
        return set(values)
    raise WorkImportError(f"Invalid selection on Excel row {item['row']}.")
