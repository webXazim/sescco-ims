"""Authorized download routes; no financial data is exported."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.http import require_GET
from .views import _require_import_access, _project_for_request, _pulse_work_editable
from .global_import_services import eligible_projects
from .models import PulseTask
from .importing.exchange import make_workbook
from .importing.security import WorkImportError
from .access import require_progress_view


def _download(projects, kind):
    if kind not in ('blank','current'):
        return HttpResponseBadRequest('Choose a blank or current progress template.')
    if not projects or len(projects)>100:
        return HttpResponseBadRequest('Select between 1 and 100 active projects.')
    grouped = {p.pk: [] for p in projects}
    if kind == 'current':
        tasks = PulseTask.objects.filter(category__project_id__in=grouped, category__archived_at__isnull=True, archived_at__isnull=True).select_related('category').order_by('category__project_id','category__sort_order','category_id','sort_order','pk')
        for t in tasks[:10001]:
            rows = grouped[t.category.project_id]
            rows.append([t.category.name,t.title,float(t.progress_percent) if t.progress_known else None,t.issues,t.remarks,t.serial_number,t.category.section,t.unit,format(t.quantity,'f') if t.quantity is not None else None,t.description,t.tracking_method,format(t.completed_quantity,'f') if t.completed_quantity is not None else None,str(t.pk),str(t.category_id)])
    try:
        raw = make_workbook([{'id':p.pk,'code':p.code,'rows':grouped[p.pk]} for p in projects])
    except WorkImportError as exc:
        return HttpResponseBadRequest(str(exc))
    response = HttpResponse(raw,content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="Pulse_{kind}_progress.xlsx"'
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required
@require_GET
def project_template(request, code, kind):
    _require_import_access(request)
    require_progress_view(request)
    project = _project_for_request(request, code)
    if not _pulse_work_editable(project): raise PermissionDenied('Only active projects support work import templates.')
    return _download([project],kind)


@login_required
@require_GET
def global_template(request, kind):
    projects = eligible_projects(request.company_membership)
    ids = request.GET.getlist('project')
    if not ids or len(ids)>100 or any(not v.isdecimal() or len(v)>18 for v in ids):
        return HttpResponseBadRequest('Select between 1 and 100 active projects.')
    selected = list(projects.filter(pk__in=ids).order_by('code'))
    if {str(p.pk) for p in selected} != set(ids): raise PermissionDenied('One or more selected projects are unavailable.')
    return _download(selected,kind)
