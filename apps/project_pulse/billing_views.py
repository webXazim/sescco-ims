from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_GET, require_http_methods
from django.views.decorators.cache import never_cache
from django.utils import timezone
from apps.accounts.access_catalog import AccessPermission as P
from apps.accounts.access_policy import membership_has_permission
from apps.accounts.roles import AccessRole
from apps.projects.models import Project
from . import billing_services as service
from .models import PulseClientInvoice as Invoice, PulseClientReceipt as Receipt
from .views import _context, _project_for_request, _error_text


def amount(label, required=True, initial=None):
    return forms.DecimalField(label=label, min_value=0, max_digits=14, decimal_places=2, required=required, initial=initial)


def date_field(label, required=True, initial=None):
    return forms.DateField(label=label, required=required, initial=initial, widget=forms.DateInput(format='%Y-%m-%d', attrs={'type':'date'}))


class InvoiceForm(forms.Form):
    kind = forms.ChoiceField(choices=Invoice.Kind.choices)
    reference = forms.CharField(max_length=120,label='Invoice / IPC reference')
    invoice_date = date_field('Submitted invoice date',initial=timezone.localdate)
    period_start = date_field('Billing period start',False)
    period_end = date_field('Billing period end',False)
    amount = amount('Submitted amount excluding VAT (SAR)')
    reason = forms.CharField(max_length=500,label='Description / supporting document reference',widget=forms.Textarea(attrs={'rows':3}))


class CertificationForm(forms.Form):
    certified_amount = amount('Certified amount excluding VAT (SAR)')
    vat = amount('Certified VAT (SAR)',False,0)
    retention = amount('Retention deduction (SAR)',False,0)
    advance_recovery = amount('Advance recovery (SAR)',False,0)
    certificate_reference = forms.CharField(max_length=120)
    certified_on = date_field('Certification date',initial=timezone.localdate)
    due_date = date_field('Payment due date')
    note = forms.CharField(max_length=500,required=False,label='Review note')


class ReceiptForm(forms.Form):
    reference = forms.CharField(max_length=120,label='Receipt / bank reference (unique)')
    received_on = date_field('Received / reversal date',initial=timezone.localdate)
    reason = forms.CharField(max_length=500,label='Description / evidence reference',widget=forms.Textarea(attrs={'rows':3}))
    amount = amount('Amount received (SAR)')


class ReversalForm(forms.Form):
    reference = forms.CharField(max_length=120,label='Reversal reference (unique)')
    received_on = date_field('Reversal date',initial=timezone.localdate)
    reason = forms.CharField(max_length=500,label='Correction reason and evidence reference')


class ReviewForm(forms.Form):
    note = forms.CharField(max_length=500,required=False,label='Review note (required for rejection)')


def context(request, code, permission=P.PULSE_BILLING_VIEW, *, write=False):
    project = _project_for_request(request,code)
    member = request.company_membership
    service.authorize(member,project.pk,permission)
    editable = project.status == Project.Status.ACTIVE and not project.archived_at
    if write and not editable:
        raise PermissionDenied('Billing changes require an active project.')
    ctx = _context(request,page_key='pulse-billing',title=f'{project.name} · Client billing')
    ctx.update(project=project,project_editable=editable,
        can_submit=editable and membership_has_permission(member,P.PULSE_BILLING_MANAGE),
        can_review=editable and membership_has_permission(member,P.PULSE_BILLING_APPROVE))
    return project,member,ctx


