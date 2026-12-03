from django.conf import settings
from django.contrib import admin, messages

from .models import Skill
from .sync import export_skills


# Actions no formato do habilitar_pessoas / desabilitar_pessoas da aula.
@admin.action(description='Ativar skills selecionadas')
def ativar_skills(modeladmin, request, queryset):
    for skill in queryset:
        skill.is_active = True
        skill.save()
    modeladmin.message_user(request, f'{queryset.count()} skill(s) ativada(s).', messages.SUCCESS)


@admin.action(description='Desativar skills selecionadas')
def desativar_skills(modeladmin, request, queryset):
    total = queryset.update(is_active=False)
    modeladmin.message_user(request, f'{total} skill(s) desativada(s).', messages.SUCCESS)


@admin.register(Skill)
class SkillAdmin(admin.ModelAdmin):
    list_display = ('name', 'short_description', 'is_active', 'folder', 'updated_at')
    list_filter = ('is_active',)
    list_editable = ('is_active',)
    search_fields = ('name', 'description', 'content')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        (None, {'fields': ('name', 'description', 'is_active')}),
        ('Instruções', {'fields': ('content',)}),
        ('Arquivo', {'fields': ('folder', 'created_at', 'updated_at'), 'classes': ('collapse',)}),
    )
    actions = [ativar_skills, desativar_skills, 'export_to_files']

    @admin.display(description='descrição')
    def short_description(self, obj: Skill) -> str:
        return obj.description if len(obj.description) <= 90 else f'{obj.description[:90]}…'

    @admin.action(description='Exportar para .agents/skills (o bot em Node passa a usar)')
    def export_to_files(self, request, queryset):
        result = export_skills(settings.SKILLS_DIR, queryset)
        written = result.created + result.updated
        self.message_user(
            request,
            f'{len(written)} skill(s) gravada(s) em arquivo; {len(result.unchanged)} sem mudança.',
            messages.SUCCESS,
        )
