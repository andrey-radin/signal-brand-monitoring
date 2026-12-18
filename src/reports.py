# <anchor7 module="reports" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="reports.generate, reports.schedule"
#          summary="Build standalone HTML and JSON reports for one topic and period.">
#   <invariant id="INV-DISC-043" requirement="REQ-DISC-044" checks="EXP-DISC-044"
#              accepts="build_report, render_html, render_json, export_report" proof="log" logs="reports.generated">EXP-DISC-044 A topic report for HTML or JSON contains period totals, platforms, days, top sources, sentiment, aspects and run health with all user text escaped, is written to a new export file without overwriting an existing one, and stays inside the requested topic and period</invariant>
#   <invariant id="INV-DISC-066" requirement="REQ-DISC-062" checks="EXP-DISC-062"
#              accepts="init_exports, save_export, list_exports, remove_export, run_exports" proof="log" logs="reports.exported">EXP-DISC-062 Export jobs are stored per topic with period, format, directory and interval, reject unknown topics and invalid settings, run only when due, write a new report file, advance the next deadline, count failures explicitly and can be listed and removed</invariant>
# </anchor7>
"""Отчёты по одной теме за период в автономном HTML и JSON."""

import html
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from time import time

from src.discovery import _normalize
from src.sentiment import annotate

_LOGGER = logging.getLogger('reports')
_PLATFORM = """CASE WHEN instr(m.domain, ':')=0 THEN 'news'
                   ELSE substr(m.domain, 1, instr(m.domain, ':')-1) END"""


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _collect(db: sqlite3.Connection, brand: str, days: int = 30) -> dict:
    key = _normalize(brand)
    clamped = max(1, min(3650, int(days)))
    row = db.execute('SELECT name FROM topics WHERE brand=?', (key,)).fetchone()
    if row is None:
        raise ValueError('Проект не найден')
    name = row[0]
    annotate(db, key, limit=-1)
    since = f'-{clamped} days'
    window = "m.brand=? AND m.found_at >= datetime('now', ?)"
    params = (key, since)
    total = db.execute(
        f'SELECT count(*) FROM mentions m WHERE {window}', params
    ).fetchone()[0]
    if _has_table(db, 'hidden_mentions'):
        hidden = db.execute(f'''SELECT count(*) FROM mentions m
                                 WHERE {window} AND EXISTS(
                                     SELECT 1 FROM hidden_mentions h
                                     WHERE h.brand=m.brand AND h.url=m.url)''', params).fetchone()[0]
    else:
        hidden = 0
    by_platform = dict(db.execute(
        f'SELECT {_PLATFORM}, count(*) FROM mentions m WHERE {window} GROUP BY 1', params))
    by_day = [{'day': day, 'total': count} for day, count in db.execute(
        f'''SELECT substr(m.found_at, 1, 10), count(*) FROM mentions m
             WHERE {window} GROUP BY 1 ORDER BY 1''', params)]
    if _has_table(db, 'sources'):
        source_rows = db.execute(
            f'''SELECT m.domain, coalesce(s.name, m.domain), {_PLATFORM}, count(*)
                 FROM mentions m LEFT JOIN sources s ON s.domain=m.domain
                 WHERE {window} GROUP BY m.domain ORDER BY 4 DESC, m.domain LIMIT 10''', params)
    else:
        source_rows = db.execute(
            f'''SELECT m.domain, m.domain, {_PLATFORM}, count(*)
                 FROM mentions m
                 WHERE {window} GROUP BY m.domain ORDER BY 4 DESC, m.domain LIMIT 10''', params)
    top_sources = [{'domain': domain, 'name': source, 'platform': platform, 'mentions': count}
                   for domain, source, platform, count in source_rows]
    sentiment = {'positive': 0, 'neutral': 0, 'negative': 0}
    for label, count in db.execute(
            f'''SELECT s.label, count(*) FROM mentions m
                 JOIN mention_sentiment s ON s.brand=m.brand AND s.url=m.url
                 WHERE {window} GROUP BY s.label''', params):
        if label in sentiment:
            sentiment[label] = count
    aspects: dict[str, int] = {}
    for (raw,) in db.execute(
            f'''SELECT s.aspects FROM mentions m
                 JOIN mention_sentiment s ON s.brand=m.brand AND s.url=m.url
                 WHERE {window}''', params):
        try:
            parsed = json.loads(raw or '[]')
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, str):
            parsed = [parsed]
        if isinstance(parsed, dict):
            parsed = list(parsed)
        if not isinstance(parsed, (list, tuple)):
            continue
        for aspect in parsed:
            aspect_key = str(aspect)
            aspects[aspect_key] = aspects.get(aspect_key, 0) + 1
    health = [{'platform': platform, 'attempts': attempts, 'ok': ok or 0,
               'added': added or 0, 'last_finished': last_finished}
              for platform, attempts, ok, added, last_finished in db.execute(
                  '''SELECT platform, count(*), sum(finished IS NOT NULL AND error IS NULL),
                            sum(added), max(finished)
                     FROM runs WHERE brand=? AND started >= ? GROUP BY platform''',
                  (key, int(time()) - clamped * 86400))]
    if total and _has_table(db, 'news_excerpts'):
        excerpts = db.execute(
            f'''SELECT count(*) FROM mentions m JOIN news_excerpts e
                 ON e.brand=m.brand AND e.url=m.url WHERE {window}''', params).fetchone()[0]
        excerpt_coverage = excerpts / total
    else:
        excerpt_coverage = 0.0
    generated_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    return {
        'brand': key,
        'name': name,
        'days': clamped,
        'generated_at': generated_at,
        'total': total,
        'hidden': hidden,
        'by_platform': by_platform,
        'by_day': by_day,
        'top_sources': top_sources,
        'sentiment': sentiment,
        'aspects': aspects,
        'health': health,
        'excerpt_coverage': excerpt_coverage,
    }


