# <anchor7 module="monitor" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="monitor.search"
#          summary="Collect brand variants across platforms into a single topic.">
#   <invariant id="INV-DISC-006" requirement="REQ-DISC-006" checks="EXP-DISC-006"
#              accepts="monitor" proof="log" logs="monitor.completed">EXP-DISC-006 Aliases share one catalog across four platforms, replay adds zero and platform failures are visible</invariant>
#   <invariant id="INV-DISC-032" requirement="REQ-DISC-032" checks="EXP-DISC-032"
#              accepts="monitor" proof="log" logs="monitor.completed">EXP-DISC-032 News variants continue after a failed request, save later alias matches once and retain failures while respecting shared HTTP 429 cooldown</invariant>
# </anchor7>
"""Поиск упоминаний по всем вариантам названия бренда."""

import argparse
import json
import logging
import sqlite3
import sys
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from xml.etree.ElementTree import ParseError

from src.avito import discover_avito
from src.discovery import _normalize, _query, _schema, direct_news, discover, history
from src.dzen import discover_dzen
from src.social import collect_public, public_mode
from src.ok import discover_ok
from src.pikabu import discover_pikabu
from src.tenchat import discover_tenchat
from src.habr import discover_habr
from src.otzovik import discover_otzovik
from src.irecommend import discover_irecommend
from src.yell import discover_yell
from src.google_maps import discover_google_maps
from src.reviews import collect_maps
from src.rutube import discover_rutube
from src.telegram import discover_telegram
from src.twogis import collect_twogis
from src.vk import discover_vk
from src.youtube import discover_youtube

CONNECTORS = {'news': discover, 'youtube': discover_youtube, 'vk': discover_vk,
              'telegram': discover_telegram}
PLATFORMS = (*CONNECTORS, 'dzen', 'yandex', '2gis', 'avito', 'rutube', 'ok', 'pikabu', 'tenchat', 'habr', 'otzovik', 'irecommend', 'yell', 'google_maps')
LATIN = str.maketrans(dict(zip('абвгдежзийклмнопрстуфхцчшщъыьэюя',
    'a b v g d e zh z i y k l m n o p r s t u f kh ts ch sh shch - y - e yu ya'.split(), strict=True)))
LATIN.update({ord('ъ'): '', ord('ь'): ''})


def _variants(brand: str, aliases: list[str]) -> list[str]:
    _query(brand)
    terms = {}
    for name in [brand, *aliases]:
        original = ' '.join(name.split())
        latin = ' '.join('pizza' if word == 'пицца' else word.translate(LATIN)
                         for word in _normalize(name).split())
        for term in (original, latin):
            for query in (term, term.replace(' ', '')):
                if query.strip():
                    terms.setdefault(_normalize(query), query)
    return list(terms.values())


def _fixture(folder: Path, platform: str) -> bytes | dict | str:
    if platform == 'news':
        return (folder / 'news.xml').read_bytes()
    if platform == 'habr':
        return (folder / 'habr.xml').read_bytes()
    if platform == 'avito':
        return (folder / 'avito.html').read_text(encoding='utf8')
    if platform == '2gis':
        return json.loads((folder / 'twogis.json').read_text(encoding='utf8'))
    data = json.loads((folder / f'{platform}.json').read_text(encoding='utf8'))
    if not isinstance(data, dict):
        raise ValueError('Ожидался объект JSON')
    return data


