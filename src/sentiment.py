# <anchor7 module="sentiment" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="sentiment.analyze"
#          summary="Score Russian mention text and extract product aspects.">
#   <invariant id="INV-DISC-034" requirement="REQ-DISC-034" checks="EXP-DISC-034"
#              accepts="analyze, analyze_many, annotate, init_sentiment" proof="log" logs="sentiment.scored">EXP-DISC-034 Russian mention text is classified as positive, neutral or negative with a bounded score, negation and intensifiers change the result, and product aspects such as price, quality, delivery, staff, assortment and freshness are extracted without treating an empty text as a match</invariant>
# </anchor7>
"""Тональность и аспекты русского текста упоминания. Детерминированно, без внешних зависимостей."""

import json
import logging
import re
import sqlite3

_LOGGER = logging.getLogger('sentiment')
_TOKEN = re.compile(r'[а-яa-z0-9]+')

_NEGATIONS = frozenset({'не', 'ни', 'без', 'нет'})
_NEGATION_WINDOW = 3
_INTENSIFIERS = frozenset({'очень', 'супер', 'крайне', 'ужасно', 'совсем'})
_INTENSIFIER_WINDOW = 2
_INTENSIFIER_FACTOR = 1.5
_MAX_MULTIPLIER = 2.0

# Веса лексикона. Ключ — основа слова, совпадение проверяется по началу токена.
_LEXICON = {
    # положительные
    'отличн': 3, 'прекрасн': 3, 'замечательн': 3, 'великолепн': 3, 'вкусн': 3,
    'хорош': 2, 'супер': 2, 'класс': 2, 'удобн': 2, 'быстр': 2, 'качествен': 2,
    'свеж': 2, 'довол': 2, 'рекоменд': 2, 'люблю': 2, 'нравит': 2, 'приятн': 2,
    'вежлив': 2, 'помог': 2, 'надежн': 2, 'чист': 1, 'аккуратн': 1, 'дешев': 1,
    # отрицательные
    'ужасн': -3, 'отвратит': -3, 'мерзк': -3, 'груб': -3, 'брак': -3,
    'обман': -3, 'разочаров': -3, 'невкусн': -3, 'тухл': -3, 'просроч': -3,
    'хамств': -3, 'плох': -2, 'медлен': -2, 'дорог': -2, 'грязн': -2,
    'сломан': -2, 'недовол': -2, 'проблем': -2, 'ошибк': -2, 'долго': -2,
    'жаль': -2, 'дорогов': -2, 'навязчив': -2, 'шумн': -1, 'скучн': -1,
}
_LEXICON_STEMS = tuple(sorted(_LEXICON, key=lambda stem: (-len(stem), stem)))

_ASPECT_MARKERS = {
    'price': ('цена', 'цены', 'цене', 'цену', 'ценой', 'ценник', 'дорог', 'дешев',
              'стоим', 'рубл', 'скидк', 'прайс'),
    'quality': ('качеств', 'некачеств', 'брак', 'надежн', 'сломан', 'дефект'),
    'delivery': ('достав', 'курьер', 'привез', 'отправ', 'посылк', 'трек'),
    'staff': ('персонал', 'сотрудник', 'продавц', 'менеджер', 'консультант',
              'официант', 'кассир', 'работник', 'администратор'),
    'assortment': ('ассортимент', 'выбор', 'каталог', 'наличи', 'разнообраз', 'полк'),
    'freshness': ('свеж', 'просроч', 'тухл', 'годност', 'испорч'),
    'service': ('сервис', 'обслуж', 'поддержк', 'ответ', 'возврат', 'гаранти', 'реакци'),
    'taste': ('вкус', 'невкусн', 'аромат', 'запах', 'блюд', 'еда', 'кофе'),
}


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.casefold().replace('ё', 'е'))


def _stem_score(token: str) -> int:
    for stem in _LEXICON_STEMS:
        if token.startswith(stem):
            return _LEXICON[stem]
    return 0


def _sentiment_ahead(tokens: list[str], index: int) -> bool:
    return any(_stem_score(token) for token in tokens[index + 1:index + 1 + _INTENSIFIER_WINDOW])


def _aspects(tokens: list[str]) -> list[str]:
    found = {aspect for token in tokens for aspect, markers in _ASPECT_MARKERS.items()
             if any(token.startswith(marker) for marker in markers)}
    return sorted(found)


def _analyze(text: str) -> dict:
    tokens = _tokens(text)
    total = 0.0
    negations = [index for index, token in enumerate(tokens) if token in _NEGATIONS]
    intensifiers = [(index, _INTENSIFIER_FACTOR) for index, token in enumerate(tokens)
                    if token in _INTENSIFIERS and _sentiment_ahead(tokens, index)]
    for index, token in enumerate(tokens):
        weight = _stem_score(token)
        if any(index == position for position, _ in intensifiers):
            weight = 0
        if not weight:
            continue
        if any(0 < index - position <= _NEGATION_WINDOW for position in negations):
            weight = -weight
        factor = 1.0
        for position, value in intensifiers:
            if 0 <= index - position <= _INTENSIFIER_WINDOW:
                factor *= value
        total += weight * min(factor, _MAX_MULTIPLIER)
    score = max(-100, min(100, int(round(total))))
    aspects = _aspects(tokens)
    label = 'positive' if score > 0 else 'negative' if score < 0 else 'neutral'
    return {'label': label, 'score': score, 'aspects': aspects}


def analyze(text: str) -> dict:
    """Оценить тональность и извлечь аспекты одного текста."""
    result = _analyze(text)
    _LOGGER.info('sentiment.scored', extra={
        'label': result['label'], 'score': result['score'], 'aspects': len(result['aspects']),
    })
    return result


def analyze_many(texts: list[str]) -> list[dict]:
    """Оценить несколько текстов, сохраняя порядок."""
    return [analyze(text) for text in texts]


def init_sentiment(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS mention_sentiment(
        brand TEXT NOT NULL, url TEXT NOT NULL, label TEXT NOT NULL, score INTEGER NOT NULL,
        aspects TEXT NOT NULL DEFAULT '[]', analyzed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(brand,url))''')


def annotate(db: sqlite3.Connection, brand: str, limit: int = 500) -> int:
    """Разметить ещё не оценённые упоминания темы, не меняя их текст."""
    init_sentiment(db)
    rows = db.execute('''SELECT m.url, m.title FROM mentions m
        LEFT JOIN mention_sentiment s ON s.brand=m.brand AND s.url=m.url
        WHERE m.brand=? AND s.url IS NULL ORDER BY m.rowid LIMIT ?''', (brand, limit)).fetchall()
    with db:
        for url, title in rows:
            result = _analyze(title or '')
            db.execute('''INSERT OR REPLACE INTO mention_sentiment(brand,url,label,score,aspects)
                VALUES(?,?,?,?,?)''', (brand, url, result['label'], result['score'],
                                      json.dumps(result['aspects'], ensure_ascii=False)))
    _LOGGER.info('sentiment.annotated', extra={'brand': brand, 'annotated': len(rows)})
    return len(rows)
