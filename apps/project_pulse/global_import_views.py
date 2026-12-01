"""Global import views use the same permissions and shell as project-specific imports."""
import json
from django.views.decorators.cache import never_cache
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from django.core.paginator import Paginator
from apps.accounts.access_policy import restrict_projects
from apps.projects.models import Project
from .views import _context, _error_text
from .models import PulseGlobalImportBatch as Batch, PulseWorksheetAlias
from .global_import_services import (authorize, actor_batches, eligible_projects, stage_upload,
    map_batch, review_projects, commit_batch, cancel_batch, expire_batches, require_live)
from .importing.global_policy import importable, suggested_project
from .importing.security import WorkImportError


def context(request, title):
    return _context(request, page_key='pulse-global-import', title=title)


def error(request, exc):
    messages.error(request, _error_text(exc))


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def center(request):
    actor = request.company_membership
    authorize(actor)
    expire_batches()
    if request.method == 'POST':
        try:
            upload = request.FILES.get('workbook')
            if upload is None:
                raise WorkImportError('Select an Excel workbook first.')
            batch = stage_upload(actor, upload)
            return redirect('project_pulse:global_import_mapping', batch_id=batch.pk)
        except (WorkImportError, ValidationError) as exc:
            error(request, exc)
    # History displays own upload metadata only. Detailed summaries recheck project scope.
    history = Paginator(actor_batches(actor), 20).get_page(request.GET.get('page'))
    return render(request, 'project_pulse/global_import_center.html', {**context(request,'Import Center'), 'history':history, 'projects':eligible_projects(actor).order_by('code')})


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def mapping(request, batch_id):
    actor = request.company_membership
    batch = get_object_or_404(actor_batches(actor), pk=batch_id)
    try:
        require_live(batch, Batch.Status.MAPPING)
    except WorkImportError as exc:
        error(request, exc)
        return redirect('project_pulse:global_import_center')
    if request.method == 'POST':
        try:
            selections = {k[6:]: v for k,v in request.POST.items() if k.startswith('sheet_')}
            map_batch(actor, batch_id, selections, remember=request.POST.get("remember_mappings") == "yes")
            return redirect('project_pulse:global_import_review', batch_id=batch.pk)
        except (WorkImportError, ValidationError) as exc:
            error(request, exc)
    projects = list(eligible_projects(actor).order_by('code').values('id','code','name'))
    allowed = {p['id'] for p in projects}
    aliases = dict(PulseWorksheetAlias.objects.filter(membership=actor, project_id__in=allowed).values_list('sheet_key','project_id'))
    rows = []
    for i,s in enumerate(batch.staging['sheets']):
        bound = s.get('project_id')
        if 'project_id' in s:
            suggested = bound if bound in allowed else None
            options = [p for p in projects if p['id']==bound]
        else:
            suggested = suggested_project(s['worksheet'],projects) or aliases.get(s['worksheet'].casefold())
            options = projects
        rows.append({'index':i,'sheet':s,'eligible':importable(s) and bool(options),'suggested':suggested,'options':options})
    return render(request,'project_pulse/global_import_mapping.html',{**context(request,'Map worksheets'), 'batch':batch,'rows':rows,'projects':projects})


@login_required
@never_cache
@require_http_methods(['GET','POST'])
def review(request, batch_id):
    actor = request.company_membership
    batch = get_object_or_404(actor_batches(actor), pk=batch_id)
    try:
        projects = review_projects(actor,batch)
    except WorkImportError as exc:
        error(request,exc)
        return redirect('project_pulse:global_import_center')
    if request.method == 'POST':
        try:
            if request.POST.get('confirm') != 'yes':
                raise WorkImportError('Confirm the selected projects before importing.')
            raw = request.POST.get('field_decisions','{}')
            if len(raw)>1000000:
                raise WorkImportError('Too many individual decisions.')
            individual = json.loads(raw)
            if not isinstance(individual,dict) or not set(individual) <= {str(p.pk) for p,_ in projects}:
                raise WorkImportError('Invalid individual decisions.')
            choices = {str(p.pk): {'include':request.POST.get(f'include_{p.pk}')=='yes', 'mode':request.POST.get(f'mode_{p.pk}'), 'decisions':individual.get(str(p.pk),{})} for p,_ in projects}
            commit_batch(actor,batch_id,choices,request=request)
            messages.success(request,'Selected projects imported successfully.')
            return redirect('project_pulse:global_import_result',batch_id=batch.pk)
        except (ValueError, TypeError, WorkImportError, ValidationError) as exc:
            error(request,exc if not isinstance(exc,(ValueError,TypeError)) else WorkImportError('Invalid import decisions.'))
    rows = [{'project':p,'preview':v} for p,v in projects]
    return render(request,'project_pulse/global_import_review.html',{**context(request,'Review global import'),'batch':batch,'rows':rows})


@login_required
@never_cache
@require_http_methods(['GET'])
def result(request,batch_id):
    actor=request.company_membership
    batch=get_object_or_404(actor_batches(actor),pk=batch_id,status=Batch.Status.APPLIED)
    ids={r['project_id'] for r in batch.summary['projects']}
    visible={str(p.pk) for p in restrict_projects(Project.objects.filter(company_id=actor.company_id, deleted_at__isnull=True, pk__in=ids), actor)}
    if ids != visible:
        raise PermissionDenied('One or more imported projects are no longer in your project scope.')
    return render(request,'project_pulse/global_import_result.html',{**context(request,'Import result'),'batch':batch})


@login_required
@never_cache
@require_POST
def cancel(request,batch_id):
    cancel_batch(request.company_membership,batch_id)
    return redirect('project_pulse:global_import_center')
