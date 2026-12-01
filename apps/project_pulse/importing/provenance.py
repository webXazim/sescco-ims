"""Framework-independent progress normalization and field provenance."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def percent(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not 0 <= number <= 100 or number != number.quantize(Decimal('0.01')):
            raise ValueError
        return number.quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('Enter a percentage from 0 to 100 with up to two decimal places.') from None


def json_percent(value):
    # Bounded two-decimal values; JSON numbers preserve legacy preview contracts.
    number = percent(value)
    return int(number) if number == number.to_integral_value() else float(number)


def quantity_percent(planned, completed):
    if completed is None:
        raise ValueError('Enter completed quantity.')
    try:
        done = Decimal(str(completed))
        total = None if planned is None else Decimal(str(planned))
        if not done.is_finite() or done < 0 or (total is not None and (not total.is_finite() or total < 0)):
            raise ValueError('Quantities must be finite and nonnegative.')
        if total is None or total == 0:
            return None
        if done > total:
            raise ValueError('Completed quantity exceeds planned quantity.')
        if done == total:
            return Decimal('100.00')
        return min(Decimal('99.99'), (done * 100 / total).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError):
        raise ValueError('Invalid quantity.') from None


def manual_changes(provenance, before, after, actor_id, timestamp):
    result = dict(provenance or {})
    edits = dict(result.get('manual', {}))
    for field, value in after.items():
        if before.get(field) != value:
            edits[field] = {'value': value, 'actor': str(actor_id), 'at': timestamp}
    result['manual'] = edits
    return result


def imported_changes(provenance, values, batch_id, row):
    result = dict(provenance or {})
    imported = dict(result.get('imported', {}))
    edits = dict(result.get('manual', {}))
    for field, value in values.items():
        imported[field] = {'value': value, 'batch': batch_id, 'row': row}
        edits.pop(field, None)
    result.update(imported=imported, manual=edits)
    return result


def protected_fields(provenance, current, incoming):
    """Unknown legacy origin is protected, never assumed safe to overwrite."""
    provenance = provenance or {}
    baseline, edits = provenance.get('imported', {}), provenance.get('manual', {})
    return [field for field, value in incoming.items() if current.get(field) != value and (
        field in edits or field not in baseline or baseline[field]['value'] != current.get(field)
    )]
