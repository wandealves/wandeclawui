from django.conf import settings
from django.db import models

from .client import MAX_POST_LENGTH


class LinkedInDraft(models.Model):
    """
    Um post escrito pelo agente (bloco `<linkedin-post>`) aguardando a decisão do usuário. Nada é
    publicado sem o clique em Publicar, e o texto publicado é exatamente o que aparece na tela.
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'rascunho'
        PUBLISHING = 'publishing', 'publicando'
        PUBLISHED = 'published', 'publicado'
        CANCELED = 'canceled', 'cancelado'
        # Timeout, rede ou 5xx: o post pode ter saído. Só volta a rascunho por decisão do usuário.
        UNKNOWN = 'unknown', 'incerto'

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='linkedin_drafts',
                              verbose_name='dono')
    # O histórico de posts continua existindo mesmo que a conversa seja excluída.
    message = models.ForeignKey('conversations.Message', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='linkedin_drafts', verbose_name='mensagem de origem')
    text = models.TextField('texto')
    status = models.CharField('situação', max_length=16, choices=Status.choices, default=Status.PENDING)
    post_url = models.URLField('link do post', blank=True)
    error = models.TextField('último aviso', blank=True)
    created_at = models.DateTimeField('criado em', auto_now_add=True)
    updated_at = models.DateTimeField('atualizado em', auto_now=True)
    published_at = models.DateTimeField('publicado em', null=True, blank=True)

    class Meta:
        verbose_name = 'rascunho do LinkedIn'
        verbose_name_plural = 'rascunhos do LinkedIn'
        ordering = ['-created_at', '-id']

    def __str__(self) -> str:
        return f'{self.get_status_display()}: {self.text[:60]}'

    @property
    def too_long(self) -> bool:
        return len(self.text) > MAX_POST_LENGTH

    @property
    def is_pending(self) -> bool:
        return self.status == self.Status.PENDING
