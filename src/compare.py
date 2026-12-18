# <anchor7 module="compare" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="compare.topics"
#          summary="Compare topics by period totals, share of voice and sentiment.">
#   <invariant id="INV-DISC-042" requirement="REQ-DISC-042" checks="EXP-DISC-042"
#              accepts="compare_topics" proof="log" logs="compare.completed">EXP-DISC-042 Topic comparison reports each existing topic with its in-period total, share of voice, platform split and sentiment mix, shares sum to the compared total, old mentions outside the period are excluded, and an empty selection stays empty</invariant>
# </anchor7>
"""Сравнение тем: итоги за период, доля упоминаний (share of voice) и тональность."""

import logging
import sqlite3

from src.discovery import _normalize
from src.sentiment import annotate


def compare_topics(db: sqlite3.Connection, brands: list[str], days: int = 30) -> dict:
    """Вернуть итоги существующих тем за период с долей в общем объёме выборки."""
    days = max(1, min(3650, int(days)))
    since = f'-{days} days'
    platform = """CASE WHEN instr(m.domain, ':')=0 THEN 'news'
                   ELSE substr(m.domain, 1, instr(m.domain, ':')-1) END"""
    window = "m.brand=? AND m.found_at >= datetime('now', ?)"
    seen: set[str] = set()
    topics: list[dict] = []
    for raw in brands or []:
        brand = _normalize(raw)
        if not brand or brand in seen:
            continue
        seen.add(brand)
        row = db.execute('SELECT name FROM topics WHERE brand=?', (brand,)).fetchone()
        if row is None:
            continue
        annotate(db, brand, limit=-1)
        total = db.execute(f'SELECT count(*) FROM mentions m WHERE {window}',
                           (brand, since)).fetchone()[0]
        by_platform = dict(db.execute(
            f'SELECT {platform}, count(*) FROM mentions m WHERE {window} GROUP BY 1',
            (brand, since)))
        sentiment = {'positive': 0, 'neutral': 0, 'negative': 0}
        for label, count in db.execute(f'''SELECT coalesce(s.label, 'neutral'), count(*)
            FROM mentions m LEFT JOIN mention_sentiment s
            ON s.brand=m.brand AND s.url=m.url WHERE {window} GROUP BY 1''',
                (brand, since)):
            if label in sentiment:
                sentiment[label] = count
        topics.append({'brand': brand, 'name': row[0], 'total': total, 'share': 0.0,
                       'by_platform': by_platform, 'sentiment': sentiment})
    total = sum(topic['total'] for topic in topics)
    for topic in topics:
        topic['share'] = topic['total'] / total if total else 0.0
    logging.getLogger('compare').info('compare.completed',
                                      extra={'topics': len(topics), 'total': total, 'days': days})
    return {'days': days, 'total': total, 'topics': topics}
