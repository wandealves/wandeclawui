from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from agent.config import AgentConfig
from agent.service import AgentService
from llm.factory import ProviderFactory
from llm.types import ChatMessage
from settings_store.store import effective_env
from skills.models import DatabaseSkillSource, Skill


class Command(BaseCommand):
    help = 'Envia uma mensagem ao agente (com roteamento de skills) e mostra a resposta, sem gravar no histórico.'

    def add_arguments(self, parser):
        parser.add_argument('mensagem', help='Texto enviado ao agente.')
        parser.add_argument('--provider', help='Usa só este provedor (ignora LLM_PROVIDER, ROUTER_PROVIDER e o fallback).')

    def handle(self, *args, **options):
        config = AgentConfig.from_env(effective_env(), base_dir=settings.REPO_DIR)
        try:
            provider = ProviderFactory(config).create(options['provider']) if options['provider'] else None
            service = AgentService.from_config(config, DatabaseSkillSource(), provider)
        except ValueError as error:
            raise CommandError(str(error)) from None

        active = Skill.objects.active().count()
        self.stderr.write(f'Provedor: {service.loop.provider.name} | Router: {service.router.provider.name} | '
                          f'Skills ativas: {active}')
        if not active:
            self.stderr.write(self.style.WARNING('Nenhuma skill no banco. Rode "manage.py sync_skills" para importar.'))

        reply = service.reply([ChatMessage(role='user', content=options['mensagem'])])
        if reply.is_error:
            raise CommandError(reply.text)
        self.stderr.write(f'Skill: {reply.skill_name or "nenhuma (chat livre)"}')
        self.stdout.write(reply.text)
