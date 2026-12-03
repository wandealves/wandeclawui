"""Configuração do agente, lida das mesmas variáveis de ambiente do `.env` do bot."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


def _positive_int(raw: str | None, fallback: int) -> int:
    try:
        value = int(raw or '')
    except ValueError:
        return fallback
    return value if value > 0 else fallback


def _parse_list(raw: str | None) -> list[str]:
    return [item.strip().lower() for item in (raw or '').split(',') if item.strip()]


def _parse_permissions(raw: str | None) -> dict[str, str]:
    """Formato "bash=deny,edit=allow"; o padrão nega Bash e acesso fora do workspace."""
    source = (raw or '').strip() or 'bash=deny,external_directory=deny'
    rules: dict[str, str] = {}
    for pair in source.split(','):
        tool, _, action = (part.strip() for part in pair.partition('='))
        # "ask" não é aceito: em modo headless não há quem responda.
        if tool and action in ('allow', 'deny'):
            rules[tool] = action
    return rules


@dataclass(frozen=True)
class ClaudeCodeConfig:
    command: str = 'claude'
    model: str | None = None
    allowed_tools: str = 'Read,Edit,Write,Glob,Grep,WebSearch,WebFetch'
    permission_mode: str = 'dontAsk'


@dataclass(frozen=True)
class OpenCodeConfig:
    command: str = 'opencode'
    model: str | None = None
    agent: str | None = None
    permissions: dict[str, str] = field(default_factory=lambda: _parse_permissions(None))
    auto_approve: bool = False


@dataclass(frozen=True)
class AgentConfig:
    llm_provider: str = 'gemini'
    fallback_providers: list[str] = field(default_factory=list)
    router_provider: str | None = None
    llm_timeout_ms: int = 120_000
    cli_timeout_ms: int = 300_000
    agent_name: str = 'WandeClaw'
    max_iterations: int = 5
    memory_window_size: int = 20
    workspace_dir: str = 'workspace'
    time_zone: str = 'America/Sao_Paulo'
    claude_code: ClaudeCodeConfig = field(default_factory=ClaudeCodeConfig)
    open_code: OpenCodeConfig = field(default_factory=OpenCodeConfig)
    env: Mapping[str, str] = field(default_factory=dict, repr=False)

    def value(self, name: str) -> str | None:
        """Valor de uma variável (ex.: API key), ou `None` se vazia."""
        return (self.env.get(name) or '').strip() or None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, base_dir: Path | None = None) -> AgentConfig:
        """
        `base_dir` resolve caminhos relativos (ex.: `WORKSPACE_DIR=./workspace`). Use a raiz do
        repositório para compartilhar o workspace com o bot em Node.
        """
        env = os.environ if env is None else env
        get = lambda name: (env.get(name) or '').strip() or None  # noqa: E731
        workspace = Path(get('WORKSPACE_DIR') or './workspace')
        if not workspace.is_absolute():
            workspace = (base_dir or Path.cwd()) / workspace
        return cls(
            llm_provider=(get('LLM_PROVIDER') or 'gemini').lower(),
            fallback_providers=_parse_list(env.get('LLM_FALLBACK_PROVIDERS')),
            router_provider=(get('ROUTER_PROVIDER') or '').lower() or None,
            llm_timeout_ms=_positive_int(env.get('LLM_TIMEOUT_MS'), 120_000),
            cli_timeout_ms=_positive_int(env.get('CLI_TIMEOUT_MS'), 300_000),
            agent_name=get('AGENT_NAME') or 'WandeClaw',
            # EC-03 (agent-loop): sem MAX_ITERATIONS válido, o fallback é 5.
            max_iterations=_positive_int(env.get('MAX_ITERATIONS'), 5),
            memory_window_size=_positive_int(env.get('MEMORY_WINDOW_SIZE'), 20),
            workspace_dir=str(workspace.resolve()),
            time_zone=get('AGENT_TIME_ZONE') or 'America/Sao_Paulo',
            claude_code=ClaudeCodeConfig(
                command=get('CLAUDE_CODE_COMMAND') or 'claude',
                model=get('CLAUDE_CODE_MODEL'),
                # Vazio desliga as ferramentas nativas; ausente usa o padrão.
                allowed_tools=''.join(env.get('CLAUDE_CODE_ALLOWED_TOOLS', ClaudeCodeConfig.allowed_tools).split()),
                permission_mode=get('CLAUDE_CODE_PERMISSION_MODE') or 'dontAsk',
            ),
            open_code=OpenCodeConfig(
                command=get('OPENCODE_COMMAND') or 'opencode',
                model=get('OPENCODE_MODEL'),
                agent=get('OPENCODE_AGENT'),
                permissions=_parse_permissions(env.get('OPENCODE_PERMISSIONS')),
                auto_approve=(get('OPENCODE_AUTO_APPROVE') or '').lower() == 'true',
            ),
            env=dict(env),
        )
