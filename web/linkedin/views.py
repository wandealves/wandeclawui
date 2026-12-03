from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from . import services
from conversations.models import Conversation

from .client import is_configured
from .models import LinkedInDraft


def render_card(request, draft, notice=None, editing=False):
    return render(request, 'linkedin/_draft.html', {'draft': draft, 'notice': notice, 'editing': editing})


@login_required
def draft_list(request):
    status = request.GET.get('situacao', '')
    drafts = LinkedInDraft.objects.filter(owner=request.user).select_related('message__conversation')
    if status in LinkedInDraft.Status.values:
        drafts = drafts.filter(status=status)
    return render(request, 'linkedin/list.html', {
        'drafts': drafts, 'status': status, 'statuses': LinkedInDraft.Status.choices,
        'linkedin_configured': is_configured(),
        'conversations': Conversation.objects.filter(owner=request.user).order_by('-updated_at'),
        'conversation': None,
    })


def _action(service):
    @login_required
    @require_POST
    def view(request, draft_id):
        get_object_or_404(LinkedInDraft, pk=draft_id, owner=request.user)
        draft, notice = service(draft_id, request.user)
        return render_card(request, draft, notice)
    return view


publish = _action(services.publish)
cancel = _action(services.cancel)
release = _action(services.release)


@login_required
def edit(request, draft_id):
    draft = get_object_or_404(LinkedInDraft, pk=draft_id, owner=request.user)
    if request.method == 'POST':
        draft, notice = services.update_text(draft_id, request.user, request.POST.get('text', ''))
        return render_card(request, draft, notice, editing=draft.is_pending and notice == services.EMPTY_POST)
    return render_card(request, draft, editing=draft.is_pending)


@login_required
def card(request, draft_id):
    return render_card(request, get_object_or_404(LinkedInDraft, pk=draft_id, owner=request.user))
