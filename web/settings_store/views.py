import logging
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_POST

from agent.config import AgentConfig
from agent.service import describe_failure
from conversations.models import Conversation
from llm.factory import ProviderFactory
from llm.types import ChatMessage

from . import store
from .registry import FIELDS, GROUPS, GROUPS_BY_SLUG

logger = logging.getLogger('wandeclaw.settings')


def staff_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied('Só administradores alteram as configurações.')
        return view(request, *args, **kwargs)
    return wrapper


def _group_context(group, states, errors=None, notice=None, values=None):
    return {'group': group, 'states': states, 'errors': errors or {}, 'notice': notice, 'values': values or {}}


@staff_required
def settings_page(request):
    states = store.field_states()
    return render(request, 'settings_store/page.html', {
        'groups': [_group_context(group, states) for group in GROUPS],
        'unreadable': [state.field.label for state in states.values() if state.unreadable],
        'providers': ProviderFactory.available_providers(),
        'conversations': Conversation.objects.filter(owner=request.user).order_by('-updated_at'),
        'conversation': None,
    })


def _submitted(request, item):
    if item.kind == 'multichoice':
        return request.POST.getlist(item.key)
    if item.kind == 'bool':
        return 'true' if request.POST.get(item.key) else 'false'
    return request.POST.get(item.key, '')


@staff_required
@require_POST
def save_group(request, slug):
    group = GROUPS_BY_SLUG.get(slug)
    if group is None:
        raise Http404()
    states = store.field_states()
    errors, changes, values = {}, {}, {}
    for item in group.fields:
        raw = _submitted(request, item)
        # Segredo em branco mantém o valor atual: ele nunca volta para a tela.
        if item.kind == 'secret' and not raw.strip():
            continue
        try:
            value = store.normalize(item, raw)
        except store.InvalidValue as error:
            errors[item.key] = str(error)
            values[item.key] = raw if isinstance(raw, str) and item.kind != 'secret' else ''
            continue
        if value != states[item.key].value or states[item.key].unreadable:
            changes[item.key] = value

    if errors:
        # Tudo ou nada: com um erro, nada da seção é salvo.
        return render(request, 'settings_store/_group.html', _group_context(
            group, states, errors, 'Nada foi salvo. Corrija os campos marcados.', values))

    with transaction.atomic():
        for key, value in changes.items():
            store.set_value(key, value, request.user)
    logger.info('Configurações alteradas por %s: %s', request.user, ', '.join(changes) or 'nenhuma')
    restart = any(FIELDS[key].restart_bot for key in changes)
    notice = ('Salvo.' if changes else 'Nada mudou.') + (
        ' Reinicie o manage.py telegram_bot para usar o novo token.' if restart else '')
    return render(request, 'settings_store/_group.html', _group_context(group, store.field_states(), notice=notice))


@staff_required
@require_POST
def reset_field(request, key):
    item = FIELDS.get(key)
    if item is None:
        raise Http404()
    store.reset(key)
    group = next(group for group in GROUPS if item in group.fields)
    notice = f'"{item.label}" voltou ao valor do .env.' + (
        ' Reinicie o manage.py telegram_bot.' if item.restart_bot else '')
    return render(request, 'settings_store/_group.html', _group_context(group, store.field_states(), notice=notice))


@staff_required
@require_POST
def test_provider(request):
    """Uma chamada curta ao provedor escolhido, com a configuração já salva."""
    name = request.POST.get('provider', '')
    if name not in ProviderFactory.available_providers():
        return render(request, 'settings_store/_test.html', {'ok': False, 'text': 'Provedor desconhecido.'})
    config = AgentConfig.from_env(store.effective_env(), base_dir=settings.REPO_DIR)
    try:
        provider = ProviderFactory(config).create(name)
        response = provider.chat([ChatMessage(role='user', content='Responda apenas com a palavra: ok')],
                                 temperature=0)
    except ValueError as error:
        return render(request, 'settings_store/_test.html', {'ok': False, 'text': str(error)})
    except Exception as error:
        return render(request, 'settings_store/_test.html', {'ok': False, 'text': describe_failure(error)})
    answer = ' '.join((response.content or '').split())[:80] or '(resposta vazia)'
    return render(request, 'settings_store/_test.html', {'ok': True, 'text': f'{name} respondeu: {answer}'})
