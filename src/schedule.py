# <anchor7 module="schedule" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="schedule.run, schedule.claim, schedule.cancel"
#          summary="Persist topics and schedule discovery and source revisits.">
#   <invariant id="INV-DISC-007" requirement="REQ-DISC-007" checks="EXP-DISC-007"
#              accepts="run_due" proof="log" logs="schedule.completed">EXP-DISC-007 Scheduled topics survive restart, skip early checks, filter exclusions, revisit sources and record errors and distinct additions per platform</invariant>
#   <invariant id="INV-DISC-009" requirement="REQ-DISC-009" checks="EXP-DISC-009"
#              accepts="claim_topic" proof="log" logs="topic.claimed">EXP-DISC-009 A busy topic rejects manual collection and skips scheduled checks without duplicate runs while other topics remain available</invariant>
#   <invariant id="INV-DISC-073" requirement="REQ-DISC-069" checks="EXP-DISC-069"
#              accepts="request_cancel, cancel_requested" proof="log" logs="collection.cancelled">EXP-DISC-069 A cancel request stops the remaining platforms of that topic after the current platform finishes, logs the cancellation, keeps other topics untouched and is cleared by the next run</invariant>
# </anchor7>
"""Регулярный мониторинг сохранённых тем."""

import argparse
import json
import logging
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from time import sleep, time

from src.discovery import _normalize, _query, _schema
from src.monitor import CONNECTORS, PLATFORMS, _variants, monitor
from src.reports import list_exports, remove_export, run_exports, save_export


