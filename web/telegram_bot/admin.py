from django.contrib import admin

from .models import TelegramAccount


@admin.register(TelegramAccount)
class TelegramAccountAdmin(admin.ModelAdmin):
    list_display = ('telegram_id', 'user', 'created_at')
    search_fields = ('telegram_id', 'user__username')
