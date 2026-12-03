import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from llm.types import ChatMessage, LlmProvider, ToolCall

from .prompt import PromptContext, SystemPromptBuilder
from .skills import ActiveSkill, SkillMetadata
from .tools.base import ToolRegistry

logger = logging.getLogger('wandeclaw.agent')


def preview(text: str, limit: int = 120) -> str:
    flat = ' '.join(text.split())
    return flat if len(flat) <= limit else f'{flat[:limit]}…'


@dataclass
class ToolObservation:
    tool_call_id: str
    name: str
    arguments: str
    output: str


@dataclass
class AgentRunInput:
    history: list[ChatMessage]
    available_skills: list[SkillMetadata] = field(default_factory=list)
    skill: ActiveSkill | None = None
    # A resposta será convertida em voz (TTS).
    audio_reply: bool = False
    # Chamado a cada observação de ferramenta (ex.: para persistir na memória).
    on_observation: Callable[[ToolObservation], None] | None = None


class MaxIterationsError(Exception):
    def __init__(self, max_iterations: int):
        super().__init__(f'Limite de {max_iterations} iterações atingido sem resposta final.')
        self.max_iterations = max_iterations


def _error(message: str) -> str:
    return json.dumps({'error': message}, ensure_ascii=False)


class AgentLoop:
    """Motor ReAct: Thought → Action → Observation, repetido até uma resposta final ou até `max_iterations`."""

    def __init__(self, provider: LlmProvider, registry: ToolRegistry, prompt_builder: SystemPromptBuilder,
                 max_iterations: int):
        self.provider = provider
        self.registry = registry
        self.prompt_builder = prompt_builder
        self.max_iterations = max_iterations

    def run(self, run_input: AgentRunInput) -> str:
        system = self.prompt_builder.build(PromptContext(
            available_skills=run_input.available_skills,
            skill=run_input.skill,
            tool_names=self.registry.names(),
            audio_reply=run_input.audio_reply,
        ))
        messages = [ChatMessage(role='system', content=system), *run_input.history]
        tools = self.registry.definitions()

        for iteration in range(1, self.max_iterations + 1):
            logger.info('── Iteração %d/%d (%s)', iteration, self.max_iterations, self.provider.name)
            response = self.provider.chat(messages, tools=tools)
            content = (response.content or '').strip()

            if not response.tool_calls:
                if content:
                    logger.info('✅ Answer: %s', preview(content))
                    return content
                logger.warning('Resposta vazia do LLM; solicitando resposta final.')
                messages.append(ChatMessage(role='user', content='Sua última resposta veio vazia. Responda ao usuário agora.'))
                continue

            if content:
                logger.info('💭 Thought: %s', preview(content))
            messages.append(ChatMessage(role='assistant', content=content, tool_calls=response.tool_calls))

            # Ferramentas executadas em sequência, na ordem pedida pelo LLM (NG-02).
            for call in response.tool_calls:
                observation = self._execute_tool_call(call)
                logger.info('👁️  Observation: %s', preview(observation))
                messages.append(ChatMessage(role='tool', content=observation, tool_call_id=call.id))
                if run_input.on_observation:
                    run_input.on_observation(ToolObservation(call.id, call.name, call.arguments, observation))

        raise MaxIterationsError(self.max_iterations)

    def _execute_tool_call(self, call: ToolCall) -> str:
        logger.info('🔧 Action: %s(%s)', call.name, preview(call.arguments or '', 200))
        tool = self.registry.get(call.name)
        if not tool:
            return _error(f'Ferramenta "{call.name}" não existe. Disponíveis: {", ".join(self.registry.names())}')

        try:
            args = json.loads(call.arguments) if (call.arguments or '').strip() else {}
        except ValueError:
            # EC-01: JSON malformado vira observação para o LLM corrigir.
            return _error('JSON inválido, reenvie a estrutura corrigida por favor.')

        validation_error = tool.validate(args)
        if validation_error:
            return _error(f'Argumentos inválidos: {validation_error}. Reenvie seguindo o schema.')

        try:
            return tool.execute(args)
        except Exception as error:
            # EC-02: erro da ferramenta volta como observação.
            return _error(str(error))