def build_report(db: sqlite3.Connection, brand: str, days: int = 30) -> dict:
    """Собрать данные отчёта по теме за период, не выходя за её пределы."""
    report = _collect(db, brand, days)
    _LOGGER.info('reports.generated', extra={
        'brand': report['brand'], 'days': report['days'],
        'rows': report['total'], 'format': 'data',
    })
    return report


def render_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)


def _esc(value) -> str:
    return html.escape(str(value), quote=True)


def render_html(report: dict) -> str:
    """Отрендерить автономный HTML; все пользовательские строки экранируются."""
    sentiment = report.get('sentiment') or {}
    aspects = report.get('aspects') or {}
    try:
        coverage = float(report.get('excerpt_coverage') or 0.0)
    except (TypeError, ValueError):
        coverage = 0.0
    coverage_text = f'{coverage} ({coverage:.2%})'
    lines = [
        '<!DOCTYPE html>',
        '<html lang="ru">',
        '<head>',
        '<meta charset="utf-8">',
        f'<title>Отчёт: {_esc(report.get("name") or "")}</title>',
        '<style>'
        'body{font-family:system-ui,sans-serif;margin:2rem;color:#1a1a1a}'
        'table{border-collapse:collapse;margin:0.5rem 0 1.5rem}'
        'th,td{border:1px solid #ccc;padding:0.35rem 0.7rem;text-align:left}'
        'h1{font-size:1.5rem}h2{font-size:1.15rem;margin-top:1.5rem}'
        '</style>',
        '</head>',
        '<body>',
        f'<h1>{_esc(report.get("name") or "")}</h1>',
        '<p>Тема: ' + _esc(report.get('brand') or '')
        + ' · Период: последние ' + _esc(report.get('days'))
        + ' дн. · Сформировано: ' + _esc(report.get('generated_at') or '') + '</p>',
        '<p>Всего упоминаний: ' + _esc(report.get('total'))
        + ' · Скрыто: ' + _esc(report.get('hidden'))
        + ' · Покрытие выдержками: ' + _esc(coverage_text) + '</p>',
        '<h2>Платформы</h2>',
        '<table><thead><tr><th>Платформа</th><th>Упоминаний</th></tr></thead><tbody>',
    ]
    for platform, count in sorted((report.get('by_platform') or {}).items()):
        lines.append(f'<tr><td>{_esc(platform)}</td><td>{_esc(count)}</td></tr>')
    lines += [
        '</tbody></table>',
        '<h2>Дни</h2>',
        '<table><thead><tr><th>День</th><th>Упоминаний</th></tr></thead><tbody>',
    ]
    for row in report.get('by_day') or []:
        lines.append(
            f'<tr><td>{_esc(row.get("day") or "")}</td><td>{_esc(row.get("total"))}</td></tr>')
    lines += [
        '</tbody></table>',
        '<h2>Источники</h2>',
        '<table><thead><tr><th>Домен</th><th>Название</th><th>Платформа</th>'
        '<th>Упоминаний</th></tr></thead><tbody>',
    ]
    for row in report.get('top_sources') or []:
        lines.append(
            f'<tr><td>{_esc(row.get("domain") or "")}</td>'
            f'<td>{_esc(row.get("name") or "")}</td>'
            f'<td>{_esc(row.get("platform") or "")}</td>'
            f'<td>{_esc(row.get("mentions"))}</td></tr>')
    lines += [
        '</tbody></table>',
        '<h2>Тональность</h2>',
        '<table><thead><tr><th>Тональность</th><th>Упоминаний</th></tr></thead><tbody>',
    ]
    labels = ['positive', 'neutral', 'negative'] + sorted(
        label for label in sentiment if label not in ('positive', 'neutral', 'negative'))
    for label in labels:
        lines.append(f'<tr><td>{_esc(label)}</td><td>{_esc(sentiment.get(label, 0))}</td></tr>')
    lines += [
        '</tbody></table>',
        '<h2>Аспекты</h2>',
        '<table><thead><tr><th>Аспект</th><th>Упоминаний</th></tr></thead><tbody>',
    ]
    for aspect, count in sorted(aspects.items(), key=lambda item: (-item[1], str(item[0]))):
        lines.append(f'<tr><td>{_esc(aspect)}</td><td>{_esc(count)}</td></tr>')
    lines += [
        '</tbody></table>',
        '<h2>Здоровье запусков</h2>',
        '<table><thead><tr><th>Платформа</th><th>Попыток</th><th>Успешно</th>'
        '<th>Добавлено</th><th>Последний завершён</th></tr></thead><tbody>',
    ]
    for row in report.get('health') or []:
        last = row.get('last_finished')
        lines.append(
            f'<tr><td>{_esc(row.get("platform") or "")}</td>'
            f'<td>{_esc(row.get("attempts"))}</td>'
            f'<td>{_esc(row.get("ok"))}</td>'
            f'<td>{_esc(row.get("added"))}</td>'
            f'<td>{_esc("" if last is None else last)}</td></tr>')
    lines += ['</tbody></table>', '</body>', '</html>']
    return '\n'.join(lines)


