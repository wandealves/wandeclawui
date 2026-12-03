from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from conversations.models import Conversation

from .maintenance import backup_dir, list_backups
from .status import collect_status


@login_required
def status(request):
    """Equivale ao /status do bot: provedores, skills, LinkedIn, dependências e backups."""
    backups = list_backups(backup_dir())
    return render(request, 'core/status.html', {
        'items': collect_status(),
        'last_backup': backups[-1].name if backups else None,
        'conversations': Conversation.objects.filter(owner=request.user).order_by('-updated_at'),
        'conversation': None,
    })
