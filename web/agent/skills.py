"""Skills: leitura dos `SKILL.md`, roteamento por LLM e tipos usados pelo system prompt."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import yaml

from llm.types import ChatMessage, LlmProvider

logger = logging.getLogger('wandeclaw.skills')

FRONTMATTER = re.compile(r'^﻿?---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n(.*))?$', re.DOTALL)
SKILL_NAME = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')


@dataclass(frozen=True)
class SkillMetadata:
    """Uma skill disponível. O roteador e o system prompt só enxergam `name` e `description`."""

    name: str
    description: str
    content: str = field(default='', repr=False)


@dataclass(frozen=True)
class ActiveSkill:
    """Skill escolhida para a mensagem atual, com as instruções completas."""

    name: str
    content: str


class SkillSource(Protocol):
    def load_all(self) -> list[SkillMetadata]: ...


def parse_skill(raw: str) -> SkillMetadata | None:
    """Separa o frontmatter YAML do corpo Markdown. Retorna `None` se inválido."""
    match = FRONTMATTER.match(raw)
    if not match:
        return None
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return None
    if not isinstance(meta, dict):
        return None
    name = meta.get('name').strip() if isinstance(meta.get('name'), str) else ''
    description = meta.get('description').strip() if isinstance(meta.get('description'), str) else ''
    if not name or not description:
        return None
    return SkillMetadata(name=name, description=description, content=(match.group(2) or '').strip())


def render_skill(skill: SkillMetadata) -> str:
    """Gera o `SKILL.md` no mesmo formato das skills do repositório."""
    # Strings JSON são escalares YAML válidos entre aspas duplas.
    description = json.dumps(skill.description, ensure_ascii=False)
    return f'---\nname: {skill.name}\ndescription: {description}\n---\n\n{skill.content.strip()}\n'


@dataclass
class LoadedSkillFile:
    folder: str
    path: Path
    skill: SkillMetadata


class FileSkillSource:
    """
    Lê `.agents/skills/<pasta>/SKILL.md` a cada chamada, o que dá hot-reload sem reiniciar o processo.
    """

    def __init__(self, skills_dir: str | Path):
        self.skills_dir = Path(skills_dir)

    def load_files(self) -> list[LoadedSkillFile]:
        if not self.skills_dir.is_dir():
            return []
        loaded: dict[str, LoadedSkillFile] = {}
        for folder in sorted(self.skills_dir.iterdir(), key=lambda entry: entry.name):
            path = folder / 'SKILL.md'
            # EC-02: pasta sem SKILL.md é ignorada silenciosamente.
            if not folder.is_dir() or not path.is_file():
                continue
            skill = parse_skill(path.read_text(encoding='utf-8'))
            # EC-03: frontmatter inválido rejeita só esta skill.
            if not skill:
                logger.warning('Frontmatter inválido em "%s"; skill ignorada.', path)
                continue
            # EC-01: nome duplicado — a última pasta lida substitui a anterior.
            if skill.name in loaded:
                logger.warning('Skill duplicada "%s" em "%s" substitui a anterior.', skill.name, folder.name)
            loaded[skill.name] = LoadedSkillFile(folder=folder.name, path=path, skill=skill)
        return list(loaded.values())

    def load_all(self) -> list[SkillMetadata]:
        return [item.skill for item in self.load_files()]


ROUTER_REPLY_EXCERPT = 600


class SkillRouter:
    """
    "Passo zero": uma chamada barata ao LLM, só com nome e descrição das skills, para decidir qual
    skill (se alguma) deve ser injetada no AgentLoop.

    Além da mensagem atual, recebe a skill da resposta anterior e um trecho dela: assim uma continuação
    curta ("mitos sobre LLMs", "publique", "mais curto") segue na mesma skill em vez de cair em outra.
    """

    def __init__(self, provider: LlmProvider):
        self.provider = provider

    def route(self, user_message: str, skills: list[SkillMetadata], previous_skill: str | None = None,
              last_reply: str | None = None) -> str | None:
        if not skills:
            return None
        try:
            response = self.provider.chat(
                [ChatMessage(role='system', content=self.build_prompt(skills)),
                 ChatMessage(role='user', content=self.build_user_content(user_message, previous_skill, last_reply))],
                temperature=0,
            )
        except Exception:
            logger.exception('Router falhou; seguindo sem skill')
            return None
        return self.parse_decision(response.content, skills)

    @staticmethod
    def build_prompt(skills: list[SkillMetadata]) -> str:
        catalog = [{'name': skill.name, 'description': skill.description} for skill in skills]
        return '\n'.join([
            'Você é um roteador de intenções. Escolha no máximo UMA skill do catálogo que atenda à mensagem do usuário.',
            'Se nenhuma skill for claramente adequada (ex.: saudações, conversa casual, perguntas gerais), escolha null.',
            'Quando houver <contexto>, use-o para entender continuações: se a mensagem atual responde a uma pergunta da '
            'resposta anterior, traz um detalhe que faltava, pede ajuste ou confirma a ação (ex.: um tema solto, '
            '"pode ser", "mais curto", "publique"), mantenha a skill da resposta anterior. Troque de skill só quando a '
            'mensagem atual for claramente um pedido novo.',
            'Responda APENAS com JSON válido, sem texto adicional, exatamente neste formato:',
            '{"skillName": "<nome-da-skill>"} ou {"skillName": null}',
            '',
            f'Catálogo de skills: {json.dumps(catalog, ensure_ascii=False)}',
        ])

    @staticmethod
    def build_user_content(user_message: str, previous_skill: str | None, last_reply: str | None) -> str:
        """Sem resposta anterior, vai só a mensagem; com ela, vai junto o contexto da conversa."""
        if not last_reply:
            return user_message
        excerpt = last_reply.strip()
        if len(excerpt) > ROUTER_REPLY_EXCERPT:
            excerpt = excerpt[:ROUTER_REPLY_EXCERPT] + '…'
        return '\n'.join([
            '<contexto>',
            f'Skill usada na resposta anterior: {previous_skill or "nenhuma"}',
            f'Resposta anterior do assistente: {excerpt}',
            '</contexto>',
            '',
            'Mensagem atual do usuário:',
            user_message,
        ])

    @staticmethod
    def parse_decision(raw: str | None, skills: list[SkillMetadata]) -> str | None:
        """Qualquer erro de parse ou skill inexistente vira `None` (fallback para chat livre)."""
        match = re.search(r'\{.*\}', raw or '', re.DOTALL)
        if not match:
            return None
        try:
            skill_name = json.loads(match.group(0)).get('skillName')
        except (ValueError, AttributeError):
            return None
        if not isinstance(skill_name, str):
            return None
        return skill_name if any(skill.name == skill_name for skill in skills) else None
