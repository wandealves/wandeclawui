from django.contrib import admin

from .models import Conversation, Message


class MessageInline(admin.TabularInline):
    model = Message
    fields = ('created_at', 'role', 'content', 'metadata')
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'channel', 'user_id', 'owner', 'provider', 'is_active', 'message_count', 'created_at', 'updated_at')
    list_filter = ('channel', 'is_active', 'provider')
    search_fields = ('id', 'title', 'user_id', 'messages__content')
    date_hierarchy = 'created_at'
    inlines = [MessageInline]

    @admin.display(description='mensagens')
    def message_count(self, obj: Conversation) -> int:
        return obj.messages.count()


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'conversation', 'role', 'short_content', 'created_at')
    list_filter = ('role',)
    search_fields = ('content',)
    list_select_related = ('conversation',)

    @admin.display(description='conteúdo')
    def short_content(self, obj: Message) -> str:
        return obj.content[:80]
