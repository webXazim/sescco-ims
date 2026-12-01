"""Framework-independent SAR billing arithmetic; amounts are recorded, not tax advice."""
from decimal import Decimal, InvalidOperation

ZERO = Decimal('0.00')
MAX = Decimal('999999999999.99')


def money(value):
    try:
        v = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('Enter a valid SAR amount.')
    if not v.is_finite() or v < ZERO or v > MAX or v.as_tuple().exponent < -2:
        raise ValueError('Amounts must be nonnegative SAR with at most two decimals.')
    return v


def invoice_payable(submitted, certified, vat, retention, recovery, *, release=False):
    submitted, certified, vat, retention, recovery = map(money, (submitted, certified, vat, retention, recovery))
    if not submitted or certified > submitted or not certified:
        raise ValueError('Certification must be positive and cannot exceed the submitted amount.')
    if release and (retention or recovery):
        raise ValueError('Retention releases cannot deduct retention or advance recovery.')
    if retention > certified or recovery > certified - retention:
        raise ValueError('Total deductions cannot exceed certified value excluding VAT.')
    return certified + vat - retention - recovery


def available_advance(received, recovered):
    received, recovered = Decimal(received), Decimal(recovered)
    if not received.is_finite() or not recovered.is_finite() or received < recovered or recovered < ZERO:
        raise ValueError('Advance receipts cannot be reduced below approved recoveries.')
    return received - recovered
