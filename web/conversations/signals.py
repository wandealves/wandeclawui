from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Message


@receiver(post_delete, sender=Message)
def remove_reply_audio(sender, instance: Message, **kwargs):
    """Apagar a mensagem (ou a conversa inteira) apaga também o MP3 da resposta falada."""
    if (instance.metadata or {}).get('audio'):
        from .services import audio_path

        path = audio_path(instance)
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass
