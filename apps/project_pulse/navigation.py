"""Read-only, company-scoped Project Pulse navigation."""
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .access import require_project_list_access, scoped_projects

SESSION_KEY = 'pulse_navigation_project'
SEARCH_LIMIT = 25


def remember_project(request, project):
    """Only called after the project has passed existing access checks."""
    if request.method == 'GET':
        selected = {'membership': str(request.company_membership.pk), 'project': project.pk}
        if request.session.get(SESSION_KEY) != selected:
            request.session[SESSION_KEY] = selected


def remembered_project(request):
    value = request.session.get(SESSION_KEY)
    if not isinstance(value, dict) or value.get('membership') != str(request.company_membership.pk):
        return None
    project_id = value.get('project')
    if not isinstance(project_id, int):
        return None
    return scoped_projects(request).filter(pk=project_id).only('pk', 'code', 'name', 'status', 'archived_at', 'deleted_at').first()


@login_required
@require_GET
@never_cache
def project_search(request):
    require_project_list_access(request)
    projects = scoped_projects(request)
    query = request.GET.get('q', '').strip()[:120]
    if query:
        projects = projects.filter(Q(code__icontains=query) | Q(name__icontains=query))
    rows = list(projects.order_by('code', 'pk').values('code', 'name', 'status')[:SEARCH_LIMIT + 1])
    return JsonResponse({'results': [dict(row, url=reverse('project_pulse:project_detail', args=[row['code']]))
                                    for row in rows[:SEARCH_LIMIT]], 'more': len(rows) > SEARCH_LIMIT})
