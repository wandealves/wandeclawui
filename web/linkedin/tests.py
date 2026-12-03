import json
from unittest import mock

import httpx
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from agent.service import AgentReply
from conversations.memory import add_message, start_web_conversation
from conversations.models import Message

from . import services
from .client import LinkedInClient, LinkedInCredentials, LinkedInPublishError, escape_commentary
from .drafts import extract_drafts
from .models import LinkedInDraft

CREDENTIALS = {'LINKEDIN_ACCESS_TOKEN': 'tok', 'LINKEDIN_PERSON_URN': 'urn:li:person:abc'}
Status = LinkedInDraft.Status


def client_returning(handler) -> tuple[LinkedInClient, list[httpx.Request]]:
    calls = []

    def record(request):
        calls.append(request)
        return handler(request)

    credentials = LinkedInCredentials('tok', 'urn:li:person:abc', '202610')
    return LinkedInClient(credentials, httpx.Client(transport=httpx.MockTransport(record))), calls


class DraftParsingTests(SimpleTestCase):
    def test_extrai_varios_rascunhos_e_mantem_o_restante(self):
        drafts, remainder = extract_drafts(
            'Duas opções:\n<linkedin-post>\nPrimeira\n</linkedin-post>\n\n<linkedin-post>Segunda</linkedin-post>\nEscolha uma.')
        self.assertEqual(drafts, ['Primeira', 'Segunda'])
        self.assertEqual(remainder, 'Duas opções:\n\nEscolha uma.')

    def test_bloco_vazio_nao_vira_rascunho(self):
        self.assertEqual(extract_drafts('Oi <linkedin-post>  \n </linkedin-post>'), ([], 'Oi'))


class ClientTests(SimpleTestCase):
    def test_escapa_reservados_e_preserva_hashtags(self):
        self.assertEqual(
            escape_commentary('Teste (ok) *a* _b_ ~c~ [d] {e} <f> g|h a@b.com \\ C# nº #1 # #MinhaTag #ação'),
            'Teste \\(ok\\) \\*a\\* \\_b\\_ \\~c\\~ \\[d\\] \\{e\\} \\<f\\> g\\|h a\\@b.com \\\\ C\\# nº #1 \\# '
            '#MinhaTag #ação')

    def test_publica_com_headers_corpo_e_autor(self):
        client, calls = client_returning(lambda r: httpx.Response(201, headers={'x-restli-id': 'urn:li:share:123'}))
        self.assertEqual(client.publish('Olá (mundo) #dev'), 'https://www.linkedin.com/feed/update/urn:li:share:123/')
        request = calls[0]
        self.assertEqual(str(request.url), 'https://api.linkedin.com/rest/posts')
        self.assertEqual(request.headers['authorization'], 'Bearer tok')
        self.assertEqual(request.headers['linkedin-version'], '202610')
        self.assertEqual(request.headers['x-restli-protocol-version'], '2.0.0')
        body = json.loads(request.content)
        self.assertEqual((body['author'], body['commentary']), ('urn:li:person:abc', 'Olá \\(mundo\\) #dev'))
        self.assertEqual((body['visibility'], body['lifecycleState']), ('PUBLIC', 'PUBLISHED'))

    def test_classifica_4xx_como_recusa_e_5xx_ou_rede_como_ambiguo(self):
        def network_error(request):
            raise httpx.ConnectError('rede', request=request)

        for handler, kind, status in [(lambda r: httpx.Response(401), 'rejected', 401),
                                      (lambda r: httpx.Response(503), 'ambiguous', 503),
                                      (network_error, 'ambiguous', None)]:
            with self.subTest(kind=kind, status=status), self.assertLogs('wandeclaw.linkedin', 'ERROR'):
                with self.assertRaises(LinkedInPublishError) as caught:
                    client_returning(handler)[0].publish('a')
                self.assertEqual((caught.exception.kind, caught.exception.status), (kind, status))

    def test_credenciais_do_env(self):
        self.assertIsNone(LinkedInCredentials.from_env({'LINKEDIN_ACCESS_TOKEN': 'x'}))
        self.assertEqual(LinkedInCredentials.from_env(CREDENTIALS).api_version, '202610')


class FakeClient:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.texts = result, error, []

    def publish(self, text):
        self.texts.append(text)
        if self.error:
            raise self.error
        return self.result


class PublishServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('ana', password='x')
        self.draft = LinkedInDraft.objects.create(owner=self.user, text='Meu post')

    def publish_with(self, client):
        with mock.patch('linkedin.services.get_client', return_value=client):
            return services.publish(self.draft.pk, self.user)

    def test_duplo_clique_publica_uma_unica_vez(self):
        client = FakeClient('https://www.linkedin.com/feed/update/urn:li:share:1/')
        draft, notice = self.publish_with(client)
        self.assertIsNone(notice)
        self.assertEqual((draft.status, draft.post_url), (Status.PUBLISHED, client.result))
        self.assertIsNotNone(draft.published_at)
        draft, notice = self.publish_with(client)
        self.assertEqual(notice, services.MESSAGES['gone'])
        self.assertEqual(client.texts, ['Meu post'])

    def test_recusa_volta_a_rascunho_e_ambiguo_fica_incerto(self):
        draft, notice = self.publish_with(FakeClient(error=LinkedInPublishError('x', 'rejected', 401)))
        self.assertEqual((draft.status, notice), (Status.PENDING, services.MESSAGES['unauthorized']))
        draft, notice = self.publish_with(FakeClient(error=LinkedInPublishError('x', 'ambiguous')))
        self.assertEqual((draft.status, notice), (Status.UNKNOWN, services.MESSAGES['ambiguous']))
        # Incerto não publica de novo até o usuário liberar.
        client = FakeClient('url')
        self.assertEqual(self.publish_with(client)[1], services.MESSAGES['gone'])
        self.assertEqual(services.release(self.draft.pk, self.user)[0].status, Status.PENDING)
        self.assertEqual(self.publish_with(client)[0].status, Status.PUBLISHED)

    def test_sem_credenciais_e_post_longo_nao_publicam(self):
        draft, notice = self.publish_with(None)
        self.assertEqual((draft.status, notice), (Status.PENDING, services.MESSAGES['not_configured']))
        LinkedInDraft.objects.filter(pk=self.draft.pk).update(text='a' * 3001)
        client = FakeClient('url')
        draft, notice = self.publish_with(client)
        self.assertIn('3001 caracteres', notice)
        self.assertEqual((draft.status, client.texts), (Status.PENDING, []))

    def test_cancelar_e_editar(self):
        self.assertEqual(services.update_text(self.draft.pk, self.user, '  ')[1], services.EMPTY_POST)
        self.assertEqual(services.update_text(self.draft.pk, self.user, 'Novo texto')[0].text, 'Novo texto')
        self.assertEqual(services.cancel(self.draft.pk, self.user)[0].status, Status.CANCELED)
        self.assertEqual(services.update_text(self.draft.pk, self.user, 'X')[1], services.MESSAGES['gone'])
        self.assertEqual(self.publish_with(FakeClient('url'))[1], services.MESSAGES['gone'])


class FakeService:
    def __init__(self, text):
        self.text = text

    def reply(self, history, audio_reply=False, on_observation=None, previous_skill=None):
        return AgentReply(text=self.text, skill_name='post-linkedin')


class FakeTts:
    def __init__(self):
        self.texts = []

    def synthesize(self, text):
        self.texts.append(text)
        return b'mp3'


class LinkedInChatTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('ana', password='x')
        self.client.force_login(self.user)
        self.conversation = start_web_conversation(self.user, 'gemini')

    def respond(self, text, env=None, audio=False):
        add_message(self.conversation, 'user', 'post', {'requires_audio_reply': True} if audio else None)
        self.tts = FakeTts()
        with mock.patch('conversations.services.build_agent_service', return_value=FakeService(text)), \
                mock.patch('conversations.services.create_text_to_speech', return_value=self.tts), \
                mock.patch.dict('os.environ', env or {}, clear=False):
            return self.client.post(reverse('chat:respond', args=[self.conversation.pk]))

    def test_resposta_cria_rascunho_com_botoes_e_nao_le_o_post_em_voz(self):
        with mock.patch.dict('os.environ', CREDENTIALS):
            response = self.respond('Segue o rascunho.\n<linkedin-post>\nAprendi Django (muito)!\n</linkedin-post>',
                                    audio=True)
        draft = LinkedInDraft.objects.get()
        self.assertEqual((draft.text, draft.owner, draft.message.role), ('Aprendi Django (muito)!', self.user, 'assistant'))
        self.assertContains(response, reverse('linkedin:publish', args=[draft.pk]))
        self.assertContains(response, 'hx-confirm')
        self.assertEqual(self.tts.texts, ['Segue o rascunho.'])

    def test_sem_credenciais_mostra_rascunho_sem_publicar(self):
        with mock.patch.dict('os.environ', {'LINKEDIN_ACCESS_TOKEN': '', 'LINKEDIN_PERSON_URN': ''}):
            response = self.respond('<linkedin-post>Post</linkedin-post>')
            draft = LinkedInDraft.objects.get()
            self.assertNotContains(response, reverse('linkedin:publish', args=[draft.pk]))
            self.assertContains(response, 'Publicação não configurada')
            page = self.client.get(reverse('linkedin:list'))
        self.assertContains(page, 'Post')
        self.assertContains(page, 'Posts do LinkedIn')

    def test_views_publicar_editar_e_dono(self):
        self.respond('<linkedin-post>Post</linkedin-post>')
        draft = LinkedInDraft.objects.get()
        client = FakeClient('https://www.linkedin.com/feed/update/urn:li:share:9/')
        with mock.patch('linkedin.services.get_client', return_value=client):
            response = self.client.post(reverse('linkedin:edit', args=[draft.pk]), {'text': 'Post revisado'})
            self.assertContains(response, 'Post revisado')
            response = self.client.post(reverse('linkedin:publish', args=[draft.pk]))
        self.assertContains(response, 'Ver no LinkedIn')
        self.assertEqual(client.texts, ['Post revisado'])

        other = get_user_model().objects.create_user('bia', password='x')
        self.client.force_login(other)
        for name in ('publish', 'cancel', 'release'):
            self.assertEqual(self.client.post(reverse(f'linkedin:{name}', args=[draft.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('linkedin:edit', args=[draft.pk])).status_code, 404)

    def test_excluir_conversa_mantem_o_historico_de_posts(self):
        self.respond('<linkedin-post>Post</linkedin-post>')
        self.client.post(reverse('chat:delete', args=[self.conversation.pk]))
        draft = LinkedInDraft.objects.get()
        self.assertIsNone(draft.message)
        self.assertFalse(Message.objects.exists())
