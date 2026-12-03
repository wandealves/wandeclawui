import re

DRAFT_BLOCK = re.compile(r'<linkedin-post>(.*?)</linkedin-post>', re.DOTALL)


def extract_drafts(content: str) -> tuple[list[str], str]:
    """Separa os blocos `<linkedin-post>` da resposta. Blocos vazios não viram rascunho."""
    drafts = [text for text in (match.group(1).strip() for match in DRAFT_BLOCK.finditer(content)) if text]
    remainder = re.sub(r'\n{3,}', '\n\n', DRAFT_BLOCK.sub('', content)).strip()
    return drafts, remainder
