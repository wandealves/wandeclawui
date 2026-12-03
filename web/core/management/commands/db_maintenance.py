from django.core.management.base import BaseCommand

from core.maintenance import backup_dir, run_maintenance


class Command(BaseCommand):
    help = 'Faz o backup diário do banco (mantém DB_BACKUP_KEEP) e roda VACUUM se o arquivo estiver fragmentado.'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='Faz o backup mesmo que o último tenha menos de 24 h.')

    def handle(self, *args, **options):
        backup, vacuumed = run_maintenance(force=options['force'])
        self.stdout.write(self.style.SUCCESS(f'Backup salvo em {backup}') if backup else
                          f'Sem backup novo (o último tem menos de 24 h, ou DB_BACKUP_KEEP=0). Pasta: {backup_dir()}')
        self.stdout.write('VACUUM executado.' if vacuumed else 'VACUUM não necessário.')
