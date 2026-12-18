# <anchor7 module="records" layer="data" domain="discovery"
#          classifiers="LAYER-DATA, DOMAIN-DISCOVERY" tools="records.manage"
#          summary="Migrate legacy mentions to record v2 metadata and preserve provenance.">
#   <invariant id="INV-DISC-051" requirement="REQ-DISC-048" checks="EXP-DISC-048"
#              accepts="init_records, save_record, get_record, record_kinds, source_methods" proof="log" logs="records.changed">EXP-DISC-048 Existing mention rows survive an idempotent schema migration, enriched records preserve native id, kind, author, body, media, metrics, rating, reply, deletion flag and collection provenance, repeated saves update without duplication, topics stay isolated and invalid kinds, methods or JSON payloads are rejected</invariant>
# </anchor7>
"""Совместимая миграция упоминаний к записям v2 с автором, метриками и происхождением.

Старые таблицы ``mentions`` создаются ``src.discovery._schema`` с полями
``brand, url, domain, title, published, found_at``. Этот модуль только добавляет
недостающие колонки через ``ALTER TABLE ADD COLUMN`` и не удаляет данные.
"""

import json
import logging
import math
import sqlite3
from datetime import datetime, timezone

_LOGGER = logging.getLogger('records')

_EXTRA_COLUMNS = {
    'native_id': 'TEXT',
    'kind': "TEXT NOT NULL DEFAULT 'mention'",
    'author': "TEXT NOT NULL DEFAULT ''",
    'author_url': "TEXT NOT NULL DEFAULT ''",
    'body': "TEXT NOT NULL DEFAULT ''",
    'media': "TEXT NOT NULL DEFAULT '[]'",
    'metrics': "TEXT NOT NULL DEFAULT '{}'",
    'rating': 'REAL',
    'reply_text': "TEXT NOT NULL DEFAULT ''",
    'reply_at': 'TEXT',
    'deleted': 'INTEGER NOT NULL DEFAULT 0',
    'source_method': "TEXT NOT NULL DEFAULT 'unknown'",
    'provenance': "TEXT NOT NULL DEFAULT '{}'",
    'language': "TEXT NOT NULL DEFAULT ''",
    'geo': "TEXT NOT NULL DEFAULT ''",
    'parent_id': "TEXT NOT NULL DEFAULT ''",
    'updated_at': 'TEXT',
}
RECORD_COLUMNS = tuple(_EXTRA_COLUMNS)
RECORD_KINDS = ('mention', 'post', 'comment', 'video', 'article', 'review', 'listing',
                 'channel', 'message', 'story')
SOURCE_METHODS = ('unknown', 'api', 'public_web', 'browser_profile', 'rss', 'fixture', 'manual')


def _normalize(text: str) -> str:
    return ' '.join(str(text or '').casefold().replace('ё', 'е').split())


def _stamp(now: int | str | None) -> str:
    if isinstance(now, str) and now.strip():
        return now.strip()
    if isinstance(now, (int, float)):
        return datetime.fromtimestamp(now, timezone.utc).isoformat().replace('+00:00', 'Z')
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _json_text(value, *, expected: type, field: str) -> str:
    if value is None:
        value = expected()
    if not isinstance(value, expected):
        raise ValueError(f'Поле {field} должно быть {expected.__name__}')
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Поле {field} не сериализуется в JSON') from exc


