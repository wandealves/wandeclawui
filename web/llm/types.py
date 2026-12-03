"""Tipos comuns a todos os "cérebros" (LLMs) do agente."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal['system', 'user', 'assistant', 'tool']
ToolDefinition = dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str

    def to_openai(self) -> dict[str, Any]:
        return {'id': self.id, 'type': 'function', 'function': {'name': self.name, 'arguments': self.arguments}}


@dataclass
class ChatMessage:
    role: Role
    content: str | None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None

    def to_openai(self) -> dict[str, Any]:
        data: dict[str, Any] = {'role': self.role, 'content': self.content or ''}
        if self.tool_calls:
            data['tool_calls'] = [call.to_openai() for call in self.tool_calls]
        if self.tool_call_id:
            data['tool_call_id'] = self.tool_call_id
        return data


@dataclass
class LlmResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LlmProvider(ABC):
    """Contrato comum a todos os provedores de LLM."""

    name: str

    @abstractmethod
    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None,
    ) -> LlmResponse: ...


class LlmProviderError(Exception):
    def __init__(self, provider: str, message: str, status: int | None = None):
        super().__init__(f'[{provider}] {message}')
        self.provider = provider
        self.status = status


class AllProvidersFailedError(Exception):
    def __init__(self, providers: list[str]):
        super().__init__(f'Todos os provedores de LLM falharam ({", ".join(providers)}).')
        self.providers = providers
