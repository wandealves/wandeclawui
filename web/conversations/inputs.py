"""Transforma o que o usuário enviou no chat (texto, documento ou áudio) na mensagem para o agente."""

import logging
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from django.core.files.uploadedfile import UploadedFile

from media import documents
from media.config import MediaConfig
from media.speech import (SpeechToTextUnavailableError, audio_extension, create_speech_to_text,
                          declined_audio_reply, is_audio, wants_audio_reply)

logger = logging.getLogger('wandeclaw.web')

MESSAGES = {
    'unsupported': 'No momento, só consigo processar texto estruturado (.md), áudio e PDF.',
    'whisper_unavailable': 'Não consegui inicializar o Whisper local agora.',
    'audio_failed': 'Falha ao processar o áudio: arquivo grande demais ou falha no serviço.',
    'empty_audio': 'Áudio vazio captado. Pode reenviar?',
}


class InputRejected(Exception):
    """A entrada não pôde ser usada; a mensagem é mostrada ao usuário e nada é gravado."""


@dataclass
class PreparedInput:
    content: str
    metadata: dict = field(default_factory=dict)
    audio_reply: bool = False


def _too_large(max_bytes: int) -> str:
    return f'Documento muito grande. O limite para extração de texto é {round(max_bytes / 1024 / 1024)} MB.'


def prepare_input(text: str, upload: UploadedFile | None, config: MediaConfig, voice_id: str) -> PreparedInput | None:
    """`None` quando não há nada para enviar."""
    text = text.replace('\0', '').strip()
    if upload is None:
        if not text:
            return None
        audio = wants_audio_reply(text)
        return PreparedInput(text, _audio_metadata(voice_id) if audio else {}, audio)
    if is_audio(upload.name, upload.content_type):
        return _prepare_audio(text, upload, config, voice_id)
    return _prepare_document(text, upload, config, voice_id)


def _audio_metadata(voice_id: str) -> dict:
    return {'requires_audio_reply': True, 'voice_id': voice_id}


def _prepare_document(caption: str, upload: UploadedFile, config: MediaConfig, voice_id: str) -> PreparedInput:
    kind = documents.detect(upload.name, upload.content_type)
    if kind is None:
        raise InputRejected(MESSAGES['unsupported'])
    name = Path(upload.name).name
    try:
        content = documents.extract(upload.file, kind, upload.size, config.max_document_bytes)
    except documents.DocumentTooLargeError:
        raise InputRejected(_too_large(config.max_document_bytes)) from None
    except documents.DocumentReadError:
        logger.exception('Falha ao ler o documento "%s"', name)
        raise InputRejected(f'Não consegui ler o documento {name}. Ele pode estar corrompido.') from None

    audio = wants_audio_reply(caption)
    metadata = {'document': {'name': name, 'kind': kind, 'chars': len(content)}, 'caption': caption}
    if audio:
        metadata |= _audio_metadata(voice_id)
    return PreparedInput(documents.document_message(caption, name, content), metadata, audio)


def _prepare_audio(caption: str, upload: UploadedFile, config: MediaConfig, voice_id: str) -> PreparedInput:
    if upload.size > config.max_audio_bytes:
        raise InputRejected(MESSAGES['audio_failed'])
    try:
        speech = create_speech_to_text(config)
    except ValueError:
        logger.exception('Configuração do Whisper inválida')
        raise InputRejected(MESSAGES['whisper_unavailable']) from None

    # O áudio só existe durante a transcrição (como no bot): o arquivo temporário é sempre removido.
    with tempfile.TemporaryDirectory(prefix='wandeclaw-audio-') as work_dir:
        path = Path(work_dir) / f'audio{audio_extension(upload.name, upload.content_type)}'
        with path.open('wb') as destination:
            for chunk in upload.chunks():
                destination.write(chunk)
        try:
            transcript = speech.transcribe(path)
        except SpeechToTextUnavailableError:
            logger.exception('Whisper indisponível')
            raise InputRejected(MESSAGES['whisper_unavailable']) from None
        except Exception:
            logger.exception('Falha ao transcrever o áudio')
            raise InputRejected(MESSAGES['audio_failed']) from None

    transcript = transcript.replace('\0', '').strip()
    # Áudio mudo não polui o agente.
    if not transcript:
        raise InputRejected(MESSAGES['empty_audio'])

    # Mensagem de voz pede resposta em voz por padrão, salvo negação explícita na legenda.
    audio = not declined_audio_reply(caption)
    metadata = {'input': 'audio', 'transcript': transcript, 'caption': caption}
    if audio:
        metadata |= _audio_metadata(voice_id)
    return PreparedInput(f'{caption}\n\n{transcript}' if caption else transcript, metadata, audio)
