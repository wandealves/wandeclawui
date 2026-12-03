import logging

from .types import AllProvidersFailedError, ChatMessage, LlmProvider, LlmResponse, ToolDefinition

logger = logging.getLogger('wandeclaw.llm')


class FallbackProvider(LlmProvider):
    """Tenta os provedores em ordem; se o principal falhar (ex.: 503), usa o próximo."""

    def __init__(self, providers: list[LlmProvider]):
        if not providers:
            raise ValueError('FallbackProvider exige ao menos um provedor.')
        self.providers = providers
        self.name = ' → '.join(provider.name for provider in providers)

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None,
    ) -> LlmResponse:
        for provider in self.providers:
            try:
                return provider.chat(messages, tools=tools, temperature=temperature)
            except Exception:
                logger.exception('Provider "%s" falhou', provider.name)
        raise AllProvidersFailedError([provider.name for provider in self.providers])
