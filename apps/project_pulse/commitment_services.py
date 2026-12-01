"""Commitments are authorized obligations, not approved actual costs."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.accounts.access_catalog import AccessPermission
from .models import PulseCostCommitment, PulseWorkCategory, PulseExpenseEntry
from .budget_services import _authorized, _amount
from .expense_services import _audit
from .cost_policy import commitment_balance

ZERO = Decimal('0.00')


def commitment_rows(project):
    rows = PulseCostCommitment.objects.filter(project=project).select_related('category').annotate(
        incurred=Sum('incurred_expenses__amount', filter=Q(incurred_expenses__approval_status=PulseExpenseEntry.ApprovalStatus.APPROVED, incurred_expenses__voided_at__isnull=True)))
    for row in rows:
        row.incurred = row.incurred or ZERO
        row.outstanding, row.overrun = commitment_balance(row.amount, row.incurred, bool(row.closed_at))
        yield row


@transaction.atomic
def record_commitment(*, actor, project_id, data, request=None):
    project = _authorized(actor, project_id, AccessPermission.PULSE_BUDGETS_APPROVE, writable=True)
    category_id = data.get('category')
    category = get_object_or_404(PulseWorkCategory, project=project, pk=category_id, archived_at__isnull=True) if category_id else None
    amount = _amount(data.get('amount'))
    if amount <= ZERO:
        raise ValidationError('Enter a positive commitment amount.')
    description = (data.get('description') or '').strip()
    if not description:
        raise ValidationError('Enter a description.')
    row = PulseCostCommitment(project=project, category=category, amount=amount, description=description,
        supplier_name=(data.get('supplier_name') or '').strip(), reference=(data.get('reference') or '').strip(), recorded_by=actor)
    row.save()
    _audit(project, actor, 'pulse.commitment.recorded', row, request)
    return row


@transaction.atomic
def close_commitment(*, actor, project_id, commitment_id, reason, request=None):
    project = _authorized(actor, project_id, AccessPermission.PULSE_BUDGETS_APPROVE, writable=True)
    row = get_object_or_404(PulseCostCommitment.objects.select_for_update(), project=project, pk=commitment_id)
    if row.closed_at:
        raise ValidationError('Commitment already closed.')
    reason = (reason or '').strip()
    if not reason or len(reason) > 500:
        raise ValidationError('Provide a closing reason (maximum 500 characters).')
    if row.incurred_expenses.filter(voided_at__isnull=True, approval_status__in=['draft','pending','rejected']).exists():
        raise ValidationError('Resolve linked unapproved expenses before closing.')
    row.closed_at, row.closed_by, row.close_reason = timezone.now(), actor, reason
    row.save()
    _audit(project, actor, 'pulse.commitment.closed', row, request)
    return row
