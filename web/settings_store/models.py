from django.conf import settings
from django.db import models


class Setting(models.Model):
    """
    Valor salvo pela tela de configurações. Vence o `.env`; apagar o registro volta ao `.env`.
    Segredos ficam criptografados em `value` (veja `crypto.py`).
    """

    key = models.CharField('chave', max_length=64, unique=True)
    value = models.TextField('valor', blank=True)
    is_secret = models.BooleanField('segredo', default=False)
    updated_at = models.DateTimeField('atualizado em', auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   verbose_name='atualizado por')

    class Meta:
        verbose_name = 'configuração'
        verbose_name_plural = 'configurações'
        ordering = ['key']

    def __str__(self) -> str:
        return self.key
