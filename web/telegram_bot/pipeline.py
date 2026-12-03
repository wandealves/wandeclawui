"""
Parte síncrona do bot: conversa ativa, memória, agente e status. Não conhece a API do Telegram, então
roda (e é testada) como o resto do Django; o `bot.py` chama estas funções numa thread.
"""

import logging
import mimetypes
from dataclasses import dataclass, field
from pathlib import Path

from django.core.files.uploadedfile import UploadedFile
from django.db import close_old_connections

from conversations.inputs import InputRejected, prepare_input
from conversations.memory import add_message
from conversations.models import Conversation, Message
from conversations.services import answer, audio_path, load_config, load_media_config
from core.status import collect_status, format_status
from linkedin.drafts import extract_drafts
from linkedin.models import LinkedInDraft
from skills.models import Skill

from .models import TelegramAccount

logger = logging.getLogger('wandeclaw.telegram')


@dataclass
class BotReply:
    text: str
    is_error: bool = False
    # Aviso sobre a entrada (tipo não suportado, áudio vazio...), não uma falha do agente.
    is_notice: bool = False
    # A resposta deveria ir em voz (entrada por áudio ou pedido explícito).
    wants_audio: bool = False
    # MP3 da resposta falada, se a síntese funcionou.
    audio_file: Path | None = None
    drafts: list[LinkedInDraft] = field(default_factory=list)
    # Posts sem dono (usuário do Telegram não vinculado): mostrados sem botões.
    loose_posts: list[str] = field(default_factory=list)


def owner_for(telegram_id: int):
    account = TelegramAccount.objects.select_related('user').filter(telegram_id=telegram_id).first()
    return account.user if account else None


def active_conversation(telegram_id: int) -> Conversation:
    """A conversa ativa do usuário no Telegram, criada se não existir (como no bot em Node)."""
    conversation = (Conversation.objects.filter(channel=Conversation.Channel.TELEGRAM, user_id=str(telegram_id),
                                                is_active=True).order_by('-created_at').first())
    if conversation:
        return conversation
    return Conversation.objects.create(user_id=str(telegram_id), owner=owner_for(telegram_id),
                                       channel=Conversation.Channel.TELEGRAM, provider=load_config().llm_provider)


def start_new_conversation(telegram_id: int) -> None:
    Conversation.objects.filter(channel=Conversation.Channel.TELEGRAM, user_id=str(telegram_id),
                                is_active=True).update(is_active=False)
    active_conversation(telegram_id)


def _respond(telegram_id: int, content: str, metadata: dict | None, wants_audio: bool) -> BotReply:
    conversation = active_conversation(telegram_id)
    add_message(conversation, Message.Role.USER, content, metadata)
    message, reply = answer(conversation)
    if message is None:
        return BotReply(text=reply.text, is_error=True)

    drafts = list(message.linkedin_drafts.order_by('id'))
    posts, remainder = extract_drafts(message.content)
    has_audio = bool((message.metadata or {}).get('audio'))
    return BotReply(
        text=remainder,
        wants_audio=wants_audio,
        audio_file=audio_path(message) if has_audio else None,
        drafts=drafts,
        loose_posts=[] if drafts else posts,
    )


def handle_input(telegram_id: int, text: str, file_path: Path | None = None, file_name: str | None = None,
                 mime_type: str | None = None) -> BotReply:
    """Texto, documento (PDF/.md) ou áudio → resposta do agente. Avisos de entrada voltam como erro."""
    try:
        media_config = load_media_config()
        upload = None
        if file_path is not None:
            name = file_name or file_path.name
            upload = UploadedFile(file=file_path.open('rb'), name=name,
                                  content_type=mime_type or mimetypes.guess_type(name)[0] or '',
                                  size=file_path.stat().st_size)
        try:
            prepared = prepare_input(text, upload, media_config, media_config.tts_voice)
        except InputRejected as rejected:
            return BotReply(text=str(rejected), is_error=True, is_notice=True)
        finally:
            if upload is not None:
                upload.close()
        if prepared is None:
            return BotReply(text='')
        return _respond(telegram_id, prepared.content, prepared.metadata or None, prepared.audio_reply)
    finally:
        close_old_connections()


def list_skills() -> list[Skill]:
    try:
        return list(Skill.objects.active())
    finally:
        close_old_connections()


def status_report() -> str:
    """Provedores, skills, LinkedIn e dependências, para o /status."""
    try:
        return format_status(collect_status())
    finally:
        close_old_connections()


def is_linked(telegram_id: int) -> bool:
    try:
        return TelegramAccount.objects.filter(telegram_id=telegram_id).exists()
    finally:
        close_old_connections()


def draft_action(telegram_id: int, action: str, draft_id: int):
    """Publicar ou cancelar pelo botão. Só o dono vinculado mexe no rascunho."""
    from linkedin import services

    try:
        owner = owner_for(telegram_id)
        if owner is None or not LinkedInDraft.objects.filter(pk=draft_id, owner=owner).exists():
            return None, services.MESSAGES['gone']
        return (services.publish if action == 'pub' else services.cancel)(draft_id, owner)
    finally:
        close_old_connections()

