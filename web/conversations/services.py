"""Liga a interface web ao `AgentService`: histórico do banco → agente → resposta gravada (e falada)."""

import logging
from pathlib import Path

from django.conf import settings

from agent.config import AgentConfig
from agent.service import AgentReply, AgentService
from media.config import MediaConfig
from media.speech import create_text_to_speech, to_speech
from linkedin.drafts import extract_drafts
from linkedin.services import create_drafts
from settings_store.store import effective_env
from skills.models import DatabaseSkillSource

from .files import extract_files
from .memory import add_message, context_window
from .models import Conversation, Message

logger = logging.getLogger('wandeclaw.web')


def load_config() -> AgentConfig:
    return AgentConfig.from_env(effective_env(), base_dir=settings.REPO_DIR)


def load_media_config() -> MediaConfig:
    return MediaConfig.from_env(effective_env())


def build_agent_service(config: AgentConfig) -> AgentService:
    return AgentService.from_config(config, DatabaseSkillSource())


def audio_path(message: Message) -> Path:
    return Path(settings.MEDIA_ROOT) / 'tts' / str(message.conversation_id) / f'{message.pk}.mp3'


def synthesize_reply(message: Message, config: MediaConfig) -> bool:
    """Gera o MP3 da resposta. Se a síntese falhar, a resposta fica só em texto (como no bot)."""
    # Documentos e posts do LinkedIn aparecem na tela, mas não são lidos em voz.
    _, text = extract_files(message.content)
    _, text = extract_drafts(text)
    text = to_speech(text)
    if not text:
        return False
    try:
        mp3 = create_text_to_speech(config).synthesize(text)
    except Exception:
        logger.exception('Falha na síntese de voz; resposta só em texto')
        return False
    path = audio_path(message)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(mp3)
    message.metadata = {**(message.metadata or {}), 'audio': True}
    message.save(update_fields=['metadata'])
    return True


def answer(conversation: Conversation) -> tuple[Message | None, AgentReply]:
    """
    Responde à última mensagem do usuário na conversa. A resposta é gravada no histórico; erros
    não são gravados (como no bot), então o usuário pode tentar de novo.
    """
    config = load_config()
    try:
        service = build_agent_service(config)
    except ValueError as error:
        logger.error('Agente sem provedor utilizável: %s', error)
        return None, AgentReply(text='Nenhum provedor de LLM configurado. Confira o .env.', is_error=True)

    last_user = conversation.messages.filter(role=Message.Role.USER).order_by('-id').first()
    audio_reply = bool(last_user and (last_user.metadata or {}).get('requires_audio_reply'))
    # Skill da resposta anterior: o roteador a mantém quando a mensagem atual só continua o pedido.
    previous = conversation.messages.filter(role=Message.Role.ASSISTANT).order_by('-id').first()
    reply = service.reply(
        context_window(conversation, config.memory_window_size),
        audio_reply=audio_reply,
        previous_skill=previous.skill_name if previous else None,
        on_observation=lambda obs: add_message(conversation, Message.Role.TOOL, obs.output, {
            'tool_call_id': obs.tool_call_id, 'name': obs.name, 'arguments': obs.arguments,
        }),
    )
    if reply.is_error:
        return None, reply
    metadata = {'skill': reply.skill_name} if reply.skill_name else None
    message = add_message(conversation, Message.Role.ASSISTANT, reply.text, metadata)
    create_drafts(message)
    if audio_reply:
        synthesize_reply(message, load_media_config())
    return message, reply
