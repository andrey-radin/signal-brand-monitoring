# <anchor7 module="pilot" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="pilot.report"
#          summary="Measure pilot run reliability without changing the archive.">
#   <invariant id="INV-DISC-028" requirement="REQ-DISC-028" checks="EXP-DISC-028"
#              accepts="pilot_report" proof="log" logs="pilot.measured">EXP-DISC-028 A read-only report counts successful, DNS, HTTP 429 and unfinished runs per platform, compares error-free attempts to 95 percent, preserves source data and labels unmeasured precision and coverage explicitly</invariant>
# </anchor7>
"""Отчёт по фактической надёжности сбора. Не измеряет полноту поиска."""

import argparse
import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def pilot_report(path: Path, *, since: int = 0) -> dict:
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        rows = db.execute('''SELECT platform, started, finished, error FROM runs
                             WHERE started >= ? ORDER BY started''', (since,)).fetchall()
        mentions = db.execute('SELECT count(*) FROM mentions').fetchone()[0]
    platforms = {}
    for platform, started, finished, error in rows:
        counts = platforms.setdefault(platform, dict(attempts=0, finished=0, ok=0, unfinished=0,
                                                     dns_errors=0, limited_429=0, other_errors=0))
        counts['attempts'] += 1
        counts['finished'] += int(finished is not None)
        counts['unfinished'] += int(finished is None)
        counts['ok'] += int(finished is not None and not error)
        text = (error or '').lower()
        dns = any(term in text for term in ('getaddrinfo', 'name resolution', 'name or service not known'))
        limited = '429' in text
        counts['dns_errors'] += int(dns)
        counts['limited_429'] += int(limited)
        counts['other_errors'] += int(bool(error) and not dns and not limited)
    totals = {field: sum(p[field] for p in platforms.values()) for field in
              ('attempts', 'finished', 'ok', 'unfinished', 'dns_errors', 'limited_429', 'other_errors')}
    for counts in [*platforms.values(), totals]:
        rate = counts['ok'] / counts['attempts'] if counts['attempts'] else None
        counts['success_rate'] = rate
        counts['target_met'] = rate >= .95 if rate is not None else None
    result = dict(observed_utc=datetime.now(timezone.utc).isoformat(), since=since, totals=totals,
                  platforms=platforms, archive_mentions=mentions, success_target=.95,
                  precision='not_measured', search_coverage='not_measured',
                  publication_duplicates='not_measured',
                  note='Промежуточный замер. Категории DNS и 429 могут пересекаться; размер архива не измеряет полноту.')
    logging.getLogger('pilot').info('pilot.measured', extra={
        'attempts': totals['attempts'], 'ok': totals['ok'], 'read_only': True,
    })
    return result


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('.anchor7/pilot/week-20261214.sqlite3'))
    parser.add_argument('--since', type=int, default=0, help='Начало окна, Unix UTC')
    args = parser.parse_args()
    try:
        print(json.dumps(pilot_report(args.db, since=args.since), ensure_ascii=False, indent=2))
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f'Не удалось прочитать данные пилота: {error}\n')


if __name__ == '__main__':
    _main()
