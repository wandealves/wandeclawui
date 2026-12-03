"""Diagnóstico usado pelo /status do Telegram e pela página de status da web."""

import shutil
from dataclasses import dataclass

from django.conf import settings

from agent.config import AgentConfig
from linkedin.client import LinkedInCredentials
from llm.factory import ProviderFactory
from media.config import MediaConfig
from settings_store.store import effective_env, saved_count
from skills.models import Skill


@dataclass
class StatusItem:
    label: str
    detail: str
    ok: bool = True


def collect_status() -> list[StatusItem]:
    env = effective_env()
    config = AgentConfig.from_env(env, base_dir=settings.REPO_DIR)
    media = MediaConfig.from_env(env)
    factory = ProviderFactory(config)
    items = []
    try:
        items.append(StatusItem('LLM', factory.create_main().name))
        items.append(StatusItem('Router', factory.create_router().name))
    except ValueError as error:
        items.append(StatusItem('LLM', str(error), ok=False))
    active = Skill.objects.active().count()
    items.append(StatusItem('Skills ativas', str(active), ok=active > 0))
    linkedin = LinkedInCredentials.from_env(env) is not None
    items.append(StatusItem('LinkedIn', 'configurado' if linkedin else 'não configurado', ok=linkedin))

    chain = [config.llm_provider, *config.fallback_providers]
    dependencies = []
    if 'claude-code' in chain:
        dependencies.append(('LLM claude-code', config.claude_code.command))
    if 'opencode' in chain:
        dependencies.append(('LLM opencode', config.open_code.command))
    dependencies += [('STT (Whisper)', media.whisper_command), ('Áudio (ffmpeg)', media.ffmpeg_path),
                     ('TTS (edge-tts)', media.tts_command)]
    for label, command in dependencies:
        found = shutil.which(command) is not None
        items.append(StatusItem(label, command if found else f'{command} não encontrado', ok=found))
    items.append(StatusItem('Configurações salvas na web', str(saved_count())))
    return items


def format_status(items: list[StatusItem]) -> str:
    lines = []
    for item in items:
        prefix = '' if item.label in ('LLM', 'Router', 'Skills ativas', 'LinkedIn',
                                      'Configurações salvas na web') and item.ok else (
            '✅ ' if item.ok else '⚠️ ')
        lines.append(f'{prefix}{item.label}: {item.detail}')
    return '\n'.join(lines)
