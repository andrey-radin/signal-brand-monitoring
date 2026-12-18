# <anchor7 module="cards" layer="data" domain="discovery"
#          classifiers="LAYER-DATA, DOMAIN-DISCOVERY" tools="cards.manage"
#          summary="Store company cards and detect duplicate locations per topic.">
#   <invariant id="INV-DISC-035" requirement="REQ-DISC-035" checks="EXP-DISC-035"
#              accepts="init_cards, list_cards, save_card, delete_card, detect_duplicates, export_cards, import_cards" proof="log" logs="cards.changed">EXP-DISC-035 Company cards are created, edited, filtered and deleted per topic with their platform links and status, duplicate cards with the same address or phone are reported, and CSV export/import round-trips the rows without touching another topic</invariant>
# </anchor7>
"""Локальный реестр карточек компаний и филиалов по темам."""

import csv
import io
import logging
import re
import sqlite3

COLUMNS = ('id', 'brand', 'name', 'address', 'phone', 'website', 'platform',
           'platform_id', 'status', 'rating', 'reviews', 'checked', 'note')
STATUSES = ('active', 'paused', 'duplicate')
_FIELDS = ', '.join(COLUMNS)
_EDITABLE = COLUMNS[2:]
_SEARCH = ('name', 'address', 'phone', 'website')


def init_cards(db: sqlite3.Connection) -> None:
    """Создать таблицу карточек и её индексы, не меняя схемы других модулей."""
    db.executescript('''
        CREATE TABLE IF NOT EXISTS cards (
            id INTEGER PRIMARY KEY,
            brand TEXT NOT NULL,
            name TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            website TEXT NOT NULL DEFAULT '',
            platform TEXT NOT NULL DEFAULT '',
            platform_id TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'paused', 'duplicate')),
            rating REAL,
            reviews INTEGER,
            checked INTEGER,
            note TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS cards_topic ON cards(brand, id);
        CREATE INDEX IF NOT EXISTS cards_platform ON cards(brand, platform, platform_id);
        CREATE INDEX IF NOT EXISTS cards_status ON cards(brand, status);
    ''')


def _rows(db: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(zip(COLUMNS, row)) for row in db.execute(sql, params)]


def _row(db: sqlite3.Connection, brand: str, card_id: int) -> dict | None:
    rows = _rows(db, f'SELECT {_FIELDS} FROM cards WHERE id=? AND brand=?', (card_id, brand))
    return rows[0] if rows else None


def list_cards(db: sqlite3.Connection, brand: str, query: str = '', status: str = '') -> list[dict]:
    """Карточки одной темы с фильтрами по тексту и статусу, стабильно по id."""
    sql, params = f'SELECT {_FIELDS} FROM cards WHERE brand=?', [brand]
    if status:
        sql += ' AND status=?'
        params.append(status)
    rows = _rows(db, sql + ' ORDER BY id', tuple(params))
    # Регистронезависимый поиск по Юникоду: lower() в SQLite понимает только ASCII.
    needle = query.strip().casefold()
    if needle:
        rows = [row for row in rows
                if any(needle in str(row[field] or '').casefold() for field in _SEARCH)]
    return rows


def _validate(data: dict) -> None:
    if 'status' in data and data['status'] not in STATUSES:
        raise ValueError(f'Недопустимый статус карточки: {data["status"]!r}')


def _insert(db: sqlite3.Connection, brand: str, data: dict) -> int:
    values = {'brand': brand, **{key: data[key] for key in _EDITABLE if key in data}}
    columns = list(values)
    placeholders = ', '.join(['?'] * len(columns))
    cursor = db.execute(f'INSERT INTO cards({", ".join(columns)}) VALUES({placeholders})',
                        [values[column] for column in columns])
    return cursor.lastrowid


def _update(db: sqlite3.Connection, brand: str, card_id: int, data: dict) -> None:
    values = {key: data[key] for key in _EDITABLE if key in data}
    if not values:
        if not db.execute('SELECT 1 FROM cards WHERE id=? AND brand=?', (card_id, brand)).fetchone():
            raise ValueError(f'Карточка {card_id} не найдена в проекте {brand}')
        return
    assignments = ', '.join(f'{column}=?' for column in values)
    cursor = db.execute(f'UPDATE cards SET {assignments} WHERE id=? AND brand=?',
                        [*values.values(), card_id, brand])
    if not cursor.rowcount:
        raise ValueError(f'Карточка {card_id} не найдена в проекте {brand}')


