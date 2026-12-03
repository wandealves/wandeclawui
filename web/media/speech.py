"""Transcrição (Whisper local) e síntese de voz (edge-tts), pelos mesmos CLIs que o bot usa."""

import tempfile
import unicodedata
import re
from abc import ABC, abstractmethod
from pathlib import Path

from .config import MediaConfig
from .process import ProcessError, run_process

FFMPEG_TIMEOUT_MS = 60_000

AUDIO_EXTENSIONS = {
    'audio/ogg': '.ogg', 'audio/opus': '.ogg', 'audio/webm': '.webm', 'video/webm': '.webm',
    'audio/mpeg': '.mp3', 'audio/mp3': '.mp3', 'audio/mp4': '.m4a', 'audio/x-m4a': '.m4a', 'audio/aac': '.aac',
    'audio/wav': '.wav', 'audio/x-wav': '.wav', 'audio/flac': '.flac',
}


def audio_extension(file_name: str | None, mime_type: str | None) -> str:
    from_name = Path(file_name or '').suffix.lower()
    if re.fullmatch(r'\.[a-z0-9]{1,5}', from_name):
        return from_name
    return AUDIO_EXTENSIONS.get((mime_type or '').split(';')[0].strip(), '.ogg')


def is_audio(file_name: str | None, mime_type: str | None) -> bool:
    base = (mime_type or '').split(';')[0].strip()
    return base.startswith('audio/') or base == 'video/webm' or Path(file_name or '').suffix.lower() in {
        ext for ext in AUDIO_EXTENSIONS.values()}


class SpeechToTextUnavailableError(Exception):
    """O Whisper (ou o ffmpeg do qual ele depende) não está instalado ou acessível."""


class TranscriptionError(Exception):
    """Falha durante a transcrição (timeout, falta de memória, erro do processo)."""


class SpeechToText(ABC):
    def __init__(self, command: str, model: str, language: str | None, timeout_ms: int):
        self.command = command
        self.model = model
        self.language = language
        self.timeout_ms = timeout_ms

    @abstractmethod
    def run(self, audio_path: Path, work_dir: Path) -> Path:
        """Roda o CLI e devolve o caminho do `.txt` gerado."""

    def transcribe(self, audio_path: Path) -> str:
        with tempfile.TemporaryDirectory(prefix='wandeclaw-stt-') as work_dir:
            try:
                transcript = self.run(audio_path, Path(work_dir))
                return ' '.join(transcript.read_text(encoding='utf-8').split())
            except ProcessError as error:
                if error.reason == 'not_found':
                    raise SpeechToTextUnavailableError(str(error)) from None
                raise TranscriptionError(str(error)) from None
            except OSError as error:
                raise TranscriptionError(str(error)) from None


class OpenAIWhisper(SpeechToText):
    """CLI do openai-whisper (`pip install openai-whisper`); lê OGG, WebM e MP3 direto via ffmpeg."""

    def run(self, audio_path: Path, work_dir: Path) -> Path:
        args = [str(audio_path), '--model', self.model, '--output_format', 'txt', '--output_dir', str(work_dir),
                '--fp16', 'False', '--verbose', 'False']
        if self.language:
            args += ['--language', self.language]
        run_process(self.command, args, self.timeout_ms)
        return work_dir / f'{audio_path.stem}.txt'


