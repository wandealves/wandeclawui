import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from conversations.models import Conversation, Message


def parse_sqlite_datetime(value: str) -> datetime:
    """O bot grava `datetime('now')` do SQLite: texto em UTC, sem fuso."""
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


class Command(BaseCommand):
    help = 'Importa conversas e mensagens do SQLite do bot (Node) para o banco do Django.'

    def add_arguments(self, parser):
        parser.add_argument('--path', default=None, help='Caminho do SQLite do bot (padrão: WANDECLAW_DB_PATH).')

    def handle(self, *args, **options):
        path = Path(options['path'] or settings.WANDECLAW_DB_PATH)
        if not path.exists():
            raise CommandError(f'Banco não encontrado: {path}')

        # Somente leitura: o bot pode estar rodando e usando o mesmo arquivo.
        source = sqlite3.connect(f'file:{path.resolve()}?mode=ro', uri=True)
        source.row_factory = sqlite3.Row
        try:
            conversations = source.execute('SELECT * FROM conversations').fetchall()
            messages = source.execute('SELECT * FROM messages ORDER BY id').fetchall()
        finally:
            source.close()

        with transaction.atomic():
            for row in conversations:
                Conversation.objects.update_or_create(
                    id=row['id'],
                    defaults={
                        'user_id': row['user_id'],
                        'provider': row['provider'],
                        'is_active': bool(row['is_active']),
                        'created_at': parse_sqlite_datetime(row['created_at']),
                        'updated_at': parse_sqlite_datetime(row['updated_at']),
                    },
                )
            known = set(Conversation.objects.values_list('id', flat=True))
            skipped = 0
            for row in messages:
                if row['conversation_id'] not in known:
                    skipped += 1
                    continue
                metadata = row['metadata'] if 'metadata' in row.keys() else None
                Message.objects.update_or_create(
                    id=row['id'],
                    defaults={
                        'conversation_id': row['conversation_id'],
                        'role': row['role'],
                        'content': row['content'],
                        'metadata': json.loads(metadata) if metadata else None,
                        'created_at': parse_sqlite_datetime(row['created_at']),
                    },
                )

        self.stdout.write(self.style.SUCCESS(
            f'Importadas {len(conversations)} conversas e {len(messages) - skipped} mensagens de {path}.'
        ))
        if skipped:
            self.stdout.write(self.style.WARNING(f'{skipped} mensagens sem conversa foram ignoradas.'))
