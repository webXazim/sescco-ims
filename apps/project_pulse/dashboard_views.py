"""Confidential read-only financial dashboards; never cache responses."""
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render
from django.http import Http404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from apps.projects.models import Project
from .access import require_financials_view
from .dashboard_services import authorized_dashboard
from .views import _context, _project_for_request


@login_required
@never_cache
@require_GET
def portfolio(request):
    require_financials_view(request)
    search=request.GET.get('q','').strip()[:120]
    status=request.GET.get('status','').strip()
    if status not in dict(Project.Status.choices):
        status=''
    rows,totals,billing=authorized_dashboard(request,search=search,status=status)
    page=Paginator(rows,25).get_page(request.GET.get('page'))
    return render(request,'project_pulse/finance_portfolio.html',{
        **_context(request,page_key='pulse-finance-portfolio',title='Company financials'),
        'totals':totals,'billing_visible':billing,'rows':page,'search_query':search,
        'selected_status':status,'status_choices':Project.Status.choices})


@login_required
@never_cache
@require_GET
def project_dashboard(request,code):
    require_financials_view(request)
    project=_project_for_request(request,code)
    rows,totals,billing=authorized_dashboard(request,code=project.code)
    if not rows:
        raise Http404('Project no longer available.')
    return render(request,'project_pulse/finance_dashboard.html',{
        **_context(request,page_key='pulse-finance-dashboard',title=f'{project.name} · Financial overview'),
        'project':project,'position':rows[0],'totals':totals,'billing_visible':billing})
