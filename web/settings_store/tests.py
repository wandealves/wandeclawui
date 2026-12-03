import os
from unittest import mock

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from agent.service import AgentReply
from conversations.memory import add_message, start_web_conversation
from conversations.services import answer, load_config
from llm.types import LlmResponse

from . import store
from .models import Setting
from .registry import FIELDS

ENV = {'LLM_PROVIDER': 'gemini', 'GEMINI_API_KEY': 'chave-do-env', 'LLM_FALLBACK_PROVIDERS': '',
       'MAX_ITERATIONS': '5', 'TELEGRAM_ALLOWED_USER_IDS': '1'}


class StoreTests(TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_web_vence_o_env_e_voltar_ao_env(self):
        self.assertEqual(store.field_states()['MAX_ITERATIONS'].source, '.env')
        store.set_value('MAX_ITERATIONS', '9')
        self.assertEqual(store.effective_env()['MAX_ITERATIONS'], '9')
        self.assertEqual(load_config().max_iterations, 9)
        self.assertEqual(store.field_states()['MAX_ITERATIONS'].source, 'web')
        store.reset('MAX_ITERATIONS')
        self.assertEqual(load_config().max_iterations, 5)

    def test_segredo_e_criptografado_e_mascarado(self):
        store.set_value('GROQ_API_KEY', 'gsk_segredo_123456')
        saved = Setting.objects.get(key='GROQ_API_KEY')
        self.assertTrue(saved.is_secret)
        self.assertNotIn('segredo', saved.value)
        state = store.field_states()['GROQ_API_KEY']
        self.assertEqual(state.value, 'gsk_segredo_123456')
        self.assertEqual(state.masked, 'definido · termina em …3456')

    def test_segredo_com_outra_chave_fica_ilegivel(self):
        store.set_value('GROQ_API_KEY', 'gsk_segredo_123456')
        with override_settings(SECRET_KEY='outra-chave'):
            # O valor ilegível é ignorado e vale o do ambiente. Compara só a chave, para não despejar o ambiente.
            self.assertEqual(store.effective_env().get('GROQ_API_KEY'), os.environ.get('GROQ_API_KEY'))
            self.assertTrue(store.field_states()['GROQ_API_KEY'].unreadable)

    def test_validacao(self):
        normalize = store.normalize
        self.assertEqual(normalize(FIELDS['MAX_ITERATIONS'], ' 007 '), '7')
        self.assertEqual(normalize(FIELDS['DB_BACKUP_KEEP'], '0'), '0')
        self.assertEqual(normalize(FIELDS['LLM_FALLBACK_PROVIDERS'], ['groq', 'DeepSeek', 'groq']), 'groq,deepseek')
        self.assertEqual(normalize(FIELDS['TELEGRAM_ALLOWED_USER_IDS'], '1, 2,2'), '1,2')
        self.assertEqual(normalize(FIELDS['WHISPER_LANGUAGE'], ''), '')
        self.assertEqual(normalize(FIELDS['OPENCODE_AUTO_APPROVE'], 'on'), 'true')
        for key, raw in [('MAX_ITERATIONS', '0'), ('MAX_ITERATIONS', 'abc'), ('LLM_PROVIDER', 'gpt'),
                         ('LLM_FALLBACK_PROVIDERS', ['gpt']), ('TELEGRAM_ALLOWED_USER_IDS', '12,abc'),
                         ('AGENT_TIME_ZONE', 'Marte/Olympus'), ('AGENT_NAME', '  ')]:
            with self.subTest(key=key, raw=raw), self.assertRaises(store.InvalidValue):
                normalize(FIELDS[key], raw)


class FakeService:
    def reply(self, history, audio_reply=False, on_observation=None, previous_skill=None):
        return AgentReply(text='ok')


class SettingsPageTests(TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, ENV)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = get_user_model().objects.create_user('admin', password='x', is_staff=True)
        self.client.force_login(self.admin)

    def test_so_staff_acessa(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('settings:page')).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user('ana', password='x'))
        self.assertEqual(self.client.get(reverse('settings:page')).status_code, 403)
        self.assertEqual(self.client.post(reverse('settings:save', args=['llm'])).status_code, 403)

    def test_pagina_nunca_mostra_segredos(self):
        store.set_value('DEEPSEEK_API_KEY', 'sk-web-muito-secreta-9876')
        page = self.client.get(reverse('settings:page'))
        self.assertContains(page, 'termina em …9876')
        self.assertNotContains(page, 'sk-web-muito-secreta')
        self.assertNotContains(page, 'chave-do-env')
        self.assertContains(page, 'Provedores de LLM')

    def llm_form(self, **changes):
        data = {'LLM_PROVIDER': 'gemini', 'ROUTER_PROVIDER': '', 'GEMINI_MODEL': 'gemini-2.5-flash',
                'DEEPSEEK_MODEL': 'deepseek-chat', 'GROQ_MODEL': 'llama-3.3-70b-versatile', 'LLM_TIMEOUT_MS': '120000'}
        data.update(changes)
        return data

    def test_salvar_secao_muda_o_provedor_do_chat_sem_reiniciar(self):
        response = self.client.post(reverse('settings:save', args=['llm']),
                                    self.llm_form(LLM_PROVIDER='groq', GROQ_API_KEY='gsk_nova_chave_0000',
                                                  LLM_FALLBACK_PROVIDERS=['gemini']))
        self.assertContains(response, 'Salvo.')
        self.assertEqual(set(Setting.objects.values_list('key', flat=True)),
                         {'LLM_PROVIDER', 'GROQ_API_KEY', 'LLM_FALLBACK_PROVIDERS'})
        self.assertEqual(load_config().llm_provider, 'groq')

        # O chat monta o agente com a configuração nova na mensagem seguinte.
        conversation = start_web_conversation(self.admin, 'gemini')
        add_message(conversation, 'user', 'oi')
        with mock.patch('conversations.services.build_agent_service', return_value=FakeService()) as build:
            answer(conversation)
        self.assertEqual(build.call_args.args[0].llm_provider, 'groq')
        self.assertEqual(build.call_args.args[0].value('GROQ_API_KEY'), 'gsk_nova_chave_0000')

        # Segredo em branco mantém o valor salvo.
        self.client.post(reverse('settings:save', args=['llm']), self.llm_form(LLM_PROVIDER='groq',
                                                                              LLM_FALLBACK_PROVIDERS=['gemini']))
        self.assertEqual(store.effective_env()['GROQ_API_KEY'], 'gsk_nova_chave_0000')

    def test_erro_nao_salva_nada_da_secao(self):
        response = self.client.post(reverse('settings:save', args=['llm']),
                                    self.llm_form(LLM_PROVIDER='groq', LLM_TIMEOUT_MS='rápido'))
        self.assertContains(response, 'Nada foi salvo')
        self.assertContains(response, 'número inteiro')
        self.assertFalse(Setting.objects.exists())

    def test_token_do_telegram_avisa_para_reiniciar_e_redefinir(self):
        response = self.client.post(reverse('settings:save', args=['telegram']),
                                    {'TELEGRAM_BOT_TOKEN': '123:abc', 'TELEGRAM_ALLOWED_USER_IDS': '1'})
        self.assertContains(response, 'Reinicie o manage.py telegram_bot')
        response = self.client.post(reverse('settings:reset', args=['TELEGRAM_BOT_TOKEN']))
        self.assertContains(response, 'voltou ao valor do .env')
        self.assertFalse(Setting.objects.exists())

    def test_testar_provedor(self):
        fake = mock.Mock()
        fake.chat.return_value = LlmResponse(content=' ok ')
        with mock.patch('settings_store.views.ProviderFactory.create', return_value=fake):
            response = self.client.post(reverse('settings:test'), {'provider': 'gemini'})
        self.assertContains(response, 'gemini respondeu: ok')
        response = self.client.post(reverse('settings:test'), {'provider': 'groq'})
        self.assertContains(response, 'sem GROQ_API_KEY')

    def test_status_conta_configuracoes_da_web(self):
        store.set_value('MAX_ITERATIONS', '8')
        self.assertContains(self.client.get(reverse('status')), 'Configurações salvas na web')


class TelegramWhitelistTests(TransactionTestCase):
    def test_whitelist_relida_da_configuracao(self):
        from telegram_bot.bot import TelegramBot

        bot = TelegramBot()
        update = mock.Mock(effective_user=mock.Mock(id=77))
        with mock.patch.dict(os.environ, {'TELEGRAM_ALLOWED_USER_IDS': '1'}):
            self.assertFalse(async_to_sync(bot.allowed)(update))
            store.set_value('TELEGRAM_ALLOWED_USER_IDS', '1,77')
            bot._cached_at = float('-inf')  # sem esperar o cache de 10 s
            self.assertTrue(async_to_sync(bot.allowed)(update))
