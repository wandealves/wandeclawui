"""
"Cérebros" que são agentes de linha de comando (Claude Code, OpenCode).

A CLI roda o próprio loop de ferramentas no workspace e devolve só a resposta final, então o
AgentLoop termina na primeira iteração. As ferramentas nativas só são liberadas quando o chamador
oferece tools (o AgentLoop); chamadas sem tools (ex.: roteador de skills) são apenas texto.
"""

import json
import os
import subprocess
from abc import abstractmethod
from dataclasses import dataclass, field

from .types import ChatMessage, LlmProvider, LlmProviderError, LlmResponse, ToolDefinition

NATIVE_TOOLS_NOTE = '\n'.join([
    '## Ferramentas nesta execução',
    'Ignore a lista de ferramentas acima: use as suas ferramentas nativas.',
    'Seu diretório atual é o workspace do agente; crie e leia arquivos somente dentro dele.',
])
TEXT_ONLY_NOTE = '## Ferramentas nesta execução\nNenhuma ferramenta disponível: responda apenas com texto.'
ROLE_LABELS = {'user': 'Usuário', 'assistant': 'Assistente', 'tool': 'Ferramenta'}

# Acima disso o system prompt vai pelo stdin (limite de argumentos no Windows ~32k).
MAX_ARG_CHARS = 24_000

# Publicar no LinkedIn é só do agente: CLIs e outros binários não recebem o token.
SECRET_ENV_VARS = ('LINKEDIN_ACCESS_TOKEN',)


class CliReportedError(Exception):
    """Erro informado pela própria CLI (ex.: modelo inválido, sem login)."""


@dataclass
class CliInvocation:
    args: list[str]
    input: str
    env: dict[str, str] = field(default_factory=dict)


class CliProvider(LlmProvider):
    def __init__(self, command: str, workspace_dir: str, timeout_ms: int):
        self.command = command
        self.workspace_dir = workspace_dir
        self.timeout_ms = timeout_ms

    @abstractmethod
    def build_invocation(self, system: str, prompt: str, with_tools: bool) -> CliInvocation: ...

    @staticmethod
    @abstractmethod
    def parse_output(stdout: str) -> str: ...

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None,
    ) -> LlmResponse:
        with_tools = bool(tools)
        system, prompt = self.to_transcript(messages)
        system = '\n\n'.join(part for part in (system, NATIVE_TOOLS_NOTE if with_tools else TEXT_ONLY_NOTE) if part)
        invocation = self.build_invocation(system, prompt, with_tools)
        stdout = self._run(invocation)
        try:
            return LlmResponse(content=self.parse_output(stdout))
        except Exception as error:
            raise LlmProviderError(self.name, str(error)) from None

    def _run(self, invocation: CliInvocation) -> str:
        env = {**os.environ, **invocation.env}
        for name in SECRET_ENV_VARS:
            env.pop(name, None)
        os.makedirs(self.workspace_dir, exist_ok=True)
        try:
            result = subprocess.run(
                [self.command, *invocation.args],
                input=invocation.input,
                capture_output=True,
                text=True,
                encoding='utf-8',
                timeout=self.timeout_ms / 1000,
                cwd=self.workspace_dir,
                env=env,
            )
        except FileNotFoundError:
            raise LlmProviderError(
                self.name, f'CLI "{self.command}" não encontrada — instale-a ou ajuste o comando no .env'
            ) from None
        except subprocess.TimeoutExpired:
            raise LlmProviderError(self.name, f'"{self.command}" excedeu {self.timeout_ms}ms e foi encerrado.') from None

        if result.returncode != 0:
            # Erros reportados pela própria CLI (JSON no stdout) são mais úteis que o stderr.
            try:
                self.parse_output(result.stdout)
            except CliReportedError as reported:
                raise LlmProviderError(self.name, str(reported)) from None
            except Exception:
                pass
            detail = ' | '.join(result.stderr.strip().splitlines()[-3:])
            raise LlmProviderError(self.name, f'"{self.command}" falhou (código {result.returncode}): {detail}')
        return result.stdout

    @staticmethod
    def to_transcript(messages: list[ChatMessage]) -> tuple[str, str]:
        """Separa o system prompt e achata o histórico num único prompt de texto."""
        system = '\n\n'.join(message.content or '' for message in messages if message.role == 'system')
        turns = [message for message in messages if message.role != 'system' and message.content]
        if not turns:
            return system, ''
        last = turns[-1]
        if len(turns) == 1:
            return system, last.content or ''
        history = '\n\n'.join(f'{ROLE_LABELS[message.role]}: {message.content}' for message in turns[:-1])
        return system, f'<historico>\n{history}\n</historico>\n\nResponda à mensagem atual do usuário:\n{last.content}'