class WhisperCpp(SpeechToText):
    """whisper.cpp (`whisper-cli`); exige WAV 16 kHz, convertido antes pelo ffmpeg."""

    def __init__(self, *args, ffmpeg_path: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.ffmpeg_path = ffmpeg_path

    def run(self, audio_path: Path, work_dir: Path) -> Path:
        wav = work_dir / 'audio.wav'
        run_process(self.ffmpeg_path, ['-y', '-loglevel', 'error', '-i', str(audio_path), '-ar', '16000', '-ac', '1',
                                       '-c:a', 'pcm_s16le', str(wav)], FFMPEG_TIMEOUT_MS)
        output = work_dir / 'transcript'
        run_process(self.command, ['-m', self.model, '-f', str(wav), '-l', self.language or 'auto', '-otxt',
                                   '-of', str(output), '-np'], self.timeout_ms)
        return output.with_suffix('.txt')


def create_speech_to_text(config: MediaConfig) -> SpeechToText:
    args = (config.whisper_command, config.whisper_model, config.whisper_language, config.whisper_timeout_ms)
    if config.whisper_backend == 'openai':
        return OpenAIWhisper(*args)
    if config.whisper_backend == 'cpp':
        return WhisperCpp(*args, ffmpeg_path=config.ffmpeg_path)
    raise ValueError(f'WHISPER_BACKEND "{config.whisper_backend}" inválido. Use "openai" ou "cpp".')


class TextToSpeech:
    """
    TTS via CLI oficial do edge-tts (`pip install edge-tts`). Na web não existe o backend "npm" do bot:
    qualquer `TTS_BACKEND` usa o CLI.
    """

    def __init__(self, command: str, voice: str, timeout_ms: int):
        self.command = command
        self.voice = voice
        self.timeout_ms = timeout_ms

    def synthesize(self, text: str) -> bytes:
        """Devolve o áudio em MP3."""
        with tempfile.TemporaryDirectory(prefix='wandeclaw-tts-') as work_dir:
            # Texto via arquivo: evita limite de tamanho de argumentos (principalmente no Windows).
            text_path, mp3_path = Path(work_dir) / 'texto.txt', Path(work_dir) / 'audio.mp3'
            text_path.write_text(text, encoding='utf-8')
            run_process(self.command, ['--voice', self.voice, '--file', str(text_path), '--write-media', str(mp3_path)],
                        self.timeout_ms)
            return mp3_path.read_bytes()


def create_text_to_speech(config: MediaConfig) -> TextToSpeech:
    return TextToSpeech(config.tts_command, config.tts_voice, config.tts_timeout_ms)


# Pedidos explícitos de resposta falada (texto já sem acentos e em minúsculas).
AUDIO_REQUESTS = [
    re.compile(r'\b(responda|responde|respondes|fala|fale|manda|mande|envia|envie|grava|grave)\b.{0,40}'
               r'\b(em|por|com|num|via)\s+(audio|voz)\b'),
    re.compile(r'\bfale comigo\b'),
    re.compile(r'\bfala comigo\b'),
    re.compile(r'\bmensagem de voz\b'),
    re.compile(r'\bresposta (em|por) (audio|voz)\b'),
]
# "sem áudio", "não precisa de voz", "nunca em áudio"...
AUDIO_NEGATION = re.compile(r'\b(sem|nao|nunca)\b.{0,30}\b(audio|voz)\b')


def _normalize(text: str | None) -> str:
    decomposed = unicodedata.normalize('NFD', text or '')
    return ''.join(char for char in decomposed if not unicodedata.combining(char)).lower()


def wants_audio_reply(text: str | None) -> bool:
    """Pedido explícito de resposta em áudio. Na dúvida (ex.: há negação), não pede."""
    normalized = _normalize(text)
    if not normalized or AUDIO_NEGATION.search(normalized):
        return False
    return any(pattern.search(normalized) for pattern in AUDIO_REQUESTS)


def declined_audio_reply(text: str | None) -> bool:
    """O usuário recusou explicitamente a resposta em áudio."""
    return bool(AUDIO_NEGATION.search(_normalize(text)))


_SPEECH_RULES = [
    (r'```.*?```', ' ', re.DOTALL),
    (r'`([^`]*)`', r'\1', 0),
    (r'!\[([^\]]*)\]\([^)]*\)', r'\1', 0),
    (r'\[([^\]]+)\]\([^)]*\)', r'\1', 0),
    (r'https?://\S+', ' ', 0),
    (r'^\s{0,3}#{1,6}\s+', '', re.MULTILINE),
    (r'^\s*>\s?', '', re.MULTILINE),
    (r'^\s*([-*+]|\d+[.)])\s+', '', re.MULTILINE),
    (r'^\s*\|?[\s:|-]+\|[\s:|-]*$', '', re.MULTILINE),
    (r'\|', ', ', 0),
    (r'(\*\*|__|~~)(.+?)\1', r'\2', 0),
    (r'(^|[\s(])[*_]([^*_\n]+)[*_]', r'\1\2', 0),
    (r'[ \t]+', ' ', 0),
    (r'^ | $', '', re.MULTILINE),
    (r'\n{2,}', '\n', 0),
]


def to_speech(markdown: str) -> str:
    """Remove a marcação Markdown para o TTS não "ler" símbolos."""
    text = markdown
    for pattern, replacement, flags in _SPEECH_RULES:
        text = re.sub(pattern, replacement, text, flags=flags)
    return text.strip()


def to_ogg_opus(ffmpeg_path: str, source: Path, target: Path) -> None:
    """OGG/Opus, o formato das mensagens de voz do Telegram."""
    run_process(ffmpeg_path, ['-y', '-loglevel', 'error', '-i', str(source), '-c:a', 'libopus', '-b:a', '48k',
                              str(target)], FFMPEG_TIMEOUT_MS)
