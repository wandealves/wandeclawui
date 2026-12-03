import json
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from agent.config import AgentConfig
from agent.loop import AgentLoop, AgentRunInput, MaxIterationsError
from agent.prompt import PromptContext, SystemPromptBuilder
from agent.service import describe_failure
from agent.skills import ActiveSkill, SkillMetadata
from agent.tools.builtin import WorkspaceSandbox, create_default_registry
from llm.types import AllProvidersFailedError, ChatMessage, LlmProvider, LlmResponse, ToolCall


class ScriptedProvider(LlmProvider):
    """Devolve respostas pré-definidas e guarda o que recebeu."""

    name = 'fake'

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[list[ChatMessage]] = []

    def chat(self, messages, tools=None, temperature=None):
        self.calls.append(list(messages))
        return self.responses.pop(0) if self.responses else LlmResponse(content=None, tool_calls=[
            ToolCall('loop', 'get_current_datetime', '{}')])


class AgentLoopTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.registry = create_default_registry(self.tmp.name)

    def make_loop(self, provider, max_iterations=5):
        return AgentLoop(provider, self.registry, SystemPromptBuilder('WandeClaw'), max_iterations)

    def run_loop(self, provider, **kwargs):
        return self.make_loop(provider).run(
            AgentRunInput(history=[ChatMessage(role='user', content='oi')], **kwargs))

    def test_executa_a_tool_e_devolve_a_observacao_antes_da_resposta(self):
        provider = ScriptedProvider([
            LlmResponse(content='vou salvar', tool_calls=[
                ToolCall('c1', 'write_file', json.dumps({'path': 'a.md', 'content': 'olá'}))]),
            LlmResponse(content='Pronto!'),
        ])
        self.assertEqual(self.run_loop(provider), 'Pronto!')
        tool_message = provider.calls[1][-1]
        self.assertEqual((tool_message.role, tool_message.tool_call_id), ('tool', 'c1'))
        self.assertIn('a.md', tool_message.content)
        self.assertEqual(provider.calls[1][-2].tool_calls[0].name, 'write_file')

    def test_notifica_observacoes_e_avisa_quando_a_resposta_sera_falada(self):
        observed = []
        provider = ScriptedProvider([
            LlmResponse(content='', tool_calls=[ToolCall('c1', 'get_current_datetime', '')]),
            LlmResponse(content='São 10h.'),
        ])
        self.run_loop(provider, audio_reply=True, on_observation=observed.append)
        self.assertEqual([obs.name for obs in observed], ['get_current_datetime'])
        self.assertIn('## Resposta em áudio', provider.calls[0][0].content)

    def test_json_malformado_vira_observacao_pedindo_correcao(self):
        provider = ScriptedProvider([
            LlmResponse(content='', tool_calls=[ToolCall('c1', 'read_file', '{path:')]),
            LlmResponse(content='ok'),
        ])
        self.run_loop(provider)
        self.assertIn('JSON inválido', provider.calls[1][-1].content)

    def test_ferramenta_inexistente_e_argumento_invalido_viram_erro(self):
        provider = ScriptedProvider([
            LlmResponse(content='', tool_calls=[
                ToolCall('c1', 'apagar_tudo', '{}'),
                ToolCall('c2', 'read_file', '{"path": 3}'),
            ]),
            LlmResponse(content='ok'),
        ])
        self.run_loop(provider)
        self.assertIn('não existe', provider.calls[1][-2].content)
        self.assertIn('deve ser do tipo string', provider.calls[1][-1].content)

    def test_resposta_vazia_pede_resposta_final(self):
        provider = ScriptedProvider([LlmResponse(content='  '), LlmResponse(content='agora sim')])
        self.assertEqual(self.run_loop(provider), 'agora sim')
        self.assertIn('veio vazia', provider.calls[1][-1].content)

    def test_para_em_max_iterations(self):
        loop = self.make_loop(ScriptedProvider([]), max_iterations=2)
        with self.assertRaises(MaxIterationsError) as caught:
            loop.run(AgentRunInput(history=[ChatMessage(role='user', content='oi')]))
        self.assertIn('limite de 2 iterações', describe_failure(caught.exception))

    def test_injeta_skill_ativa_e_skills_disponiveis_no_prompt(self):
        provider = ScriptedProvider([LlmResponse(content='ok')])
        self.run_loop(
            provider,
            available_skills=[SkillMetadata('tradutor', 'Traduz textos')],
            skill=ActiveSkill('tradutor', 'Traduza fielmente.'),
        )
        system = provider.calls[0][0].content
        self.assertIn('- tradutor: Traduz textos', system)
        self.assertIn('## Skill ativa: tradutor', system)
        self.assertIn('<skill>\nTraduza fielmente.\n</skill>', system)


class SystemPromptBuilderTests(SimpleTestCase):
    def test_data_em_portugues_e_ferramentas(self):
        now = datetime(2026, 11, 16, 14, 30, tzinfo=ZoneInfo('America/Sao_Paulo'))
        prompt = SystemPromptBuilder('WandeClaw').build(PromptContext(tool_names=['read_file']), now=now)
        self.assertIn('segunda-feira, 16 de novembro de 2026 às 14:30', prompt)
        self.assertIn('Ferramentas disponíveis: read_file.', prompt)
        self.assertIn('## Skills instaladas\nNenhuma.', prompt)


class WorkspaceSandboxTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sandbox = WorkspaceSandbox(self.tmp.name)

    def test_bloqueia_caminhos_fora_do_workspace(self):
        for path in ('../fora.txt', '/etc/passwd', '', 'a/../../b'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.sandbox.resolve(path)

    def test_erro_nao_vaza_caminho_absoluto(self):
        registry = create_default_registry(self.tmp.name)
        with self.assertRaises(RuntimeError) as caught:
            registry.get('read_file').execute({'path': 'nao-existe.md'})
        self.assertNotIn(self.tmp.name, str(caught.exception))
        self.assertIn('<workspace>', str(caught.exception))


class AgentConfigTests(SimpleTestCase):
    def test_le_variaveis_do_env(self):
        config = AgentConfig.from_env({
            'LLM_PROVIDER': 'Groq',
            'LLM_FALLBACK_PROVIDERS': 'gemini, deepseek',
            'MAX_ITERATIONS': 'abc',
            'WORKSPACE_DIR': '/tmp/ws',
            'CLAUDE_CODE_ALLOWED_TOOLS': '',
            'OPENCODE_PERMISSIONS': 'bash=allow,edit=ask',
        })
        self.assertEqual(config.llm_provider, 'groq')
        self.assertEqual(config.fallback_providers, ['gemini', 'deepseek'])
        self.assertEqual(config.max_iterations, 5)
        self.assertEqual(config.workspace_dir, '/tmp/ws')
        self.assertEqual(config.claude_code.allowed_tools, '')
        self.assertEqual(config.open_code.permissions, {'bash': 'allow'})
        self.assertEqual(AgentConfig.from_env({}).open_code.permissions,
                         {'bash': 'deny', 'external_directory': 'deny'})

    def test_falha_de_todos_os_provedores_vira_mensagem_segura(self):
        message = describe_failure(AllProvidersFailedError(['gemini', 'deepseek']))
        self.assertEqual(message, 'API Provider gemini, deepseek falhou. Tente novamente em instantes.')