def _changed(action: str, rows: int, db: sqlite3.Connection, brand: str) -> None:
    logging.getLogger('cards').info('cards.changed', extra={
        'action': action, 'rows': rows, 'duplicates': len(detect_duplicates(db, brand)),
    })


def save_card(db: sqlite3.Connection, brand: str, data: dict) -> dict:
    """Создать карточку или обновить свою карточку по id и вернуть строку."""
    _validate(data)
    card_id = data.get('id')
    with db:
        if card_id in (None, ''):
            card_id = _insert(db, brand, data)
        else:
            card_id = int(card_id)
            _update(db, brand, card_id, data)
    row = _row(db, brand, card_id)
    _changed('save', 1, db, brand)
    return row


def delete_card(db: sqlite3.Connection, brand: str, card_id: int) -> bool:
    """Удалить карточку, только если она принадлежит теме."""
    with db:
        cursor = db.execute('DELETE FROM cards WHERE id=? AND brand=?', (card_id, brand))
    deleted = cursor.rowcount > 0
    _changed('delete', int(deleted), db, brand)
    return deleted


def _phone(value: str | None) -> str:
    return re.sub(r'\D', '', value or '')


def _address(value: str | None) -> str:
    return ' '.join((value or '').lower().split())


def detect_duplicates(db: sqlite3.Connection, brand: str) -> list[dict]:
    """Пары карточек темы с совпадающим телефоном (цифры) или адресом."""
    cards = list_cards(db, brand)
    pairs = []
    for index, left in enumerate(cards):
        for right in cards[index + 1:]:
            reasons = []
            phone = _phone(left['phone'])
            if phone and phone == _phone(right['phone']):
                reasons.append('phone')
            address = _address(left['address'])
            if address and address == _address(right['address']):
                reasons.append('address')
            if reasons:
                pairs.append({'left': left, 'right': right, 'reason': ','.join(reasons)})
    return pairs


def export_cards(rows: list[dict]) -> str:
    """Сериализовать карточки в CSV с заголовком и разделителем ';'."""
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=COLUMNS, delimiter=';', lineterminator='\n',
                            extrasaction='ignore', restval='')
    writer.writeheader()
    for row in rows:
        writer.writerow({key: '' if row.get(key) is None else row.get(key) for key in COLUMNS})
    return stream.getvalue()


def _import_row(row: dict) -> dict | None:
    """Одна строка CSV в данные карточки; None для битой строки."""
    if None in row:
        return None
    data = {}
    for key in _EDITABLE:
        value = row.get(key)
        if value is None:
            continue
        if key in ('rating', 'reviews', 'checked'):
            value = value.strip()
            if not value:
                data[key] = None
                continue
            try:
                data[key] = float(value) if key == 'rating' else int(value)
            except ValueError:
                return None
        else:
            data[key] = value
    if 'status' in data:
        if not data['status']:
            data.pop('status')
        elif data['status'] not in STATUSES:
            return None
    if not any(data.get(key) for key in _SEARCH):
        return None
    return data


def _match(db: sqlite3.Connection, brand: str, data: dict) -> int | None:
    """Найти карточку темы по platform+platform_id, иначе по name+address."""
    platform, platform_id = data.get('platform', ''), data.get('platform_id', '')
    if platform and platform_id:
        row = db.execute('''SELECT id FROM cards WHERE brand=? AND platform=? AND platform_id=?
                            ORDER BY id LIMIT 1''', (brand, platform, platform_id)).fetchone()
        return row[0] if row else None
    name, address = data.get('name', ''), data.get('address', '')
    if name or address:
        row = db.execute('''SELECT id FROM cards WHERE brand=? AND name=? AND address=?
                            ORDER BY id LIMIT 1''', (brand, name, address)).fetchone()
        return row[0] if row else None
    return None


def import_cards(db: sqlite3.Connection, brand: str, csv_text: str) -> dict:
    """Импортировать export-формат: добавить/обновить карточки только этой темы."""
    reader = csv.DictReader(io.StringIO(csv_text), delimiter=';')
    if not reader.fieldnames or not set(reader.fieldnames) & set(COLUMNS):
        raise ValueError('CSV не содержит заголовка карточек')
    added = updated = skipped = 0
    with db:
        for row in reader:
            data = _import_row(row)
            if data is None:
                skipped += 1
                continue
            card_id = _match(db, brand, data)
            if card_id is None:
                _insert(db, brand, data)
                added += 1
            else:
                _update(db, brand, card_id, data)
                updated += 1
    _changed('import', added + updated, db, brand)
    return {'added': added, 'updated': updated, 'skipped': skipped}
