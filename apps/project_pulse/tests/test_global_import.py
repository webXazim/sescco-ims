"""Database acceptance tests for U04 (run with the normal Django test settings)."""
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError, PermissionDenied
from django.test import TestCase
from django.utils import timezone
from django.http import Http404
from apps.accounts.models import CompanyMembership, AccessProfilePermission
from apps.accounts.roles import AccessRole
from apps.core.models import Company
from apps.projects.models import Project
from apps.project_pulse.models import PulseTask, PulseGlobalImportBatch, PulseWorkImportBatch
from apps.project_pulse.global_import_services import stage_upload, map_batch, commit_batch, expire_batches
from apps.project_pulse.importing.security import WorkImportError
from .test_work_import_excel import build_progress_report


class GlobalImportTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Global U04',slug='global-u04')
        self.owner = self.make_owner(self.company,'global-owner')
        self.a=Project.objects.create(company=self.company,code='A',name='Import project')
        self.b=Project.objects.create(company=self.company,code='B',name='Other Site')

    def make_owner(self,company,name):
        user=get_user_model().objects.create_user(username=name,password='StrongTestPass!2026')
        return CompanyMembership.objects.create(company=company,user=user,role=AccessRole.OWNER)

    def prepare(self):
        batch=stage_upload(self.owner,build_progress_report())
        return map_batch(self.owner,batch.pk,{'0':str(self.b.pk),'1':str(self.a.pk)})

    def choices(self,mode='smart'):
        return {str(p.pk):{'include':True,'mode':mode,'decisions':{}} for p in (self.a,self.b)}

    def test_atomic_and_reimport(self):
        batch=self.prepare(); result=commit_batch(self.owner,batch.pk,self.choices())
        self.assertEqual(result.status,'applied'); self.assertEqual(result.staging,{})
        self.assertEqual(PulseTask.objects.count(),4)
        with self.assertRaises(WorkImportError): commit_batch(self.owner,batch.pk,self.choices())
        batch=self.prepare(); commit_batch(self.owner,batch.pk,self.choices()); self.assertEqual(PulseTask.objects.count(),4)

    def test_atomic_rollback_on_second_project(self):
        from apps.project_pulse.global_import_services import apply_work_import
        batch=self.prepare(); calls=[]
        def failing(**kwargs):
            calls.append(kwargs['project_id'])
            if len(calls)==2: raise ValidationError('Simulated stale project')
            return apply_work_import(**kwargs)
        with patch('apps.project_pulse.global_import_services.apply_work_import',side_effect=failing):
            with self.assertRaises(ValidationError): commit_batch(self.owner,batch.pk,self.choices())
        self.assertEqual(PulseTask.objects.count(),0); self.assertEqual(PulseWorkImportBatch.objects.count(),0)
        batch.refresh_from_db(); self.assertEqual(batch.status,'review')

    def test_cross_company_and_actor(self):
        foreign=Company.objects.create(name='Other U04',slug='other-u04')
        other=self.make_owner(foreign,'other-owner'); foreign_project=Project.objects.create(company=foreign,code='F',name='Foreign')
        batch=stage_upload(self.owner,build_progress_report())
        with self.assertRaises(WorkImportError): map_batch(self.owner,batch.pk,{'0':str(foreign_project.pk)})
        with self.assertRaises(Http404): map_batch(other,batch.pk,{'0':str(foreign_project.pk)})

    def test_revoked_global_permission(self):
        batch=self.prepare()
        AccessProfilePermission.objects.filter(profile=self.owner.access_profile,permission='pulse.global_import.manage').delete()
        with self.assertRaises(PermissionDenied): commit_batch(self.owner,batch.pk,self.choices())
        self.assertEqual(PulseTask.objects.count(),0)

    def test_expiry_clears_data(self):
        batch=self.prepare(); PulseGlobalImportBatch.objects.filter(pk=batch.pk).update(expires_at=timezone.now())
        expire_batches(); batch.refresh_from_db(); self.assertEqual(batch.status,'expired'); self.assertEqual(batch.staging,{})
