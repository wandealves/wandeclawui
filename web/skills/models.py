from django.core.validators import RegexValidator
from django.db import models

from agent.skills import SKILL_NAME, SkillMetadata


class SkillQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class Skill(models.Model):
    """
    Uma skill do agente. Pode vir de `.agents/skills/<pasta>/SKILL.md` (comando `sync_skills`) ou ser
    criada no admin; `sync_skills --export` grava as do banco de volta nos arquivos para o bot em Node.
    """

    name = models.CharField(
        'nome', max_length=64, unique=True,
        validators=[RegexValidator(SKILL_NAME, 'Use letras minúsculas, números, "-" ou "_" (ex.: minha-skill).')],
    )
    description = models.TextField(
        'descrição', help_text='Quando usar esta skill. É o único texto que o roteador enxerga.'
    )
    content = models.TextField('instruções', blank=True, help_text='Injetadas no prompt quando a skill é escolhida.')
    is_active = models.BooleanField('ativa', default=True)
    folder = models.CharField(
        'pasta', max_length=128, blank=True, help_text='Pasta em .agents/skills. Vazio usa o nome da skill.'
    )
    created_at = models.DateTimeField('criada em', auto_now_add=True)
    updated_at = models.DateTimeField('atualizada em', auto_now=True)

    objects = SkillQuerySet.as_manager()

    class Meta:
        verbose_name = 'skill'
        verbose_name_plural = 'skills'
        ordering = ['name']

    def __str__(self) -> str:
        return self.name

    def to_metadata(self) -> SkillMetadata:
        return SkillMetadata(name=self.name, description=self.description, content=self.content)


class DatabaseSkillSource:
    """Catálogo de skills do agente web: as skills ativas do banco, relidas a cada mensagem."""

    def load_all(self) -> list[SkillMetadata]:
        return [skill.to_metadata() for skill in Skill.objects.active()]
