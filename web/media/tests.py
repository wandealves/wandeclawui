import io
import os
import stat
import tempfile
from pathlib import Path
from unittest import skipIf

from django.test import SimpleTestCase

from media import documents
from media.config import MediaConfig
from media.speech import (OpenAIWhisper, SpeechToTextUnavailableError, TextToSpeech, TranscriptionError,
                          audio_extension, create_speech_to_text, declined_audio_reply, is_audio, wants_audio_reply)

SAMPLE_PDF = Path(__file__).resolve().parents[2] / 'harness' / 'tests' / 'fixtures' / 'sample.pdf'
unix_only = skipIf(os.name == 'nt', 'usa script de shell')


def fake_cli(directory: str, body: str) -> str:
    script = Path(directory) / 'fake-cli'
    script.write_text('#!/usr/bin/env python3\nimport sys, pathlib\n' + body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


class DocumentTests(SimpleTestCase):
    def test_detecta_pelo_tipo_ou_extensao(self):
        self.assertEqual(documents.detect('a.PDF', None), 'pdf')
        self.assertEqual(documents.detect('x', 'application/pdf'), 'pdf')
        self.assertEqual(documents.detect('notas.markdown', 'application/octet-stream'), 'markdown')
        self.assertIsNone(documents.detect('planilha.xlsx', 'application/vnd.ms-excel'))

    def test_extrai_pdf_e_markdown(self):
        with SAMPLE_PDF.open('rb') as pdf:
            self.assertEqual(documents.extract(pdf, 'pdf', SAMPLE_PDF.stat().st_size, 10**6), 'Ola PDF de teste')
        markdown = io.BytesIO('# Título\n\n\n\n\nfim\0'.encode())
        self.assertEqual(documents.extract(markdown, 'markdown', 20, 10**6), '# Título\n\nfim')

    def test_limites_e_pdf_corrompido(self):
        with self.assertRaises(documents.DocumentTooLargeError):
            documents.extract(io.BytesIO(b'x'), 'markdown', 2 * 1024 * 1024, 1024 * 1024)
        with self.assertRaises(documents.DocumentReadError):
            documents.extract(io.BytesIO(b'nao e pdf'), 'pdf', 9, 10**6)
        long_text = documents.clean('a' * (documents.MAX_DOCUMENT_CHARS + 10))
        self.assertTrue(long_text.endswith('caracteres]'))

    def test_mensagem_para_o_agente(self):
        self.assertEqual(documents.document_message('', 'a.md', 'texto'),
                         'Analise o documento anexado.\n\n<documento nome="a.md">\ntexto\n</documento>')
        self.assertIn('Não foi possível extrair', documents.document_message('resume', 'b.pdf', ''))


class AudioReplyTests(SimpleTestCase):
    def test_pedido_explicito_de_audio(self):
        for text in ('me responde em áudio', 'Fala comigo', 'manda uma mensagem de voz', 'responda por voz, por favor'):
            with self.subTest(text=text):
                self.assertTrue(wants_audio_reply(text))
        for text in ('oi', 'responde sem áudio, em voz não', 'qual o melhor formato de áudio?', ''):
            with self.subTest(text=text):
                self.assertFalse(wants_audio_reply(text))
        self.assertTrue(declined_audio_reply('nao precisa de voz'))
        self.assertFalse(declined_audio_reply(None))

    def test_tipos_de_audio(self):
        self.assertTrue(is_audio('gravacao.webm', 'audio/webm;codecs=opus'))
        self.assertTrue(is_audio('nota.m4a', 'application/octet-stream'))
        self.assertFalse(is_audio('a.pdf', 'application/pdf'))
        self.assertEqual(audio_extension('blob', 'audio/webm;codecs=opus'), '.webm')
        self.assertEqual(audio_extension('voz.MP3', None), '.mp3')


class SpeechTests(SimpleTestCase):
    def test_config_e_factory(self):
        config = MediaConfig.from_env({'WHISPER_LANGUAGE': '', 'MAX_DOCUMENT_MB': '5', 'WHISPER_BACKEND': 'CPP'})
        self.assertIsNone(config.whisper_language)
        self.assertEqual(config.max_document_bytes, 5 * 1024 * 1024)
        self.assertEqual(type(create_speech_to_text(config)).__name__, 'WhisperCpp')
        with self.assertRaises(ValueError):
            create_speech_to_text(MediaConfig(whisper_backend='nuvem'))

    def test_whisper_ausente(self):
        with self.assertRaises(SpeechToTextUnavailableError):
            OpenAIWhisper('whisper-que-nao-existe-123', 'base', 'pt', 5000).transcribe(Path('a.ogg'))

    @unix_only
    def test_whisper_le_o_txt_gerado(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Grava "<nome>.txt" em --output_dir, como o CLI do openai-whisper.
            command = fake_cli(tmp, (
                'args = sys.argv[1:]\n'
                'assert args[args.index("--language") + 1] == "pt"\n'
                'out = pathlib.Path(args[args.index("--output_dir") + 1])\n'
                '(out / (pathlib.Path(args[0]).stem + ".txt")).write_text("  bom\\n dia  ")\n'
            ))
            self.assertEqual(OpenAIWhisper(command, 'base', 'pt', 5000).transcribe(Path(tmp) / 'audio.ogg'), 'bom dia')

    @unix_only
    def test_whisper_com_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            command = fake_cli(tmp, 'sys.stderr.write("CUDA out of memory")\nsys.exit(1)\n')
            with self.assertRaisesMessage(TranscriptionError, 'CUDA out of memory'):
                OpenAIWhisper(command, 'base', None, 5000).transcribe(Path(tmp) / 'audio.ogg')

    @unix_only
    def test_tts_le_o_texto_de_arquivo_e_devolve_o_mp3(self):
        with tempfile.TemporaryDirectory() as tmp:
            command = fake_cli(tmp, (
                'args = sys.argv[1:]\n'
                'text = pathlib.Path(args[args.index("--file") + 1]).read_text()\n'
                'voice = args[args.index("--voice") + 1]\n'
                'pathlib.Path(args[args.index("--write-media") + 1]).write_bytes(f"MP3:{voice}:{text}".encode())\n'
            ))
            self.assertEqual(TextToSpeech(command, 'pt-BR-Thalita', 5000).synthesize('olá'), 'MP3:pt-BR-Thalita:olá'.encode())
