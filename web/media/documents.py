"""Converte documentos recebidos (PDF e Markdown) em texto para o agente."""

import re
from pathlib import Path
from typing import BinaryIO, Literal

from pypdf import PdfReader
from pypdf.errors import PdfReadError

DocumentKind = Literal['pdf', 'markdown']

# Texto extraído acima disso é truncado (a memória também limita cada mensagem).
MAX_DOCUMENT_CHARS = 90_000


class DocumentTooLargeError(Exception):
    def __init__(self, max_bytes: int):
        super().__init__(f'Documento excede o limite de {round(max_bytes / 1024 / 1024)} MB.')
        self.max_bytes = max_bytes


class DocumentReadError(Exception):
    """Documento corrompido ou ilegível."""


def detect(file_name: str | None, mime_type: str | None) -> DocumentKind | None:
    """Identifica o tipo pelo mimetype ou extensão; `None` = não suportado."""
    extension = Path(file_name or '').suffix.lower()
    if mime_type == 'application/pdf' or extension == '.pdf':
        return 'pdf'
    if extension in ('.md', '.markdown') or mime_type == 'text/markdown':
        return 'markdown'
    return None


def clean(text: str) -> str:
    text = re.sub(r'\n{3,}', '\n\n', text.replace('\0', '')).strip()
    if len(text) > MAX_DOCUMENT_CHARS:
        return f'{text[:MAX_DOCUMENT_CHARS]}\n[... documento truncado em {MAX_DOCUMENT_CHARS} caracteres]'
    return text


def extract(stream: BinaryIO, kind: DocumentKind, size: int, max_bytes: int) -> str:
    if size > max_bytes:
        raise DocumentTooLargeError(max_bytes)
    try:
        if kind == 'pdf':
            text = ''.join(page.extract_text() or '' for page in PdfReader(stream).pages)
        else:
            text = stream.read().decode('utf-8', errors='replace')
    except (PdfReadError, ValueError, OSError) as error:
        raise DocumentReadError(str(error)) from None
    return clean(text)


def document_message(caption: str, file_name: str, content: str) -> str:
    """Mensagem enviada ao agente, no mesmo formato do bot."""
    body = content or '(Não foi possível extrair texto deste documento.)'
    return f'{caption or "Analise o documento anexado."}\n\n<documento nome="{file_name}">\n{body}\n</documento>'
