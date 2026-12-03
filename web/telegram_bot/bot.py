"""
Bot do Telegram (long polling) com python-telegram-bot. Os handlers são assíncronos e chamam o
`pipeline` (Django síncrono) numa thread, para um áudio ou um LLM lento não travar as outras mensagens.
"""

import asyncio
import contextlib
import logging
import re
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

from asgiref.sync import sync_to_async
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ChatAction
from telegram.error import Forbidden, TelegramError
from telegram.ext import (Application, ApplicationBuilder, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

from conversations.files import extract_files
from linkedin.client import MAX_POST_LENGTH, is_configured
from linkedin.models import LinkedInDraft
from media.speech import to_ogg_opus

from . import pipeline

logger = logging.getLogger('wandeclaw.telegram')

CHAT_ACTION_INTERVAL_S = 4.5
# Margem abaixo do limite de 4096 caracteres por mensagem do Telegram.
CHUNK_LIMIT = 4000
# Limite da Bot API para download de arquivos.
DOWNLOAD_LIMIT = 20 * 1024 * 1024
CALLBACK = re.compile(r'^li:(pub|del):(\d+)$')

MESSAGES = {
    'start': ('Olá! Estou online. Mande texto, áudio, PDF ou .md.\n\n/novo — inicia uma nova conversa\n'
              '/skills — lista as skills instaladas\n/status — provedores e dependências'),
    'new': '🧹 Nova conversa iniciada. O histórico anterior continua salvo, mas fora do contexto.',
    'unsupported': '⚠️ No momento, só consigo processar texto estruturado (.md), áudio e PDF.',
    'download_failed': '⚠️ Falha ao baixar arquivo do Telegram. Tente novamente.',
    'audio_too_large': '⚠️ Falha ao processar o áudio: arquivo grande demais ou falha no serviço.',
    'no_tts': '⚠️ Não consegui gerar o áudio, segue em texto:\n\n',
    'not_configured': ('ℹ️ Publicação no LinkedIn não configurada: defina LINKEDIN_ACCESS_TOKEN e '
                       'LINKEDIN_PERSON_URN no .env.'),
    'not_linked': ('ℹ️ Para publicar daqui, vincule seu ID do Telegram a um usuário no admin do Django '
                   '(Telegram → Contas do Telegram).'),
}

run_sync = sync_to_async(lambda fn, *args, **kwargs: fn(*args, **kwargs), thread_sensitive=False)


def split_text(text: str, limit: int = CHUNK_LIMIT) -> list[str]:
    """Corta em parágrafo, depois linha, depois espaço; no meio de palavra só se não houver jeito."""
    chunks, rest = [], text.strip()
    while len(rest) > limit:
        window = rest[:limit]
        cut = window.rfind('\n\n')
        if cut < limit * 0.5:
            cut = window.rfind('\n')
        if cut < limit * 0.5:
            cut = window.rfind(' ')
        if cut <= 0:
            cut = limit
        chunks.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        chunks.append(rest)
    return chunks


def draft_keyboard(draft_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton('✅ Publicar', callback_data=f'li:pub:{draft_id}'),
                                  InlineKeyboardButton('❌ Cancelar', callback_data=f'li:del:{draft_id}')]])


WHITELIST_CACHE_S = 10


def parse_ids(raw: str) -> set[int]:
    """IDs numéricos separados por vírgula. Itens inválidos são ignorados."""
    ids = set()
    for item in (raw or '').split(','):
        item = item.strip()
        if item.lstrip('-').isdigit():
            ids.add(int(item))
    return ids


def load_whitelist() -> set[int]:
    from django.db import close_old_connections

    from settings_store.store import effective_env

    try:
        return parse_ids(effective_env().get('TELEGRAM_ALLOWED_USER_IDS', ''))
    finally:
        close_old_connections()


