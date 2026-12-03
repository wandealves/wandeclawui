from django.contrib import admin, messages
from django.utils import timezone

from .models import Conversation, Message


@admin.action(description='Encerrar conversas selecionadas (saem do contexto do agente)')
def encerrar_conversas(modeladmin, request, queryset):
    total = queryset.update(is_active=False)
    modeladmin.message_user(request, f'{total} conversa(s) encerrada(s).', messages.SUCCESS)


class MessageInline(admin.TabularInline):
    model = Message
    fields = ('created_at', 'role', 'content', 'metadata')
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('title', 'channel', 'user_id', 'owner', 'provider', 'is_active', 'message_count', 'ultima_skill', 'idade', 'updated_at')
    list_filter = ('channel', 'is_active', 'provider')
    search_fields = ('id', 'title', 'user_id', 'messages__content')
    date_hierarchy = 'created_at'
    inlines = [MessageInline]
    actions = [encerrar_conversas]

    @admin.display(description='mensagens')
    def message_count(self, obj: Conversation) -> int:
        return obj.messages.count()

    @admin.display(description='última skill')
    def ultima_skill(self, obj: Conversation) -> str:
        ultima = obj.messages.filter(role=Message.Role.ASSISTANT, metadata__skill__isnull=False).order_by('-id').first()
        return ultima.skill_name if ultima else '—'

    @admin.display(description='idade')
    def idade(self, obj: Conversation) -> str:
        dias = (timezone.now() - obj.created_at).days
        return 'hoje' if dias == 0 else f'{dias} dia(s)'


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'conversation', 'role', 'short_content', 'created_at')
    list_filter = ('role',)
    search_fields = ('content',)
    list_select_related = ('conversation',)

    @admin.display(description='conteúdo')
    def short_content(self, obj: Message) -> str:
        return obj.content[:80]
