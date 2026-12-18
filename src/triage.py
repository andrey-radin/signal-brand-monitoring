# <anchor7 module="triage" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="triage.manage, triage.reply"
#          summary="Store per-mention triage status, tags and notes scoped to a topic.">
#   <invariant id="INV-DISC-044" requirement="REQ-DISC-045" checks="EXP-DISC-045"
#              accepts="init_triage, set_triage, get_triage, list_triage" proof="log" logs="triage.changed">EXP-DISC-045 Mentions carry triage status, normalized tags and a note scoped to their topic, another topic or an unknown URL is rejected, and lists filter by status or tag without changing the mention itself</invariant>
#   <invariant id="INV-DISC-064" requirement="REQ-DISC-060" checks="EXP-DISC-060"
#              accepts="set_reply, get_replies" proof="log" logs="triage.changed">EXP-DISC-060 A reply draft is saved on one mention of its topic with a timestamp, can be cleared, is limited in length, rejects unknown mentions and other topics, and reads back without changing triage status, tags or note</invariant>
# </anchor7>
"""Триаж упоминаний по темам: статус, теги и заметка, без изменения самих упоминаний."""

import json
import logging
import sqlite3
from datetime import datetime, timezone
from time import time

from src.records import init_records

STATUSES = ('new', 'in_progress', 'done', 'ignored')
REPLY_LIMIT = 2000


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _normalize(text: str) -> str:
    return ' '.join((text or '').casefold().replace('ё', 'е').split())


def init_triage(db: sqlite3.Connection) -> None:
    """Создать таблицу триажа и её индекс, не меняя схемы других модулей."""
    db.execute('''CREATE TABLE IF NOT EXISTS mention_triage (
            brand TEXT, url TEXT, status TEXT DEFAULT 'new',
            tags TEXT DEFAULT '[]', note TEXT DEFAULT '', updated INTEGER,
             PRIMARY KEY (brand, url))''')
    db.execute('''CREATE INDEX IF NOT EXISTS mention_triage_status
                  ON mention_triage(brand, status)''')


def _single_tag(value: object) -> str:
    if value is None:
        return ''
    return str(value).strip().lower()[:60].strip()


def _normalize_tags(tags) -> list[str]:
    if isinstance(tags, str):
        tags = [tags]
    normalized = []
    seen = set()
    for raw in tags or []:
        tag = _single_tag(raw)
        if not tag or tag in seen:
            continue
        seen.add(tag)
        normalized.append(tag)
        if len(normalized) >= 10:
            break
    return normalized


def _parse_tags(raw: object) -> list[str]:
    try:
        parsed = json.loads(raw or '[]')
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [tag for tag in (_single_tag(item) for item in parsed) if tag]


def _triage_row(row) -> dict:
    brand, url, status, tags, note, updated = row
    return {'brand': brand, 'url': url, 'status': status or 'new',
            'tags': _parse_tags(tags), 'note': note or '', 'updated': updated}


def set_triage(db: sqlite3.Connection, brand: str, url: str, status: str = 'new',
               tags=None, note: str | None = None) -> dict:
    """Создать или обновить триаж одного упоминания своей темы и вернуть запись."""
    brand = _normalize(brand)
    url = (url or '').strip()
    if status not in STATUSES:
        raise ValueError(f'Недопустимый статус триажа: {status!r}')
    init_triage(db)
    if not db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?', (brand, url)).fetchone():
        raise ValueError('Упоминание не найдено в проекте')
    existing = db.execute(
        'SELECT tags, note FROM mention_triage WHERE brand=? AND url=?', (brand, url)).fetchone()
    final_tags = (_normalize_tags(tags) if tags is not None
                  else _parse_tags(existing[0]) if existing else [])
    final_note = (str(note) if note is not None
                  else (existing[1] or '') if existing else '')
    updated = int(time())
    with db:
        db.execute('''INSERT INTO mention_triage(brand, url, status, tags, note, updated)
                      VALUES (?, ?, ?, ?, ?, ?)
                      ON CONFLICT(brand, url) DO UPDATE SET
                          status=excluded.status, tags=excluded.tags,
                          note=excluded.note, updated=excluded.updated''',
                   (brand, url, status, json.dumps(final_tags, ensure_ascii=False),
                    final_note, updated))
    logging.getLogger('triage').info('triage.changed', extra={
        'brand': brand, 'triage_status': status, 'tags': len(final_tags),
    })
    return {'brand': brand, 'url': url, 'status': status, 'tags': final_tags,
            'note': final_note, 'updated': updated}


