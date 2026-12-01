"""Read-only approval inbox. All decisions use existing scoped review endpoints."""
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.urls import reverse
from apps.accounts.roles import AccessRole
from apps.projects.models import Project
from . import access, models as m
from apps.accounts.access_catalog import AccessPermission as P
from apps.accounts.access_policy import membership_has_permission


def queues(request):
    # Never query a ledger without its complete existing view/approval grant.
    access.require_pulse_view(request)
    access.require_project_list_access(request)
    actor = request.company_membership
    projects = access.scoped_projects(request).filter(status=Project.Status.ACTIVE, archived_at__isnull=True)
    result = {}
    def add(key, label, gate, model, *, expense=False, budget=False, billing=False):
        try:
            gate(request)
        except PermissionDenied:
            return
        if billing and not all(membership_has_permission(actor,p) for p in (P.PULSE_BILLING_VIEW,P.PULSE_BILLING_APPROVE)):
            return
        if expense:
            qs = model.objects.filter(expense_category__project__in=projects,approval_status='pending',voided_at__isnull=True).select_related('expense_category__project','recorded_by__user')
            if actor.role != AccessRole.OWNER:
                qs = qs.exclude(recorded_by=actor)
        else:
            qs = model.objects.filter(project__in=projects,status='pending').select_related('project','submitted_by__user')
            if actor.role != AccessRole.OWNER:
                qs = qs.exclude(submitted_by=actor)
        if budget:
            qs = qs.filter(Q(category__isnull=True)|Q(category__archived_at__isnull=True)).select_related('category')
        result[key]=(label,qs.order_by('submitted_at','pk'))
    add('expense','Expenses',access.require_expenses_approve,m.PulseExpenseEntry,expense=True)
    add('budget','Budgets',access.require_budgets_approve,m.PulseBudgetRevision,budget=True)
    add('contract','Contracts',access.require_contracts_approve,m.PulseContractRevision)
    add('variation','Variations',access.require_contracts_approve,m.PulseContractVariation)
    add('forecast','Forecasts',access.require_forecasts_approve,m.PulseCostForecast)
    add('invoice','Client invoices',access.require_financials_view,m.PulseClientInvoice,billing=True)
    add('receipt','Client receipts',access.require_financials_view,m.PulseClientReceipt,billing=True)
    return result


def navigation_count(request):
    try:
        available=queues(request)
    except PermissionDenied:
        return False,0
    return bool(available),sum(q.count() for _,q in available.values())


def row_for(key,obj):
    expense=key=='expense'
    project=obj.expense_category.project if expense else obj.project
    actor=obj.recorded_by if expense else obj.submitted_by
    label=obj.description if expense else getattr(obj,'reference',None) or obj.reason
    args=[project.code]
    if expense:
        url=reverse('project_pulse:expense_detail',args=args+[obj.route_task_id,obj.pk])
    elif key=='budget':
        url=reverse('project_pulse:budgets',args=args)
        label=f'{obj.category.name if obj.category_id else "Project overhead"} — revision {obj.revision_number}'
    elif key in ('invoice','receipt'):
        url=reverse('project_pulse:billing_'+key+'_review',args=args+[obj.pk])
    else:
        url=reverse('project_pulse:financials',args=args)
    return dict(project=project,actor=actor,description=label,amount=obj.amount,submitted=obj.submitted_at,url=url,reference=obj.pk)