def _parse_json(value: str, default):
    try:
        parsed = json.loads(value or '')
    except (TypeError, ValueError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def init_records(db: sqlite3.Connection) -> list[str]:
    """Создать базовую таблицу при необходимости и добавить колонки v2.

    Возвращает имена реально добавленных колонок; повторный вызов — ``[]``.
    Старые записи не переписываются и получают явные значения по умолчанию:
    ``kind='mention'`` и ``source_method='unknown'``.
    """
    db.execute('''CREATE TABLE IF NOT EXISTS mentions (
        brand TEXT, url TEXT, domain TEXT, title TEXT,
        published TEXT, found_at TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(brand, url))''')
    existing = {row[1] for row in db.execute('PRAGMA table_info(mentions)')}
    added = []
    with db:
        for name, definition in _EXTRA_COLUMNS.items():
            if name not in existing:
                db.execute(f'ALTER TABLE mentions ADD COLUMN {name} {definition}')
                added.append(name)
        db.execute('CREATE INDEX IF NOT EXISTS mentions_native '
                   'ON mentions(brand, domain, native_id)')
        db.execute('CREATE INDEX IF NOT EXISTS mentions_kind ON mentions(brand, kind)')
    if added:
        _LOGGER.info('records.changed', extra={
            'action': 'migrate', 'columns_added': len(added),
        })
    return added


def save_record(db: sqlite3.Connection, brand: str, url: str, domain: str, *,
                title: str = '', published: str | None = None, kind: str = 'mention',
                native_id: str | None = None, author: str = '', author_url: str = '',
                body: str = '', media=None, metrics=None, rating: float | None = None,
                reply_text: str = '', reply_at: str | None = None, deleted: bool = False,
                source_method: str = 'unknown', provenance: dict | None = None,
                language: str = '', geo: str = '', parent_id: str = '',
                now: int | str | None = None) -> dict:
    """Вставить или обновить одну запись по ключу ``(brand, url)``.

    Все поля v2 валидируются до записи. JSON-поля сохраняются канонически,
    а ``found_at`` существующей записи не перезаписывается.
    """
    key = _normalize(brand)
    clean_url = str(url or '').strip()
    clean_domain = str(domain or '').strip()
    if not key:
        raise ValueError('Укажите бренд')
    if not clean_url:
        raise ValueError('Укажите URL записи')
    if not clean_domain:
        raise ValueError('Укажите домен или источник')
    if kind not in RECORD_KINDS:
        raise ValueError(f'Недопустимый тип записи: {kind!r}')
    if source_method not in SOURCE_METHODS:
        raise ValueError(f'Недопустимый способ сбора: {source_method!r}')
    if rating is not None:
        try:
            rating = float(rating)
        except (TypeError, ValueError) as exc:
            raise ValueError('Рейтинг должен быть числом') from exc
        if not math.isfinite(rating):
            raise ValueError('Рейтинг должен быть конечным числом')
    media_text = _json_text(media, expected=list, field='media')
    metrics_text = _json_text(metrics, expected=dict, field='metrics')
    provenance_text = _json_text(provenance, expected=dict, field='provenance')
    stamp = _stamp(now)
    init_records(db)
    columns = ('brand', 'url', 'domain', 'title', 'published', 'native_id', 'kind',
               'author', 'author_url', 'body', 'media', 'metrics', 'rating',
               'reply_text', 'reply_at', 'deleted', 'source_method', 'provenance',
               'language', 'geo', 'parent_id', 'updated_at')
    values = (key, clean_url, clean_domain, str(title or ''), published,
              None if native_id is None else str(native_id), kind, str(author or ''),
              str(author_url or ''), str(body or ''), media_text, metrics_text, rating,
              str(reply_text or ''), reply_at, int(bool(deleted)), source_method,
              provenance_text, str(language or '').strip().lower(), str(geo or '').strip(),
              str(parent_id or ''), stamp)
    updates = ', '.join(f'{name}=excluded.{name}' for name in columns
                        if name not in ('brand', 'url'))
    with db:
        db.execute(
            f'''INSERT INTO mentions({', '.join(columns)}) VALUES({', '.join('?' for _ in columns)})
                ON CONFLICT(brand, url) DO UPDATE SET {updates}''', values)
    _LOGGER.info('records.changed', extra={
        'action': 'save', 'brand': key, 'kind': kind, 'source_method': source_method,
        'native_id': bool(native_id),
    })
    return get_record(db, key, clean_url)


def get_record(db: sqlite3.Connection, brand: str, url: str) -> dict | None:
    """Прочитать запись вместе с разобранными JSON-полями метаданных."""
    key = _normalize(brand)
    clean_url = str(url or '').strip()
    init_records(db)
    columns = ('brand', 'url', 'domain', 'title', 'published', 'found_at', *RECORD_COLUMNS)
    row = db.execute(
        f'''SELECT {', '.join(columns)} FROM mentions
            WHERE brand=? AND url=?''', (key, clean_url)).fetchone()
    if row is None:
        return None
    item = dict(zip(columns, row))
    item['media'] = _parse_json(item.get('media'), [])
    item['metrics'] = _parse_json(item.get('metrics'), {})
    item['provenance'] = _parse_json(item.get('provenance'), {})
    item['deleted'] = bool(item.get('deleted'))
    return item


def record_kinds() -> tuple[str, ...]:
    """Допустимые типы записей v2."""
    return RECORD_KINDS


def source_methods() -> tuple[str, ...]:
    """Допустимые способы получения записи."""
    return SOURCE_METHODS
