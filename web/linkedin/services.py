import logging

from django.db import transaction
from django.utils import timezone

from .client import MAX_POST_LENGTH, LinkedInPublishError, get_client
from .drafts import extract_drafts
from .models import LinkedInDraft

logger = logging.getLogger('wandeclaw.linkedin')
Status = LinkedInDraft.Status

MESSAGES = {
    'not_configured': 'Publicação no LinkedIn não configurada: defina LINKEDIN_ACCESS_TOKEN e LINKEDIN_PERSON_URN '
                      'no .env.',
    'gone': 'Rascunho já processado.',
    'ambiguous': 'Não tive confirmação do LinkedIn e o post pode ter saído. Confira seu perfil antes de tentar de novo.',
    'unauthorized': 'O LinkedIn recusou o token, que pode ter vencido. Gere outro e atualize o .env.',
    'forbidden': 'O LinkedIn negou a publicação. Confira se o token tem a permissão w_member_social.',
    'rate_limited': 'Limite de publicações do LinkedIn atingido. Tente mais tarde.',
}


EMPTY_POST = 'O post não pode ficar vazio.'


def too_long_message(text: str) -> str:
    return (f'O post tem {len(text)} caracteres e o limite é {MAX_POST_LENGTH}. '
            'Edite ou peça uma versão mais curta para poder publicar.')


def create_drafts(message) -> list[LinkedInDraft]:
    """Cria um rascunho para cada bloco `<linkedin-post>` de uma resposta do agente."""
    owner = message.conversation.owner
    if owner is None:
        return []
    texts, _ = extract_drafts(message.content)
    return [LinkedInDraft.objects.create(owner=owner, message=message, text=text) for text in texts]


def describe_rejection(error: LinkedInPublishError) -> str:
    return {401: MESSAGES['unauthorized'], 403: MESSAGES['forbidden'], 429: MESSAGES['rate_limited']}.get(
        error.status, f'Não publiquei: {error}')


def publish(draft_id: int, owner) -> tuple[LinkedInDraft, str | None]:
    """
    Publica um rascunho pendente e devolve o rascunho atualizado e um aviso (ou `None`).
    A troca atômica de "rascunho" para "publicando" faz um duplo clique publicar uma única vez.
    """
    with transaction.atomic():
        claimed = LinkedInDraft.objects.filter(pk=draft_id, owner=owner, status=Status.PENDING).update(
            status=Status.PUBLISHING, error='')
    draft = LinkedInDraft.objects.get(pk=draft_id, owner=owner)
    if not claimed:
        return draft, MESSAGES['gone']

    def back_to_pending(notice: str):
        draft.status, draft.error = Status.PENDING, notice
        draft.save(update_fields=['status', 'error', 'updated_at'])
        return draft, notice

    client = get_client()
    if client is None:
        return back_to_pending(MESSAGES['not_configured'])
    if draft.too_long:
        return back_to_pending(too_long_message(draft.text))

    try:
        url = client.publish(draft.text)
    except LinkedInPublishError as error:
        if error.kind == 'ambiguous':
            draft.status, draft.error = Status.UNKNOWN, MESSAGES['ambiguous']
            draft.save(update_fields=['status', 'error', 'updated_at'])
            return draft, draft.error
        # Recusa explícita: nada foi publicado, então o mesmo botão pode ser usado de novo.
        return back_to_pending(describe_rejection(error))
    except Exception:
        logger.exception('Resultado da publicação desconhecido')
        draft.status, draft.error = Status.UNKNOWN, MESSAGES['ambiguous']
        draft.save(update_fields=['status', 'error', 'updated_at'])
        return draft, draft.error

    draft.status, draft.post_url, draft.published_at = Status.PUBLISHED, url or '', timezone.now()
    draft.save(update_fields=['status', 'post_url', 'published_at', 'updated_at'])
    return draft, None


def _transition(draft_id: int, owner, from_status: str, to_status: str) -> tuple[LinkedInDraft, str | None]:
    changed = LinkedInDraft.objects.filter(pk=draft_id, owner=owner, status=from_status).update(
        status=to_status, error='', updated_at=timezone.now())
    return LinkedInDraft.objects.get(pk=draft_id, owner=owner), None if changed else MESSAGES['gone']


def cancel(draft_id: int, owner):
    return _transition(draft_id, owner, Status.PENDING, Status.CANCELED)


def release(draft_id: int, owner):
    """Depois de conferir o perfil, o usuário confirma que o post incerto não saiu e o devolve a rascunho."""
    return _transition(draft_id, owner, Status.UNKNOWN, Status.PENDING)


def update_text(draft_id: int, owner, text: str) -> tuple[LinkedInDraft, str | None]:
    text = text.replace('\0', '').strip()
    draft = LinkedInDraft.objects.get(pk=draft_id, owner=owner)
    if not text:
        return draft, EMPTY_POST
    changed = LinkedInDraft.objects.filter(pk=draft_id, owner=owner, status=Status.PENDING).update(
        text=text, error='', updated_at=timezone.now())
    draft.refresh_from_db()
    return draft, None if changed else MESSAGES['gone']
