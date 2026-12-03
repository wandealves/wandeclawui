from django.contrib import admin, messages

from .models import LinkedInDraft


@admin.action(description='Cancelar rascunhos selecionados (só os pendentes)')
def cancelar_rascunhos(modeladmin, request, queryset):
    total = queryset.filter(status=LinkedInDraft.Status.PENDING).update(status=LinkedInDraft.Status.CANCELED)
    modeladmin.message_user(request, f'{total} rascunho(s) cancelado(s).', messages.SUCCESS)


@admin.register(LinkedInDraft)
class LinkedInDraftAdmin(admin.ModelAdmin):
    list_display = ('id', 'short_text', 'status', 'owner', 'created_at', 'published_at')
    list_filter = ('status',)
    search_fields = ('text',)
    readonly_fields = ('message', 'post_url', 'created_at', 'updated_at', 'published_at')
    actions = [cancelar_rascunhos]

    @admin.display(description='texto')
    def short_text(self, obj: LinkedInDraft) -> str:
        return obj.text[:80]
