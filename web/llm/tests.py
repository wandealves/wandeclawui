import json
import os
import stat
import tempfile
from pathlib import Path
from unittest import skipIf

import httpx
from django.test import SimpleTestCase

from agent.config import AgentConfig
from llm.cli import ClaudeCodeProvider, CliProvider, OpenCodeProvider
from llm.factory import ProviderFactory
from llm.fallback import FallbackProvider
from llm.openai_compatible import GeminiProvider
from llm.types import AllProvidersFailedError, ChatMessage, LlmProvider, LlmProviderError, LlmResponse

unix_only = skipIf(os.name == 'nt', 'usa script de shell')
USER = [ChatMessage(role='user', content='oi')]


def gemini_with(handler) -> GeminiProvider:
    return GeminiProvider('chave', 'gemini-2.5-flash', 1000, client=httpx.Client(transport=httpx.MockTransport(handler)))


class OpenAICompatibleProviderTests(SimpleTestCase):
    def test_envia_ferramentas_e_normaliza_tool_calls(self):
        seen = {}

        def handler(request):
            seen['url'] = str(request.url)
            seen['auth'] = request.headers['authorization']
            seen['body'] = json.loads(request.content)
            return httpx.Response(200, json={'choices': [{'message': {'content': None, 'tool_calls': [
                {'id': 'c1', 'function': {'name': 'read_file', 'arguments': {'path': 'a.md'}}},
                {'function': {'name': 'list_files', 'arguments': '{}'}},
            ]}}]})

        tools = [{'type': 'function', 'function': {'name': 'read_file', 'description': '', 'parameters': {}}}]
        response = gemini_with(handler).chat(USER, tools=tools)

        self.assertTrue(seen['url'].endswith('/v1beta/openai/chat/completions'))
        self.assertEqual(seen['auth'], 'Bearer chave')
        self.assertEqual(seen['body']['tool_choice'], 'auto')
        self.assertEqual(seen['body']['messages'], [{'role': 'user', 'content': 'oi'}])
        self.assertEqual(response.tool_calls[0].arguments, '{"path": "a.md"}')
        self.assertTrue(response.tool_calls[1].id.startswith('call_'))

    def test_http_401_vira_erro_com_dica(self):
        provider = gemini_with(lambda request: httpx.Response(401, text='invalid key'))
        with self.assertRaises(LlmProviderError) as caught:
            provider.chat(USER)
        self.assertEqual(caught.exception.status, 401)
        self.assertIn('verifique a API key', str(caught.exception))

    def test_timeout_vira_erro_do_provedor(self):
        def handler(request):
            raise httpx.ReadTimeout('lento', request=request)

        with self.assertRaisesMessage(LlmProviderError, 'timeout após 1000ms'):
            gemini_with(handler).chat(USER)


class FailingProvider(LlmProvider):
    def __init__(self, name):
        self.name = name

    def chat(self, messages, tools=None, temperature=None):
        raise LlmProviderError(self.name, 'HTTP 503')


class OkProvider(LlmProvider):
    name = 'ok'

    def chat(self, messages, tools=None, temperature=None):
        return LlmResponse(content='resposta')


class FallbackAndFactoryTests(SimpleTestCase):
    def test_usa_o_proximo_provedor_quando_o_principal_falha(self):
        provider = FallbackProvider([FailingProvider('gemini'), OkProvider()])
        self.assertEqual(provider.name, 'gemini → ok')
        with self.assertLogs('wandeclaw.llm', 'ERROR'):
            self.assertEqual(provider.chat(USER).content, 'resposta')

    def test_todos_falhando(self):
        provider = FallbackProvider([FailingProvider('a'), FailingProvider('b')])
        with self.assertLogs('wandeclaw.llm', 'ERROR'), self.assertRaises(AllProvidersFailedError) as caught:
            provider.chat(USER)
        self.assertEqual(caught.exception.providers, ['a', 'b'])

    def test_factory_ignora_provedor_sem_chave(self):
        config = AgentConfig.from_env({'GEMINI_API_KEY': 'x', 'GROQ_MODEL': 'llama'})
        factory = ProviderFactory(config)
        with self.assertLogs('wandeclaw.llm', 'ERROR'):
            provider = factory.create_with_fallback(['groq', 'gemini', 'gemini'])
        self.assertIsInstance(provider, GeminiProvider)
        self.assertEqual(provider.model, 'gemini-2.5-flash')
        with self.assertRaisesMessage(ValueError, 'desconhecido'):
            factory.create('gpt')
        with self.assertLogs('wandeclaw.llm', 'ERROR'), self.assertRaises(ValueError):
            ProviderFactory(AgentConfig.from_env({})).create_with_fallback(['groq'])


