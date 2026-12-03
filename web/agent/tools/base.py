import re
from abc import ABC, abstractmethod
from typing import Any

from llm.types import ToolDefinition

ToolArgs = dict[str, Any]
TOOL_NAME = re.compile(r'^[a-zA-Z0-9_-]{1,64}$')


def _matches(value: Any, expected: str) -> bool:
    # bool é subclasse de int em Python: precisa ser excluído de "number"/"integer".
    if expected == 'string':
        return isinstance(value, str)
    if expected == 'boolean':
        return isinstance(value, bool)
    if expected == 'integer':
        return isinstance(value, int) and not isinstance(value, bool) or (
            isinstance(value, float) and value.is_integer())
    if expected == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return True


class BaseTool(ABC):
    """Classe base de toda ferramenta ("braço atuador") que o AgentLoop pode acionar."""

    name: str
    description: str
    parameters: dict[str, Any] = {'type': 'object', 'properties': {}}

    @abstractmethod
    def execute(self, args: ToolArgs) -> str:
        """Executa a ferramenta e devolve a observação (texto) para o LLM."""

    def to_definition(self) -> ToolDefinition:
        return {
            'type': 'function',
            'function': {'name': self.name, 'description': self.description, 'parameters': self.parameters},
        }

    def validate(self, args: Any) -> str | None:
        """Valida os argumentos contra o schema. Retorna a mensagem de erro ou `None`."""
        if not isinstance(args, dict):
            return 'os argumentos devem ser um objeto JSON'
        for key in self.parameters.get('required', []):
            if args.get(key) is None:
                return f'parâmetro obrigatório "{key}" ausente'
        properties = self.parameters.get('properties', {})
        for key, value in args.items():
            schema = properties.get(key)
            if not schema or value is None:
                continue
            if not _matches(value, schema['type']):
                return f'parâmetro "{key}" deve ser do tipo {schema["type"]}'
        return None


class ToolRegistry:
    """Registro dinâmico das ferramentas disponíveis ao AgentLoop."""

    def __init__(self):
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> 'ToolRegistry':
        if not TOOL_NAME.match(tool.name):
            raise ValueError(f'Nome de ferramenta inválido: "{tool.name}"')
        self._tools[tool.name] = tool
        return self

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def definitions(self) -> list[ToolDefinition]:
        return [tool.to_definition() for tool in self._tools.values()]
