from django.contrib import admin

from .models import LinkedInDraft


@admin.register(LinkedInDraft)
class LinkedInDraftAdmin(admin.ModelAdmin):
    list_display = ('id', 'short_text', 'status', 'owner', 'created_at', 'published_at')
    list_filter = ('status',)
    search_fields = ('text',)
    readonly_fields = ('message', 'post_url', 'created_at', 'updated_at', 'published_at')

    @admin.display(description='texto')
    def short_text(self, obj: LinkedInDraft) -> str:
        return obj.text[:80]
