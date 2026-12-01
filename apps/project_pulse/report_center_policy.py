"""Pure helpers for consolidated exports."""
from decimal import Decimal

ZERO=Decimal('0.00')


def net_approved_receipts(received,reversed_amount):
    return (received if received is not None else ZERO)-(reversed_amount if reversed_amount is not None else ZERO)


def receipt_cash_effect(amount, *, approved, reversal):
    return (-amount if reversal else amount) if approved else None


def invoice_balance(payable, collected, *, approved):
    return payable-collected if approved else None


def pdf_export_allowed(rows):
    # Very wide reports with exceptionally long cells can fail ReportLab layout.
    return len(rows)<=1000 and all(len(str(v))<=1000 for r in rows for v in r)
