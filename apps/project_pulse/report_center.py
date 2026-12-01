"""Authorized consolidated reports; no financial data in operational reports."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q, Sum
from . import access, models as m
from .dashboard_services import authorized_dashboard
from .report_services import PulseReport, _limit
from apps.accounts.access_catalog import AccessPermission as P
from apps.accounts.access_policy import membership_has_permission
from apps.accounts.roles import AccessRole
from decimal import Decimal
from .report_center_policy import net_approved_receipts, receipt_cash_effect, invoice_balance

REPORTS = {'progress':'Global work progress','issues':'Recorded work issues','finance':'Company financial register','invoices':'Client invoice register','receipts':'Client receipt register','imports':'Project import history'}


def allowed_reports(request):
    access.require_reports_view(request)
    access.require_pulse_view(request)
    actor=request.company_membership
    result={'imports':REPORTS['imports']} if actor.role==AccessRole.OWNER or all(membership_has_permission(actor,p) for p in (P.PULSE_CATEGORIES_MANAGE,P.PULSE_TASKS_MANAGE,P.PULSE_TASKS_VIEW,P.PULSE_CATEGORIES_VIEW)) else {}
    try:
        access.require_progress_view(request)
    except PermissionDenied:
        pass
    else:
        result.update(progress=REPORTS['progress'],issues=REPORTS['issues'])
    try:
        access.require_financials_view(request)
    except PermissionDenied:
        pass
    else:
        result['finance']=REPORTS['finance']
        if membership_has_permission(actor,P.PULSE_BILLING_VIEW):
            result.update(invoices=REPORTS['invoices'],receipts=REPORTS['receipts'])
    return {k:v for k,v in REPORTS.items() if k in result}


def build(request,kind,*,search='',status='',export=False):
    if export: access.require_reports_export(request)
    if kind not in allowed_reports(request): raise PermissionDenied('Report unavailable for your access profile.')
    projects=access.scoped_projects(request)
    if search: projects=projects.filter(Q(code__icontains=search)|Q(name__icontains=search))
    if status: projects=projects.filter(status=status)
    notes=['Current records for authorized projects matching the filters; not a historical accounting snapshot.']
    stats=[]
    if kind in ('progress','issues'):
        qs=m.PulseTask.objects.filter(category__project__in=projects,archived_at__isnull=True,category__archived_at__isnull=True).exclude(status='cancelled').select_related('category__project').order_by('category__project__code','category__sort_order','category_id','sort_order','pk')
        if kind=='issues': qs=qs.exclude(issues='')
        headers=('Project','Section','Category','SN','Work','Completion %','Issues','Remarks')
        rows=[(t.category.project.code,t.category.section,t.category.name,t.serial_number,t.title,t.progress_percent if t.progress_known else None,t.issues,t.remarks) for t in _limit(qs)]
        notes.append('Unknown completion is blank; cancelled and archived works are excluded. This is a reporting export, not an import template.')
    elif kind=='finance':
        items,totals,billing=authorized_dashboard(request,search=search,status=status)
        if len(items)>5000: raise ValidationError('Too many projects; narrow filters.')
        columns=[('contract','Revised contract'),('budget','Approved budget'),('actual','Approved cost'),('commitments','Commitments'),('available','Available budget'),('supplier_payable','Unpaid cost'),('forecast_profit','Current forecast profit')]
        if billing: columns += [('receivables','Receivables'),('overdue','Overdue'),('recorded_cash_position','Recorded cash')]
        headers=('Project','Budget complete','Forecast current')+tuple(label for _,label in columns)
        rows=[(r['project'].code,'Yes' if r['budget_complete'] else 'No','Yes' if r['current_forecast'] else 'No')+tuple(r[k] for k,_ in columns) for r in items]
        stats=[(label,totals[k]) for k,label in columns]+[('Complete budgets',totals['budget_coverage']),('Current forecasts',totals['forecast_coverage'])]
        notes.append('SAR. Incomplete budgets are not spending authority; missing or stale forecasts are excluded from current profit. Recorded cash is not bank cash flow.')
    elif kind=='invoices':
        qs=m.PulseClientInvoice.objects.filter(project__in=projects).select_related('project').order_by('project__code','invoice_date','pk')
        invoices=_limit(qs)
        paid={r['invoice_id']:net_approved_receipts(r['received'],r['reversed']) for r in m.PulseClientReceipt.objects.filter(project__in=projects,invoice_id__in=[i.pk for i in invoices],status='approved').order_by().values('invoice_id').annotate(received=Sum('amount',filter=Q(reverses__isnull=True)),reversed=Sum('amount',filter=Q(reverses__isnull=False)))}
        headers=('Project','Reference','Type','Date','Status','Submitted','Certified','VAT','Retention','Advance recovery','Payable','Collected','Outstanding','Due date')
        rows=[]
        for i in invoices:
            approved=i.status=='approved'; collected=paid.get(i.pk,Decimal(0)); payable=i.payable if approved else None
            rows.append((i.project.code,i.reference,i.get_kind_display(),i.invoice_date,i.get_status_display(),i.amount,i.certified_amount,i.vat if approved else None,i.retention if approved else None,i.advance_recovery if approved else None,payable,collected if approved else None,invoice_balance(payable,collected,approved=approved),i.due_date))
        notes.append('SAR. Only approved certifications create receivables. Collections are net of approved reversals.')
    elif kind=='receipts':
        qs=m.PulseClientReceipt.objects.filter(project__in=projects).select_related('project','invoice','reverses').order_by('project__code','received_on','pk')
        headers=('Project','Reference','Invoice','Date','Status','Type','Amount SAR','Approved cash effect SAR')
        rows=[(r.project.code,r.reference,r.invoice.reference if r.invoice_id else None,r.received_on,r.get_status_display(),'Reversal' if r.reverses_id else 'Collection' if r.invoice_id else 'Advance',r.amount,receipt_cash_effect(r.amount,approved=r.status=='approved',reversal=bool(r.reverses_id))) for r in _limit(qs)]
        notes.append('Pending and rejected receipts have no approved cash effect.')
    else:
        qs=m.PulseWorkImportBatch.objects.filter(project__in=projects,status='applied').select_related('project','uploaded_by__user').order_by('-applied_at','-pk')
        if request.company_membership.role!=AccessRole.OWNER: qs=qs.filter(uploaded_by=request.company_membership)
        headers=('Project','Batch','Workbook','Applied date','Uploader','Created','Updated','Retained / skipped','Reversed date')
        rows=[(b.project.code,b.pk,b.filename,b.applied_at.date() if b.applied_at else None,b.uploaded_by.user.get_username(),b.created_count,b.updated_count,b.unchanged_count,b.reverted_at.date() if b.reverted_at else None) for b in _limit(qs)]
        notes.append('Applied project batches only, including batches created by global imports. Reversed batches remain in history. Eligible recent update-only project imports can be reversed from Import Works by an authorized owner. Legacy, creation and global batches are not reversible.')
    stats.insert(0,('Records',len(rows)))
    return PulseReport(kind,REPORTS[kind],headers,rows,stats,notes)
