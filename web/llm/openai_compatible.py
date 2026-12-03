import json
import time
from typing import Any

import httpx

from .types import ChatMessage, LlmProvider, LlmProviderError, LlmResponse, ToolCall, ToolDefinition


class OpenAICompatibleProvider(LlmProvider):
    """
    Base para provedores que expõem `/chat/completions` no formato OpenAI
    (Gemini, DeepSeek e Groq oferecem essa compatibilidade, incluindo tool calling).
    """

    base_url: str

    def __init__(self, api_key: str, model: str, timeout_ms: int, client: httpx.Client | None = None):
        self.api_key = api_key
        self.model = model
        self.timeout_ms = timeout_ms
        self._client = client or httpx.Client()

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None,
    ) -> LlmResponse:
        body: dict[str, Any] = {'model': self.model, 'messages': [message.to_openai() for message in messages]}
        if tools:
            body['tools'] = tools
            body['tool_choice'] = 'auto'
        if temperature is not None:
            body['temperature'] = temperature

        try:
            response = self._client.post(
                f'{self.base_url}/chat/completions',
                json=body,
                headers={'Authorization': f'Bearer {self.api_key}'},
                timeout=self.timeout_ms / 1000,
            )
        except httpx.TimeoutException:
            raise LlmProviderError(self.name, f'timeout após {self.timeout_ms}ms') from None
        except httpx.HTTPError as error:
            raise LlmProviderError(self.name, f'falha de rede ({error})') from None

        if response.status_code >= 400:
            hint = ' — verifique a API key no .env' if response.status_code in (401, 403) else ''
            raise LlmProviderError(
                self.name, f'HTTP {response.status_code}{hint}: {response.text[:300]}', response.status_code
            )

        try:
            data = response.json()
        except ValueError:
            raise LlmProviderError(self.name, 'resposta não é JSON') from None
        choices = data.get('choices') if isinstance(data, dict) else None
        message = choices[0].get('message') if choices else None
        if not message:
            raise LlmProviderError(self.name, 'resposta sem "choices"')

        raw_calls = message.get('tool_calls') or []
        return LlmResponse(
            content=message.get('content'),
            tool_calls=[self._normalize_tool_call(call, index) for index, call in enumerate(raw_calls)],
        )

    @staticmethod
    def _normalize_tool_call(call: dict[str, Any], index: int) -> ToolCall:
        function = call.get('function') or {}
        args = function.get('arguments')
        return ToolCall(
            id=call.get('id') or f'call_{time.time_ns()}_{index}',
            name=function.get('name') or '',
            arguments=args if isinstance(args, str) else json.dumps(args or {}, ensure_ascii=False),
        )


class GeminiProvider(OpenAICompatibleProvider):
    name = 'gemini'
    base_url = 'https://generativelanguage.googleapis.com/v1beta/openai'


class DeepSeekProvider(OpenAICompatibleProvider):
    name = 'deepseek'
    base_url = 'https://api.deepseek.com'


class GroqProvider(OpenAICompatibleProvider):
    name = 'groq'
    base_url = 'https://api.groq.com/openai/v1'
