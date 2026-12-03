from django.contrib import admin

from .models import Setting


@admin.register(Setting)
class SettingAdmin(admin.ModelAdmin):
    """Só leitura: os valores são editados na tela de configurações, que valida e criptografa."""

    list_display = ('key', 'is_secret', 'updated_at', 'updated_by')
    readonly_fields = ('key', 'shown_value', 'is_secret', 'updated_at', 'updated_by')
    exclude = ('value',)

    @admin.display(description='valor')
    def shown_value(self, obj: Setting) -> str:
        return '•••• (criptografado)' if obj.is_secret else obj.value

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
