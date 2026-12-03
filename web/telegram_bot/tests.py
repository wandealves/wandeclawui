import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from agent.service import AgentReply
from conversations.memory import add_message
from conversations.models import Conversation, Message
from linkedin.models import LinkedInDraft
from media.speech import to_speech

from . import pipeline
from .bot import TelegramBot, split_text
from .management.commands.telegram_bot import parse_ids
from .models import TelegramAccount

TG_ID = 4242
CREDENTIALS = {'LINKEDIN_ACCESS_TOKEN': 'tok', 'LINKEDIN_PERSON_URN': 'urn:li:person:abc'}


class FakeService:
    def __init__(self, text='Olá!', is_error=False):
        self.reply_value = AgentReply(text=text, is_error=is_error)
        self.histories = []

    def reply(self, history, audio_reply=False, on_observation=None, previous_skill=None):
        self.histories.append(history)
        return self.reply_value


def patch_agent(test, service):
    patcher = mock.patch('conversations.services.build_agent_service', return_value=service)
    patcher.start()
    test.addCleanup(patcher.stop)


class HelpersTests(SimpleTestCase):
    def test_split_text_prefere_paragrafos(self):
        text = ('a' * 30 + '\n\n') * 5
        chunks = split_text(text, limit=70)
        self.assertTrue(all(len(chunk) <= 70 for chunk in chunks))
        self.assertEqual(''.join(chunks).replace('\n', ''), 'a' * 150)
        self.assertEqual(split_text('x' * 10, limit=4), ['xxxx', 'xxxx', 'xx'])

    def test_to_speech_remove_markdown(self):
        self.assertEqual(to_speech('# Título\n\n**Negrito** e [link](http://x.com)\n- item\n\n```\ncode\n```'),
                         'Título\nNegrito e link\nitem')

    def test_whitelist_do_env(self):
        self.assertEqual(parse_ids(' 1, 22 ,,'), {1, 22})
        with self.assertRaises(Exception):
            parse_ids('abc')


class PipelineTests(TestCase):
    def setUp(self):
        self.service = FakeService()
        patch_agent(self, self.service)

    def test_conversa_ativa_e_novo(self):
        reply = pipeline.handle_input(TG_ID, 'oi')
        self.assertEqual((reply.text, reply.is_error), ('Olá!', False))
        first = Conversation.objects.get()
        self.assertEqual((first.channel, first.user_id, first.owner), ('telegram', str(TG_ID), None))

        pipeline.handle_input(TG_ID, 'tudo bem?')
        self.assertEqual([m.content for m in self.service.histories[-1]], ['oi', 'Olá!', 'tudo bem?'])

        pipeline.start_new_conversation(TG_ID)
        pipeline.handle_input(TG_ID, 'de novo')
        self.assertEqual([m.content for m in self.service.histories[-1]], ['de novo'])
        self.assertEqual(Conversation.objects.filter(is_active=True).count(), 1)

    def test_erro_do_agente_e_aviso_de_entrada(self):
        self.service.reply_value = AgentReply(text='API Provider x falhou.', is_error=True)
        reply = pipeline.handle_input(TG_ID, 'oi')
        self.assertEqual((reply.is_error, reply.is_notice), (True, False))
        self.assertEqual(Message.objects.filter(role='assistant').count(), 0)

        path = Path(self.id().replace('.', '_') + '.xlsx')
        path.write_bytes(b'x')
        self.addCleanup(path.unlink)
        reply = pipeline.handle_input(TG_ID, '', path, 'planilha.xlsx', 'application/vnd.ms-excel')
        self.assertEqual((reply.is_error, reply.is_notice), (True, True))
        self.assertIn('só consigo processar', reply.text)

    def test_vinculo_traz_conversas_antigas_e_cria_rascunhos(self):
        pipeline.handle_input(TG_ID, 'oi')
        user = get_user_model().objects.create_user('ana', password='x')
        TelegramAccount.objects.create(user=user, telegram_id=TG_ID)
        self.assertEqual(Conversation.objects.get().owner, user)

        self.service.reply_value = AgentReply(text='Rascunho:\n<linkedin-post>Meu post</linkedin-post>')
        reply = pipeline.handle_input(TG_ID, 'escreve um post')
        self.assertEqual(reply.text, 'Rascunho:')
        self.assertEqual([d.text for d in reply.drafts], ['Meu post'])
        self.assertEqual(reply.loose_posts, [])

    def test_sem_vinculo_post_fica_sem_dono(self):
        self.service.reply_value = AgentReply(text='<linkedin-post>Meu post</linkedin-post>')
        reply = pipeline.handle_input(TG_ID, 'escreve um post')
        self.assertEqual((reply.drafts, reply.loose_posts), ([], ['Meu post']))
        self.assertFalse(LinkedInDraft.objects.exists())

    def test_botao_so_vale_para_o_dono(self):
        owner = get_user_model().objects.create_user('ana', password='x')
        TelegramAccount.objects.create(user=owner, telegram_id=TG_ID)
        draft = LinkedInDraft.objects.create(owner=owner, text='Post')
        self.assertEqual(pipeline.draft_action(999, 'del', draft.pk)[0], None)
        self.assertEqual(pipeline.draft_action(TG_ID, 'del', draft.pk)[0].status, 'canceled')

    def test_status(self):
        with mock.patch.dict('os.environ', {'LLM_PROVIDER': 'gemini', 'GEMINI_API_KEY': 'x',
                                            'LLM_FALLBACK_PROVIDERS': ''}):
            report = pipeline.status_report()
        self.assertIn('LLM: gemini', report)
        self.assertIn('Skills ativas: 0', report)
        self.assertIn('STT (Whisper)', report)


