from django import template

from conversations.files import extract_files
from linkedin.drafts import extract_drafts

register = template.Library()


@register.filter
def split_files(content: str) -> dict:
    """Separa os blocos <arquivo> e <linkedin-post> do texto da resposta para mostrar cada um à parte."""
    files, remainder = extract_files(content or '')
    posts, remainder = extract_drafts(remainder)
    return {'files': list(enumerate(files)), 'posts': posts, 'text': remainder}
