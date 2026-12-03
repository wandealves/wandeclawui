import asyncio
import logging

from django.core.management.base import BaseCommand, CommandError
from asgiref.sync import sync_to_async
from telegram import Update

from core.maintenance import DAY_S, run_maintenance
from settings_store.store import effective_env

from telegram_bot.bot import TelegramBot
from telegram_bot.pipeline import status_report

logger = logging.getLogger('wandeclaw.telegram')


def parse_ids(raw: str) -> set[int]:
    ids = set()
    for item in raw.split(','):
        item = item.strip()
        if item:
            try:
                ids.add(int(item))
            except ValueError:
                raise CommandError(f'ID inválido em TELEGRAM_ALLOWED_USER_IDS: "{item}"') from None
    return ids


class Command(BaseCommand):
    help = 'Roda o bot do Telegram (long polling) usando o agente, a memória e as skills do Django.'

    def handle(self, *args, **options):
        env = effective_env()
        token = (env.get('TELEGRAM_BOT_TOKEN') or '').strip()
        if not token:
            raise CommandError('Defina o token do bot em Configurações (web) ou TELEGRAM_BOT_TOKEN no .env.')
        allowed = parse_ids(env.get('TELEGRAM_ALLOWED_USER_IDS', ''))
        if not allowed:
            raise CommandError('Defina os IDs autorizados em Configurações (web) ou TELEGRAM_ALLOWED_USER_IDS no '
                               '.env: sem whitelist o bot não atende ninguém.')

        self.stdout.write(status_report())
        self.stdout.write(self.style.WARNING(
            'Não rode o bot em Node ao mesmo tempo: o Telegram entrega cada mensagem a um só processo.'))
        # A whitelist é relida da configuração a cada poucos segundos: mudar pela web vale sem reiniciar.
        app = TelegramBot().build(token)

        async def maintenance_loop():
            # Backup diário e VACUUM quando compensa, como no bot em Node.
            while True:
                await sync_to_async(run_maintenance, thread_sensitive=False)()
                await asyncio.sleep(DAY_S)

        async def announce(application):
            me = await application.bot.get_me()
            self.stdout.write(self.style.SUCCESS(f'🤖 @{me.username} online (Ctrl+C para parar)'))
            application.create_task(maintenance_loop())

        app.post_init = announce
        app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])
