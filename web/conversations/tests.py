import sqlite3
from io import StringIO
import tempfile
from pathlib import Path

from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from agent.loop import ToolObservation
from agent.service import AgentReply
from conversations.files import extract_files, safe_name
from conversations.memory import add_message, context_window, start_web_conversation
from conversations.models import Conversation, Message

SCHEMA = """
CREATE TABLE conversations (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, provider TEXT NOT NULL,
  is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL,
  role TEXT NOT NULL, content TEXT NOT NULL, metadata TEXT, created_at TEXT NOT NULL);
"""


class ImportWandeclawDbTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / 'bot.db'
        db = sqlite3.connect(self.db_path)
        db.executescript(SCHEMA)
        db.execute("INSERT INTO conversations VALUES ('c1', '42', 'gemini', 1, '2026-10-23 16:26:05', '2026-10-23 16:30:00')")
        db.execute("INSERT INTO messages VALUES (1, 'c1', 'user', 'oi', NULL, '2026-10-23 16:26:05')")
        db.execute("""INSERT INTO messages VALUES (2, 'c1', 'assistant', 'olá!', '{"requires_audio_reply": true}', '2026-10-23 16:26:09')""")
        db.execute("INSERT INTO messages VALUES (3, 'orfa', 'user', 'perdida', NULL, '2026-10-23 16:27:00')")
        db.commit()
        db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_importa_conversas_e_mensagens(self):
        call_command('import_wandeclaw_db', path=str(self.db_path), stdout=StringIO())

        conversation = Conversation.objects.get(id='c1')
        self.assertEqual(conversation.provider, 'gemini')
        self.assertTrue(conversation.is_active)
        self.assertEqual(conversation.created_at.isoformat(), '2026-10-23T16:26:05+00:00')
        self.assertEqual(list(conversation.messages.values_list('role', flat=True)), ['user', 'assistant'])
        self.assertEqual(Message.objects.get(id=2).metadata, {'requires_audio_reply': True})
        self.assertFalse(Message.objects.filter(id=3).exists())

    def test_reimportar_nao_duplica(self):
        for _ in range(2):
            call_command('import_wandeclaw_db', path=str(self.db_path), stdout=StringIO())
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 2)


class FilesTests(SimpleTestCase):
    def test_extrai_blocos_de_arquivo_e_limpa_o_texto(self):
        files, text = extract_files('Segue:\n\n<arquivo nome="../prd final">\n# PRD\n</arquivo>\n\n\nFim.')
        self.assertEqual([(f.name, f.content) for f in files], [('prd_final.md', '# PRD')])
        self.assertEqual(text, 'Segue:\n\nFim.')

    def test_nome_seguro(self):
        self.assertEqual(safe_name('..\\..\\x.txt'), 'x.txt')
        self.assertEqual(safe_name('...'), 'documento.md')


class MemoryTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('ana', password='x')
        self.conversation = start_web_conversation(self.user, 'gemini')

    def test_nova_conversa_desativa_as_anteriores(self):
        other = start_web_conversation(self.user, 'gemini')
        self.conversation.refresh_from_db()
        self.assertFalse(self.conversation.is_active)
        self.assertTrue(other.is_active)
        self.assertEqual(other.user_id, f'web:{self.user.pk}')

    def test_janela_comeca_pelo_usuario_e_ignora_ferramentas(self):
        for role, text in [('user', 'um'), ('assistant', 'dois'), ('tool', 'obs'), ('user', 'tres'), ('assistant', 'quatro')]:
            add_message(self.conversation, role, text)
        window = context_window(self.conversation, 3)
        self.assertEqual([(m.role, m.content) for m in window], [('user', 'tres'), ('assistant', 'quatro')])
        self.assertEqual(self.conversation.title, 'um')

    def test_titulo_e_conteudo_sao_limitados(self):
        add_message(self.conversation, 'user', 'palavra ' * 50 + '\0')
        self.assertTrue(self.conversation.title.endswith('…'))
        self.assertLessEqual(len(self.conversation.title), 61)
        self.assertNotIn('\0', self.conversation.messages.get().content)


class FakeService:
    """Responde com a skill "tradutor" e registra uma observação de ferramenta."""

    def __init__(self, reply=None):
        self.reply_value = reply or AgentReply(text='Hello <b>team</b>\n<arquivo nome="a.md">\n# A\n</arquivo>',
                                               skill_name='tradutor')
        self.histories = []
        self.previous_skills = []

    def reply(self, history, audio_reply=False, on_observation=None, previous_skill=None):
        self.histories.append(history)
        self.previous_skills.append(previous_skill)
        if on_observation and not self.reply_value.is_error:
            on_observation(ToolObservation('c1', 'get_current_datetime', '{}', '{"iso": "x"}'))
        return self.reply_value


class ChatViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('ana', password='senha-forte')
        self.client.force_login(self.user)
        self.service = FakeService()
        patcher = mock.patch('conversations.services.build_agent_service', return_value=self.service)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_exige_login(self):
        self.client.logout()
        response = self.client.get(reverse('chat:home'))
        self.assertRedirects(response, f"{reverse('login')}?next=/")

    def test_fluxo_completo_de_uma_mensagem(self):
        response = self.client.post(reverse('chat:send_new'), {'text': 'traduz: olá equipe'}, HTTP_HX_REQUEST='true')
        conversation = Conversation.objects.get(owner=self.user)
        self.assertEqual(response['HX-Push-Url'], reverse('chat:detail', args=[conversation.pk]))
        self.assertContains(response, 'traduz: olá equipe')
        self.assertContains(response, reverse('chat:respond', args=[conversation.pk]))
        self.assertContains(response, 'hx-swap-oob')

        response = self.client.post(reverse('chat:respond', args=[conversation.pk]))
        self.assertContains(response, 'tradutor')
        self.assertContains(response, 'Hello &lt;b&gt;team&lt;/b&gt;')
        self.assertContains(response, 'a.md')
        self.assertEqual(self.service.histories[0][-1].content, 'traduz: olá equipe')
        roles = list(conversation.messages.values_list('role', flat=True))
        self.assertEqual(roles, ['user', 'tool', 'assistant'])
        self.assertEqual(conversation.messages.last().metadata, {'skill': 'tradutor'})

        # Segundo clique não chama o agente de novo.
        self.client.post(reverse('chat:respond', args=[conversation.pk]))
        self.assertEqual(len(self.service.histories), 1)
        self.assertEqual(self.service.previous_skills, [None])

        # Na mensagem seguinte, a skill da resposta anterior vai junto para o roteador.
        self.client.post(reverse('chat:send', args=[conversation.pk]), {'text': 'agora em espanhol'})
        self.client.post(reverse('chat:respond', args=[conversation.pk]))
        self.assertEqual(self.service.previous_skills, [None, 'tradutor'])

        assistant = conversation.messages.last()
        download = self.client.get(reverse('chat:file', args=[conversation.pk, assistant.pk, 0]))
        self.assertEqual(download.content.decode(), '# A')
        self.assertIn('filename="a.md"', download['Content-Disposition'])
        self.assertEqual(self.client.get(reverse('chat:file', args=[conversation.pk, assistant.pk, 1])).status_code, 404)

        page = self.client.get(reverse('chat:detail', args=[conversation.pk]))
        self.assertContains(page, 'get_current_datetime')
        self.assertNotContains(page, 'ainda não tem resposta')

    def test_erro_nao_e_gravado_e_permite_tentar_de_novo(self):
        self.service.reply_value = AgentReply(text='API Provider x falhou.', is_error=True)
        conversation = start_web_conversation(self.user, 'gemini')
        add_message(conversation, 'user', 'oi')

        response = self.client.post(reverse('chat:respond', args=[conversation.pk]))
        self.assertContains(response, 'API Provider x falhou.')
        self.assertContains(response, 'Tentar de novo')
        self.assertEqual(conversation.messages.count(), 1)
        self.assertContains(self.client.get(reverse('chat:detail', args=[conversation.pk])), 'ainda não tem resposta')

    def test_mensagem_vazia_e_conversa_de_outro_usuario(self):
        self.assertEqual(self.client.post(reverse('chat:send_new'), {'text': '  '}).status_code, 204)
        other = get_user_model().objects.create_user('bia', password='x')
        conversation = start_web_conversation(other, 'gemini')
        self.assertEqual(self.client.get(reverse('chat:detail', args=[conversation.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('chat:respond', args=[conversation.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('chat:delete', args=[conversation.pk])).status_code, 404)

    def test_excluir_conversa(self):
        conversation = start_web_conversation(self.user, 'gemini')
        response = self.client.post(reverse('chat:delete', args=[conversation.pk]))
        self.assertRedirects(response, reverse('chat:home'))
        self.assertFalse(Conversation.objects.exists())


TMP_MEDIA = tempfile.mkdtemp()
SAMPLE_PDF = Path(__file__).resolve().parents[2] / 'harness' / 'tests' / 'fixtures' / 'sample.pdf'


class FakeSpeech:
    def __init__(self, transcript):
        self.transcript = transcript
        self.paths = []

    def transcribe(self, path):
        self.paths.append(path)
        assert path.is_file()
        return self.transcript


class FakeTts:
    def __init__(self, fail=False):
        self.fail = fail
        self.texts = []

    def synthesize(self, text):
        self.texts.append(text)
        if self.fail:
            raise RuntimeError('403')
        return b'ID3-mp3'


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class MediaChatTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('ana', password='x')
        self.client.force_login(self.user)
        self.service = FakeService(AgentReply(text='Resposta falada.\n<arquivo nome="r.md">\n# R\n</arquivo>'))
        self.speech = FakeSpeech('qual é a capital da França')
        self.tts = FakeTts()
        for target, value in [('conversations.services.build_agent_service', self.service),
                              ('conversations.inputs.create_speech_to_text', self.speech),
                              ('conversations.services.create_text_to_speech', self.tts)]:
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def send(self, **data):
        return self.client.post(reverse('chat:send_new'), data)

    def test_pdf_vira_mensagem_com_documento(self):
        response = self.send(text='resume isso', file=SimpleUploadedFile('artigo.pdf', SAMPLE_PDF.read_bytes(),
                                                                       'application/pdf'))
        message = Message.objects.get()
        self.assertEqual(message.content, 'resume isso\n\n<documento nome="artigo.pdf">\nOla PDF de teste\n</documento>')
        self.assertEqual(message.metadata['document'], {'name': 'artigo.pdf', 'kind': 'pdf', 'chars': 16})
        self.assertContains(response, 'artigo.pdf')
        self.assertContains(response, '16 caracteres extraídos')
        self.assertNotIn('requires_audio_reply', message.metadata)

    def test_arquivo_nao_suportado_nao_cria_conversa(self):
        response = self.send(file=SimpleUploadedFile('planilha.xlsx', b'x', 'application/vnd.ms-excel'))
        self.assertContains(response, 'só consigo processar')
        self.assertFalse(Conversation.objects.exists())

    def test_pdf_grande_demais(self):
        with mock.patch.dict('os.environ', {'MAX_DOCUMENT_MB': '1'}):
            response = self.send(file=SimpleUploadedFile('a.md', b'x' * (1024 * 1024 + 1), 'text/markdown'))
        self.assertContains(response, 'limite para extração de texto é 1 MB')

    def test_audio_transcrito_pede_resposta_em_voz(self):
        response = self.send(file=SimpleUploadedFile('gravacao.webm', b'webm', 'audio/webm'))
        message = Message.objects.get()
        self.assertEqual(message.content, 'qual é a capital da França')
        self.assertTrue(message.metadata['requires_audio_reply'])
        self.assertEqual(self.speech.paths[0].suffix, '.webm')
        self.assertFalse(self.speech.paths[0].exists())
        self.assertContains(response, 'áudio transcrito')
        self.assertContains(response, 'gravando a resposta')

        conversation = message.conversation
        response = self.client.post(reverse('chat:respond', args=[conversation.pk]))
        reply = conversation.messages.get(role='assistant')
        self.assertTrue(reply.metadata['audio'])
        self.assertEqual(self.tts.texts, ['Resposta falada.'])
        self.assertContains(response, reverse('chat:audio', args=[conversation.pk, reply.pk]))
        self.assertContains(response, 'autoplay')

        audio = self.client.get(reverse('chat:audio', args=[conversation.pk, reply.pk]))
        self.assertEqual(audio['Content-Type'], 'audio/mpeg')
        self.assertEqual(b''.join(audio.streaming_content), b'ID3-mp3')

        mp3 = Path(TMP_MEDIA) / 'tts' / conversation.pk / f'{reply.pk}.mp3'
        self.assertTrue(mp3.exists())
        self.client.post(reverse('chat:delete', args=[conversation.pk]))
        self.assertFalse(mp3.exists())

    def test_legenda_recusando_audio_e_falha_do_tts(self):
        self.send(text='responde sem áudio', file=SimpleUploadedFile('a.ogg', b'ogg', 'audio/ogg'))
        message = Message.objects.get()
        self.assertEqual(message.content, 'responde sem áudio\n\nqual é a capital da França')
        self.assertNotIn('requires_audio_reply', message.metadata)

        self.tts.fail = True
        conversation = start_web_conversation(self.user, 'gemini')
        add_message(conversation, 'user', 'me responde em áudio: oi', {'requires_audio_reply': True})
        with self.assertLogs('wandeclaw.web', 'ERROR'):
            response = self.client.post(reverse('chat:respond', args=[conversation.pk]))
        self.assertContains(response, 'Resposta falada.')
        self.assertNotContains(response, '<audio')

    def test_audio_vazio_e_whisper_indisponivel(self):
        self.speech.transcript = '   '
        self.assertContains(self.send(file=SimpleUploadedFile('a.ogg', b'o', 'audio/ogg')), 'Áudio vazio')
        with mock.patch('conversations.inputs.create_speech_to_text', side_effect=ValueError('x')):
            with self.assertLogs('wandeclaw.web', 'ERROR'):
                response = self.send(file=SimpleUploadedFile('a.ogg', b'o', 'audio/ogg'))
        self.assertContains(response, 'Whisper local')
        self.assertFalse(Conversation.objects.exists())

    def test_audio_de_outro_usuario_nao_e_servido(self):
        other = get_user_model().objects.create_user('bia', password='x')
        conversation = start_web_conversation(other, 'gemini')
        reply = add_message(conversation, 'assistant', 'oi', {'audio': True})
        self.assertEqual(self.client.get(reverse('chat:audio', args=[conversation.pk, reply.pk])).status_code, 404)
