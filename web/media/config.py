"""Configuração de documentos e voz, lida das mesmas variáveis do `.env` do bot."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


def _positive_int(raw: str | None, fallback: int) -> int:
    try:
        value = int(raw or '')
    except ValueError:
        return fallback
    return value if value > 0 else fallback


@dataclass(frozen=True)
class MediaConfig:
    max_document_bytes: int = 20 * 1024 * 1024
    max_audio_bytes: int = 25 * 1024 * 1024
    whisper_backend: str = 'openai'
    whisper_command: str = 'whisper'
    whisper_model: str = 'base'
    whisper_language: str | None = 'pt'
    whisper_timeout_ms: int = 60_000
    ffmpeg_path: str = 'ffmpeg'
    tts_backend: str = 'cli'
    tts_command: str = 'edge-tts'
    tts_voice: str = 'pt-BR-ThalitaMultilingualNeural'
    tts_timeout_ms: int = 60_000

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> MediaConfig:
        env = os.environ if env is None else env
        get = lambda name, default: (env.get(name) or '').strip() or default  # noqa: E731
        mb = 1024 * 1024
        # WHISPER_LANGUAGE vazio = detecção automática do idioma.
        language = env.get('WHISPER_LANGUAGE', 'pt').strip() or None
        return cls(
            max_document_bytes=_positive_int(env.get('MAX_DOCUMENT_MB'), 20) * mb,
            max_audio_bytes=_positive_int(env.get('MAX_AUDIO_MB'), 25) * mb,
            whisper_backend=get('WHISPER_BACKEND', 'openai').lower(),
            whisper_command=get('WHISPER_COMMAND', 'whisper'),
            whisper_model=get('WHISPER_MODEL', 'base'),
            whisper_language=language,
            whisper_timeout_ms=_positive_int(env.get('WHISPER_TIMEOUT_MS'), 60_000),
            ffmpeg_path=get('FFMPEG_PATH', 'ffmpeg'),
            tts_backend=get('TTS_BACKEND', 'cli').lower(),
            tts_command=get('TTS_COMMAND', 'edge-tts'),
            tts_voice=get('TTS_VOICE', 'pt-BR-ThalitaMultilingualNeural'),
            tts_timeout_ms=_positive_int(env.get('TTS_TIMEOUT_MS'), 60_000),
        )