def _file_brand(brand: str) -> str:
    cleaned = ''.join('-' if char in '<>:"/\\|?*' else char for char in brand).strip()
    return cleaned or 'topic'


def _write_new(out_dir: Path, stem: str, ext: str, content: str) -> Path:
    candidate = out_dir / f'{stem}.{ext}'
    attempt = 0
    while True:
        try:
            with candidate.open('x', encoding='utf-8', newline='\n') as stream:
                stream.write(content)
            return candidate
        except FileExistsError:
            attempt += 1
            suffix = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')
            if attempt == 1:
                candidate = out_dir / f'{stem}-{suffix}.{ext}'
            else:
                candidate = out_dir / f'{stem}-{suffix}-{attempt}.{ext}'


def export_report(db: sqlite3.Connection, brand: str, days: int, fmt: str, out_dir) -> Path:
    """Записать отчёт в новый файл внутри out_dir, ничего не перезаписывая."""
    if fmt not in ('html', 'json'):
        raise ValueError(f'Неподдерживаемый формат отчёта: {fmt}')
    report = _collect(db, brand, days)
    content = render_html(report) if fmt == 'html' else render_json(report)
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"signal-{_file_brand(report['brand'])}-{report['days']}d"
    path = _write_new(folder, stem, fmt, content)
    _LOGGER.info('reports.generated', extra={
        'brand': report['brand'], 'days': report['days'],
        'rows': report['total'], 'format': fmt,
    })
    return path


