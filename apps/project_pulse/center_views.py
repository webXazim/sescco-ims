from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from apps.projects.models import Project
from types import SimpleNamespace
from .approval_center import queues,row_for
from .report_center import allowed_reports,build
from .report_exports import report_response
from .report_center_policy import pdf_export_allowed
from reportlab.platypus.doctemplate import LayoutError
from .views import _context
from .access import require_reports_export

@login_required
@never_cache
@require_GET
def approvals(request):
    available=queues(request)
    if not available: raise PermissionDenied('No approval authority.')
    selected=request.GET.get('kind','')
    if selected and selected not in available: raise PermissionDenied('Approval queue unavailable.')
    sections=[]
    for key,(label,qs) in available.items():
        if selected and selected!=key: continue
        page=Paginator(qs,25).get_page(request.GET.get('page') if selected else 1)
        sections.append(dict(key=key,label=label,page=page,rows=[row_for(key,o) for o in page],count=page.paginator.count))
    return render(request,'project_pulse/approval_center.html',{**_context(request,page_key='pulse-approvals',title='Approvals'),'sections':sections,'selected':selected,'kinds':[(k,v[0]) for k,v in available.items()]})


def filters(request):
    search=request.GET.get('q','').strip()[:120]
    status=request.GET.get('status','')
    if status and status not in dict(Project.Status.choices): raise ValidationError('Unknown project status.')
    return search,status

@login_required
@never_cache
@require_GET
def reports(request):
    allowed=allowed_reports(request)
    kind=request.GET.get('kind',next(iter(allowed),''))
    report=None; error=''; search=''; status=''
    try:
        search,status=filters(request)
        if kind: report=build(request,kind,search=search,status=status)
    except ValidationError as exc: error='; '.join(exc.messages)
    page=Paginator(report.rows,35).get_page(request.GET.get('page')) if report else None
    return render(request,'project_pulse/report_center.html',{**_context(request,page_key='pulse-report-center',title='Reports'),'kinds':allowed.items(),'kind':kind,'report':report,'rows':page,'error':error,'q':search,'status':status,'statuses':Project.Status.choices})

@login_required
@never_cache
@require_GET
def export(request,format_name):
    require_reports_export(request)
    if format_name not in ('xlsx','pdf'): return HttpResponseBadRequest('Unsupported format.')
    try:
        search,status=filters(request)
        report=build(request,request.GET.get('kind',''),search=search,status=status,export=True)
        if format_name=='pdf' and not pdf_export_allowed(report.rows):
            return HttpResponseBadRequest('PDF is limited to 1,000 rows and short cell values. Use Excel or narrow filters.')
        return report_response(report,SimpleNamespace(pk='company',code='Portfolio',name='Authorized projects'),format_name)
    except ValidationError as exc: return HttpResponseBadRequest('; '.join(exc.messages))
    except LayoutError: return HttpResponseBadRequest('The PDF layout cannot fit the selected content. Use Excel or narrow filters.')
