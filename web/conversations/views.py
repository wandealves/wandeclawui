from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .files import extract_files
from .inputs import InputRejected, prepare_input
from .memory import add_message, start_web_conversation
from .models import Conversation, Message
from .services import answer, audio_path, load_config, load_media_config


def _conversations(user):
    return Conversation.objects.filter(owner=user).order_by('-updated_at')


def _get_conversation(request, conversation_id) -> Conversation:
    return get_object_or_404(Conversation, pk=conversation_id, owner=request.user)


@login_required
def home(request):
    """Tela de conversa nova: a conversa só é criada quando a primeira mensagem é enviada."""
    return render(request, 'conversations/chat.html', {
        'conversations': _conversations(request.user),
        'conversation': None,
        'chat_messages': [],
    })


@login_required
def detail(request, conversation_id):
    conversation = _get_conversation(request, conversation_id)
    messages = list(conversation.messages.order_by('id'))
    return render(request, 'conversations/chat.html', {
        'conversations': _conversations(request.user),
        'conversation': conversation,
        'chat_messages': messages,
        # Última mensagem sem resposta (ex.: erro ou página recarregada no meio): oferece tentar de novo.
        'awaiting_reply': bool(messages) and messages[-1].role == Message.Role.USER,
    })


@login_required
@require_POST
def send(request, conversation_id=None):
    conversation = _get_conversation(request, conversation_id) if conversation_id else None
    media_config = load_media_config()
    try:
        prepared = prepare_input(request.POST.get('text', ''), request.FILES.get('file'), media_config,
                                 media_config.tts_voice)
    except InputRejected as rejected:
        # Nada é gravado: o aviso aparece só na tela e a conversa nova nem chega a ser criada.
        return render(request, 'conversations/_notice.html', {'text': str(rejected)})
    if prepared is None:
        return HttpResponse(status=204)

    created = conversation is None
    if created:
        conversation = start_web_conversation(request.user, load_config().llm_provider)

    message = add_message(conversation, Message.Role.USER, prepared.content, prepared.metadata)
    response = render(request, 'conversations/_sent.html', {
        'conversation': conversation,
        'message': message,
        'created': created,
        'conversations': _conversations(request.user) if created else None,
    })
    if created:
        response['HX-Push-Url'] = reverse('chat:detail', args=[conversation.pk])
    return response


@login_required
@require_POST
def respond(request, conversation_id):
    conversation = _get_conversation(request, conversation_id)
    last = conversation.messages.exclude(role=Message.Role.TOOL).order_by('-id').first()
    if last is None:
        return HttpResponse(status=204)
    # Já respondida (ex.: dois cliques): devolve a resposta existente em vez de chamar o LLM de novo.
    if last.role != Message.Role.USER:
        return render(request, 'conversations/_message.html', {'conversation': conversation, 'message': last})

    message, reply = answer(conversation)
    if message is None:
        return render(request, 'conversations/_error.html', {'conversation': conversation, 'text': reply.text})
    return render(request, 'conversations/_message.html', {
        'conversation': conversation, 'message': message, 'autoplay': True,
    })


@login_required
def reply_audio(request, conversation_id, message_id):
    conversation = _get_conversation(request, conversation_id)
    message = get_object_or_404(conversation.messages, pk=message_id, role=Message.Role.ASSISTANT)
    path = audio_path(message)
    if not (message.metadata or {}).get('audio') or not path.is_file():
        raise Http404('Áudio não encontrado.')
    return FileResponse(path.open('rb'), content_type='audio/mpeg')


@login_required
def download_file(request, conversation_id, message_id, index):
    conversation = _get_conversation(request, conversation_id)
    message = get_object_or_404(conversation.messages, pk=message_id, role=Message.Role.ASSISTANT)
    files, _ = extract_files(message.content)
    if index >= len(files):
        raise Http404('Arquivo não encontrado.')
    file = files[index]
    response = HttpResponse(file.content, content_type='text/markdown; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{file.name}"'
    return response


@login_required
@require_POST
def delete(request, conversation_id):
    _get_conversation(request, conversation_id).delete()
    return redirect('chat:home')
