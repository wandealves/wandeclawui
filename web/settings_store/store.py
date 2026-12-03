"""
Configuração efetiva: o ambiente (que já inclui o `.env`) com os valores salvos pela web por cima.
Todo o código lê a configuração por aqui, então uma mudança na web vale na próxima mensagem.
"""

import os
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import DatabaseError

from .crypto import SecretUnreadable, decrypt, encrypt
from .models import Setting
from .registry import FIELDS, Field


class InvalidValue(ValueError):
    pass


def _saved() -> dict[str, Setting]:
    try:
        return {setting.key: setting for setting in Setting.objects.all()}
    except DatabaseError:
        # Banco ainda sem a tabela (antes do migrate): vale só o .env.
        return {}


def _plain(setting: Setting) -> str:
    return decrypt(setting.value) if setting.is_secret else setting.value


def effective_env() -> dict[str, str]:
    env = dict(os.environ)
    for key, setting in _saved().items():
        try:
            env[key] = _plain(setting)
        except SecretUnreadable:
            continue
    return env


@dataclass
class FieldState:
    field: Field
    value: str
    # "web", ".env" ou "padrão"
    source: str
    unreadable: bool = False

    @property
    def masked(self) -> str:
        """Como o segredo aparece na tela: nunca o valor inteiro."""
        if not self.value:
            return ''
        return f'definido · termina em …{self.value[-4:]}' if len(self.value) > 8 else 'definido'

    @property
    def selected(self) -> list[str]:
        return [item.strip() for item in self.value.split(',') if item.strip()]


def field_states() -> dict[str, FieldState]:
    saved = _saved()
    states = {}
    for key, item in FIELDS.items():
        if key in saved:
            try:
                states[key] = FieldState(item, _plain(saved[key]), 'web')
            except SecretUnreadable:
                states[key] = FieldState(item, os.environ.get(key, ''), 'web', unreadable=True)
        elif key in os.environ:
            states[key] = FieldState(item, os.environ[key], '.env')
        else:
            states[key] = FieldState(item, item.default, 'padrão')
    return states


def normalize(item: Field, raw: str | list[str]) -> str:
    """Valida e normaliza o valor enviado pelo formulário."""
    if item.kind == 'multichoice':
        values = raw if isinstance(raw, list) else [part for part in raw.split(',')]
        values = [value.strip().lower() for value in values if value.strip()]
        valid = {key for key, _ in item.choices}
        invalid = [value for value in values if value not in valid]
        if invalid:
            raise InvalidValue(f'Opção inválida: {", ".join(invalid)}.')
        return ','.join(dict.fromkeys(values))

    value = (raw if isinstance(raw, str) else ','.join(raw)).replace('\0', '').strip()
    if item.kind == 'bool':
        return 'true' if value.lower() in ('true', 'on', '1') else 'false'
    if not value:
        if not item.allow_empty:
            raise InvalidValue('Este campo não pode ficar vazio.')
        return ''
    if item.kind == 'int':
        if not re.fullmatch(r'\d+', value) or int(value) < item.min_value:
            raise InvalidValue(f'Use um número inteiro a partir de {item.min_value}.')
        return str(int(value))
    if item.kind == 'choice':
        if value not in {key for key, _ in item.choices}:
            raise InvalidValue('Opção inválida.')
        return value
    if item.kind == 'id_list':
        parts = [part.strip() for part in value.split(',') if part.strip()]
        if not all(re.fullmatch(r'-?\d+', part) for part in parts):
            raise InvalidValue('Use só IDs numéricos separados por vírgula.')
        return ','.join(dict.fromkeys(parts))
    if item.key == 'AGENT_TIME_ZONE':
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise InvalidValue('Fuso horário desconhecido.') from None
    return value


def set_value(key: str, value: str, user=None) -> Setting:
    item = FIELDS[key]
    secret = item.kind == 'secret'
    setting, _ = Setting.objects.update_or_create(
        key=key, defaults={'value': encrypt(value) if secret else value, 'is_secret': secret, 'updated_by': user})
    return setting


def reset(key: str) -> None:
    """Apaga o valor da web: volta a valer o `.env` (ou o padrão)."""
    Setting.objects.filter(key=key).delete()


def saved_count() -> int:
    try:
        return Setting.objects.count()
    except DatabaseError:
        return 0