@login_required
@never_cache
@require_GET
def ledger(request,code):
    project,member,ctx = context(request,code)
    invoices = Invoice.objects.filter(project=project).select_related('submitted_by__user','reviewed_by__user')
    receipts = Receipt.objects.filter(project=project).select_related('invoice','reverses','submitted_by__user','reviewed_by__user')
    q = request.GET.get('q','').strip()[:120]
    if q:
        invoices = invoices.filter(Q(reference__icontains=q)|Q(certificate_reference__icontains=q))
        receipts = receipts.filter(Q(reference__icontains=q)|Q(invoice__reference__icontains=q))
    ipage=Paginator(invoices,30).get_page(request.GET.get('invoices'))
    rpage=Paginator(receipts,30).get_page(request.GET.get('receipts'))
    for obj in ipage:
        obj.paid=service.net_receipts(obj.client_receipts.all())
        obj.balance=obj.payable-obj.paid
        obj.overdue=bool(obj.due_date and obj.due_date<timezone.localdate() and obj.balance>0)
        obj.payment_status = ('Not certified' if obj.status!='approved' else 'Settled' if obj.balance==0 else 'Partially collected' if obj.paid>0 else 'Unpaid')
        obj.can_review=ctx['can_review'] and obj.status=='pending' and (member.role==AccessRole.OWNER or obj.submitted_by_id!=member.pk)
    reversed_ids=set(Receipt.objects.filter(project=project,status__in=['pending','approved'],reverses_id__in=[o.pk for o in rpage]).values_list('reverses_id',flat=True))
    for obj in rpage:
        obj.can_review=ctx['can_review'] and obj.status=='pending' and (member.role==AccessRole.OWNER or obj.submitted_by_id!=member.pk)
        obj.can_reverse=ctx['can_submit'] and obj.status=='approved' and not obj.reverses_id and obj.pk not in reversed_ids
    ctx.update(summary=service.billing_summary(project),invoices=ipage,receipts=rpage,q=q)
    return render(request,'project_pulse/billing.html',ctx)


def _form(request,ctx,form,heading,save,*,review=False):
    if request.method=='POST' and form.is_valid():
        try:
            save(form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None,_error_text(exc))
        else:
            messages.success(request,'Billing record saved.')
            return redirect('project_pulse:billing',code=ctx['project'].code)
    return render(request,'project_pulse/billing_form.html',{**ctx,'form':form,'heading':heading,'review':review})


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def invoice_new(request,code):
    project,actor,ctx=context(request,code,P.PULSE_BILLING_MANAGE,write=True)
    return _form(request,ctx,InvoiceForm(request.POST if request.method=='POST' else None),'Submit client invoice / IPC',lambda d:service.submit_invoice(actor=actor,project_id=project.pk,data=d,request=request))


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def invoice_review(request,code,record_id):
    project,actor,ctx=context(request,code,P.PULSE_BILLING_APPROVE,write=True)
    obj=get_object_or_404(Invoice,project=project,pk=record_id,status='pending')
    if actor.role!=AccessRole.OWNER and obj.submitted_by_id==actor.pk:
        raise PermissionDenied('Non-owners cannot approve their own submissions.')
    reject=request.GET.get('decision')=='reject'
    form=(ReviewForm if reject else CertificationForm)(request.POST if request.method=='POST' else None)
    ctx['record']=obj
    return _form(request,ctx,form,'Reject invoice' if reject else 'Record and approve client certification',lambda d:service.review_invoice(actor=actor,project_id=project.pk,record_id=obj.pk,approve=not reject,data=d,note=d.get('note',''),request=request),review=True)


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def receipt_new(request,code,record_id=0):
    project,actor,ctx=context(request,code,P.PULSE_BILLING_MANAGE,write=True)
    if record_id:
        ctx['record']=get_object_or_404(Invoice,project=project,pk=record_id,status='approved')
    return _form(request,ctx,ReceiptForm(request.POST if request.method=='POST' else None),'Record invoice collection' if record_id else 'Record client advance',lambda d:service.submit_receipt(actor=actor,project_id=project.pk,data={**d,'invoice':record_id or None},request=request))


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def receipt_reverse(request,code,record_id):
    project,actor,ctx=context(request,code,P.PULSE_BILLING_MANAGE,write=True)
    obj=get_object_or_404(Receipt,project=project,pk=record_id,status='approved',reverses__isnull=True)
    ctx['record']=obj
    return _form(request,ctx,ReversalForm(request.POST if request.method=='POST' else None),'Propose full receipt reversal',lambda d:service.submit_receipt(actor=actor,project_id=project.pk,data={**d,'reverses':obj.pk},request=request))


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def receipt_review(request,code,record_id):
    project,actor,ctx=context(request,code,P.PULSE_BILLING_APPROVE,write=True)
    obj=get_object_or_404(Receipt,project=project,pk=record_id,status='pending')
    if actor.role!=AccessRole.OWNER and obj.submitted_by_id==actor.pk:
        raise PermissionDenied('Non-owners cannot approve their own submissions.')
    reject=request.GET.get('decision')=='reject'
    ctx['record']=obj
    return _form(request,ctx,ReviewForm(request.POST if request.method=='POST' else None),'Reject receipt' if reject else 'Approve receipt',lambda d:service.review_receipt(actor=actor,project_id=project.pk,record_id=obj.pk,approve=not reject,note=d['note'],request=request),review=True)
