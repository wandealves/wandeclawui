from django.conf import settings
from django.db import models, transaction


class TelegramAccount(models.Model):
    """
    Liga um usuário do Telegram a um usuário do Django. Com o vínculo, as conversas do Telegram aparecem
    no chat web e os rascunhos do LinkedIn ganham dono (e os botões Publicar e Cancelar).
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='telegram_account',
                                verbose_name='usuário')
    telegram_id = models.BigIntegerField('ID do Telegram', unique=True,
                                         help_text='ID numérico, o mesmo de TELEGRAM_ALLOWED_USER_IDS.')
    created_at = models.DateTimeField('criado em', auto_now_add=True)

    class Meta:
        verbose_name = 'conta do Telegram'
        verbose_name_plural = 'contas do Telegram'

    def __str__(self) -> str:
        return f'{self.telegram_id} → {self.user}'

    def save(self, *args, **kwargs):
        from conversations.models import Conversation

        with transaction.atomic():
            super().save(*args, **kwargs)
            # Conversas antigas desse ID (inclusive as importadas do bot em Node) passam a ser do usuário.
            Conversation.objects.filter(channel=Conversation.Channel.TELEGRAM, user_id=str(self.telegram_id),
                                        owner__isnull=True).update(owner=self.user)
