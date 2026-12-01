from django.core.management.base import BaseCommand
from apps.project_pulse.global_import_services import expire_batches
from apps.project_pulse.undo_services import purge_project_staging


class Command(BaseCommand):
    help = 'Purge expired global/project staging and undo journals.'

    def handle(self, *args, **options):
        self.stdout.write(f'Expired {expire_batches()} global import batches.')
        previews, journals = purge_project_staging()
        self.stdout.write(f'Purged {previews} project previews and {journals} undo journals.')
