# <anchor7 module="maintenance" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="maintenance.backup"
#          summary="Create checked SQLite backups and restore into a new database file.">
#   <invariant id="INV-DISC-027" requirement="REQ-DISC-027" checks="EXP-DISC-027"
#              accepts="backup_database, restore_database, verify_database" proof="log" logs="maintenance.checked">EXP-DISC-027 Checked backups preserve settings and mentions, retain only owned validated snapshots and refuse existing restore destinations</invariant>
# </anchor7>
"""Проверенные резервные копии SQLite и восстановление в новый файл."""

import argparse
import hashlib
import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from uuid import uuid4


def _read(path: Path) -> sqlite3.Connection:
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f'Нет непустой базы: {path}')
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)


def _check(db: sqlite3.Connection) -> dict[str, int]:
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise ValueError('Проверка целостности SQLite не пройдена')
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {'topics', 'mentions'} <= tables:
        raise ValueError('В базе отсутствуют таблицы topics/mentions')
    return {name: db.execute(f'SELECT count(*) FROM {name}').fetchone()[0]
            for name in ('topics', 'mentions', 'jobs', 'schedules') if name in tables}


def verify_database(path: Path | str) -> dict[str, int]:
    """Проверить целостность и показать число бизнес-записей без изменения базы."""
    with closing(_read(Path(path))) as db:
        return _check(db)


def _copy(source: Path, destination: Path) -> dict[str, int]:
    # Exclusive creation also refuses hardlinks, symlinks and a concurrently created target.
    with destination.open('xb'):
        pass
    try:
        deadline = monotonic() + 60

        def progress(status: int, remaining: int, total: int) -> None:
            if monotonic() > deadline:
                raise TimeoutError('Копирование SQLite превысило 60 секунд')

        with closing(_read(source)) as src, closing(sqlite3.connect(destination)) as dst:
            src.backup(dst, pages=256, progress=progress, sleep=0.1)
            result = _check(dst)
        # Reopen the finished on-disk snapshot, rather than checking only the connection.
        if verify_database(destination) != result:
            raise ValueError('Результат повторной проверки не совпал')
        return result
    except BaseException:  # remove a partial destination even on interrupt, then re-raise
        destination.unlink(missing_ok=True)
        raise


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _retain(directory: Path, source: Path, prefix: str, keep: int) -> None:
    owned = []
    pattern = re.compile(re.escape(prefix) + r'\d{8}T\d{12}Z-[0-9a-f]{32}\.sqlite3')
    for path in directory.iterdir():
        receipt = path.with_suffix('.sqlite3.checked.json')
        if not pattern.fullmatch(path.name) or path.is_symlink() or receipt.is_symlink():
            continue
        try:
            data = json.loads(receipt.read_text(encoding='utf8'))
            if data != {'version': 1, 'source': str(source), 'sha256': _digest(path)}:
                continue
            verify_database(path)
        except (OSError, ValueError, sqlite3.Error):
            continue
        owned.append(path)
    for path in sorted(owned, key=lambda p: p.name, reverse=True)[keep:]:
        path.unlink()
        path.with_suffix('.sqlite3.checked.json').unlink()


def backup_database(db: Path | str, directory: Path | str, keep: int = 14) -> Path:
    """Снять согласованную копию; ротация касается только проверенных собственных файлов."""
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 1:
        raise ValueError('keep должен быть положительным целым числом')
    source = Path(db).resolve()
    # Validate before creating any output, and never create a missing source database.
    verify_database(source)
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    identity = hashlib.sha256(str(source).encode('utf8')).hexdigest()[:16]
    prefix = f'discovery-{identity}-'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    target = directory / f'{prefix}{stamp}-{uuid4().hex}.sqlite3'
    result = _copy(source, target)
    receipt = target.with_suffix('.sqlite3.checked.json')
    with receipt.open('x', encoding='utf8') as stream:
        json.dump({'version': 1, 'source': str(source), 'sha256': _digest(target)}, stream)
    _retain(directory, source, prefix, keep)
    logging.getLogger('maintenance').info('maintenance.checked', extra={
        'operation': 'backup', 'integrity': 'ok', 'snapshot': str(target), 'keep': keep, **result,
    })
    return target


def restore_database(backup: Path | str, destination: Path | str) -> Path:
    """Восстановить в НОВЫЙ путь; существующий файл никогда не заменяется."""
    source, target = Path(backup).resolve(), Path(destination).absolute()
    # lexists semantics: dangling symlinks are existing destinations too.
    if target.exists() or target.is_symlink():
        raise FileExistsError(f'Назначение уже существует: {target}')
    verify_database(source)
    result = _copy(source, target)
    logging.getLogger('maintenance').info('maintenance.checked', extra={
        'operation': 'restore', 'integrity': 'ok', 'destination_new': True, **result,
    })
    return target


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    backup = commands.add_parser('backup')
    backup.add_argument('--db', type=Path, required=True)
    backup.add_argument('--directory', type=Path, required=True)
    backup.add_argument('--keep', type=int, default=14)
    restore = commands.add_parser('restore')
    restore.add_argument('--backup', type=Path, required=True)
    restore.add_argument('--destination', type=Path, required=True)
    commands.add_parser('verify').add_argument('--db', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'backup':
            print(backup_database(args.db, args.directory, args.keep))
        elif args.command == 'restore':
            print(restore_database(args.backup, args.destination))
        else:
            print(json.dumps({'integrity': 'ok', **verify_database(args.db)}, ensure_ascii=False))
    except (OSError, ValueError, sqlite3.Error, TimeoutError) as exc:
        parser.exit(1, f'Ошибка: {exc}\n')


if __name__ == '__main__':
    _main()
