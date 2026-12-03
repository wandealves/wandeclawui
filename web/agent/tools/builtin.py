import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from agent.prompt import format_datetime_pt

from .base import BaseTool, ToolArgs, ToolRegistry

MAX_WRITE_BYTES = 1024 * 1024
MAX_READ_CHARS = 100_000


class WorkspaceSandbox:
    """
    Confina as ferramentas de arquivo a um diretório de trabalho, sem expor caminhos absolutos do
    host nas observações enviadas ao LLM.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, relative_path: str) -> Path:
        cleaned = relative_path.replace('\0', '').strip()
        if not cleaned:
            raise ValueError('Caminho vazio.')
        if Path(cleaned).is_absolute():
            raise ValueError('Use um caminho relativo ao workspace, não absoluto.')
        full_path = (self.root / cleaned).resolve()
        if full_path != self.root and not full_path.is_relative_to(self.root):
            raise ValueError('Acesso fora do workspace não é permitido.')
        return full_path

    def relative(self, full_path: Path) -> str:
        return str(full_path.relative_to(self.root)) if full_path != self.root else '.'

    def sanitize(self, error: Exception) -> str:
        """Remove o caminho absoluto do workspace de mensagens de erro (ex.: arquivo inexistente)."""
        return str(error).replace(str(self.root), '<workspace>')


class WorkspaceTool(BaseTool):
    """Base das ferramentas de arquivo: garante que erros de sistema de arquivos não vazem caminhos do host."""

    def __init__(self, sandbox: WorkspaceSandbox):
        self.sandbox = sandbox

    def execute(self, args: ToolArgs) -> str:
        try:
            return self.run(args)
        except Exception as error:
            raise RuntimeError(self.sandbox.sanitize(error)) from None

    def run(self, args: ToolArgs) -> str:
        raise NotImplementedError


class DateTimeTool(BaseTool):
    name = 'get_current_datetime'
    description = 'Retorna a data e a hora atuais da máquina local do usuário.'

    def __init__(self, time_zone: str = 'America/Sao_Paulo'):
        self.time_zone = time_zone

    def execute(self, args: ToolArgs) -> str:
        now = datetime.now(timezone.utc)
        local = now.astimezone(ZoneInfo(self.time_zone))
        return json.dumps({
            'iso': now.isoformat(timespec='milliseconds').replace('+00:00', 'Z'),
            'local': f'{format_datetime_pt(local)}:{local:%S}',
            'timeZone': self.time_zone,
        }, ensure_ascii=False)


class WriteFileTool(WorkspaceTool):
    name = 'write_file'
    description = ('Cria ou sobrescreve um arquivo de texto no workspace local do agente. '
                   'Use caminhos relativos (ex.: "notas/ideias.md").')
    parameters = {
        'type': 'object',
        'properties': {
            'path': {'type': 'string', 'description': 'Caminho relativo ao workspace.'},
            'content': {'type': 'string', 'description': 'Conteúdo completo do arquivo.'},
        },
        'required': ['path', 'content'],
    }

    def run(self, args: ToolArgs) -> str:
        content = str(args['content'])
        if len(content.encode('utf-8')) > MAX_WRITE_BYTES:
            raise ValueError('Conteúdo excede o limite de 1MB.')
        full_path = self.sandbox.resolve(str(args['path']))
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(content, encoding='utf-8')
        return f'Arquivo "{self.sandbox.relative(full_path)}" salvo ({len(content)} caracteres).'


class ReadFileTool(WorkspaceTool):
    name = 'read_file'
    description = 'Lê um arquivo de texto do workspace local do agente.'
    parameters = {
        'type': 'object',
        'properties': {'path': {'type': 'string', 'description': 'Caminho relativo ao workspace.'}},
        'required': ['path'],
    }

    def run(self, args: ToolArgs) -> str:
        content = self.sandbox.resolve(str(args['path'])).read_text(encoding='utf-8')
        if len(content) <= MAX_READ_CHARS:
            return content
        return f'{content[:MAX_READ_CHARS]}\n\n[... arquivo truncado em {MAX_READ_CHARS} caracteres]'


class ListFilesTool(WorkspaceTool):
    name = 'list_files'
    description = 'Lista arquivos e pastas de um diretório do workspace local do agente.'
    parameters = {
        'type': 'object',
        'properties': {
            'path': {'type': 'string', 'description': 'Diretório relativo ao workspace. Padrão: raiz (".").'},
        },
    }

    def run(self, args: ToolArgs) -> str:
        path = args.get('path')
        entries = sorted(self.sandbox.resolve(path if isinstance(path, str) and path else '.').iterdir(),
                         key=lambda entry: entry.name)
        if not entries:
            return 'Diretório vazio.'
        return '\n'.join(f'{"[dir] " if entry.is_dir() else "      "}{entry.name}' for entry in entries)


def create_default_registry(workspace_dir: str, time_zone: str = 'America/Sao_Paulo') -> ToolRegistry:
    """Registro com as ferramentas padrão do agente."""
    sandbox = WorkspaceSandbox(workspace_dir)
    return (ToolRegistry()
            .register(DateTimeTool(time_zone))
            .register(WriteFileTool(sandbox))
            .register(ReadFileTool(sandbox))
            .register(ListFilesTool(sandbox)))
