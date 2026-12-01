"""Django/staging integration tests for U07; offline policy tests are separate."""
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import QueryDict
from apps.accounts.models import CompanyMembership
from apps.accounts.roles import AccessRole
from apps.core.models import Company, AuditEvent
from apps.projects.models import Project
from apps.project_pulse.models import PulseTask, PulseWorkCategory, PulseProgressUpdate
from apps.project_pulse.execution_services import row_token, apply_execution_edits
from apps.project_pulse.progress_services import record_progress


class ExecutionWorkspaceTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Execution Company', slug='execution-company')
        user = get_user_model().objects.create_user(username='executionowner', password='SecureTest!2026')
        self.actor = CompanyMembership.objects.create(company=self.company, user=user, role=AccessRole.OWNER)
        self.project = Project.objects.create(company=self.company, code='EXEC', name='Execution')
        self.other = Project.objects.create(company=self.company, code='OTHER', name='Other')
        self.cat = PulseWorkCategory.objects.create(project=self.project, name='Civil', code='civil')
        self.a = PulseTask.objects.create(category=self.cat, title='Excavation')
        self.b = PulseTask.objects.create(category=self.cat, title='Casting')

    def payload(self, *rows):
        data = QueryDict('', mutable=True)
        for task, value in rows:
            data.appendlist('selected', str(task.pk))
            data[f'token_{task.pk}'] = row_token(self.actor, task)
            data[f'value_{task.pk}'] = str(value)
        return data

    def apply(self, data):
        return apply_execution_edits(actor=self.actor, project_id=self.project.pk, data=data)

    def test_bulk_progress_and_notes(self):
        data = self.payload((self.a, '65.5'), (self.b, '40'))
        data[f'issues_{self.a.pk}'] = 'Inspection pending'
        data[f'remarks_{self.a.pk}'] = 'Work measured'
        self.assertEqual(self.apply(data), 2)
        self.a.refresh_from_db()
        self.assertEqual(str(self.a.progress_percent), '65.50')
        self.assertEqual(self.a.issues, 'Inspection pending')
        self.assertIn('issues', self.a.import_provenance['manual'])
        self.assertEqual(PulseProgressUpdate.objects.filter(task__category=self.cat).count(), 2)
        self.assertTrue(AuditEvent.objects.filter(object_id=str(self.a.pk), action='pulse.task.progress_updated').exists())

    def test_stale_selection_atomic(self):
        data = self.payload((self.a, 50), (self.b, 60))
        record_progress(actor=self.actor, project_id=self.project.pk, task_id=self.b.pk, progress_percent=10)
        with self.assertRaises(ValidationError):
            self.apply(data)
        self.a.refresh_from_db()
        self.assertEqual(self.a.progress_percent, 0)

    def test_invalid_second_row_atomic(self):
        data = self.payload((self.a, 50), (self.b, 100))
        data[f'status_{self.b.pk}'] = 'blocked'
        with self.assertRaises(ValidationError):
            self.apply(data)
        self.a.refresh_from_db()
        self.assertEqual(self.a.progress_percent, 0)
        self.assertFalse(PulseProgressUpdate.objects.filter(task=self.a).exists())

    def test_cross_project_rejected(self):
        cat = PulseWorkCategory.objects.create(project=self.other, name='Civil', code='civil')
        task = PulseTask.objects.create(category=cat, title='Other work')
        with self.assertRaises(PermissionDenied):
            self.apply(self.payload((self.a, 50), (task, 50)))

    def test_noop(self):
        self.assertEqual(self.apply(self.payload((self.a, 0))), 0)
        self.assertFalse(PulseProgressUpdate.objects.filter(task=self.a).exists())
