from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from .skills import ActiveSkill, SkillMetadata

WEEKDAYS = ['segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado', 'domingo']
MONTHS = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro',
          'novembro', 'dezembro']


def format_datetime_pt(moment: datetime) -> str:
    """Ex.: "segunda-feira, 16 de novembro de 2026 às 14:30" (sem depender do locale do sistema)."""
    return (f'{WEEKDAYS[moment.weekday()]}, {moment.day} de {MONTHS[moment.month - 1]} de {moment.year} '
            f'às {moment:%H:%M}')


@dataclass
class PromptContext:
    available_skills: list[SkillMetadata] = field(default_factory=list)
    skill: ActiveSkill | None = None
    tool_names: list[str] = field(default_factory=list)
    audio_reply: bool = False


class SystemPromptBuilder:
    """Monta o system prompt de cada execução do AgentLoop."""

    def __init__(self, agent_name: str, time_zone: str = 'America/Sao_Paulo'):
        self.agent_name = agent_name
        self.time_zone = ZoneInfo(time_zone)

    def build(self, context: PromptContext, now: datetime | None = None) -> str:
        now = (now or datetime.now(self.time_zone)).astimezone(self.time_zone)
        sections = [
            f'Você é o {self.agent_name}, um agente pessoal de IA que roda localmente no computador do usuário '
            'e conversa com ele pelo Telegram ou pelo navegador.',
            f'Data e hora atuais: {format_datetime_pt(now)}.',
            '\n'.join([
                '## Como trabalhar',
                '- Raciocine passo a passo. Quando precisar de informação ou agir no ambiente, chame as ferramentas '
                'disponíveis em vez de supor.',
                '- Nunca afirme que executou algo sem ter chamado a ferramenta correspondente e recebido o resultado.',
                '- Se uma ferramenta retornar erro, leia a mensagem e corrija a chamada.',
                '- Responda em português do Brasil, de forma direta. Use texto simples (sem MarkdownV2 do Telegram).',
                f'- Ferramentas disponíveis: {", ".join(context.tool_names) or "nenhuma"}.',
            ]),
            '\n'.join([
                '## Entrega de documentos',
                'Quando o usuário pedir um documento (spec, PRD, relatório, código longo etc.), entregue-o como '
                'arquivo, envolvendo o conteúdo completo assim:',
                '<arquivo nome="nome-do-arquivo.md">',
                'conteúdo completo do documento',
                '</arquivo>',
                'Fora do bloco, escreva apenas um resumo curto.',
            ]),
            self._skills_section(context.available_skills),
        ]
        if context.audio_reply:
            sections.append('\n'.join([
                '## Resposta em áudio',
                'Sua resposta final será convertida em mensagem de voz. Escreva como fala: texto corrido, curto e '
                'natural,',
                'sem Markdown, listas, tabelas, emojis, links ou blocos de código.',
                'Só use o bloco <arquivo> se o usuário pedir explicitamente um documento.',
            ]))
        if context.skill:
            sections.append('\n'.join([
                f'## Skill ativa: {context.skill.name}',
                'Siga rigorosamente as instruções abaixo para atender esta solicitação:',
                '<skill>',
                context.skill.content,
                '</skill>',
            ]))
        return '\n\n'.join(sections)

    @staticmethod
    def _skills_section(skills: list[SkillMetadata]) -> str:
        if not skills:
            return '## Skills instaladas\nNenhuma.'
        lines = '\n'.join(f'- {skill.name}: {skill.description}' for skill in skills)
        return f'## Skills instaladas (availableSkills)\n{lines}'
