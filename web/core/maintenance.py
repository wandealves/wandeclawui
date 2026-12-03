"""Backups diários do SQLite do Django (mantendo os N mais recentes) e VACUUM quando o arquivo fragmenta."""

import logging
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db import connection

logger = logging.getLogger('wandeclaw.maintenance')

DAY_S = 24 * 60 * 60
# Fração de páginas livres a partir da qual o VACUUM compensa.
VACUUM_FREE_RATIO = 0.2


def backup_dir() -> Path:
    return Path(os.environ.get('DJANGO_BACKUP_DIR') or settings.BASE_DIR / 'data' / 'backups')


def backup_keep() -> int:
    try:
        from settings_store.store import effective_env

        return max(0, int(effective_env().get('DB_BACKUP_KEEP') or '7'))
    except ValueError:
        return 7


def list_backups(directory: Path) -> list[Path]:
    """Backups em ordem cronológica (o nome contém o timestamp ISO)."""
    return sorted(directory.glob('backup-*.sqlite3')) if directory.is_dir() else []


def backup_if_due(force: bool = False) -> Path | None:
    keep = backup_keep()
    if keep == 0:
        return None
    directory = backup_dir()
    directory.mkdir(parents=True, exist_ok=True)
    backups = list_backups(directory)
    if not force and backups and time.time() - backups[-1].stat().st_mtime < DAY_S:
        return None

    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%S-%fZ')
    target = directory / f'backup-{stamp}.sqlite3'
    connection.ensure_connection()
    # API de backup do SQLite: cópia consistente mesmo com o bot e a web gravando.
    with sqlite3.connect(target) as destination:
        connection.connection.backup(destination)
    destination.close()
    logger.info('Backup do banco salvo em %s.', target.name)
    for old in list_backups(directory)[:-keep]:
        old.unlink(missing_ok=True)
    return target


def vacuum_if_fragmented() -> bool:
    with connection.cursor() as cursor:
        pages = cursor.execute('PRAGMA page_count').fetchone()[0]
        free = cursor.execute('PRAGMA freelist_count').fetchone()[0]
        if pages == 0 or free / pages < VACUUM_FREE_RATIO:
            return False
        cursor.execute('VACUUM')
    logger.info('VACUUM executado (%s/%s páginas livres).', free, pages)
    return True


def run_maintenance(force: bool = False) -> tuple[Path | None, bool]:
    """Falhas aqui nunca derrubam o bot nem a web."""
    if connection.vendor != 'sqlite' or settings.DATABASES['default']['NAME'] == ':memory:':
        return None, False
    try:
        return backup_if_due(force), vacuum_if_fragmented()
    except Exception:
        logger.exception('Falha na manutenção do banco')
        return None, False