class TelegramBot:
    def __init__(self, allowed_user_ids: set[int] | None = None):
        # Com IDs fixos (testes), a whitelist não muda. Sem eles, é relida da configuração (web ou .env).
        self.fixed_ids = allowed_user_ids
        self._cached_ids: set[int] = set()
        self._cached_at = float('-inf')

    # ---------- infraestrutura ----------

    async def allowed_ids(self) -> set[int]:
        if self.fixed_ids is not None:
            return self.fixed_ids
        loop = asyncio.get_running_loop()
        if loop.time() - self._cached_at > WHITELIST_CACHE_S:
            self._cached_ids = await run_sync(load_whitelist)
            self._cached_at = loop.time()
        return self._cached_ids

    async def allowed(self, update: Update) -> bool:
        user = update.effective_user
        return user is not None and user.id in await self.allowed_ids()

    @contextlib.asynccontextmanager
    async def chat_action(self, message: Message, action: str = ChatAction.TYPING):
        """Mantém o "digitando..." / "gravando áudio..." enquanto o bloco roda."""
        async def loop():
            while True:
                with contextlib.suppress(TelegramError):
                    await message.chat.send_action(action)
                await asyncio.sleep(CHAT_ACTION_INTERVAL_S)

        task = asyncio.create_task(loop())
        try:
            yield
        finally:
            task.cancel()

    def guarded(self, handler: Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[None]]):
        """Whitelist antes de tudo (quem não está nela é ignorado) e nenhum erro derruba o bot."""
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
            if not await self.allowed(update):
                return
            try:
                await handler(update, context)
            except Forbidden:
                logger.warning('Mensagem abandonada: o usuário bloqueou o bot.')
            except Exception:
                logger.exception('Erro ao processar o update %s', update.update_id)
        return wrapper

    def build(self, token: str) -> Application:
        app = ApplicationBuilder().token(token).concurrent_updates(True).build()
        app.add_handler(CommandHandler('start', self.guarded(self.on_start)))
        app.add_handler(CommandHandler('novo', self.guarded(self.on_new)))
        app.add_handler(CommandHandler('skills', self.guarded(self.on_skills)))
        app.add_handler(CommandHandler('status', self.guarded(self.on_status)))
        app.add_handler(CallbackQueryHandler(self.guarded(self.on_draft_button), pattern=CALLBACK))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.guarded(self.on_text)))
        app.add_handler(MessageHandler(filters.Document.ALL, self.guarded(self.on_document)))
        app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, self.guarded(self.on_audio)))
        app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, self.guarded(self.on_unsupported)))
        return app

    # ---------- comandos ----------

    async def on_start(self, update: Update, context):
        await update.effective_message.reply_text(MESSAGES['start'])

    async def on_new(self, update: Update, context):
        await run_sync(pipeline.start_new_conversation, update.effective_user.id)
        await update.effective_message.reply_text(MESSAGES['new'])

    async def on_skills(self, update: Update, context):
        skills = await run_sync(pipeline.list_skills)
        text = ('Skills instaladas:\n\n' + '\n'.join(f'• {s.name} — {s.description}' for s in skills)
                if skills else 'Nenhuma skill ativa. Rode "manage.py sync_skills" ou crie uma no admin.')
        for chunk in split_text(text):
            await update.effective_message.reply_text(chunk)

    async def on_status(self, update: Update, context):
        async with self.chat_action(update.effective_message):
            report = await run_sync(pipeline.status_report)
        await update.effective_message.reply_text(report)

    # ---------- entradas ----------

    async def on_text(self, update: Update, context):
        message = update.effective_message
        text = (message.text or '').replace('\0', '').strip()
        if text:
            await self.process(message, text)

    async def on_document(self, update: Update, context):
        message = update.effective_message
        document = message.document
        if (document.file_size or 0) > DOWNLOAD_LIMIT:
            await message.reply_text('⚠️ Documento muito grande. O Telegram só deixa o bot baixar arquivos de até 20 MB.')
            return
        await self.process_file(message, document, document.file_name or 'documento', document.mime_type)

    async def on_audio(self, update: Update, context):
        message = update.effective_message
        media = message.voice or message.audio
        if (media.file_size or 0) > DOWNLOAD_LIMIT:
            await message.reply_text(MESSAGES['audio_too_large'])
            return
        name = getattr(media, 'file_name', None) or 'voz.ogg'
        await self.process_file(message, media, name, media.mime_type or 'audio/ogg', action=ChatAction.RECORD_VOICE)

    async def on_unsupported(self, update: Update, context):
        await update.effective_message.reply_text(MESSAGES['unsupported'])

    async def process_file(self, message: Message, media, name: str, mime_type: str | None,
                           action: str = ChatAction.TYPING):
        """Baixa o anexo para um diretório temporário, processa e sempre apaga o arquivo."""
        caption = (message.caption or '').replace('\0', '').strip()
        with tempfile.TemporaryDirectory(prefix='wandeclaw-tg-') as work_dir:
            path = Path(work_dir) / (Path(name).name or 'arquivo')
            async with self.chat_action(message, action):
                try:
                    telegram_file = await media.get_file()
                    await telegram_file.download_to_drive(path)
                except TelegramError:
                    logger.exception('Falha ao baixar o arquivo "%s"', name)
                    await message.reply_text(MESSAGES['download_failed'])
                    return
                reply = await run_sync(pipeline.handle_input, message.from_user.id, caption, path, name, mime_type)
        await self.send_reply(message, reply)

    async def process(self, message: Message, text: str):
        async with self.chat_action(message):
            reply = await run_sync(pipeline.handle_input, message.from_user.id, text)
        await self.send_reply(message, reply)

    # ---------- saída ----------

    async def send_text(self, message: Message, text: str, **kwargs):
        chunks = split_text(text)
        for index, chunk in enumerate(chunks):
            # Botões, se houver, vão na última parte.
            await message.reply_text(chunk, **(kwargs if index == len(chunks) - 1 else {}))

    async def send_reply(self, message: Message, reply: pipeline.BotReply):
        if reply.is_error:
            await message.reply_text(f'⚠️ {reply.text}' if reply.is_notice else f'⚠️ Erro: {reply.text}')
            return

        files, text = extract_files(reply.text)
        if text:
            if reply.audio_file and await self.send_voice(message, reply.audio_file):
                pass
            elif reply.wants_audio:
                await self.send_text(message, MESSAGES['no_tts'] + text)
            else:
                await self.send_text(message, text)
        for file in files:
            await message.reply_document(file.content.encode('utf-8'), filename=file.name)

        # Rascunhos saem em mensagem própria, com botões, mesmo quando a resposta é em voz.
        configured = await run_sync(is_configured)
        for draft in reply.drafts:
            await self.send_draft(message, draft, configured)
        for post in reply.loose_posts:
            await self.send_text(message, post)
            await message.reply_text(MESSAGES['not_linked'] if configured else MESSAGES['not_configured'])

    async def send_voice(self, message: Message, mp3: Path) -> bool:
        with tempfile.TemporaryDirectory(prefix='wandeclaw-tg-voz-') as work_dir:
            ogg = Path(work_dir) / 'resposta.ogg'
            try:
                await message.chat.send_action(ChatAction.RECORD_VOICE)
                ffmpeg = (await run_sync(pipeline.load_media_config)).ffmpeg_path
                await run_sync(to_ogg_opus, ffmpeg, mp3, ogg)
                with ogg.open('rb') as voice:
                    await message.reply_voice(voice, filename='resposta.ogg')
                return True
            except Forbidden:
                raise
            except Exception:
                logger.exception('Falha ao gerar/enviar o áudio; enviando como texto')
                return False

    async def send_draft(self, message: Message, draft: LinkedInDraft, configured: bool):
        if configured and len(draft.text) <= MAX_POST_LENGTH:
            await self.send_text(message, draft.text, reply_markup=draft_keyboard(draft.pk))
            return
        await self.send_text(message, draft.text)
        await message.reply_text(
            MESSAGES['not_configured'] if not configured else
            f'⚠️ O post tem {len(draft.text)} caracteres e o limite é {MAX_POST_LENGTH}. '
            'Peça uma versão mais curta ou edite em Posts do LinkedIn, na web.')

    # ---------- botões do LinkedIn ----------

    async def on_draft_button(self, update: Update, context):
        query = update.callback_query
        action, draft_id = CALLBACK.match(query.data or '').groups()
        draft_id = int(draft_id)
        if action == 'pub':
            await query.answer('Publicando...')
        with contextlib.suppress(TelegramError):
            await query.edit_message_reply_markup(None)

        draft, notice = await run_sync(pipeline.draft_action, query.from_user.id, action, draft_id)
        if action == 'del':
            if draft is not None and draft.status == LinkedInDraft.Status.CANCELED:
                await query.answer('Rascunho cancelado.')
            else:
                await query.answer(notice or 'Rascunho já processado.')
            return
        if draft is None:
            await query.message.reply_text(notice)
            return
        if draft.status == LinkedInDraft.Status.PUBLISHED:
            await query.message.reply_text(
                f'✅ Publicado no LinkedIn: {draft.post_url}' if draft.post_url else '✅ Publicado no LinkedIn.')
            return
        if draft.status == LinkedInDraft.Status.PENDING:
            # Recusa explícita: nada foi publicado, então os botões voltam.
            with contextlib.suppress(TelegramError):
                await query.edit_message_reply_markup(draft_keyboard(draft.pk))
        await query.message.reply_text(f'⚠️ {notice}' if notice else 'Rascunho já processado.')
