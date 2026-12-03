"""Blocos `<arquivo nome="x.md">...</arquivo>` que o agente usa para entregar documentos."""

import re
from dataclasses import dataclass
from pathlib import PurePath

FILE_BLOCK = re.compile(r'<arquivo\s+nome="([^"]+)"\s*>\r?\n?(.*?)</arquivo>', re.DOTALL)


@dataclass(frozen=True)
class ExtractedFile:
    name: str
    content: str


def safe_name(raw: str) -> str:
    base = re.sub(r'[^\w.\-]+', '_', PurePath(raw.strip().replace('\\', '/')).name).lstrip('.') or 'documento'
    return base if PurePath(base).suffix else f'{base}.md'


def extract_files(content: str) -> tuple[list[ExtractedFile], str]:
    """Separa os arquivos do texto. Devolve os arquivos e o texto restante."""
    files = [ExtractedFile(safe_name(match.group(1)), match.group(2).rstrip()) for match in FILE_BLOCK.finditer(content)]
    remainder = re.sub(r'\n{3,}', '\n\n', FILE_BLOCK.sub('', content)).strip()
    return files, remainder
