import tempfile
from pathlib import Path

from django.test import SimpleTestCase, TestCase

from agent.loop import AgentLoop
from agent.prompt import SystemPromptBuilder
from agent.service import AgentService
from agent.skills import FileSkillSource, SkillMetadata, SkillRouter, parse_skill, render_skill
from agent.tools.base import ToolRegistry
from llm.types import ChatMessage, LlmProvider, LlmProviderError, LlmResponse

from .models import DatabaseSkillSource, Skill
from .sync import export_skills, import_skills


def make_skills_dir(files: dict[str, str | None]) -> Path:
    root = Path(tempfile.mkdtemp())
    for folder, content in files.items():
        (root / folder).mkdir()
        if content is not None:
            (root / folder / 'SKILL.md').write_text(content, encoding='utf-8')
    return root


class FileSkillSourceTests(SimpleTestCase):
    def test_carrega_validas_e_ignora_sem_skill_md_ou_frontmatter_invalido(self):
        root = make_skills_dir({
            'boa': '---\nname: boa\ndescription: Uma skill boa\n---\n# Corpo',
            'ghost': None,
            'sem_frontmatter': '# Só um header\nname: x',
            'sem_descricao': '---\nname: incompleta\n---\ncorpo',
            'yaml_quebrado': '---\nname: [x\ndescription: y\n---\n',
        })
        with self.assertLogs('wandeclaw.skills', 'WARNING'):
            skills = FileSkillSource(root).load_all()
        self.assertEqual([skill.name for skill in skills], ['boa'])
        self.assertEqual(skills[0].content, '# Corpo')

    def test_duplicada_a_ultima_lida_substitui(self):
        root = make_skills_dir({
            'a': '---\nname: dup\ndescription: primeira\n---\n',
            'b': '---\nname: dup\ndescription: segunda\n---\n',
        })
        with self.assertLogs('wandeclaw.skills', 'WARNING'):
            skills = FileSkillSource(root).load_all()
        self.assertEqual([(s.name, s.description) for s in skills], [('dup', 'segunda')])

    def test_diretorio_inexistente_retorna_vazio(self):
        self.assertEqual(FileSkillSource('/caminho/que/nao/existe').load_all(), [])

    def test_render_e_parse_sao_inversos(self):
        skill = SkillMetadata('minha-skill', 'Usa "aspas": e dois-pontos', '# Corpo\n\ntexto')
        self.assertEqual(parse_skill(render_skill(skill)), skill)

    def test_skills_do_repositorio_sao_validas(self):
        repo_skills = Path(__file__).resolve().parents[2] / '.agents' / 'skills'
        names = [skill.name for skill in FileSkillSource(repo_skills).load_all()]
        self.assertIn('tradutor', names)
        self.assertEqual(len(names), len([p for p in repo_skills.iterdir() if (p / 'SKILL.md').is_file()]))


class FixedProvider(LlmProvider):
    name = 'fixo'

    def __init__(self, *contents):
        self.contents = list(contents)
        self.calls = []

    def chat(self, messages, tools=None, temperature=None):
        self.calls.append({'messages': messages, 'tools': tools, 'temperature': temperature})
        content = self.contents.pop(0)
        if isinstance(content, Exception):
            raise content
        return LlmResponse(content=content)


SKILLS = [SkillMetadata('prd-manager', 'x'), SkillMetadata('tradutor', 'Traduz', 'Traduza fielmente.')]


class SkillRouterTests(SimpleTestCase):
    def test_parse_de_decisao_com_fallback_para_none(self):
        parse = SkillRouter.parse_decision
        self.assertEqual(parse('{"skillName": "prd-manager"}', SKILLS), 'prd-manager')
        self.assertEqual(parse('```json\n{"skillName":"prd-manager"}\n```', SKILLS), 'prd-manager')
        self.assertIsNone(parse('{"skillName": null}', SKILLS))
        self.assertIsNone(parse('{"skillName": "inventada"}', SKILLS))
        self.assertIsNone(parse('[1, 2]', SKILLS))
        self.assertIsNone(parse('não é json', SKILLS))
        self.assertIsNone(parse(None, SKILLS))

    def test_route_usa_temperatura_zero_e_so_nome_e_descricao(self):
        provider = FixedProvider('{"skillName": "tradutor"}')
        self.assertEqual(SkillRouter(provider).route('traduz isso', SKILLS), 'tradutor')
        call = provider.calls[0]
        self.assertEqual(call['temperature'], 0)
        self.assertIsNone(call['tools'])
        self.assertNotIn('Traduza fielmente', call['messages'][0].content)

    def test_falha_do_provedor_vira_chat_livre(self):
        router = SkillRouter(FixedProvider(LlmProviderError('fixo', 'HTTP 500')))
        with self.assertLogs('wandeclaw.skills', 'ERROR'):
            self.assertIsNone(router.route('oi', SKILLS))
        self.assertIsNone(SkillRouter(FixedProvider()).route('oi', []))


