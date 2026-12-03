from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from skills.sync import export_skills, import_skills


class Command(BaseCommand):
    help = 'Importa as skills de .agents/skills para o banco, ou exporta do banco para os arquivos (--export).'

    def add_arguments(self, parser):
        parser.add_argument('--export', action='store_true', help='Banco → arquivos, em vez de arquivos → banco.')
        parser.add_argument('--dir', default=None, help='Pasta das skills (padrão: SKILLS_DIR).')

    def handle(self, *args, **options):
        skills_dir = Path(options['dir'] or settings.SKILLS_DIR)
        if options['export']:
            result = export_skills(skills_dir)
            verb = f'Exportadas para {skills_dir}'
        else:
            if not skills_dir.is_dir():
                raise CommandError(f'Pasta de skills não encontrada: {skills_dir}')
            result = import_skills(skills_dir)
            verb = f'Importadas de {skills_dir}'
        self.stdout.write(self.style.SUCCESS(
            f'{verb}: {len(result.created)} nova(s), {len(result.updated)} atualizada(s), '
            f'{len(result.unchanged)} sem mudança.'
        ))
        for label, names in (('novas', result.created), ('atualizadas', result.updated)):
            if names:
                self.stdout.write(f'  {label}: {", ".join(names)}')
