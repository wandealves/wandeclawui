"""Monta o agente a partir da configuração e traduz falhas em mensagens seguras para o usuário."""

import logging
from collections.abc import Callable
from dataclasses import dataclass

from llm.factory import ProviderFactory
from llm.types import AllProvidersFailedError, ChatMessage, LlmProvider, LlmProviderError

from .config import AgentConfig
from .loop import AgentLoop, AgentRunInput, MaxIterationsError, ToolObservation
from .prompt import SystemPromptBuilder
from .skills import ActiveSkill, SkillRouter, SkillSource
from .tools.builtin import create_default_registry

logger = logging.getLogger('wandeclaw.agent')


def build_agent_loop(config: AgentConfig, provider: LlmProvider | None = None) -> AgentLoop:
    return AgentLoop(
        provider=provider or ProviderFactory(config).create_main(),
        registry=create_default_registry(config.workspace_dir, config.time_zone),
        prompt_builder=SystemPromptBuilder(config.agent_name, config.time_zone),
        max_iterations=config.max_iterations,
    )


def describe_failure(error: Exception) -> str:
    """Mensagem segura para o usuário: nunca expõe stack, chaves ou caminhos internos."""
    if isinstance(error, MaxIterationsError):
        logger.warning(str(error))
        return (f'Desculpe, desisti do processamento: atingi o limite de {error.max_iterations} iterações '
                'sem chegar a uma resposta.')
    if isinstance(error, AllProvidersFailedError):
        return f'API Provider {", ".join(error.providers)} falhou. Tente novamente em instantes.'
    if isinstance(error, LlmProviderError):
        logger.error('Falha no provedor de LLM: %s', error)
        return f'API Provider {error.provider} falhou. Tente novamente em instantes.'
    logger.exception('Erro inesperado no pipeline', exc_info=error)
    return 'Erro interno ao processar sua mensagem.'


@dataclass
class AgentReply:
    text: str
    skill_name: str | None = None
    is_error: bool = False


class AgentService:
    """
    Pipeline sem estado de uma mensagem: skills (catálogo → roteador → injeção) → AgentLoop.
    Quem chama cuida do histórico (memória), então web e Telegram podem reaproveitar o mesmo serviço.
    """

    def __init__(self, loop: AgentLoop, router: SkillRouter, skills: SkillSource):
        self.loop = loop
        self.router = router
        self.skills = skills

    @classmethod
    def from_config(cls, config: AgentConfig, skills: SkillSource,
                    provider: LlmProvider | None = None) -> 'AgentService':
        """Com `provider`, ele é usado também no roteador; sem, valem `LLM_PROVIDER` e `ROUTER_PROVIDER`."""
        factory = ProviderFactory(config)
        return cls(
            loop=build_agent_loop(config, provider or factory.create_main()),
            router=SkillRouter(provider or factory.create_router()),
            skills=skills,
        )

    def reply(self, history: list[ChatMessage], audio_reply: bool = False,
              on_observation: Callable[[ToolObservation], None] | None = None,
              previous_skill: str | None = None) -> AgentReply:
        """
        `history` termina com a mensagem atual do usuário, usada para escolher a skill. `previous_skill` é a
        skill da resposta anterior; junto com o texto dela, ajuda o roteador a reconhecer continuações.
        """
        skill_name = None
        try:
            available = self.skills.load_all()
            user_text, last_reply = _last_turn(history)
            skill_name = self.router.route(user_text, available, previous_skill=previous_skill, last_reply=last_reply)
            if skill_name:
                logger.info('Router escolheu a skill "%s".', skill_name)
            else:
                logger.info('Router: nenhuma skill (chat livre).')
            skill = next((ActiveSkill(s.name, s.content) for s in available if s.name == skill_name), None)
            if skill:
                logger.info('Skill "%s" injetada (%d caracteres).', skill.name, len(skill.content))
            answer = self.loop.run(AgentRunInput(
                history=history, available_skills=available, skill=skill,
                audio_reply=audio_reply, on_observation=on_observation,
            ))
            return AgentReply(text=answer, skill_name=skill_name)
        except Exception as error:
            return AgentReply(text=describe_failure(error), skill_name=skill_name, is_error=True)


def _last_turn(history: list[ChatMessage]) -> tuple[str, str | None]:
    """Mensagem atual do usuário e a resposta do assistente que veio antes dela (se houver)."""
    user_index = next((i for i in range(len(history) - 1, -1, -1)
                       if history[i].role == 'user' and history[i].content), None)
    if user_index is None:
        return '', None
    last_reply = next((m.content for m in reversed(history[:user_index]) if m.role == 'assistant' and m.content), None)
    return history[user_index].content, last_reply