class CliProviderTests(SimpleTestCase):
    def test_transcript_separa_system_e_achata_historico(self):
        system, prompt = CliProvider.to_transcript([
            ChatMessage(role='system', content='regras'),
            ChatMessage(role='user', content='oi'),
            ChatMessage(role='assistant', content='olá'),
            ChatMessage(role='user', content='tudo bem?'),
        ])
        self.assertEqual(system, 'regras')
        self.assertIn('<historico>\nUsuário: oi\n\nAssistente: olá\n</historico>', prompt)
        self.assertTrue(prompt.endswith('Responda à mensagem atual do usuário:\ntudo bem?'))
        self.assertEqual(CliProvider.to_transcript(USER), ('', 'oi'))

    def test_parse_da_saida_do_claude_code(self):
        self.assertEqual(ClaudeCodeProvider.parse_output('log\n{"subtype":"success","result":" ok "}'), 'ok')
        with self.assertRaisesMessage(Exception, 'sem login'):
            ClaudeCodeProvider.parse_output('{"is_error":true,"result":"sem login"}')

    def test_parse_dos_eventos_do_opencode_usa_o_ultimo_passo(self):
        stdout = '\n'.join(json.dumps(event) for event in [
            {'type': 'text', 'part': {'text': 'pensando'}},
            {'type': 'step_start'},
            {'type': 'text', 'part': {'text': 'Resposta '}},
            {'type': 'text', 'part': {'text': 'final'}},
            {'type': 'step_start'},
        ])
        self.assertEqual(OpenCodeProvider.parse_output(stdout), 'Resposta final')

    def make_claude(self, command, workspace):
        return ClaudeCodeProvider(command, workspace, 5000, model='sonnet', allowed_tools='Read,Write',
                                  permission_mode='dontAsk')

    def test_cli_ausente_vira_erro_com_dica(self):
        with tempfile.TemporaryDirectory() as workspace:
            with self.assertRaisesMessage(LlmProviderError, 'não encontrada'):
                self.make_claude('cli-que-nao-existe-123', workspace).chat(USER)

    @unix_only
    def test_claude_code_tools_so_com_tools_stdin_e_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'fake-claude'
            # Devolve os argumentos, o stdin e o cwd recebidos dentro do campo "result".
            script.write_text(
                '#!/usr/bin/env python3\n'
                'import json, os, sys\n'
                'print(json.dumps({"subtype": "success", "result": json.dumps('
                '{"args": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(),'
                ' "linkedin": os.environ.get("LINKEDIN_ACCESS_TOKEN")})}))\n'
            )
            script.chmod(script.stat().st_mode | stat.S_IEXEC)
            workspace = Path(tmp) / 'ws'
            provider = self.make_claude(str(script), str(workspace))
            os.environ['LINKEDIN_ACCESS_TOKEN'] = 'segredo'
            self.addCleanup(os.environ.pop, 'LINKEDIN_ACCESS_TOKEN', None)

            with_tools = json.loads(provider.chat(USER, tools=[{'type': 'function'}]).content)
            without_tools = json.loads(provider.chat(USER).content)

        self.assertEqual(with_tools['stdin'], 'oi')
        self.assertEqual(with_tools['cwd'], str(workspace))
        self.assertIsNone(with_tools['linkedin'])
        self.assertIn('--allowedTools', with_tools['args'])
        self.assertNotIn('--allowedTools', without_tools['args'])
        self.assertEqual(without_tools['args'][without_tools['args'].index('--tools') + 1], '')

    @unix_only
    def test_erro_reportado_pela_cli_chega_legivel(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'fake-claude'
            script.write_text('#!/bin/sh\ncat >/dev/null\n'
                              'echo \'{"is_error":true,"result":"Modelo inválido"}\'\nexit 1\n')
            script.chmod(script.stat().st_mode | stat.S_IEXEC)
            with self.assertRaisesMessage(LlmProviderError, '[claude-code] Modelo inválido'):
                self.make_claude(str(script), tmp).chat(USER)
