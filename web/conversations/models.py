import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Conversation(models.Model):
    """Uma conversa do usuário com o agente. Espelha a tabela `conversations` do bot."""

    class Channel(models.TextChoices):
        TELEGRAM = 'telegram', 'Telegram'
        WEB = 'web', 'Web'

    id = models.CharField(primary_key=True, max_length=36, default=uuid.uuid4, editable=False)
    # No Telegram é o ID numérico do usuário; na web, "web:<id do usuário Django>".
    user_id = models.CharField('usuário', max_length=64, db_index=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='conversations', verbose_name='dono (web)',
    )
    channel = models.CharField('canal', max_length=16, choices=Channel.choices, default=Channel.TELEGRAM)
    title = models.CharField('título', max_length=120, blank=True)
    provider = models.CharField('provedor de LLM', max_length=64)
    # A conversa "atual" do usuário, como no bot: "nova conversa" desativa as anteriores.
    is_active = models.BooleanField('ativa', default=True)
    created_at = models.DateTimeField('criada em', default=timezone.now)
    updated_at = models.DateTimeField('atualizada em', default=timezone.now)

    class Meta:
        verbose_name = 'conversa'
        verbose_name_plural = 'conversas'
        ordering = ['-updated_at']
        indexes = [models.Index(fields=['user_id', 'is_active'])]

    def __str__(self) -> str:
        return self.title or f'{self.user_id} · {self.created_at:%d/%m/%Y %H:%M}'


class Message(models.Model):
    """Uma mensagem de uma conversa. Espelha a tabela `messages` do bot."""

    class Role(models.TextChoices):
        USER = 'user', 'usuário'
        ASSISTANT = 'assistant', 'assistente'
        SYSTEM = 'system', 'sistema'
        TOOL = 'tool', 'ferramenta'

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name='messages', verbose_name='conversa'
    )
    role = models.CharField('papel', max_length=16, choices=Role.choices)
    content = models.TextField('conteúdo')
    metadata = models.JSONField('metadados', null=True, blank=True)
    created_at = models.DateTimeField('criada em', default=timezone.now)

    class Meta:
        verbose_name = 'mensagem'
        verbose_name_plural = 'mensagens'
        ordering = ['id']

    def __str__(self) -> str:
        return f'{self.get_role_display()}: {self.content[:60]}'

    @property
    def skill_name(self) -> str | None:
        return (self.metadata or {}).get('skill')
