import subprocess
from pathlib import Path


class ProcessError(Exception):
    def __init__(self, command: str, reason: str, message: str):
        super().__init__(message)
        self.command = command
        # "not_found", "timeout" ou "failed".
        self.reason = reason


def run_process(command: str, args: list[str], timeout_ms: int, input_text: str | None = None,
                cwd: str | Path | None = None) -> str:
    """Executa um binário externo (sem shell) com timeout; o processo é morto se estourar."""
    try:
        result = subprocess.run(
            [command, *args], input=input_text if input_text is not None else '', capture_output=True,
            text=True, encoding='utf-8', errors='replace', timeout=timeout_ms / 1000, cwd=cwd,
        )
    except FileNotFoundError:
        raise ProcessError(command, 'not_found', f'Comando "{command}" não encontrado no PATH.') from None
    except subprocess.TimeoutExpired:
        raise ProcessError(command, 'timeout', f'"{command}" excedeu {timeout_ms}ms e foi encerrado.') from None
    if result.returncode != 0:
        detail = ' | '.join(result.stderr.strip().splitlines()[-3:])
        raise ProcessError(command, 'failed', f'"{command}" falhou (código {result.returncode}): {detail}')
    return result.stdout