def monitor(db: sqlite3.Connection, brand: str, queries: list[str], platforms: list[str],
            fixtures: Path | None = None, *, exclusions: tuple[str, ...] = (),
            revisit: str | None = None, unattended: bool = False) -> tuple[int, dict[str, str]]:
    key, _ = _query(brand)
    _schema(db)
    count = '''SELECT count(*) FROM mentions WHERE brand=? AND
               CASE WHEN instr(domain, ':') = 0 THEN 'news'
               ELSE substr(domain, 1, instr(domain, ':') - 1) END = ?'''
    added = 0
    errors = {}
    for platform in platforms:
        before = db.execute(count, (key, platform)).fetchone()[0]
        failures = direct_news(db, brand, queries, exclusions) if platform == 'news' and fixtures is None else []
        try:
            if fixtures is None and platform == 'yandex':
                if error := collect_maps(db, key, queries, exclusions):
                    errors[platform] = error
            elif platform == '2gis':
                data = _fixture(fixtures, platform) if fixtures else None
                if error := collect_twogis(db, key, queries, exclusions, fixture=data):
                    errors[platform] = error
            elif platform == 'rutube':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_rutube(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'dzen':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_dzen(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'ok':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_ok(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'pikabu':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_pikabu(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'tenchat':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_tenchat(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'habr':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_habr(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'otzovik':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_otzovik(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'irecommend':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_irecommend(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'yell':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_yell(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'google_maps':
                data = _fixture(fixtures, platform) if fixtures else None
                discover_google_maps(db, brand, data, queries=queries, exclusions=exclusions)
            elif platform == 'avito':
                html = _fixture(fixtures, platform) if fixtures else None
                try:
                    discover_avito(db, brand, html, live=fixtures is None, exclusions=exclusions)
                except ValueError as error:
                    errors[platform] = str(error) or type(error).__name__
            elif fixtures is None and public_mode(platform):
                if error := collect_public(db, key, platform, queries, exclusions):
                    errors[platform] = error
            else:
                data = _fixture(fixtures, platform) if fixtures else None
                options = {'unattended': unattended} if platform == 'telegram' else {}
                if platform == 'telegram' and revisit and not revisit.split(':')[-1].isdigit():
                    revisit = None
                for source in ([None, revisit] if revisit else [None]):
                    for query in queries:
                        try:
                            CONNECTORS[platform](db, query, data, topic=brand, exclusions=exclusions,
                                                 source_id=source, **options)
                        except (OSError, HTTPException, ParseError, ValueError) as error:
                            if platform != 'news':
                                raise
                            issue = str(error) or type(error).__name__
                            if issue not in failures:
                                failures.append(issue)
        except (OSError, HTTPException, ParseError, ImportError, EOFError, ValueError, KeyError) as error:
            errors[platform] = str(error) or type(error).__name__
        except (TypeError, AttributeError, IndexError, OverflowError, RuntimeError) as error:
            if not unattended:
                raise
            errors[platform] = f'Ошибка обработки ответа — {type(error).__name__}'
        if failures:
            if platform in errors:
                failures.append(f'Google News: {errors[platform]}')
            errors[platform] = ' · '.join(failures)
        added += db.execute(count, (key, platform)).fetchone()[0] - before
    logging.getLogger('monitor').info('monitor.completed', extra={
        'new_mentions': added, 'failed_platforms': len(errors),
    })
    return added, errors


def _main() -> None:
    try:
        sys.stdout.reconfigure(errors='replace')
    except (AttributeError, OSError):
        pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brand')
    parser.add_argument('--alias', action='append', default=[])
    parser.add_argument('--platform', action='append', choices=PLATFORMS)
    parser.add_argument('--fixtures', type=Path)
    parser.add_argument('--db', default='discovery.sqlite3')
    parser.add_argument('--plan', action='store_true')
    args = parser.parse_args()
    platforms = list(dict.fromkeys(args.platform or CONNECTORS))
    try:
        queries = _variants(args.brand, args.alias)
        print(' | '.join(queries))
        if args.plan:
            return
        with closing(sqlite3.connect(args.db)) as db:
            added, errors = monitor(db, args.brand, queries, platforms, args.fixtures)
            for platform in platforms:
                if platform in errors:
                    print(f'{platform} — поиск не завершён — {errors[platform]}', file=sys.stderr)
                rows = history(db, args.brand, platform)
                print(f'{platform} sources={len({row[1] for row in rows})} mentions={sum(bool(row[3]) for row in rows)}')
                for name, _, _, url in rows:
                    print(f"{name} | {url or 'кандидат'}")
            print(f'monitor.completed new_mentions={added} failed_platforms={len(errors)}')
            if errors:
                sys.exit(1)
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    _main()