def get_triage(db: sqlite3.Connection, brand: str, urls: list[str]) -> dict[str, dict]:
    """Записи триажа указанной темы по списку URL; отсутствующие не включать."""
    brand = _normalize(brand)
    wanted = [url.strip() for url in urls or [] if url and url.strip()]
    if not wanted:
        return {}
    init_triage(db)
    placeholders = ', '.join(['?'] * len(wanted))
    rows = db.execute(
        f'''SELECT brand, url, status, tags, note, updated FROM mention_triage
            WHERE brand=? AND url IN ({placeholders})''',
        (brand, *wanted))
    return {row[1]: _triage_row(row) for row in rows}


def list_triage(db: sqlite3.Connection, brand: str, status: str = '', tag: str = '') -> list[dict]:
    """Упоминания темы с триажем, с фильтрами по статусу и тегу.

    Упоминание без записи триажа показывается со статусом 'new', пустыми
    тегами и заметкой; сортировка — по updated DESC, затем по URL.
    """
    brand = _normalize(brand)
    init_triage(db)
    sql = '''SELECT m.url, m.title, coalesce(s.name, m.domain) AS source,
                    CASE WHEN instr(m.domain, ':')=0 THEN 'news'
                         ELSE substr(m.domain, 1, instr(m.domain, ':') - 1) END AS platform,
                    coalesce(t.status, 'new') AS status, coalesce(t.tags, '[]') AS tags,
                    coalesce(t.note, '') AS note, t.updated AS updated
             FROM mentions m
             LEFT JOIN sources s ON s.domain=m.domain
             LEFT JOIN mention_triage t ON t.brand=m.brand AND t.url=m.url
             WHERE m.brand=?'''
    params = [brand]
    if status:
        sql += " AND coalesce(t.status, 'new')=?"
        params.append(status)
    rows = db.execute(sql + ' ORDER BY t.updated DESC, m.url', tuple(params))
    wanted_tag = _single_tag(tag)
    result = []
    for url, title, source, platform, row_status, raw_tags, note, updated in rows:
        tags = _parse_tags(raw_tags)
        if wanted_tag and wanted_tag not in tags:
            continue
        result.append({'url': url, 'title': title, 'source': source, 'platform': platform,
                       'status': row_status, 'tags': tags, 'note': note or '',
                       'updated': updated})
    return result


def set_reply(db: sqlite3.Connection, brand: str, url: str, reply: str) -> dict:
    """Сохранить или очистить черновик ответа на упоминание своей темы."""
    brand = _normalize(brand)
    url = (url or '').strip()
    text = str(reply or '').strip()
    if len(text) > REPLY_LIMIT:
        raise ValueError(f'Ответ длиннее {REPLY_LIMIT} символов')
    if not url:
        raise ValueError('Укажите URL упоминания')
    init_triage(db)
    init_records(db)
    if not db.execute('SELECT 1 FROM mentions WHERE brand=? AND url=?', (brand, url)).fetchone():
        raise ValueError('Упоминание не найдено в проекте')
    stamp = _stamp() if text else None
    with db:
        db.execute('UPDATE mentions SET reply_text=?, reply_at=? WHERE brand=? AND url=?',
                   (text, stamp, brand, url))
    logging.getLogger('replies').info('triage.changed', extra={
        'brand': brand, 'triage_status': 'reply', 'tags': 0, 'reply': bool(text),
    })
    return {'brand': brand, 'url': url, 'reply': text, 'reply_at': stamp}


def get_replies(db: sqlite3.Connection, brand: str, urls: list[str]) -> dict[str, dict]:
    """Черновики ответов темы по списку URL; отсутствующие не включаются."""
    brand = _normalize(brand)
    wanted = [url.strip() for url in urls or [] if url and url.strip()]
    if not wanted:
        return {}
    init_records(db)
    placeholders = ', '.join(['?'] * len(wanted))
    rows = db.execute(
        f'''SELECT url, reply_text, reply_at FROM mentions
            WHERE brand=? AND url IN ({placeholders})
              AND (coalesce(reply_text,'')!='' OR reply_at IS NOT NULL)''',
        (brand, *wanted))
    return {url: {'reply': text or '', 'reply_at': reply_at} for url, text, reply_at in rows}