EXPORT_FORMATS = ('html', 'json')


def init_exports(db: sqlite3.Connection) -> None:
    """Создать таблицу регулярных выгрузок, не меняя другие схемы."""
    db.execute('''CREATE TABLE IF NOT EXISTS export_jobs (
        brand TEXT PRIMARY KEY, days INTEGER NOT NULL, fmt TEXT NOT NULL,
        directory TEXT NOT NULL, minutes INTEGER NOT NULL, next_due INTEGER NOT NULL)''')


def save_export(db: sqlite3.Connection, brand: str, days: int = 30, fmt: str = 'html',
                directory='exports', minutes: int = 1440,
                now: int | None = None) -> dict:
    """Сохранить или заменить задание регулярной выгрузки отчёта темы."""
    key = _normalize(brand)
    days, minutes = int(days), int(minutes)
    if not 1 <= days <= 3650:
        raise ValueError('Период выгрузки должен быть от 1 до 3650 дней')
    if fmt not in EXPORT_FORMATS:
        raise ValueError(f'Неподдерживаемый формат отчёта: {fmt}')
    if minutes < 1:
        raise ValueError('Интервал выгрузки должен быть не меньше минуты')
    folder = str(directory or '').strip()
    if not folder:
        raise ValueError('Укажите каталог выгрузки')
    if db.execute('SELECT 1 FROM topics WHERE brand=?', (key,)).fetchone() is None:
        raise ValueError('Проект не найден')
    init_exports(db)
    due = int(time()) if now is None else int(now)
    with db:
        db.execute('''INSERT INTO export_jobs(brand, days, fmt, directory, minutes, next_due)
                      VALUES (?, ?, ?, ?, ?, ?)
                      ON CONFLICT(brand) DO UPDATE SET days=excluded.days, fmt=excluded.fmt,
                          directory=excluded.directory, minutes=excluded.minutes,
                          next_due=excluded.next_due''',
                   (key, days, fmt, folder, minutes, due))
    _LOGGER.info('reports.scheduled', extra={
        'brand': key, 'days': days, 'format': fmt, 'minutes': minutes})
    return {'brand': key, 'days': days, 'format': fmt, 'directory': folder, 'minutes': minutes}


def list_exports(db: sqlite3.Connection) -> list[dict]:
    """Вернуть задания выгрузки по темам."""
    init_exports(db)
    return [dict(zip(('brand', 'days', 'format', 'directory', 'minutes', 'next_due'), row))
            for row in db.execute('''SELECT brand, days, fmt, directory, minutes, next_due
                                     FROM export_jobs ORDER BY brand''')]


def remove_export(db: sqlite3.Connection, brand: str) -> bool:
    """Удалить задание выгрузки темы; False, если его не было."""
    init_exports(db)
    with db:
        return bool(db.execute('DELETE FROM export_jobs WHERE brand=?',
                               (_normalize(brand),)).rowcount)


def run_exports(db: sqlite3.Connection, now: int | None = None) -> tuple[int, int]:
    """Выполнить созревшие выгрузки; вернуть (выполнено, ошибок)."""
    now = int(time()) if now is None else int(now)
    init_exports(db)
    jobs = db.execute('''SELECT brand, days, fmt, directory, minutes FROM export_jobs
                         WHERE next_due <= ? ORDER BY next_due''', (now,)).fetchall()
    exported = failed = 0
    for brand, days, fmt, directory, minutes in jobs:
        try:
            export_report(db, brand, days, fmt, directory)
            exported += 1
        except (ValueError, OSError, sqlite3.Error):
            failed += 1
        with db:
            db.execute('UPDATE export_jobs SET next_due=? WHERE brand=?',
                       (now + minutes * 60, brand))
    if jobs:
        logging.getLogger('exports').info('reports.exported', extra={
            'exported': exported, 'failed': failed, 'due': len(jobs)})
    return exported, failed