class StaticSource:
    def load_all(self):
        return SKILLS


class AgentServiceTests(SimpleTestCase):
    def make_service(self, router_provider, loop_provider):
        loop = AgentLoop(loop_provider, ToolRegistry(), SystemPromptBuilder('WandeClaw'), 3)
        return AgentService(loop, SkillRouter(router_provider), StaticSource())

    def test_injeta_a_skill_escolhida_pela_ultima_mensagem_do_usuario(self):
        router, brain = FixedProvider('{"skillName": "tradutor"}'), FixedProvider('Good morning')
        history = [ChatMessage(role='user', content='oi'), ChatMessage(role='assistant', content='olá'),
                   ChatMessage(role='user', content='traduz: bom dia')]
        reply = self.make_service(router, brain).reply(history)

        self.assertEqual((reply.text, reply.skill_name, reply.is_error), ('Good morning', 'tradutor', False))
        self.assertEqual(router.calls[0]['messages'][1].content, 'traduz: bom dia')
        self.assertIn('<skill>\nTraduza fielmente.\n</skill>', brain.calls[0]['messages'][0].content)

    def test_erro_do_llm_vira_resposta_de_erro_segura(self):
        service = self.make_service(FixedProvider('{"skillName": null}'),
                                    FixedProvider(LlmProviderError('fixo', 'HTTP 503 chave=abc')))
        with self.assertLogs('wandeclaw.agent', 'ERROR'):
            reply = service.reply([ChatMessage(role='user', content='oi')])
        self.assertTrue(reply.is_error)
        self.assertEqual(reply.text, 'API Provider fixo falhou. Tente novamente em instantes.')


class SkillSyncTests(TestCase):
    def setUp(self):
        self.root = make_skills_dir({
            'tradutor': '---\nname: tradutor\ndescription: Traduz textos\n---\n\nTraduza.',
            'pasta-diferente': '---\nname: resumidor\ndescription: "Resume"\n---\nResuma.',
        })

    def test_importa_atualiza_e_preserva_is_active(self):
        result = import_skills(self.root)
        self.assertEqual(sorted(result.created), ['resumidor', 'tradutor'])
        self.assertEqual(Skill.objects.get(name='resumidor').folder, 'pasta-diferente')

        Skill.objects.filter(name='tradutor').update(is_active=False)
        (self.root / 'tradutor' / 'SKILL.md').write_text('---\nname: tradutor\ndescription: Nova\n---\nX')
        result = import_skills(self.root)
        self.assertEqual((result.updated, result.unchanged), (['tradutor'], ['resumidor']))
        tradutor = Skill.objects.get(name='tradutor')
        self.assertEqual((tradutor.description, tradutor.is_active), ('Nova', False))
        self.assertEqual([s.name for s in DatabaseSkillSource().load_all()], ['resumidor'])

    def test_exporta_so_o_que_mudou_e_cria_skill_nova(self):
        import_skills(self.root)
        original = (self.root / 'pasta-diferente' / 'SKILL.md').read_text()
        Skill.objects.create(name='nova-skill', description='Criada no admin', content='Faça X.')
        Skill.objects.filter(name='tradutor').update(content='Traduza com cuidado.')

        result = export_skills(self.root)

        self.assertEqual((result.created, result.updated, result.unchanged),
                         (['nova-skill'], ['tradutor'], ['resumidor']))
        self.assertEqual((self.root / 'pasta-diferente' / 'SKILL.md').read_text(), original)
        exported = FileSkillSource(self.root).load_all()
        self.assertIn(SkillMetadata('nova-skill', 'Criada no admin', 'Faça X.'), exported)
        self.assertIn(SkillMetadata('tradutor', 'Traduz textos', 'Traduza com cuidado.'), exported)
