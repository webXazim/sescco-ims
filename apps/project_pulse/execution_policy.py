"""Small framework-independent rules for bounded execution edits."""
from decimal import Decimal, InvalidOperation
from .importing.provenance import percent

MAX_ROWS = 50
EXCEPTION_STATUSES = ('blocked', 'on_hold', 'cancelled')


def selected_ids(values):
    if not values or len(values) > MAX_ROWS:
        raise ValueError('Select between 1 and 50 works.')
    if any(not isinstance(v, str) or not v.isascii() or not v.isdecimal() or len(v) > 18 or int(v) <= 0 for v in values):
        raise ValueError('Invalid work selection.')
    ids = [int(v) for v in values]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate work selection.')
    return ids


def measurement(value, method):
    if method == 'percentage':
        return percent(value)
    if method != 'quantity':
        raise ValueError('Unsupported progress method.')
    try:
        n = Decimal(str(value))
        if not n.is_finite() or not 0 <= n < Decimal('100000000000000') or n != n.quantize(Decimal('.0001')):
            raise ValueError
        return n
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError('Enter a nonnegative quantity with up to four decimal places.') from None


def edit_status(current, selection, completion):
    if selection == 'keep':
        return current if current in EXCEPTION_STATUSES else 'auto'
    if selection not in ('auto', 'blocked', 'on_hold', 'cancelled'):
        raise ValueError('Invalid work status selection.')
    return selection
