import logging
from collections.abc import Callable
from dataclasses import dataclass

from agent.config import AgentConfig

from .cli import ClaudeCodeProvider, OpenCodeProvider
from .fallback import FallbackProvider
from .openai_compatible import DeepSeekProvider, GeminiProvider, GroqProvider, OpenAICompatibleProvider
from .types import LlmProvider

logger = logging.getLogger('wandeclaw.llm')


@dataclass(frozen=True)
class ProviderPreset:
    cls: type[OpenAICompatibleProvider]
    api_key_env: str
    model_env: str
    default_model: str


PRESETS = {
    'gemini': ProviderPreset(GeminiProvider, 'GEMINI_API_KEY', 'GEMINI_MODEL', 'gemini-2.5-flash'),
    'deepseek': ProviderPreset(DeepSeekProvider, 'DEEPSEEK_API_KEY', 'DEEPSEEK_MODEL', 'deepseek-chat'),
    'groq': ProviderPreset(GroqProvider, 'GROQ_API_KEY', 'GROQ_MODEL', 'llama-3.3-70b-versatile'),
}

# Agentes de linha de comando: usam o login da própria CLI, sem API key no .env.
CLI_PRESETS: dict[str, Callable[[AgentConfig], LlmProvider]] = {
    'claude-code': lambda config: ClaudeCodeProvider(
        config.claude_code.command, config.workspace_dir, config.cli_timeout_ms,
        model=config.claude_code.model,
        allowed_tools=config.claude_code.allowed_tools,
        permission_mode=config.claude_code.permission_mode,
    ),
    'opencode': lambda config: OpenCodeProvider(
        config.open_code.command, config.workspace_dir, config.cli_timeout_ms,
        model=config.open_code.model,
        agent=config.open_code.agent,
        permissions=config.open_code.permissions,
        auto_approve=config.open_code.auto_approve,
    ),
}


class ProviderFactory:
    """Factory dos "cérebros" do agente. Trocar `LLM_PROVIDER` no `.env` troca o provedor."""

    def __init__(self, config: AgentConfig):
        self.config = config

    @staticmethod
    def available_providers() -> list[str]:
        return [*PRESETS, *CLI_PRESETS]

    @staticmethod
    def is_cli_provider(name: str) -> bool:
        return name in CLI_PRESETS

    def create(self, name: str) -> LlmProvider:
        if name in CLI_PRESETS:
            return CLI_PRESETS[name](self.config)
        preset = PRESETS.get(name)
        if not preset:
            available = ', '.join(self.available_providers())
            raise ValueError(f'Provedor "{name}" desconhecido. Disponíveis: {available}')
        api_key = self.config.value(preset.api_key_env)
        if not api_key:
            raise ValueError(f'Provedor "{name}" sem {preset.api_key_env} configurada no .env')
        model = self.config.value(preset.model_env) or preset.default_model
        return preset.cls(api_key, model, self.config.llm_timeout_ms)

    def create_with_fallback(self, names: list[str]) -> LlmProvider:
        """
        Cria o provedor principal com fallback em cascata. Provedores mal configurados são
        ignorados com aviso; se nenhum restar, falha.
        """
        providers: list[LlmProvider] = []
        for name in dict.fromkeys(names):
            try:
                providers.append(self.create(name))
            except ValueError as error:
                logger.error('Ignorando provedor "%s": %s', name, error)
        if not providers:
            raise ValueError(f'Nenhum provedor de LLM utilizável entre: {", ".join(names)}')
        return providers[0] if len(providers) == 1 else FallbackProvider(providers)

    def create_main(self) -> LlmProvider:
        return self.create_with_fallback([self.config.llm_provider, *self.config.fallback_providers])

    def create_router(self) -> LlmProvider:
        if self.config.router_provider:
            return self.create_with_fallback([self.config.router_provider, self.config.llm_provider])
        return self.create_main()
