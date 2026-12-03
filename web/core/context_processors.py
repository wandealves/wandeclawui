from conversations.models import Conversation


def menu(request):
    """Conversas do menu lateral, disponíveis em todas as páginas com login (a view pode sobrescrever)."""
    if not request.user.is_authenticated:
        return {}
    return {'conversations': Conversation.objects.filter(owner=request.user).order_by('-updated_at')}
