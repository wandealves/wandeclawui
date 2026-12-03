from django import template

from linkedin.client import MAX_POST_LENGTH, is_configured

register = template.Library()


@register.simple_tag
def linkedin_configured() -> bool:
    return is_configured()


@register.simple_tag
def linkedin_max_length() -> int:
    return MAX_POST_LENGTH


@register.simple_tag
def pending_drafts(user) -> int:
    return user.linkedin_drafts.filter(status='pending').count() if user.is_authenticated else 0
