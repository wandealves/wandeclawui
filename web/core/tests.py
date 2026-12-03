import os
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from core import maintenance
from core.status import collect_status, format_status


class StatusTests(TestCase):
    def test_pagina_de_status_exige_login_e_mostra_os_itens(self):
        self.assertEqual(self.client.get(reverse('status')).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user('ana', password='x'))
        with mock.patch.dict(os.environ, {'LLM_PROVIDER': 'gemini', 'GEMINI_API_KEY': 'x', 'LLM_FALLBACK_PROVIDERS': '',
                                          'LINKEDIN_ACCESS_TOKEN': '', 'WHISPER_COMMAND': 'whisper-inexistente-1'}):
            response = self.client.get(reverse('status'))
            text = format_status(collect_status())
        self.assertContains(response, 'gemini')
        self.assertContains(response, 'whisper-inexistente-1 não encontrado')
        self.assertIn('LLM: gemini', text)
        self.assertIn('⚠️ STT (Whisper)', text)
        self.assertIn('⚠️ LinkedIn: não configurado', text)

    def test_sem_provedor(self):
        with mock.patch.dict(os.environ, {'LLM_PROVIDER': 'groq', 'GROQ_API_KEY': '', 'LLM_FALLBACK_PROVIDERS': ''}), \
                self.assertLogs('wandeclaw.llm', 'ERROR'):
            items = collect_status()
        self.assertFalse(items[0].ok)


class MaintenanceTests(TransactionTestCase):
    def test_backup_respeita_24h_e_mantem_os_mais_recentes(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.dict(os.environ, {'DJANGO_BACKUP_DIR': directory, 'DB_BACKUP_KEEP': '2'}), \
                mock.patch.object(maintenance.connection, 'vendor', 'sqlite'), \
                mock.patch.dict(maintenance.settings.DATABASES['default'], {'NAME': 'arquivo.sqlite3'}):
            first = maintenance.backup_if_due()
            self.assertTrue(first.is_file())
            self.assertIsNone(maintenance.backup_if_due())
            for _ in range(3):
                maintenance.backup_if_due(force=True)
            backups = maintenance.list_backups(Path(directory))
            self.assertEqual(len(backups), 2)
            self.assertNotIn(first, backups)
        with mock.patch.dict(os.environ, {'DB_BACKUP_KEEP': '0'}):
            self.assertIsNone(maintenance.backup_if_due(force=True))
