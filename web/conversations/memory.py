"""Memória das conversas: persiste o histórico completo e entrega ao agente só a janela recente."""

from django.db import transaction
from django.utils import timezone

from llm.types import ChatMessage

from .models import Conversation, Message

MAX_MESSAGE_CHARS = 100_000
TITLE_CHARS = 60
# Só user/assistant voltam ao LLM: observações de ferramenta ficam no histórico, mas sem a mensagem
# de tool_calls correspondente seriam rejeitadas pela API.
CONTEXT_ROLES = (Message.Role.USER, Message.Role.ASSISTANT)


def sanitize(content: str) -> str:
    clean = content.replace('\0', '')
    return f'{clean[:MAX_MESSAGE_CHARS]}\n[... truncado]' if len(clean) > MAX_MESSAGE_CHARS else clean


def make_title(text: str) -> str:
    flat = ' '.join(text.split())
    return flat if len(flat) <= TITLE_CHARS else f'{flat[:TITLE_CHARS].rstrip()}…'


@transaction.atomic
def start_web_conversation(user, provider: str) -> Conversation:
    """Equivale ao `/novo` do bot: a nova conversa vira a ativa do usuário."""
    Conversation.objects.filter(owner=user, channel=Conversation.Channel.WEB, is_active=True).update(is_active=False)
    return Conversation.objects.create(
        owner=user, user_id=f'web:{user.pk}', channel=Conversation.Channel.WEB, provider=provider,
    )


def add_message(conversation: Conversation, role: str, content: str, metadata: dict | None = None) -> Message:
    message = Message.objects.create(
        conversation=conversation, role=role, content=sanitize(content), metadata=metadata or None,
    )
    conversation.updated_at = timezone.now()
    fields = ['updated_at']
    if role == Message.Role.USER and not conversation.title:
        conversation.title = make_title(content)
        fields.append('title')
    conversation.save(update_fields=fields)
    return message


def context_window(conversation: Conversation, size: int) -> list[ChatMessage]:
    """Últimas `size` mensagens de usuário e assistente, em ordem cronológica, começando pelo usuário."""
    recent = list(
        conversation.messages.filter(role__in=CONTEXT_ROLES).order_by('-id').values_list('role', 'content')[:size]
    )[::-1]
    first_user = next((index for index, (role, _) in enumerate(recent) if role == Message.Role.USER), None)
    if first_user is None:
        return []
    return [ChatMessage(role=role, content=content) for role, content in recent[first_user:]]
