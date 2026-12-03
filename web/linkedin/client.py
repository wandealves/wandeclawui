"""Publica posts de texto no perfil do usuário pela Posts API do LinkedIn."""

import json
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import httpx

logger = logging.getLogger('wandeclaw.linkedin')

POSTS_URL = 'https://api.linkedin.com/rest/posts'
DEFAULT_TIMEOUT_MS = 30_000
# Limite documentado para posts na UGC API; a doc da Posts API não informa um número.
MAX_POST_LENGTH = 3000
# Hashtag (mantida como está) ou caractere reservado do formato `little`.
LITTLE_TOKEN = re.compile(r'(?<!\w)#[^\W_]+|[|{}@\[\]()<>#\\*_~]')


@dataclass(frozen=True)
class LinkedInCredentials:
    access_token: str
    person_urn: str
    api_version: str = '202610'

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> 'LinkedInCredentials | None':
        """`None` quando o token ou o URN não estão no `.env`: os rascunhos aparecem sem o botão Publicar."""
        env = os.environ if env is None else env
        token = (env.get('LINKEDIN_ACCESS_TOKEN') or '').strip()
        urn = (env.get('LINKEDIN_PERSON_URN') or '').strip()
        if not token or not urn:
            return None
        return cls(token, urn, (env.get('LINKEDIN_API_VERSION') or '').strip() or '202610')


class LinkedInPublishError(Exception):
    """
    `rejected`: o LinkedIn recusou (4xx), nada foi publicado e pode tentar de novo.
    `ambiguous`: timeout, rede ou 5xx; o post pode ter saído, então não se repete sozinho.
    """

    def __init__(self, message: str, kind: Literal['rejected', 'ambiguous'], status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


def escape_commentary(text: str) -> str:
    """O `commentary` usa o formato `little`: reservados sem escape podem cortar o texto publicado."""
    return LITTLE_TOKEN.sub(lambda match: match.group(0) if len(match.group(0)) > 1 else f'\\{match.group(0)}', text)


class LinkedInClient:
    def __init__(self, credentials: LinkedInCredentials, client: httpx.Client | None = None,
                 timeout_ms: int = DEFAULT_TIMEOUT_MS):
        self.credentials = credentials
        self._client = client or httpx.Client()
        self.timeout_ms = timeout_ms

    def publish(self, text: str) -> str | None:
        """Retorna o link do post, ou `None` se o LinkedIn não informar o identificador."""
        body = {
            'author': self.credentials.person_urn,
            'commentary': escape_commentary(text),
            'visibility': 'PUBLIC',
            'distribution': {'feedDistribution': 'MAIN_FEED', 'targetEntities': [], 'thirdPartyDistributionChannels': []},
            'lifecycleState': 'PUBLISHED',
            'isReshareDisabledByAuthor': False,
        }
        try:
            response = self._client.post(
                POSTS_URL,
                content=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                headers={
                    'Authorization': f'Bearer {self.credentials.access_token}',
                    'Content-Type': 'application/json',
                    'Linkedin-Version': self.credentials.api_version,
                    'X-Restli-Protocol-Version': '2.0.0',
                },
                timeout=self.timeout_ms / 1000,
            )
        except httpx.HTTPError as error:
            logger.error('Sem resposta do LinkedIn: %s', error)
            raise LinkedInPublishError('Sem resposta do LinkedIn.', 'ambiguous') from None

        if response.status_code >= 400:
            logger.error('LinkedIn respondeu %s: %s', response.status_code, response.text[:300])
            kind = 'ambiguous' if response.status_code >= 500 else 'rejected'
            raise LinkedInPublishError(f'LinkedIn respondeu {response.status_code}.', kind, response.status_code)

        urn = response.headers.get('x-restli-id')
        return f'https://www.linkedin.com/feed/update/{urn}/' if urn else None


def is_configured() -> bool:
    from settings_store.store import effective_env

    return LinkedInCredentials.from_env(effective_env()) is not None


def get_client() -> LinkedInClient | None:
    from settings_store.store import effective_env

    credentials = LinkedInCredentials.from_env(effective_env())
    return LinkedInClient(credentials) if credentials else None
