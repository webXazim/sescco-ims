"""Django staging acceptance: export / reimport and permission boundaries."""
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from apps.accounts.models import CompanyMembership
from apps.accounts.roles import AccessRole
from apps.core.models import Company
from apps.projects.models import Project
from apps.project_pulse.models import PulseTask, PulseWorkCategory, PulseWorksheetAlias
from apps.project_pulse.import_services import build_import_preview, create_preview_batch, apply_work_import
from apps.project_pulse.importing.workbook import parse_workbook
from apps.project_pulse.importing.exchange import make_workbook
from apps.project_pulse.importing.security import WorkImportError
from apps.project_pulse.global_import_services import stage_upload, map_batch, commit_batch
from .test_work_import_excel import STORAGES, build_progress_report


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=STORAGES)
class ExchangeIntegrationTests(TestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Exchange U05',slug='exchange-u05')
        self.user=get_user_model().objects.create_user(username='exchange-owner',password='ExampleStrong2026!')
        self.owner=CompanyMembership.objects.create(company=self.company,user=self.user,role=AccessRole.OWNER)
        self.project=Project.objects.create(company=self.company,code='A',name='Import project')
        self.other=Project.objects.create(company=self.company,code='B',name='Other Site')
        self.category=PulseWorkCategory.objects.create(project=self.project,name='Civil',created_by=self.owner)
        self.task=PulseTask.objects.create(category=self.category,title='Unnumbered work',created_by=self.owner)
        self.client.force_login(self.user)

    def test_current_export_roundtrip_unnumbered(self):
        response=self.client.get(reverse('project_pulse:project_import_template',args=['A','current']))
        self.assertEqual(response.status_code,200)
        upload=SimpleUploadedFile('current.xlsx',response.content)
        parsed=parse_workbook(upload,project=self.project)
        preview=build_import_preview(self.project,parsed)
        self.assertEqual(preview['errors'],[])
        self.assertEqual(preview['counts']['unchanged'],1)
        batch=create_preview_batch(project=self.project,actor=self.owner,preview=preview)
        apply_work_import(actor=self.owner,project_id=self.project.pk,batch_id=batch.pk,decisions={},mode='smart')
        self.assertEqual(PulseTask.objects.filter(category__project=self.project).count(),1)

    def test_tampered_work_identity_is_blocked(self):
        raw=make_workbook([{'id':self.other.pk,'code':'B','rows':[['Civil','Other work',20,None,None,None,None,None,None,None,'percentage',None,str(self.task.pk),str(self.category.pk)]]}])
        parsed=parse_workbook(SimpleUploadedFile('tampered.xlsx',raw),project=self.other)
        self.assertTrue(build_import_preview(self.other,parsed)['errors'])
        with self.assertRaises(WorkImportError):
            parse_workbook(SimpleUploadedFile('tampered.xlsx',raw),project=self.project)

    def test_alias_only_after_successful_commit(self):
        batch=stage_upload(self.owner,build_progress_report())
        batch=map_batch(self.owner,batch.pk,{'0':str(self.other.pk),'1':str(self.project.pk)},remember=True)
        self.assertFalse(PulseWorksheetAlias.objects.exists())
        choices={str(p.pk):{'include':True,'mode':'smart','decisions':{}} for p in (self.project,self.other)}
        commit_batch(self.owner,batch.pk,choices)
        self.assertEqual(PulseWorksheetAlias.objects.filter(membership=self.owner).count(),2)
