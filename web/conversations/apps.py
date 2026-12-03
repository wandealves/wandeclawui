from django.apps import AppConfig


class ConversationsConfig(AppConfig):
    name = 'conversations'
    verbose_name = 'Conversas'

    def ready(self):
        from . import signals  # noqa: F401
