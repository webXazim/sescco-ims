"""Read-only, bounded-query snapshots of the authorized Project Pulse scope.

Aggregate each ledger independently to avoid multiplying financial records in joins.
Caller must use the request-based entry points, not an unscoped project queryset.
"""
from collections import defaultdict
from django.db.models import Q, Sum, Max
from django.db.models.functions import Coalesce
from django.utils import timezone
from apps.accounts.access_catalog import AccessPermission as P
from apps.accounts.access_policy import membership_has_permission
from .access import require_financials_view, scoped_projects
from .models import (PulseWorkCategory, PulseBudgetRevision, PulseExpenseEntry, PulseExpensePayment,
                     PulseCostCommitment, PulseContractRevision, PulseContractVariation, PulseCostForecast,
                     PulseClientInvoice, PulseClientReceipt)
from .dashboard_policy import ZERO, cost_position, forecast_position, billing_position, portfolio_totals
from .cost_policy import commitment_balance


def _latest(model, ids, *fields):
    result = {}
    for row in model.objects.filter(project_id__in=ids,status='approved').order_by('project_id','-reviewed_at','-pk').values('project_id','reviewed_at',*fields).iterator():
        result.setdefault(row['project_id'],row)
    return result


def _chunk(projects, *, billing):
    ids = [p.pk for p in projects]
    if not ids:
        return []
    active = defaultdict(set)
    categories = defaultdict(set)
    for pid,cid,archived in PulseWorkCategory.objects.filter(project_id__in=ids).values_list('project_id','pk','archived_at'):
        categories[pid].add(cid)
        if archived is None:
            active[pid].add(cid)
    budgets = defaultdict(dict)
    for pid,cid,amount in PulseBudgetRevision.objects.filter(project_id__in=ids,status='approved').order_by('project_id','category_id','-revision_number','-pk').values_list('project_id','category_id','amount').iterator():
        budgets[pid].setdefault(cid,amount)
    pending_overhead = set(PulseBudgetRevision.objects.filter(project_id__in=ids,status='pending',category_id__isnull=True).values_list('project_id',flat=True))
    expenses = defaultdict(dict)
    for row in PulseExpenseEntry.objects.filter(expense_category__project_id__in=ids,voided_at__isnull=True,approval_status='approved').order_by().annotate(allocation=Coalesce('task__category_id','work_category_id')).values('expense_category__project_id','allocation').annotate(total=Sum('amount')):
        expenses[row['expense_category__project_id']][row['allocation']] = row['total']
    paid = {r['entry__expense_category__project_id']:r['total'] for r in PulseExpensePayment.objects.filter(entry__expense_category__project_id__in=ids,voided_at__isnull=True,entry__voided_at__isnull=True,entry__approval_status='approved').order_by().values('entry__expense_category__project_id').annotate(total=Sum('amount'))}
    commitments = defaultdict(dict)
    for r in PulseCostCommitment.objects.filter(project_id__in=ids).order_by().values('pk','project_id','category_id','amount','closed_at').annotate(incurred=Sum('incurred_expenses__amount',filter=Q(incurred_expenses__approval_status='approved',incurred_expenses__voided_at__isnull=True))):
        outstanding,_ = commitment_balance(r['amount'],r['incurred'] or ZERO,bool(r['closed_at']))
        bucket=commitments[r['project_id']]
        bucket[r['category_id']]=bucket.get(r['category_id'],ZERO)+outstanding
    bases = _latest(PulseContractRevision, ids, 'amount')
    forecasts = _latest(PulseCostForecast, ids, 'amount','actual_cost_basis','as_of_date')
    variations = {r['project_id']:r for r in PulseContractVariation.objects.filter(project_id__in=ids,status='approved').order_by().values('project_id').annotate(total=Sum('amount'),latest=Max('reviewed_at'))}
    invoice_totals = defaultdict(lambda:defaultdict(lambda:ZERO))
    receipts = defaultdict(lambda:defaultdict(lambda:ZERO))
    overdue = defaultdict(lambda:ZERO)
    if billing:
        # Group receipts by invoice (or advance), and reverse approved corrections.
        invoice_paid = {}
        for r in PulseClientReceipt.objects.filter(project_id__in=ids,status='approved').order_by().values('project_id','invoice_id').annotate(incoming=Sum('amount',filter=Q(reverses_id__isnull=True)),reversed=Sum('amount',filter=Q(reverses_id__isnull=False))):
            net=(r['incoming'] or ZERO)-(r['reversed'] or ZERO)
            receipts[r['project_id']]['advances' if r['invoice_id'] is None else 'collected']+=net
            invoice_paid[(r['project_id'],r['invoice_id'])]=net
        today=timezone.localdate()
        for r in PulseClientInvoice.objects.filter(project_id__in=ids).exclude(status='rejected').values('pk','project_id','kind','status','amount','certified_amount','vat','retention','advance_recovery','due_date').iterator():
            pid=r['project_id']; totals=invoice_totals[pid]
            if r['kind']=='work':
                totals['submitted']+=r['amount']
            if r['status']!='approved':
                continue
            value=r['certified_amount']
            totals['certified' if r['kind']=='work' else 'released']+=value
            totals['vat']+=r['vat']
            if r['kind']=='work':
                totals['retained']+=r['retention']; totals['recovered']+=r['advance_recovery']
            if r['due_date'] and r['due_date']<today:
                overdue[pid]+=max(ZERO,value+r['vat']-r['retention']-r['advance_recovery']-invoice_paid.get((pid,r['pk']),ZERO))
    rows=[]
    for project in projects:
        pid=project.pk; b=budgets[pid]; e=expenses[pid]; c=commitments[pid]
        if None in b or pid in pending_overhead or e.get(None,ZERO) or c.get(None,ZERO):
            categories[pid].add(None); active[pid].add(None)
        complete=bool(categories[pid]) and active[pid].issubset(b) and not any(v for k,v in e.items() if k not in b)
        row=dict(project=project)
        row.update(cost_position(budget=sum(b.values(),ZERO),actual=sum(e.values(),ZERO),paid=paid.get(pid,ZERO),outstanding=sum(c.values(),ZERO),complete=complete))
        base=bases.get(pid); forecast=forecasts.get(pid); variation=variations.get(pid)
        row['base']=base['amount'] if base else None
        row['variations']=variation['total'] if variation else ZERO
        contract=row['base']+row['variations'] if base else None
        changed=bool(forecast and ((base and base['reviewed_at']>forecast['reviewed_at']) or (variation and variation['latest']>forecast['reviewed_at'])))
        row.update(forecast_position(contract=contract,actual=row['actual'],baseline=forecast['actual_cost_basis'] if forecast else None,remaining=forecast['amount'] if forecast else None,changed=changed,outstanding=row['commitments']))
        row['forecast_date']=forecast['as_of_date'] if forecast else None
        if billing:
            t=invoice_totals[pid]; r=receipts[pid]
            row.update(billing_position(**{k:t[k] for k in ('submitted','certified','released','vat','retained','recovered')},advances=r['advances'],collected=r['collected'],paid=row['paid'],overdue=overdue[pid]))
        rows.append(row)
    return rows


def authorized_dashboard(request, *, code=None, search='', status=''):
    """Enforce full financial-view grant plus project scope, before querying ledgers."""
    require_financials_view(request)
    projects=scoped_projects(request).order_by('code','pk')
    if code is not None:
        from django.shortcuts import get_object_or_404
        projects=projects.filter(pk=get_object_or_404(projects,code__iexact=code).pk)
    else:
        if search:
            projects=projects.filter(Q(code__icontains=search)|Q(name__icontains=search))
        if status:
            projects=projects.filter(status=status)
    billing=membership_has_permission(request.company_membership,P.PULSE_BILLING_VIEW)
    rows=[]; chunk=[]
    for p in projects.iterator(chunk_size=200):
        chunk.append(p)
        if len(chunk)==200:
            rows.extend(_chunk(chunk,billing=billing)); chunk=[]
    rows.extend(_chunk(chunk,billing=billing))
    return rows,portfolio_totals(rows,billing=billing),billing
