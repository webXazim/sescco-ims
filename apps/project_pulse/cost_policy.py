"""Framework-independent exact SAR commitment arithmetic."""
from decimal import Decimal

ZERO = Decimal("0.00")

def commitment_balance(amount, incurred, closed=False):
    if not amount.is_finite() or not incurred.is_finite() or amount <= ZERO or incurred < ZERO:
        raise ValueError("Invalid commitment or incurred amount.")
    return (ZERO if closed else max(ZERO, amount - incurred), max(ZERO, incurred - amount))
