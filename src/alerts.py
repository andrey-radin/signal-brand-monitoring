# <anchor7 module="alerts" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="alerts.deliver"
#          summary="Store topic alert rules and deliver matching events from an outbox.">
#   <invariant id="INV-DISC-038" requirement="REQ-DISC-038" checks="EXP-DISC-038"
#              accepts="init_alerts, save_rule, evaluate, deliver, list_rules, delete_rule, telegram_transport" proof="log" logs="alerts.delivered">EXP-DISC-038 Alert rules for new mentions, keywords, negative mentions and run errors are stored per topic, matching events enter an outbox once, a Telegram delivery is recorded as sent or failed through an injectable transport, and disabled rules or another topic send nothing</invariant>
# </anchor7>
"""Правила оповещений по темам и очередь доставки."""

import logging
import os
import sqlite3
from time import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.discovery import _normalize


KINDS = ('new_mention', 'keyword', 'negative', 'run_error')
CHANNELS = ('telegram',)


def _topic(brand: str) -> str:
    key = _normalize(brand or '')
    if not key:
        raise ValueError('Укажите бренд')
    return key


def init_alerts(db: sqlite3.Connection) -> None:
    """Создать только собственные таблицы правил и очереди."""
    db.executescript('''
        CREATE TABLE IF NOT EXISTS alert_rules (
            id INTEGER PRIMARY KEY, brand TEXT NOT NULL, kind TEXT NOT NULL,
            value TEXT NOT NULL DEFAULT '', channel TEXT NOT NULL,
            destination TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
            created INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS alert_rules_topic ON alert_rules(brand, kind);
        CREATE TABLE IF NOT EXISTS alert_outbox (
            id INTEGER PRIMARY KEY, brand TEXT NOT NULL, rule_id INTEGER NOT NULL,
            event_key TEXT NOT NULL UNIQUE, text TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'sent', 'failed')),
            attempts INTEGER NOT NULL DEFAULT 0, response TEXT,
            created INTEGER NOT NULL, updated INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS alert_outbox_pending ON alert_outbox(status, brand);
    ''')


def _rule_row(row) -> dict:
    return {'id': row[0], 'brand': row[1], 'kind': row[2], 'value': row[3],
            'channel': row[4], 'destination': row[5], 'enabled': bool(row[6]),
            'created': row[7]}


def _rule(db: sqlite3.Connection, rule_id: int) -> dict:
    row = db.execute('''SELECT id, brand, kind, value, channel, destination, enabled, created
                        FROM alert_rules WHERE id=?''', (rule_id,)).fetchone()
    if row is None:
        raise ValueError('Правило не найдено')
    return _rule_row(row)


def save_rule(db: sqlite3.Connection, brand: str, data: dict) -> dict:
    """Создать правило или обновить существующее по id, не выходя за тему."""
    key = _topic(brand)
    kind = data.get('kind')
    if kind not in KINDS:
        raise ValueError(f'Неизвестный тип оповещения: {kind}')
    channel = data.get('channel', 'telegram')
    if channel not in CHANNELS:
        raise ValueError(f'Неизвестный канал: {channel}')
    destination = str(data.get('destination') or '').strip()
    if not destination:
        raise ValueError('Укажите получателя доставки')
    enabled = data.get('enabled', True)
    if not isinstance(enabled, bool):
        raise ValueError('enabled должен быть bool')
    value = str(data.get('value') or '').strip()
    rule_id = data.get('id')
    with db:
        if rule_id is None:
            rule_id = db.execute('''INSERT INTO alert_rules
                                    (brand, kind, value, channel, destination, enabled, created)
                                    VALUES (?, ?, ?, ?, ?, ?, ?)''',
                                 (key, kind, value, channel, destination, enabled,
                                  int(time()))).lastrowid
        else:
            changed = db.execute('''UPDATE alert_rules
                                    SET kind=?, value=?, channel=?, destination=?, enabled=?
                                    WHERE id=? AND brand=?''',
                                 (kind, value, channel, destination, enabled, rule_id, key)).rowcount
            if not changed:
                raise ValueError('Правило не найдено в этом проекте')
    return _rule(db, rule_id)


