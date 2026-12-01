"""Project-scoped billing ledger. All writes serialize on the existing project lock."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.accounts.access_catalog import AccessPermission as P
from apps.accounts.access_policy import membership_has_permission
from .commercial_services import _authorized, _audit, _approve, _money, _text, ZERO
from .models import PulseClientInvoice as Invoice, PulseClientReceipt as Receipt
from .billing_policy import invoice_payable


def authorize(actor, project_id, permission=P.PULSE_BILLING_VIEW, *, writable=False):
    if not membership_has_permission(actor, P.PULSE_BILLING_VIEW):
        raise PermissionDenied('Client billing is restricted.')
    return _authorized(actor, project_id, permission, writable=writable)


def net_receipts(qs):
    totals = qs.filter(status='approved').aggregate(
        incoming=Sum('amount', filter=Q(reverses__isnull=True)),
        reversed=Sum('amount', filter=Q(reverses__isnull=False)))
    return (totals['incoming'] or ZERO) - (totals['reversed'] or ZERO)


def _sum(qs, field):
    return qs.aggregate(total=Sum(field))['total'] or ZERO


def billing_summary(project):
    invoices = Invoice.objects.filter(project=project)
    approved = invoices.filter(status='approved')
    work = approved.filter(kind='work')
    release = approved.filter(kind='release')
    receipts = Receipt.objects.filter(project=project)
    certified = _sum(work, 'certified_amount')
    released = _sum(release, 'certified_amount')
    vat = _sum(approved, 'vat')
    retained = _sum(work, 'retention')
    recovered = _sum(work, 'advance_recovery')
    advances = net_receipts(receipts.filter(invoice__isnull=True))
    collected = net_receipts(receipts.filter(invoice__isnull=False))
    payable = certified + released + vat - retained - recovered
    return dict(submitted=_sum(invoices.exclude(status='rejected').filter(kind='work'), 'amount'),
        pending_submitted=_sum(invoices.filter(status='pending',kind='work'),'amount'),
        certified=certified, vat=vat, retained=retained, released=released,
        retention_balance=retained-released, recovered=recovered, advances=advances,
        advance_balance=advances-recovered, invoice_collected=collected,
        cash_received=advances+collected, payable=payable, receivables=payable-collected)


def _reference(value):
    value = _text(value, 120).upper()
    if len(value) > 120:
        raise ValidationError('Reference must be within 120 characters.')
    return value


def _positive(value):
    amount = _money(value)
    if not amount:
        raise ValidationError('Amount must be greater than zero.')
    return amount


def _date(value, label):
    if not value or value > timezone.localdate():
        raise ValidationError(f'{label} must be today or earlier.')
    return value


@transaction.atomic
def submit_invoice(*, actor, project_id, data, request=None):
    project = authorize(actor, project_id, P.PULSE_BILLING_MANAGE, writable=True)
    obj = Invoice.objects.create(project=project, submitted_by=actor,
        kind=data['kind'], reference=_reference(data['reference']), amount=_positive(data['amount']),
        reason=_text(data['reason']), invoice_date=_date(data['invoice_date'],'Invoice date'),
        period_start=data.get('period_start'), period_end=data.get('period_end'))
    _audit(project, actor, 'pulse.billing.invoice.submitted', obj, request)
    return obj


@transaction.atomic
def review_invoice(*, actor, project_id, record_id, approve, data, note='', request=None):
    project = authorize(actor, project_id, P.PULSE_BILLING_APPROVE, writable=True)
    obj = get_object_or_404(Invoice.objects.select_for_update(), project=project, pk=record_id)
    if obj.status != 'pending':
        raise ValidationError('This invoice has already been reviewed.')
    if approve:
        obj.certified_amount = _positive(data['certified_amount'])
        for field in ('vat','retention','advance_recovery'):
            setattr(obj,field,_money(data.get(field) or ZERO))
        obj.certified_on = _date(data['certified_on'],'Certification date')
        obj.due_date = data['due_date']
        obj.certificate_reference = _reference(data['certificate_reference'])
        try:
            invoice_payable(obj.amount,obj.certified_amount,obj.vat,obj.retention,obj.advance_recovery,release=obj.kind=='release')
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        summary = billing_summary(project)
        if obj.advance_recovery > summary['advance_balance']:
            raise ValidationError('Recovery exceeds recorded unrecovered approved advances.')
        if obj.kind == 'release' and obj.certified_amount > summary['retention_balance']:
            raise ValidationError('Release exceeds the retained balance.')
    _approve(actor,obj,approve,note)
    _audit(project,actor,'pulse.billing.invoice.approved' if approve else 'pulse.billing.invoice.rejected',obj,request)
    return obj


def _check_receipt(project, obj):
    if obj.invoice_id:
        invoice = get_object_or_404(Invoice,project=project,pk=obj.invoice_id,status='approved')
        paid = net_receipts(Receipt.objects.filter(project=project,invoice=invoice))
        if not obj.reverses_id and obj.amount > invoice.payable-paid:
            raise ValidationError('Receipt exceeds the outstanding certified invoice balance.')
        if obj.reverses_id and obj.amount > paid:
            raise ValidationError('Reversal exceeds net receipts.')
        if obj.received_on < invoice.certified_on:
            raise ValidationError('Invoice receipts must be dated on or after certification; record earlier advances separately.')
    elif obj.reverses_id and obj.amount > billing_summary(project)['advance_balance']:
        raise ValidationError('Reversal would reduce advances below approved recoveries.')


@transaction.atomic
def submit_receipt(*,actor,project_id,data,request=None):
    project = authorize(actor,project_id,P.PULSE_BILLING_MANAGE,writable=True)
    original = None
    if data.get('reverses'):
        original = get_object_or_404(Receipt,project=project,pk=data['reverses'],status='approved',reverses__isnull=True)
        invoice = original.invoice
        amount = original.amount
    else:
        invoice = get_object_or_404(Invoice,project=project,pk=data['invoice'],status='approved') if data.get('invoice') else None
        amount = _positive(data['amount'])
    obj = Receipt(project=project,submitted_by=actor,invoice=invoice,reverses=original,amount=amount,
        reference=_reference(data['reference']),received_on=_date(data['received_on'],'Receipt date'),reason=_text(data['reason']))
    _check_receipt(project,obj)
    obj.save()
    _audit(project,actor,'pulse.billing.receipt.submitted',obj,request)
    return obj


@transaction.atomic
def review_receipt(*,actor,project_id,record_id,approve,note='',request=None):
    project = authorize(actor,project_id,P.PULSE_BILLING_APPROVE,writable=True)
    obj = get_object_or_404(Receipt.objects.select_for_update(),project=project,pk=record_id)
    if obj.status != 'pending':
        raise ValidationError('This receipt has already been reviewed.')
    if approve:
        _check_receipt(project,obj)
    _approve(actor,obj,approve,note)
    _audit(project,actor,'pulse.billing.receipt.approved' if approve else 'pulse.billing.receipt.rejected',obj,request)
    return obj