class ClaudeCodeProvider(CliProvider):
    """Claude Code em modo headless (`claude -p`), usando o login da própria CLI."""

    name = 'claude-code'

    def __init__(self, command: str, workspace_dir: str, timeout_ms: int, *, model: str | None,
                 allowed_tools: str, permission_mode: str):
        super().__init__(command, workspace_dir, timeout_ms)
        self.model = model
        self.allowed_tools = allowed_tools
        self.permission_mode = permission_mode

    def build_invocation(self, system: str, prompt: str, with_tools: bool) -> CliInvocation:
        args = ['-p', '--output-format', 'json', '--no-session-persistence', '--strict-mcp-config']
        if self.model:
            args += ['--model', self.model]
        if with_tools and self.allowed_tools:
            # --tools restringe o conjunto; --allowedTools aprova sem perguntar; o resto é negado.
            args += ['--tools', self.allowed_tools, '--allowedTools', self.allowed_tools]
            args += ['--permission-mode', self.permission_mode]
        else:
            args += ['--tools', '']
        if len(system) <= MAX_ARG_CHARS:
            return CliInvocation(args=[*args, '--append-system-prompt', system], input=prompt)
        return CliInvocation(args=args, input=f'<instrucoes_do_sistema>\n{system}\n</instrucoes_do_sistema>\n\n{prompt}')

    @staticmethod
    def parse_output(stdout: str) -> str:
        raw = stdout.strip()
        if not raw:
            raise ValueError('Claude Code não retornou resposta.')
        # Em JSON a saída é um único objeto; por segurança, usa a última linha que for JSON.
        json_lines = [line for line in raw.splitlines() if line.strip().startswith('{')]
        try:
            data = json.loads(json_lines[-1] if json_lines else raw)
        except ValueError:
            raise ValueError(f'Saída inesperada do Claude Code: {raw[:200]}') from None
        subtype = data.get('subtype')
        if data.get('is_error') or (subtype and subtype != 'success'):
            raise CliReportedError(data.get('result') or f'Claude Code terminou com "{subtype or "erro"}".')
        result = (data.get('result') or '').strip()
        if not result:
            raise ValueError('Claude Code retornou resposta vazia.')
        return result


class OpenCodeProvider(CliProvider):
    """OpenCode em modo headless (`opencode run`), usando os provedores configurados nele."""

    name = 'opencode'

    def __init__(self, command: str, workspace_dir: str, timeout_ms: int, *, model: str | None,
                 agent: str | None, permissions: dict[str, str], auto_approve: bool):
        super().__init__(command, workspace_dir, timeout_ms)
        self.model = model
        self.agent = agent
        self.permissions = permissions
        self.auto_approve = auto_approve

    def build_invocation(self, system: str, prompt: str, with_tools: bool) -> CliInvocation:
        args = ['run', '--format', 'json', '--dir', self.workspace_dir]
        if self.model:
            args += ['--model', self.model]
        # Sem tools (ex.: roteador de skills) usa o agente "plan", que não edita nada.
        agent = self.agent if with_tools else 'plan'
        if agent:
            args += ['--agent', agent]
        if with_tools and self.auto_approve:
            args.append('--auto')
        # O OpenCode não tem flag de system prompt: as instruções vão no início da mensagem.
        return CliInvocation(
            args=args,
            input=f'<instrucoes_do_sistema>\n{system}\n</instrucoes_do_sistema>\n\n{prompt}',
            env={'OPENCODE_CONFIG_CONTENT': json.dumps({'permission': self.permissions})},
        )

    @staticmethod
    def parse_output(stdout: str) -> str:
        """Lê os eventos JSON (um por linha) e devolve o texto do último passo que tiver texto."""
        steps: list[list[str]] = [[]]
        for line in stdout.splitlines():
            if not line.strip().startswith('{'):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get('type')
            if kind == 'error':
                error = event.get('error') or {}
                raise CliReportedError(
                    (error.get('data') or {}).get('message') or error.get('name') or 'OpenCode reportou um erro.'
                )
            if kind == 'step_start':
                steps.append([])
            text = (event.get('part') or {}).get('text')
            if kind == 'text' and text:
                steps[-1].append(text)
        with_text = [texts for texts in steps if texts]
        answer = ''.join(with_text[-1]).strip() if with_text else ''
        if not answer:
            raise ValueError('OpenCode não retornou resposta.')
        return answer