def list_rules(db: sqlite3.Connection, brand: str) -> list[dict]:
    key = _topic(brand)
    rows = db.execute('''SELECT id, brand, kind, value, channel, destination, enabled, created
                         FROM alert_rules WHERE brand=? ORDER BY id''', (key,)).fetchall()
    return [_rule_row(row) for row in rows]


def delete_rule(db: sqlite3.Connection, brand: str, rule_id: int) -> bool:
    key = _topic(brand)
    with db:
        deleted = db.execute('DELETE FROM alert_rules WHERE id=? AND brand=?',
                             (rule_id, key)).rowcount
    return bool(deleted)


def evaluate(db: sqlite3.Connection, brand: str, events: list[dict]) -> int:
    """Поставить в очередь по одной записи на каждое подходящее событие и правило."""
    key = _topic(brand)
    rules = db.execute('''SELECT id, kind, value FROM alert_rules
                          WHERE brand=? AND enabled ORDER BY id''', (key,)).fetchall()
    stamp = int(time())
    added = 0
    with db:
        for event in events:
            kind = event.get('kind')
            text = str(event.get('text') or '').strip()
            marker = str(event.get('key') or text).strip()
            if kind not in KINDS or not text or not marker:
                continue
            for rule_id, rule_kind, value in rules:
                if rule_kind != kind:
                    continue
                if kind == 'keyword' and value and _normalize(value) not in _normalize(text):
                    continue
                added += db.execute('''INSERT OR IGNORE INTO alert_outbox
                                       (brand, rule_id, event_key, text, status, attempts,
                                        created, updated)
                                       VALUES (?, ?, ?, ?, 'pending', 0, ?, ?)''',
                                    (key, rule_id, f'{key}:{rule_id}:{marker}', text,
                                     stamp, stamp)).rowcount
    return added


def deliver(db: sqlite3.Connection, transport, brand: str | None = None) -> dict[str, int]:
    """Доставить pending-записи и записать итог каждой попытки в транзакции."""
    key = _topic(brand) if brand is not None else None
    rows = db.execute('''SELECT o.id, o.text, r.destination, r.enabled
                         FROM alert_outbox o LEFT JOIN alert_rules r ON r.id=o.rule_id
                         WHERE o.status='pending' AND (? IS NULL OR o.brand=?)
                         ORDER BY o.id''', (key, key)).fetchall()
    counts = {'sent': 0, 'failed': 0, 'skipped': 0}
    for row_id, text, destination, enabled in rows:
        if not enabled or not destination:
            counts['skipped'] += 1
            continue
        try:
            response = transport(destination, text)
        except Exception as error:  # transport is a plugin boundary: any failure is a failed delivery
            status, response = 'failed', str(error)
        else:
            status = 'sent'
        counts[status] += 1
        with db:
            db.execute('''UPDATE alert_outbox SET status=?, attempts=attempts+1,
                          response=?, updated=? WHERE id=?''',
                       (status, str(response), int(time()), row_id))
    logging.getLogger('alerts').info('alerts.delivered', extra=counts)
    return counts


def telegram_transport(destination: str, text: str) -> str:
    """Отправить сообщение в Telegram; сеть нужна только при фактическом вызове."""
    token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    if not token:
        raise ValueError('Не задан TELEGRAM_BOT_TOKEN')
    request = Request(f'https://api.telegram.org/bot{token}/sendMessage',
                      data=urlencode({'chat_id': destination, 'text': text}).encode(),
                      headers={'Content-Type': 'application/x-www-form-urlencoded'})
    with urlopen(request, timeout=20) as response:
        return response.read().decode('utf8')
