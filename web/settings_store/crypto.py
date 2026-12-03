"""Criptografia dos segredos salvos pela web, com chave derivada do DJANGO_SECRET_KEY."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


class SecretUnreadable(Exception):
    """O segredo foi salvo com outro DJANGO_SECRET_KEY e não pode mais ser lido."""


def _fernet() -> Fernet:
    digest = hashlib.sha256(b'wandeclaw-settings:' + settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        raise SecretUnreadable() from None