class FakeChat:
    def __init__(self):
        self.actions = []

    async def send_action(self, action):
        self.actions.append(action)


class FakeMessage:
    def __init__(self, text=None, user_id=TG_ID):
        self.text, self.caption = text, None
        self.from_user = SimpleNamespace(id=user_id)
        self.chat = FakeChat()
        self.sent = []

    async def reply_text(self, text, **kwargs):
        self.sent.append(('text', text, kwargs.get('reply_markup')))

    async def reply_document(self, content, filename):
        self.sent.append(('document', filename, content))

    async def reply_voice(self, voice, filename):
        self.sent.append(('voice', filename, voice.read()))


def update_for(message):
    return SimpleNamespace(effective_user=message.from_user, effective_message=message, update_id=1)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class BotHandlerTests(TransactionTestCase):
    def setUp(self):
        self.bot = TelegramBot({TG_ID})
        self.service = FakeService()
        patch_agent(self, self.service)

    def call(self, handler, message):
        async_to_sync(self.bot.guarded(handler))(update_for(message), None)
        return message.sent

    def test_ignora_quem_nao_esta_na_whitelist(self):
        sent = self.call(self.bot.on_text, FakeMessage('oi', user_id=1))
        self.assertEqual(sent, [])
        self.assertFalse(Conversation.objects.exists())

    def test_texto_arquivos_e_erros(self):
        self.service.reply_value = AgentReply(text='Resumo curto.\n<arquivo nome="prd.md">\n# PRD\n</arquivo>')
        sent = self.call(self.bot.on_text, FakeMessage('cria um prd'))
        self.assertEqual(sent[0][:2], ('text', 'Resumo curto.'))
        self.assertEqual(sent[1], ('document', 'prd.md', b'# PRD'))

        self.service.reply_value = AgentReply(text='API Provider x falhou.', is_error=True)
        self.assertEqual(self.call(self.bot.on_text, FakeMessage('oi'))[0][1], '⚠️ Erro: API Provider x falhou.')

    def test_rascunho_com_botoes_quando_vinculado_e_configurado(self):
        user = get_user_model().objects.create_user('ana', password='x')
        TelegramAccount.objects.create(user=user, telegram_id=TG_ID)
        self.service.reply_value = AgentReply(text='<linkedin-post>Meu post</linkedin-post>')
        with mock.patch.dict('os.environ', CREDENTIALS):
            sent = self.call(self.bot.on_text, FakeMessage('post'))
        draft = LinkedInDraft.objects.get()
        kind, text, markup = sent[0]
        self.assertEqual(text, 'Meu post')
        buttons = [button.callback_data for button in markup.inline_keyboard[0]]
        self.assertEqual(buttons, [f'li:pub:{draft.pk}', f'li:del:{draft.pk}'])

    def test_resposta_em_voz_e_queda_para_texto(self):
        with mock.patch('conversations.services.synthesize_reply', return_value=False):
            sent = self.call(self.bot.on_text, FakeMessage('me responde em áudio: oi'))
        self.assertTrue(sent[0][1].startswith('⚠️ Não consegui gerar o áudio'))

        def fake_synthesize(message, config):
            from conversations.services import audio_path
            path = audio_path(message)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'mp3')
            message.metadata = {**(message.metadata or {}), 'audio': True}
            message.save(update_fields=['metadata'])
            return True

        def fake_ogg(ffmpeg, source, target):
            target.write_bytes(b'OGG:' + source.read_bytes())

        with mock.patch('conversations.services.synthesize_reply', side_effect=fake_synthesize), \
                mock.patch('telegram_bot.bot.to_ogg_opus', side_effect=fake_ogg):
            sent = self.call(self.bot.on_text, FakeMessage('fale comigo'))
        self.assertEqual(sent[0], ('voice', 'resposta.ogg', b'OGG:mp3'))

    def test_comandos(self):
        self.assertIn('/novo', self.call(self.bot.on_start, FakeMessage('/start'))[0][1])
        self.assertIn('Nova conversa', self.call(self.bot.on_new, FakeMessage('/novo'))[0][1])
        self.assertIn('Nenhuma skill', self.call(self.bot.on_skills, FakeMessage('/skills'))[0][1])
