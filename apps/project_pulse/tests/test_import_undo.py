"""Runtime acceptance tests; must run against Django and the migrated database."""
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone
from apps.accounts.models import CompanyMembership
from apps.accounts.roles import AccessRole
from apps.core.models import Company
from apps.projects.models import Project
from apps.project_pulse.models import PulseTask, PulseProgressUpdate
from apps.project_pulse.import_services import build_import_preview, create_preview_batch, apply_work_import
from apps.project_pulse.importing.workbook import parse_workbook
from apps.project_pulse.importing.security import WorkImportError
from apps.project_pulse.undo_services import revert_import, purge_project_staging
from .test_work_import_excel import build_progress_report


class ImportUndoTests(TestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Undo U12',slug='undo-u12')
        self.owner=CompanyMembership.objects.create(company=self.company,user=get_user_model().objects.create_user(username='undo-owner'),role=AccessRole.OWNER)
        self.project=Project.objects.create(company=self.company,code='UNDO',name='Import project')

    def apply(self, progress):
        preview=build_import_preview(self.project,parse_workbook(build_progress_report(progress=progress),project=self.project))
        batch=create_preview_batch(project=self.project,actor=self.owner,preview=preview)
        apply_work_import(actor=self.owner,project_id=self.project.pk,batch_id=batch.pk,decisions={},mode='replace')
        batch.refresh_from_db()
        return batch

    def revert(self,batch,actor=None):
        return revert_import(actor=actor or self.owner,project_id=self.project.pk,batch_id=batch.pk)

    def test_reversal_preserves_identity_and_appends_history(self):
        first=self.apply(.2); second=self.apply(.65)
        task=PulseTask.objects.get(category__project=self.project,serial_number='1.1'); pk=task.pk
        self.assertEqual(task.progress_percent,Decimal('65'))
        self.assertEqual(self.revert(second),1)
        task.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((task.pk,task.progress_percent,task.last_import_batch_id),(pk,Decimal('20'),first.pk))
        self.assertIsNotNone(second.reverted_at); self.assertEqual(second.undo_journal,{})
        self.assertEqual(PulseProgressUpdate.objects.filter(task=task).count(),3)
        with self.assertRaises(WorkImportError): self.revert(second)

    def test_creation_batch_cannot_reverse(self):
        first=self.apply(.2)
        self.assertEqual(first.undo_journal,{})
        with self.assertRaises(WorkImportError): self.revert(first)

    def test_later_edit_prevents_reversal(self):
        self.apply(.2); second=self.apply(.65)
        task=PulseTask.objects.get(category__project=self.project,serial_number='1.1')
        task.remarks='Site edit'; task.save()
        with self.assertRaises(WorkImportError): self.revert(second)
        task.refresh_from_db(); self.assertEqual(task.remarks,'Site edit')
        self.assertEqual(task.progress_percent,Decimal('65'))

    def test_expired_journal_purged(self):
        self.apply(.2); second=self.apply(.65)
        second.undo_expires_at=timezone.now(); second.save(update_fields=['undo_expires_at'])
        purge_project_staging(); second.refresh_from_db()
        self.assertEqual(second.undo_journal,{})
        with self.assertRaises(WorkImportError): self.revert(second)

    def test_other_company_owner_cannot_reverse(self):
        from django.http import Http404
        self.apply(.2); second=self.apply(.65)
        other=Company.objects.create(name='Foreign U12',slug='foreign-u12')
        actor=CompanyMembership.objects.create(company=other,user=get_user_model().objects.create_user(username='foreign-undo-owner'),role=AccessRole.OWNER)
        with self.assertRaises((PermissionDenied,Http404)): self.revert(second,actor)