def _init(db: sqlite3.Connection) -> None:
    _schema(db)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS topics (
            brand TEXT PRIMARY KEY, name TEXT NOT NULL, aliases TEXT NOT NULL,
            exclusions TEXT NOT NULL, minutes INTEGER NOT NULL CHECK(minutes > 0),
            enabled INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS jobs (
            brand TEXT, platform TEXT, due INTEGER DEFAULT 0, cursor TEXT DEFAULT '',
            PRIMARY KEY(brand, platform));
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY, brand TEXT, platform TEXT, started INTEGER,
            finished INTEGER, source TEXT, added INTEGER, error TEXT);
        CREATE INDEX IF NOT EXISTS runs_topic ON runs(brand, id);
        CREATE TABLE IF NOT EXISTS schedules (brand TEXT PRIMARY KEY, active INTEGER NOT NULL);
    ''')


def _save(db: sqlite3.Connection, name: str, aliases: list[str], exclusions: list[str],
          minutes: int, platforms: list[str], *, manual_only: bool = False) -> None:
    key, _ = _query(name)
    if minutes < 1:
        raise ValueError('Интервал должен быть не меньше минуты')
    if any(not term.strip() for term in aliases + exclusions):
        raise ValueError('Пустой вариант или исключение')
    with db:
        db.execute('''INSERT INTO topics(brand,name,aliases,exclusions,minutes) VALUES(?,?,?,?,?)
                      ON CONFLICT(brand) DO UPDATE SET name=excluded.name, aliases=excluded.aliases,
                      exclusions=excluded.exclusions, minutes=excluded.minutes''',
                   (key, name.strip(), json.dumps(aliases, ensure_ascii=False),
                    json.dumps([_normalize(t) for t in exclusions], ensure_ascii=False), minutes))
        db.execute('DELETE FROM jobs WHERE brand=?', (key,))
        db.executemany('INSERT INTO jobs(brand,platform) VALUES(?,?)',
                       [(key, p) for p in dict.fromkeys(platforms)])
        if manual_only:
            db.execute('INSERT OR REPLACE INTO schedules VALUES(?, 0)', (key,))
        else:
            db.execute('DELETE FROM schedules WHERE brand=? AND active=0', (key,))


def _next_source(db: sqlite3.Connection, brand: str, platform: str, cursor: str) -> str | None:
    row = db.execute('''WITH catalog AS (
        SELECT domain FROM candidates WHERE brand=? UNION SELECT domain FROM mentions WHERE brand=?
    ) SELECT domain FROM catalog WHERE CASE WHEN instr(domain, ':') = 0 THEN 'news'
        ELSE substr(domain, 1, instr(domain, ':') - 1) END = ?
        AND domain NOT IN (SELECT domain FROM paused_publishers WHERE brand=?)
        ORDER BY domain <= ?, domain LIMIT 1''', (brand, brand, platform, brand, cursor)).fetchone()
    return row[0] if row else None


def _lock_path(db: sqlite3.Connection, key: str) -> str:
    filename = db.execute('PRAGMA database_list').fetchone()[2]
    if not filename:
        return ':memory:'
    folder = Path(f'{filename}.locks')
    folder.mkdir(exist_ok=True)
    return str(folder / sha256(key.encode()).hexdigest())


def claim_topic(db: sqlite3.Connection, key: str) -> sqlite3.Connection | None:
    """Закрытие соединения освобождает тему, в том числе при остановке процесса."""
    lock = sqlite3.connect(_lock_path(db, key), timeout=0, check_same_thread=False)
    try:
        lock.execute('BEGIN EXCLUSIVE')
    except sqlite3.Error as exc:
        lock.close()
        if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
            raise
        lock = None
    logging.getLogger('claims').info('topic.claimed', extra={'acquired': lock is not None})
    return lock


def _running(db: sqlite3.Connection, key: str) -> bool:
    path = _lock_path(db, key)
    if not Path(path).exists():
        return False
    with closing(sqlite3.connect(path, timeout=0)) as probe:
        try:
            probe.execute('PRAGMA schema_version').fetchone()
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                return True
            raise
    return False


def run_due(db: sqlite3.Connection, fixtures: Path | None = None, *,
            only: str | None = None, embedded: bool = False) -> tuple[int, int, int]:
    topics = db.execute('''SELECT brand FROM jobs JOIN topics USING(brand)
                           LEFT JOIN schedules USING(brand)
                           WHERE enabled AND coalesce(active, ?) AND due <= ? AND (? IS NULL OR brand=?)
                           GROUP BY brand ORDER BY min(due), min(jobs.rowid)''',
                        (not embedded, int(time()), only, only)).fetchall()
    checked = total = failed = 0
    for (key,) in topics:
        lock = claim_topic(db, key)
        if lock is None:
            continue
        with closing(lock):
            count, added, errors = _run_topic(db, key, fixtures, embedded=embedded)
        checked += count
        total += added
        failed += errors
    logging.getLogger('schedule').info('schedule.completed', extra={
        'checked': checked, 'new_mentions': total, 'failed_platforms': failed,
    })
    run_exports(db)
    return checked, total, failed


def _print(text: str) -> None:
    """Печать в консоль с заменой символов, недоступных в её кодировке."""
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        encoding = sys.stdout.encoding or 'ascii'
        print(text.encode(encoding, 'replace').decode(encoding), flush=True)


_CANCELLED: set[str] = set()


def request_cancel(key: str) -> None:
    """Попросить остановить текущий сбор темы после текущей площадки."""
    _CANCELLED.add(_normalize(key))


def cancel_requested(key: str) -> bool:
    return key in _CANCELLED


def _run_topic(db: sqlite3.Connection, key: str, fixtures: Path | None = None, *,
               manual: bool = False, embedded: bool = False) -> tuple[int, int, int]:
    """Вызывается под блокировкой темы. Ручной запуск игнорирует срок проверки."""
    _CANCELLED.discard(key)
    jobs = db.execute('SELECT platform FROM jobs WHERE brand=? ORDER BY due, rowid', (key,)).fetchall()
    checked = total = failed = 0
    for (platform,) in jobs:
        if cancel_requested(key):
            logging.getLogger('schedule.cancel').info('collection.cancelled', extra={'brand': key})
            break
        started = int(time())
        with db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute('''SELECT name, aliases, exclusions, minutes, cursor FROM jobs JOIN topics USING(brand)
                                LEFT JOIN schedules USING(brand)
                                WHERE brand=? AND platform=? AND enabled
                                AND (? OR (coalesce(active, ?) AND due <= ?))''',
                             (key, platform, manual, not embedded, started)).fetchone()
            if not job:
                continue
            name, aliases, exclusions, minutes, cursor = job
            source = _next_source(db, key, platform, cursor)
            due = started + minutes * 60
            db.execute('UPDATE jobs SET due=?, cursor=? WHERE brand=? AND platform=?',
                       (due, source or '', key, platform))
            run = db.execute('INSERT INTO runs(brand,platform,started,source) VALUES(?,?,?,?)',
                             (key, platform, started, source)).lastrowid
        added, errors = monitor(db, name, _variants(name, json.loads(aliases)), [platform], fixtures,
                                exclusions=tuple(json.loads(exclusions)), revisit=source, unattended=True)
        error = errors.get(platform)
        finished = int(time())
        with db:
            db.execute('UPDATE runs SET finished=?, added=?, error=? WHERE id=?',
                       (finished, added, error, run))
            db.execute('UPDATE jobs SET due=? WHERE brand=? AND platform=? AND due=?',
                       (finished + minutes * 60, key, platform, due))
        checked += 1
        total += added
        failed += int(bool(error))
        _print(f'{name} {platform} revisit={source or "-"} new_mentions={added} {error or "ok"}')
    return checked, total, failed


def _main() -> None:
    try:
        sys.stdout.reconfigure(errors='replace')
    except (AttributeError, OSError):
        pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='discovery.sqlite3')
    commands = parser.add_subparsers(dest='action', required=True)
    save = commands.add_parser('save')
    save.add_argument('brand')
    save.add_argument('--alias', action='append', default=[])
    save.add_argument('--exclude', action='append', default=[])
    save.add_argument('--minutes', type=int, default=60)
    save.add_argument('--platform', action='append', choices=PLATFORMS)
    commands.add_parser('list')
    commands.add_parser('feeds', help='Автоматически проверенные RSS и сроки повтора в UTC')
    for command in ('history', 'pause', 'resume'):
        commands.add_parser(command).add_argument('brand')
    for command in ('run', 'watch'):
        commands.add_parser(command).add_argument('--fixtures', type=Path)
    export_save = commands.add_parser('export-save', help='Сохранить регулярную выгрузку отчёта')
    export_save.add_argument('brand')
    export_save.add_argument('--days', type=int, default=30)
    export_save.add_argument('--format', choices=('html', 'json'), default='html')
    export_save.add_argument('--directory', default='exports')
    export_save.add_argument('--minutes', type=int, default=1440)
    commands.add_parser('export-list')
    commands.add_parser('export-run')
    commands.add_parser('export-remove').add_argument('brand')
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.db, timeout=15)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA foreign_keys=ON')
            _init(db)
            if args.action == 'save':
                _save(db, args.brand, args.alias, args.exclude, args.minutes, args.platform or list(CONNECTORS))
                print(f'Сохранено {args.brand}')
            elif args.action == 'list':
                for row in db.execute('''SELECT name, aliases, exclusions, minutes, enabled, platform,
                        CASE WHEN due=0 THEN 'ready' ELSE datetime(due,'unixepoch') END
                        FROM topics JOIN jobs USING(brand) ORDER BY brand,platform'''):
                    print(*row, sep=' | ')
            elif args.action == 'feeds':
                for row in db.execute('''SELECT domain, coalesce(url,'—'), status,
                        CASE WHEN retry_at=0 THEN 'ready' ELSE datetime(retry_at,'unixepoch') END
                        FROM publisher_feeds ORDER BY domain'''):
                    print(*row, sep=' | ')
            elif args.action == 'export-save':
                saved = save_export(db, args.brand, args.days, args.format,
                                    args.directory, args.minutes)
                print(f"Сохранено {saved['brand']} | {saved['format']} | раз в {saved['minutes']} мин | {saved['directory']}")
            elif args.action == 'export-list':
                for row in list_exports(db):
                    print(f"{row['brand']} | {row['format']} | {row['days']} дн | "
                          f"раз в {row['minutes']} мин | {row['directory']} | "
                          f"next {row['next_due']}")
            elif args.action == 'export-run':
                exported, failed = run_exports(db)
                print(f'reports.exported exported={exported} failed={failed}')
                if failed:
                    raise SystemExit(1)
            elif args.action == 'export-remove':
                print('Удалено' if remove_export(db, args.brand) else 'Не найдено')
            elif args.action == 'history':
                for row in db.execute('''SELECT datetime(started,'unixepoch'), datetime(finished,'unixepoch'),
                        platform, source, added, CASE WHEN finished IS NULL THEN 'unfinished'
                        ELSE coalesce(error,'ok') END FROM runs WHERE brand=? ORDER BY id DESC LIMIT 100''',
                                      (_normalize(args.brand),)):
                    print(*row, sep=' | ')
            elif args.action in ('pause', 'resume'):
                with db:
                    if not db.execute('UPDATE topics SET enabled=? WHERE brand=?',
                                      (args.action == 'resume', _normalize(args.brand))).rowcount:
                        raise ValueError('Проект не найден')
            else:
                while True:
                    checked, total, failed = run_due(db, args.fixtures)
                    if checked or args.action == 'run':
                        print(f'schedule.completed checked={checked} new_mentions={total} failed={failed}', flush=True)
                    if args.action == 'run':
                        raise SystemExit(int(bool(failed)))
                    sleep(10)
    except KeyboardInterrupt:
        return
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    _main()
