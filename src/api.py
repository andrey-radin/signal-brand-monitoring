# <anchor7 module="api" layer="api" domain="discovery"
#          classifiers="LAYER-API, DOMAIN-DISCOVERY" tools="workspace.read, workspace.schedule, workspace.publishers, workspace.add_publisher, workspace.coverage, workspace.hide, workspace.analytics, workspace.topic_edit, workspace.health, workspace.overview, workspace.reviews, compare.topics, reports.generate, triage.manage"
#          summary="Serve topics, publisher controls, linked mentions and run outcomes.">
#   <invariant id="INV-DISC-008" requirement="REQ-DISC-008" checks="EXP-DISC-008"
#              accepts="workspace, Mention, NewTopic, Run, Topic, Workspace" proof="log" logs="workspace.loaded">EXP-DISC-008 A saved topic returns its own linked mentions, searchable excerpts and platform runs without collecting other topics or duplicating results</invariant>
#   <invariant id="INV-DISC-010" requirement="REQ-DISC-010" checks="EXP-DISC-010"
#              accepts="configure_schedule, Schedule" proof="log" logs="schedule.updated">EXP-DISC-010 Opted-in checks survive restart, respect the selected interval and stop when disabled while manual collection remains available</invariant>
#   <invariant id="INV-DISC-015" requirement="REQ-DISC-015" checks="EXP-DISC-015"
#              accepts="publishers, configure_publisher, Publisher, PublisherSettings" proof="log" logs="publishers.loaded">EXP-DISC-015 The catalog shows topic mentions, checked articles, time and failures. Pausing a publisher blocks new direct and Google matches only for this topic, keeps history and allows resuming</invariant>
#   <invariant id="INV-DISC-016" requirement="REQ-DISC-016" checks="EXP-DISC-016"
#              accepts="add_publisher, NewPublisher" proof="log" logs="publisher.added">EXP-DISC-016 Validated RSS and sitemap sources start with zero mentions, survive reopening and collect only for the selected topic. Invalid and duplicate additions fail and pause stops checks</invariant>
#   <invariant id="INV-DISC-017" requirement="REQ-DISC-017" checks="EXP-DISC-017"
#              accepts="publisher_coverage" proof="log" logs="coverage.loaded">EXP-DISC-017 The catalog distinguishes scanned, empty, missing RSS, failed, waiting and paused publishers per topic. A positive scan with zero matches counts as scanned and pause takes precedence</invariant>
#   <invariant id="INV-DISC-021" requirement="REQ-DISC-021" checks="EXP-DISC-021"
#              accepts="hide_mention, HiddenMention, Mention" proof="log" logs="mention.hidden">EXP-DISC-021 The workspace separates visible and hidden mentions with a hidden count. Hiding removes a mention from the default feed and keeps it in the hidden view, restoring returns it, other topics are untouched and non-web URLs are rejected</invariant>
#   <invariant id="INV-DISC-025" requirement="REQ-DISC-025" checks="EXP-DISC-025"
#              accepts="analytics, Analytics, DayPoint, SourceRow, RunHealth" proof="log" logs="analytics.loaded">EXP-DISC-025 One topic returns its own bounded-period totals by platform and day, top sources, run health, hidden count, repeats and match coverage. All numerators use the same period, old mentions and another topic are excluded, coverage never exceeds one and a zero window stays empty</invariant>
#   <invariant id="INV-DISC-026" requirement="REQ-DISC-026" checks="EXP-DISC-026"
#              accepts="edit_topic, TopicEdit, Topic, NewTopic" proof="log" logs="topic.updated">EXP-DISC-026 The operator creates and edits a topic with all six supported platforms, aliases, exclusions and interval and pauses or resumes it from the workspace. Existing platform state is kept, removed platforms stop collecting, an empty platform list is rejected and another topic is untouched</invariant>
#   <invariant id="INV-DISC-029" requirement="REQ-DISC-029" checks="EXP-DISC-029"
#              accepts="health" proof="log" logs="health.checked">EXP-DISC-029 Health returns ready for a readable initialized database and running scheduler, and HTTP 503 for a missing database, missing schema or failed scheduler without creating a database or leaking its path</invariant>
#   <invariant id="INV-DISC-039" requirement="REQ-DISC-035" checks="EXP-DISC-035"
#              accepts="CardInput, CardImport, card_list, card_create, card_update, card_delete, card_duplicates, card_export, card_import" proof="log" logs="cards.changed">EXP-DISC-035 The workspace API lists, creates, updates and deletes cards only within the requested topic and exposes duplicate pairs plus CSV import and export</invariant>
#   <invariant id="INV-DISC-040" requirement="REQ-DISC-038" checks="EXP-DISC-038"
#              accepts="AlertRuleInput, alert_list, alert_create, alert_update, alert_delete, alert_deliver" proof="log" logs="alerts.delivered">EXP-DISC-038 The workspace API stores, edits and deletes alert rules per topic and delivers pending notifications through the configured Telegram transport</invariant>
#   <invariant id="INV-DISC-041" requirement="REQ-DISC-041" checks="EXP-DISC-041"
#              accepts="overview" proof="log" logs="overview.loaded">EXP-DISC-041 The overview aggregates every topic for the selected period with in-period totals, new and negative mentions, failed and unfinished runs and the last check, ranks projects needing attention first, and never mixes counts between topics</invariant>
#   <invariant id="INV-DISC-045" requirement="REQ-DISC-042" checks="EXP-DISC-042"
#              accepts="compare" proof="log" logs="compare.completed">EXP-DISC-042 The compare endpoint returns each existing requested topic with its in-period total, share of voice, platform split and sentiment mix over the same bounded period</invariant>
#   <invariant id="INV-DISC-046" requirement="REQ-DISC-044" checks="EXP-DISC-044"
#              accepts="ReportExport, report, export_report_file" proof="log" logs="reports.generated">EXP-DISC-044 The reports endpoints return or write a standalone HTML or JSON topic report for the requested period without overwriting an existing export file</invariant>
#   <invariant id="INV-DISC-047" requirement="REQ-DISC-045" checks="EXP-DISC-045"
#              accepts="TriageInput, triage_set, triage_list" proof="log" logs="triage.changed">EXP-DISC-045 The triage endpoints store status, normalized tags and a note only for mentions of the requested topic and list them filtered by status or tag</invariant>
#   <invariant id="INV-DISC-053" requirement="REQ-DISC-050" checks="EXP-DISC-050"
#              accepts="browser_profile_list, browser_profile_login, browser_profile_clear" proof="log" logs="browser.profile.changed">EXP-DISC-050 The local API lists browser profiles without cookie contents or paths, runs injected login, returns explicit failures and clears only with confirmation</invariant>
#   <invariant id="INV-DISC-065" requirement="REQ-DISC-061" checks="EXP-DISC-061"
#              accepts="reviews_list, Review, Reviews, ReplyInput, triage_reply" proof="log" logs="reviews.loaded">EXP-DISC-061 The reviews endpoint lists only review-like mentions of one topic with source, platform, author, rating, body, provenance, reply draft and triage, filters by platform and text, paginates deterministically and exposes no other topic</invariant>
#   <invariant id="INV-DISC-070" requirement="REQ-DISC-066" checks="EXP-DISC-066"
#              accepts="workspace, reviews_list, triage_reply" proof="manual">EXP-DISC-066 The workspace shows a retryable first-load error, paginates reviews, autosaves reply drafts with an unload guard, exposes day-chart values, avoids duplicate source/platform badges and keeps 44px touch controls on narrow screens</invariant>
#   <invariant id="INV-DISC-071" requirement="REQ-DISC-067" checks="EXP-DISC-067"
#              accepts="workspace" proof="manual">EXP-DISC-067 Back and forward keep the Reviews view, saved views reset on manual filter changes and require confirmation to overwrite or delete, the global refresh reloads Cards, Alerts and Connections, the reviews filter grid is consistent and counts use Russian plurals</invariant>
#   <invariant id="INV-DISC-072" requirement="REQ-DISC-068" checks="EXP-DISC-068"
#              accepts="workspace" proof="manual">EXP-DISC-068 A CSV export keeps the captured project and filters, the undo toast pauses while hovered or focused, Cards and Alerts keep a retry action after errors, the Sources select exposes all coverage keys, the collection switch has a stable label and switching projects scrolls to the top</invariant>
#   <invariant id="INV-DISC-074" requirement="REQ-DISC-070" checks="EXP-DISC-070"
#              accepts="workspace" proof="manual">EXP-DISC-070 The interface calls a workspace a project, uses shared Russian number and plural formatting, restores and clears new-form drafts, shows inline triage state, and renders section navigation as links with aria-current and mobile scroll-to-active</invariant>
#   <invariant id="INV-DISC-075" requirement="REQ-DISC-071" checks="EXP-DISC-071"
#              accepts="workspace" proof="manual">EXP-DISC-071 The workspace keeps one responsive grid: metric cards fill their row at every width, headings share one scale, prose stays within a readable measure, one period control is shown and the schedule panel starts collapsed</invariant>
#   <invariant id="INV-DISC-076" requirement="REQ-DISC-072" checks="EXP-DISC-072"
#              accepts="analytics, Analytics, RunHealth" proof="manual">EXP-DISC-072 Analytics selects discovery or publication dates, optionally excludes hidden mentions while still counting them, reports undated mentions and unique stories, exposes the last successful run and opens the matching feed from a metric, platform or source</invariant>
#   <invariant id="INV-DISC-077" requirement="REQ-DISC-073" checks="EXP-DISC-073"
#              accepts="workspace" proof="manual">EXP-DISC-073 Day and match-location analytics open the matching feed, the feed shows and clears both filters, stories explain their grouping and the workspace filters by day and match location</invariant>
# </anchor7>
"""Локальное рабочее место мониторинга."""

import asyncio
import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path
from threading import Event, Lock, Thread
from time import time
from typing import Annotated, Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src import alerts as alerts_store
from src import browser_profiles as browser_profiles_store
from src import cards as cards_store
from src import triage as triage_store
from src.compare import compare_topics
from src.discovery import PUBLISHERS, _normalize, _paused, publisher_address, validate_publisher
from src.records import init_records
from src.reports import build_report, export_report, render_html, render_json
from src.schedule import _init, _run_topic, _running, _save, claim_topic, request_cancel, run_due
from src.sources import get_source
from src.sentiment import annotate

Platform = Literal['news', 'youtube', 'vk', 'telegram', 'dzen', 'yandex', '2gis', 'avito', 'rutube', 'ok', 'pikabu', 'tenchat', 'habr', 'otzovik', 'irecommend', 'yell', 'google_maps']
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
DATABASE = os.getenv('DISCOVERY_DB', 'discovery.sqlite3')
_worker = Lock()


class NewTopic(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: Term
    aliases: list[Term] = Field(default_factory=list, max_length=10)
    exclusions: list[Term] = Field(default_factory=list, max_length=30)
    platforms: list[Platform] = Field(default=['news'], min_length=1, max_length=6)
    minutes: int = Field(default=60, ge=1, le=10080)


class Schedule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    automatic: bool
    minutes: int = Field(ge=1, le=10080)


class TopicEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    aliases: list[Term] = Field(default_factory=list, max_length=10)
    exclusions: list[Term] = Field(default_factory=list, max_length=30)
    platforms: list[Platform] = Field(min_length=1, max_length=6)
    minutes: int = Field(ge=1, le=10080)
    enabled: bool = True


class Topic(BaseModel):
    brand: str
    name: str
    aliases: list[str]
    exclusions: list[str]
    enabled: bool
    minutes: int
    platforms: list[Platform]
    running: bool
    automatic: bool
    next_due: int | None
    scheduler_ok: bool
    total: int


class Mention(BaseModel):
    url: str
    title: str
    matched_in: str | None
    excerpt: str | None
    source: str
    platform: Platform
    published: str | None
    found_at: str
    hidden: bool
    sentiment: str | None = None
    sentiment_score: int | None = None
    aspects: list[str] = Field(default_factory=list)
    triage_status: str = 'new'
    triage_tags: list[str] = Field(default_factory=list)
    triage_note: str = ''
    reply: str = ''
    reply_at: str | None = None


class Run(BaseModel):
    platform: Platform
    started: int
    finished: int | None
    added: int | None
    error: str | None


class Workspace(BaseModel):
    runs: list[Run]
    mentions: list[Mention]
    sources: list[str]
    total: int
    hidden_total: int


def _story_key(url: str, title: str, domain: str) -> str:
    """Group one story by normalized title; untitled mentions fall back to their URL."""
    clean_title = _normalize(title or '')
    if clean_title:
        return f'title:{clean_title}'
    return f'url:{(url or "").strip().lower()}|{(domain or "").strip().lower()}'


def _connection() -> sqlite3.Connection:
    db = sqlite3.connect(DATABASE, timeout=15)
    db.row_factory = sqlite3.Row
    db.create_function('normalize', 1, _normalize)
    db.create_function('story_key', 3, _story_key)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA foreign_keys=ON')
    return db


def _watch(stop: Event) -> None:
    while not stop.is_set():
        try:
            with closing(_connection()) as db:
                run_due(db, embedded=True)
            app.state.scheduler_ok = True
        except Exception:  # background guard: keep serving and report scheduler health
            app.state.scheduler_ok = False
            logging.getLogger('schedule').exception('Ошибка планировщика')
        stop.wait(5)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    with closing(_connection()) as db:
        _init(db)
        cards_store.init_cards(db)
        alerts_store.init_alerts(db)
        triage_store.init_triage(db)
    stop = Event()
    app.state.scheduler_ok = True
    thread = Thread(target=_watch, args=(stop,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        await asyncio.to_thread(thread.join)


app = FastAPI(title='Мониторинг брендов', lifespan=_lifespan)


@app.get('/api/health')
def health() -> dict[str, str | bool]:
    database = False
    try:
        uri = Path(DATABASE).resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            for table in ('topics', 'jobs', 'mentions'):
                db.execute(f'SELECT brand FROM {table} LIMIT 1').fetchone()
        database = True
    except (sqlite3.Error, OSError, ValueError):
        pass
    scheduler = bool(getattr(app.state, 'scheduler_ok', False))
    ready = database and scheduler
    result = {'status': 'ready' if ready else 'unavailable', 'database': database, 'scheduler': scheduler}
    logging.getLogger('health').info('health.checked', extra={
        'ready': ready, 'database': database, 'scheduler': scheduler,
    })
    if not ready:
        raise HTTPException(503, detail=result)
    return result


def _topics(db: sqlite3.Connection) -> list[Topic]:
    rows = db.execute('''SELECT brand, name, t.aliases aliases, t.exclusions exclusions, enabled, minutes,
        group_concat(platform) platforms,
        coalesce(active,0) automatic, CASE WHEN enabled AND active THEN min(due) END next_due,
        (SELECT count(*) FROM mentions m WHERE m.brand=t.brand) total
        FROM topics t JOIN jobs USING(brand) LEFT JOIN schedules USING(brand)
        GROUP BY brand ORDER BY t.rowid DESC''')
    return [Topic(**{**dict(row), 'platforms': row['platforms'].split(','),
                     'aliases': json.loads(row['aliases']), 'exclusions': json.loads(row['exclusions']),
                     'running': _running(db, row['brand']),
                     'scheduler_ok': app.state.scheduler_ok}) for row in rows]


@app.get('/api/topics')
def _list() -> list[Topic]:
    with closing(_connection()) as db:
        return _topics(db)


@app.post('/api/topics', status_code=201)
def _create(topic: NewTopic) -> Topic:
    key = _normalize(topic.name)
    with closing(_connection()) as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM topics WHERE brand=?', (key,)).fetchone():
            raise HTTPException(409, 'Тема с таким названием уже существует')
        _save(db, topic.name, topic.aliases, topic.exclusions, topic.minutes, topic.platforms, manual_only=True)
        return next(t for t in _topics(db) if t.brand == key)


@app.put('/api/topics')
def edit_topic(brand: Term, settings: TopicEdit) -> Topic:
    key = _normalize(brand)
    platforms = list(dict.fromkeys(settings.platforms))
    with closing(_connection()) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM topics WHERE brand=?', (key,)).fetchone():
                raise HTTPException(404, 'Проект не найден')
            db.execute('UPDATE topics SET aliases=?, exclusions=?, minutes=?, enabled=? WHERE brand=?',
                       (json.dumps(settings.aliases, ensure_ascii=False),
                        json.dumps([_normalize(term) for term in settings.exclusions], ensure_ascii=False),
                        settings.minutes, int(settings.enabled), key))
            known = {row[0] for row in db.execute('SELECT platform FROM jobs WHERE brand=?', (key,))}
            db.executemany('DELETE FROM jobs WHERE brand=? AND platform=?',
                           [(key, platform) for platform in known - set(platforms)])
            db.executemany('INSERT OR IGNORE INTO jobs(brand, platform) VALUES(?,?)',
                           [(key, platform) for platform in platforms])
        topic = next(t for t in _topics(db) if t.brand == key)
    logging.getLogger('topics').info('topic.updated', extra={
        'platforms': len(platforms), 'enabled': topic.enabled, 'minutes': topic.minutes,
    })
    return topic


def _require_topic(db: sqlite3.Connection, key: str) -> bool:
    row = db.execute('SELECT enabled FROM topics WHERE brand=?', (key,)).fetchone()
    if not row:
        raise HTTPException(404, 'Проект не найден')
    return bool(row[0])


@app.put('/api/schedule')
def configure_schedule(brand: Term, settings: Schedule) -> Topic:
    key = _normalize(brand)
    with closing(_connection()) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            if not _require_topic(db, key) and settings.automatic:
                raise HTTPException(409, 'Тема приостановлена')
            previous = db.execute('''SELECT minutes, active FROM topics LEFT JOIN schedules USING(brand)
                                     WHERE brand=?''', (key,)).fetchone()
            db.execute('INSERT OR REPLACE INTO schedules VALUES(?, ?)', (key, settings.automatic))
            db.execute('UPDATE topics SET minutes=? WHERE brand=?', (settings.minutes, key))
            if settings.automatic and (not previous['active'] or previous['minutes'] != settings.minutes):
                db.execute('UPDATE jobs SET due=? WHERE brand=?', (int(time()) + settings.minutes * 60, key))
        topic = next(t for t in _topics(db) if t.brand == key)
    logging.getLogger('automation').info('schedule.updated', extra={
        'automatic': topic.automatic, 'minutes': topic.minutes, 'next_due': topic.next_due,
    })
    return topic


def _collect(key: str, lock: sqlite3.Connection) -> None:
    with closing(lock), _worker, closing(_connection()) as db:
        _run_topic(db, key, manual=True)


@app.post('/api/runs', status_code=202)
def _start(brand: Term, tasks: BackgroundTasks) -> dict[str, str]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        if not _require_topic(db, key):
            raise HTTPException(409, 'Тема приостановлена')
        lock = claim_topic(db, key)
        if lock is None:
            raise HTTPException(409, 'Проверка уже запущена')
    tasks.add_task(_collect, key, lock)
    return {'brand': key}


@app.post('/api/runs/cancel')
def _cancel(brand: Term) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
    request_cancel(key)
    return {'brand': key, 'cancel_requested': True}


@app.get('/api/workspace')
def workspace(brand: Term, platform: Platform | None = None, source: str = '',
              q: str = Query('', max_length=200), offset: int = Query(0, ge=0),
              limit: int = Query(30, ge=1, le=100), domain: str = '', hidden: bool = False,
              sentiment: Literal['positive', 'neutral', 'negative'] | None = None,
              status: Literal['new', 'in_progress', 'done', 'ignored'] | None = None,
              tag: str = Query('', max_length=60),
              day: str | None = Query(None, pattern=r'^\d{4}-\d{2}-\d{2}$'),
              date_field: Literal['found', 'published'] = 'found',
              matched_in: Literal['summary', 'body', 'page', 'not_recorded'] | None = None) -> Workspace:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        annotate(db, key, limit=-1)
        triage_store.init_triage(db)
        runs = db.execute('''SELECT platform, started, finished, added, error FROM runs
                             WHERE brand=? ORDER BY id DESC LIMIT 100''', (key,))
        feed = '''WITH feed AS (SELECT m.rowid id, m.domain domain, m.url url, m.title title, s.name source,
                  m.published published, m.found_at found_at, e.matched_in matched_in, e.excerpt excerpt,
                  h.url IS NOT NULL hidden, st.label sentiment, st.score sentiment_score,
                  coalesce(st.aspects,'[]') aspects,
                  coalesce(tr.status,'new') triage_status, coalesce(tr.tags,'[]') triage_tags,
                  coalesce(tr.note,'') triage_note, coalesce(m.reply_text,'') reply, m.reply_at,
                  CASE WHEN instr(m.domain, ':')=0 THEN 'news' ELSE substr(m.domain,1,instr(m.domain,':')-1) END platform
                  FROM mentions m JOIN sources s ON s.domain=m.domain
                  LEFT JOIN news_excerpts e ON e.brand=m.brand AND e.url=m.url
                  LEFT JOIN hidden_mentions h ON h.brand=m.brand AND h.url=m.url
                  LEFT JOIN mention_sentiment st ON st.brand=m.brand AND st.url=m.url
                  LEFT JOIN mention_triage tr ON tr.brand=m.brand AND tr.url=m.url WHERE m.brand=?) '''
        scope = ''' FROM feed WHERE (? IS NULL OR platform=?) AND hidden=? AND (? IS NULL OR sentiment=?)
                    AND (? IS NULL OR triage_status=?)
                    AND (?='' OR EXISTS (SELECT 1 FROM json_each(feed.triage_tags) WHERE value=?))'''
        wanted_tag = tag.strip().lower()
        params = (key, platform, platform, hidden, sentiment, sentiment, status, status, wanted_tag, wanted_tag)
        sources = db.execute(feed + 'SELECT DISTINCT source' + scope + ' ORDER BY source', params)
        scope += """ AND (?='' OR domain=?) AND (?='' OR source=?) AND (?='' OR instr(normalize(title), ?)>0
                     OR instr(normalize(coalesce(excerpt,'')), ?)>0)
                     AND (? IS NULL OR substr(CASE WHEN ?='published' THEN coalesce(published,'')
                                                  ELSE found_at END,1,10)=?)
                     AND (? IS NULL OR coalesce(matched_in,'not_recorded')=?)"""
        query = _normalize(q)
        params += (domain, domain, source, source, query, query, query,
                   day, date_field, day, matched_in, matched_in)
        total = db.execute(feed + 'SELECT count(*)' + scope, params).fetchone()[0]
        rows = db.execute(feed + 'SELECT *' + scope + ' ORDER BY id DESC LIMIT ? OFFSET ?',
                          (*params, limit, offset))
        mentions = []
        for row in rows:
            item = dict(row)
            for field in ('aspects', 'triage_tags'):
                try:
                    item[field] = json.loads(item.get(field) or '[]')
                except ValueError:
                    item[field] = []
            mentions.append(item)
        result = Workspace(runs=[dict(r) for r in runs], mentions=mentions,
                           sources=[r[0] for r in sources], total=total,
                           hidden_total=db.execute('''SELECT count(*) FROM mentions m
                               JOIN hidden_mentions h ON h.brand=m.brand AND h.url=m.url
                               WHERE m.brand=?''', (key,)).fetchone()[0])
    logging.getLogger('workspace').info('workspace.loaded', extra={'total': total, 'runs': len(result.runs)})
    return result


class DayPoint(BaseModel):
    day: str
    platform: Platform
    total: int
    hidden: int


class SourceRow(BaseModel):
    domain: str
    name: str
    platform: Platform
    mentions: int
    hidden: int
    last_found: str


class RunHealth(BaseModel):
    platform: Platform
    attempts: int
    completed: int
    ok: int
    unfinished: int
    added: int
    last_finished: int | None
    last_ok: int | None = None


class Analytics(BaseModel):
    brand: str
    name: str
    days: int
    date_field: str = 'found'
    include_hidden: bool = True
    total: int
    hidden: int
    undated: int = 0
    stories: int = 0
    by_platform: dict[str, int]
    by_day: list[DayPoint]
    top_sources: list[SourceRow]
    matched_in: dict[str, int]
    excerpt_coverage: float
    health: list[RunHealth]
    repeats: int


_ISO_DAY = "GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'"


@app.get('/api/analytics')
def analytics(brand: Term, days: int = Query(30, ge=1, le=3650),
              date_field: Literal['found', 'published'] = 'found',
              include_hidden: bool = True) -> Analytics:
    key = _normalize(brand)
    since = f'-{days} days'
    platform = """CASE WHEN instr(m.domain, ':')=0 THEN 'news'
                   ELSE substr(m.domain, 1, instr(m.domain, ':')-1) END"""
    hidden = '''EXISTS(SELECT 1 FROM hidden_mentions h
                       WHERE h.brand=m.brand AND h.url=m.url)'''
    scope = '' if include_hidden else f' AND NOT {hidden}'
    dated = f'm.published {_ISO_DAY}'
    if date_field == 'published':
        window = f"m.brand=? AND {dated} AND substr(m.published,1,10) >= date('now', ?)"
        day_expr = 'substr(m.published,1,10)'
    else:
        window = "m.brand=? AND m.found_at >= datetime('now', ?)"
        day_expr = 'substr(m.found_at,1,10)'
    params = (key, since)
    with closing(_connection()) as db:
        _require_topic(db, key)
        name = db.execute('SELECT name FROM topics WHERE brand=?', (key,)).fetchone()[0]
        total = db.execute(f'SELECT count(*) FROM mentions m WHERE {window}{scope}', params).fetchone()[0]
        hidden_total = db.execute(f'''SELECT count(*) FROM mentions m
                                      WHERE {window} AND {hidden}''', params).fetchone()[0]
        undated = db.execute(f'''SELECT count(*) FROM mentions m
                                 WHERE m.brand=? AND m.found_at >= datetime('now', ?)
                                 AND COALESCE(trim(m.published),'') NOT {_ISO_DAY}''',
                             params).fetchone()[0]
        by_platform = dict(db.execute(f'SELECT {platform}, count(*) FROM mentions m WHERE {window}{scope} GROUP BY 1',
                                      params))
        by_day = [DayPoint(day=day, platform=channel, total=count, hidden=hidden_count) for day, channel, count, hidden_count
                  in db.execute(f'''SELECT {day_expr}, {platform}, count(*), sum({hidden})
                                    FROM mentions m WHERE {window}{scope} GROUP BY 1,2 ORDER BY 1,2''', params)]
        top_sources = [SourceRow(domain=domain, name=source, platform=channel, mentions=count,
                                 hidden=hidden_count, last_found=last)
                       for domain, source, channel, count, hidden_count, last in db.execute(
                           f'''SELECT m.domain, coalesce(s.name, m.domain), {platform}, count(*), sum({hidden}), max(m.found_at)
                               FROM mentions m LEFT JOIN sources s ON s.domain=m.domain
                               WHERE {window}{scope} GROUP BY m.domain ORDER BY 4 DESC LIMIT 20''', params)]
        matched_in = dict(db.execute(f'''SELECT coalesce(e.matched_in, 'not_recorded'), count(*)
                                         FROM mentions m LEFT JOIN news_excerpts e
                                         ON e.brand=m.brand AND e.url=m.url WHERE {window}{scope} GROUP BY 1''', params))
        excerpts = db.execute(f'''SELECT count(*) FROM mentions m JOIN news_excerpts e
                                  ON e.brand=m.brand AND e.url=m.url WHERE {window}{scope}''', params).fetchone()[0]
        health = [RunHealth(platform=channel, attempts=attempts, completed=completed, ok=ok, unfinished=unfinished,
                            added=added or 0, last_finished=last, last_ok=last_ok)
                  for channel, attempts, completed, ok, unfinished, added, last, last_ok in db.execute(
                      '''SELECT platform, count(*), sum(finished IS NOT NULL),
                         sum(finished IS NOT NULL AND error IS NULL), sum(finished IS NULL), sum(added), max(finished),
                         max(CASE WHEN finished IS NOT NULL AND error IS NULL THEN finished END)
                         FROM runs WHERE brand=? AND started >= ? GROUP BY platform''',
                      (key, int(time()) - days * 86400))]
        repeats = db.execute(f'''SELECT coalesce(sum(copies-1), 0) FROM (
                                    SELECT count(*) copies FROM mentions m WHERE {window}{scope} AND trim(title) <> ''
                                    GROUP BY normalize(title) HAVING copies > 1)''', params).fetchone()[0]
        stories = db.execute(f'''SELECT count(*) FROM (
                                    SELECT story_key(m.url, m.title, m.domain) FROM mentions m
                                    WHERE {window}{scope} GROUP BY 1)''', params).fetchone()[0]
    result = Analytics(brand=key, name=name, days=days, date_field=date_field,
                       include_hidden=include_hidden, total=total, hidden=hidden_total,
                       undated=undated, stories=stories, by_platform=by_platform, by_day=by_day,
                       top_sources=top_sources, matched_in=matched_in,
                       excerpt_coverage=excerpts / total if total else 0.0,
                       health=health, repeats=repeats)
    logging.getLogger('analytics').info('analytics.loaded', extra={
        'total': total, 'days': days, 'stories': stories,
        'date_field': date_field, 'include_hidden': include_hidden,
    })
    return result


@app.get('/api/overview')
def overview(days: int = Query(30, ge=1, le=3650)) -> dict:
    since = f'-{days} days'
    since_ts = int(time()) - days * 86400
    with closing(_connection()) as db:
        topics = db.execute('SELECT brand, name, enabled FROM topics ORDER BY name').fetchall()
        rows = []
        for topic in topics:
            key = topic['brand']
            annotate(db, key, limit=-1)
            total, new = db.execute('''SELECT count(*), sum(m.found_at >= datetime('now','-1 day'))
                FROM mentions m WHERE m.brand=? AND m.found_at >= datetime('now', ?)''', (key, since)).fetchone()
            negative = db.execute('''SELECT count(*) FROM mentions m
                JOIN mention_sentiment st ON st.brand=m.brand AND st.url=m.url
                WHERE m.brand=? AND m.found_at >= datetime('now', ?) AND st.label='negative' ''', (key, since)).fetchone()[0]
            errors, unfinished, last_started = db.execute('''SELECT
                coalesce(sum(finished IS NOT NULL AND error IS NOT NULL), 0),
                coalesce(sum(finished IS NULL), 0), max(started)
                FROM runs WHERE brand=? AND started >= ?''', (key, since_ts)).fetchone()
            rows.append({
                'brand': key, 'name': topic['name'], 'enabled': bool(topic['enabled']),
                'total': total or 0, 'new': new or 0, 'negative': negative,
                'errors': errors or 0, 'unfinished': unfinished or 0,
                'last_started': last_started,
                'attention': (errors or 0) * 3 + (unfinished or 0) * 2 + negative + (new or 0),
            })
    rows.sort(key=lambda row: (-(row['errors'] + row['unfinished']), -row['attention'], -row['new'], row['name']))
    totals = {
        'days': days, 'topics': len(rows),
        'total': sum(row['total'] for row in rows), 'new': sum(row['new'] for row in rows),
        'negative': sum(row['negative'] for row in rows),
        'errors': sum(row['errors'] for row in rows), 'unfinished': sum(row['unfinished'] for row in rows),
    }
    logging.getLogger('overview').info('overview.loaded', extra={
        'topics': totals['topics'], 'total': totals['total'], 'new': totals['new'],
        'errors': totals['errors'] + totals['unfinished'],
    })
    return {**totals, 'rows': rows}


@app.get('/api/compare')
def compare(brands: str = '', days: int = Query(30, ge=1, le=3650),
            topics: list[str] | None = Query(default=None)) -> dict:
    with closing(_connection()) as db:
        wanted = topics if topics is not None else [item.strip() for item in brands.split(',') if item.strip()]
        result = compare_topics(db, wanted, days)
    logging.getLogger('compare').info('compare.completed', extra={
        'topics': len(result['topics']), 'total': result['total'], 'days': days,
    })
    return result


@app.get('/api/reports')
def report(brand: Term, days: int = Query(30, ge=1, le=3650),
           format: Literal['html', 'json'] = 'html') -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        data = build_report(db, key, days)
    content = render_html(data) if format == 'html' else render_json(data)
    logging.getLogger('reports').info('reports.generated', extra={
        'brand': key, 'days': days, 'rows': data['total'], 'format': format,
    })
    return {
        'filename': f"signal-{key}-{days}d.{format}",
        'content_type': 'text/html; charset=utf-8' if format == 'html' else 'application/json; charset=utf-8',
        'content': content,
    }


class ReportExport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    brand: Term
    days: int = Field(30, ge=1, le=3650)
    format: Literal['html', 'json'] = 'html'


@app.post('/api/reports/export')
def export_report_file(payload: ReportExport) -> dict:
    key = _normalize(payload.brand)
    out_dir = Path(__file__).resolve().parents[1] / '.anchor7' / 'reports'
    with closing(_connection()) as db:
        _require_topic(db, key)
        path = export_report(db, key, payload.days, payload.format, out_dir)
    logging.getLogger('reports').info('reports.generated', extra={
        'brand': key, 'days': payload.days, 'format': payload.format,
    })
    return {'filename': path.name, 'path': str(path)}


class TriageInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    url: str = Field(min_length=1, max_length=2048, pattern=r'^https?://')
    status: Literal['new', 'in_progress', 'done', 'ignored'] = 'new'
    tags: list[str] = Field(default_factory=list, max_length=10)
    note: str = Field('', max_length=1000)


@app.put('/api/triage')
def triage_set(brand: Term, payload: TriageInput) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        triage_store.init_triage(db)
        try:
            result = triage_store.set_triage(db, key, payload.url, payload.status, payload.tags, payload.note)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    logging.getLogger('triage').info('triage.changed', extra={
        'brand': key, 'triage_status': payload.status, 'tags': len(result['tags']),
    })
    return result


@app.get('/api/triage')
def triage_list(brand: Term, status: str = '', tag: str = '') -> list[dict]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        triage_store.init_triage(db)
        return triage_store.list_triage(db, key, status, tag)


class ReplyInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    url: str = Field(min_length=1, max_length=2048, pattern=r'^https?://')
    reply: str = Field('', max_length=2000)


@app.put('/api/triage/reply')
def triage_reply(brand: Term, payload: ReplyInput) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        try:
            return triage_store.set_reply(db, key, payload.url, payload.reply)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


class Review(BaseModel):
    url: str
    title: str
    source: str
    platform: Platform
    published: str | None
    found_at: str
    author: str
    rating: float | None
    body: str
    provenance: dict
    reply: str
    reply_at: str | None
    triage_status: str
    triage_tags: list[str]
    triage_note: str
    hidden: bool


class Reviews(BaseModel):
    total: int
    reviews: list[Review]


@app.get('/api/reviews')
def reviews_list(brand: Term, platform: Platform | None = None,
                 q: str = Query('', max_length=200), offset: int = Query(0, ge=0),
                 limit: int = Query(30, ge=1, le=100)) -> Reviews:
    key = _normalize(brand)
    query = _normalize(q)
    with closing(_connection()) as db:
        _require_topic(db, key)
        triage_store.init_triage(db)
        init_records(db)
        feed = '''WITH feed AS (
            SELECT m.url url, m.title title, coalesce(s.name, m.domain) source,
                   CASE WHEN instr(m.domain, ':')=0 THEN 'news'
                        ELSE substr(m.domain, 1, instr(m.domain, ':')-1) END platform,
                   m.published published, m.found_at found_at,
                   coalesce(m.author,'') author, m.rating rating,
                   coalesce(m.body,'') body, coalesce(m.provenance,'{}') provenance,
                   coalesce(m.reply_text,'') reply, m.reply_at reply_at,
                   coalesce(tr.status,'new') triage_status, coalesce(tr.tags,'[]') triage_tags,
                   coalesce(tr.note,'') triage_note, h.url IS NOT NULL hidden, m.kind kind
            FROM mentions m LEFT JOIN sources s ON s.domain=m.domain
            LEFT JOIN mention_triage tr ON tr.brand=m.brand AND tr.url=m.url
            LEFT JOIN hidden_mentions h ON h.brand=m.brand AND h.url=m.url
            WHERE m.brand=?) '''
        scope = ''' WHERE (kind IN ('review','listing') OR platform IN ('yandex','2gis','avito'))
                    AND (? IS NULL OR platform=?)
                    AND (?='' OR instr(normalize(title), ?)>0 OR instr(normalize(body), ?)>0
                         OR instr(normalize(author), ?)>0)'''
        params = (key, platform, platform, query, query, query, query)
        total = db.execute(feed + 'SELECT count(*) FROM feed' + scope, params).fetchone()[0]
        rows = db.execute(feed + 'SELECT * FROM feed' + scope +
                          ' ORDER BY found_at DESC, url DESC LIMIT ? OFFSET ?',
                          (*params, limit, offset))
        items = []
        for row in rows:
            item = dict(row)
            for field, default in (('triage_tags', []), ('provenance', {})):
                try:
                    item[field] = json.loads(item.get(field) or 'null') or default
                except ValueError:
                    item[field] = default
            items.append(item)
    logging.getLogger('reviews_view').info('reviews.loaded', extra={
        'total': total, 'platform': platform or 'all'})
    return Reviews(total=total, reviews=items)


class PublisherSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    paused: bool


class HiddenMention(BaseModel):
    model_config = ConfigDict(extra='forbid')
    brand: Term
    url: str = Field(pattern=r'^https?://')
    hidden: bool = True


@app.put('/api/mentions/hidden')
def hide_mention(body: HiddenMention) -> bool:
    key = _normalize(body.brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        with db:
            if body.hidden:
                db.execute('INSERT OR IGNORE INTO hidden_mentions VALUES(?,?)', (key, body.url))
            else:
                db.execute('DELETE FROM hidden_mentions WHERE brand=? AND url=?', (key, body.url))
    logging.getLogger('mention').info('mention.hidden', extra={'hidden': body.hidden})
    return body.hidden


Coverage = Literal['scanned', 'empty', 'missing', 'error', 'waiting', 'paused']


def publisher_coverage(paused: bool, check: sqlite3.Row | None) -> Coverage:
    if paused:
        return 'paused'
    if check is None:
        return 'waiting'
    if check['error']:
        return 'error'
    if check['method'] == 'discovery':
        return 'missing'
    return 'scanned' if check['scanned'] else 'empty'


class Publisher(PublisherSettings):
    coverage: Coverage
    manual: bool
    domain: str
    name: str
    mentions: int
    method: str | None
    checked: int | None
    scanned: int | None
    error: str | None


def _catalog(db: sqlite3.Connection, key: str) -> list[Publisher]:
    _require_topic(db, key)
    if not db.execute("SELECT 1 FROM jobs WHERE brand=? AND platform='news'", (key,)).fetchone():
        return []
    paused = _paused(db, key)
    names = {host: name for host, (name, _) in PUBLISHERS.items()}
    manual = dict(db.execute('SELECT domain,feed FROM manual_publishers WHERE brand=?', (key,)))
    names.update(db.execute('''WITH visible AS (
        SELECT brand,domain FROM mentions UNION SELECT brand,domain FROM publisher_checks
    ) SELECT domain,name FROM sources WHERE instr(domain, ':')=0 AND domain IN (
        SELECT domain FROM visible LEFT JOIN manual_publishers m USING(brand,domain)
        WHERE m.domain IS NULL OR brand=?)''', (key,)))
    for domain in manual:
        names.setdefault(domain, domain)
    totals = dict(db.execute('SELECT domain,count(*) FROM mentions WHERE brand=? GROUP BY domain', (key,)))
    checks = {r['domain']: r for r in db.execute('SELECT * FROM publisher_checks WHERE brand=?', (key,))}
    items = []
    for host, name in names.items():
        check = checks.get(host)
        method = ('rss' if manual[host] else 'sitemap') if host in manual else None
        items.append(Publisher(domain=host, name=name or host, mentions=totals.get(host, 0), paused=host in paused,
                               coverage=publisher_coverage(host in paused, check),
                               manual=host in manual, method=check['method'] if check else method,
                               checked=check['checked'] if check else None,
                               scanned=check['scanned'] if check else None, error=check['error'] if check else None))
    return sorted(items, key=lambda item: (-item.mentions, item.domain))


@app.get('/api/publishers')
def publishers(brand: Term) -> list[Publisher]:
    with closing(_connection()) as db:
        result = _catalog(db, _normalize(brand))
    counts = {}
    for item in result:
        counts[item.coverage] = counts.get(item.coverage, 0) + 1
    logging.getLogger('coverage').info('coverage.loaded', extra={'counts': counts, 'total': len(result)})
    logging.getLogger('publishers').info('publishers.loaded', extra={
        'mentions': sum(p.mentions for p in result), 'paused': sum(p.paused for p in result),
        'errors': sum(bool(p.error) for p in result), 'scanned': sum(p.scanned or 0 for p in result),
    })
    return result


class NewPublisher(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    address: str = Field(min_length=1, max_length=2048)


@app.post('/api/publishers', status_code=201)
def add_publisher(brand: Term, source: NewPublisher) -> Publisher:
    key = _normalize(brand)
    try:
        domain, feed = publisher_address(source.address)
    except ValueError as exc:
        raise HTTPException(422, 'Укажите публичный домен или HTTPS-ссылку на RSS или Atom. Встроенные и контрольные сайты исключены.') from exc
    with closing(_connection()) as db, db:
        _require_topic(db, key)
        if not db.execute("SELECT 1 FROM jobs WHERE brand=? AND platform='news'", (key,)).fetchone():
            raise HTTPException(422, 'В этом проекте отключены СМИ.')
        duplicate = 'Этот домен уже добавлен в проект.'
        if db.execute('SELECT 1 FROM manual_publishers WHERE brand=? AND domain=?', (key, domain)).fetchone():
            raise HTTPException(409, duplicate)
        try:
            verified = validate_publisher(domain, feed)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        db.execute('INSERT OR IGNORE INTO sources(domain,name) VALUES(?,?)', (domain, domain))
        if not db.execute('INSERT OR IGNORE INTO manual_publishers VALUES(?,?,?)', (key, domain, verified)).rowcount:
            raise HTTPException(409, duplicate)
        db.execute('INSERT OR IGNORE INTO candidates VALUES(?,?)', (key, domain))
        # A new subscription should not inherit the automatic discovery cooldown.
        db.execute('DELETE FROM feed_visits WHERE brand=? AND domain=?', (key, domain))
        db.execute('DELETE FROM sitemap_visits WHERE brand=? AND domain=?', (key, domain))
        item = next(p for p in _catalog(db, key) if p.domain == domain)
    logging.getLogger('manual').info('publisher.added', extra={
        'method': 'rss' if verified else 'sitemap', 'mentions': item.mentions, 'publisher': domain,
    })
    return item


@app.put('/api/publishers')
def configure_publisher(brand: Term, domain: str, settings: PublisherSettings) -> Publisher:
    key = _normalize(brand)
    with closing(_connection()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        item = next((p for p in _catalog(db, key) if p.domain == domain), None)
        if not item:
            raise HTTPException(404, 'Издание не найдено')
        if settings.paused:
            db.execute('INSERT OR IGNORE INTO paused_publishers VALUES(?,?)', (key, domain))
        else:
            db.execute('DELETE FROM paused_publishers WHERE brand=? AND domain=?', (key, domain))
        return next(p for p in _catalog(db, key) if p.domain == domain)


class CardInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: int | None = None
    name: Term
    address: str = Field('', max_length=300)
    phone: str = Field('', max_length=40)
    website: str = Field('', max_length=500)
    platform: str = Field('', max_length=40)
    platform_id: str = Field('', max_length=120)
    status: Literal['active', 'paused', 'duplicate'] = 'active'
    rating: float | None = Field(None, ge=0, le=5)
    reviews: int = Field(0, ge=0)
    checked: int | None = None
    note: str = Field('', max_length=1000)


class CardImport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    csv: str = Field(min_length=1, max_length=2_000_000)


@app.get('/api/cards')
def card_list(brand: Term, query: str = '', status: str = '') -> list[dict]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        return cards_store.list_cards(db, key, query, status)


@app.get('/api/cards/duplicates')
def card_duplicates(brand: Term) -> list[dict]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        return cards_store.detect_duplicates(db, key)


@app.get('/api/cards/export')
def card_export(brand: Term) -> dict[str, str]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        rows = cards_store.list_cards(db, key)
    return {'filename': f'cards-{key}.csv', 'csv': cards_store.export_cards(rows)}


@app.post('/api/cards', status_code=201)
def card_create(brand: Term, card: CardInput) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        try:
            result = cards_store.save_card(db, key, card.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    logging.getLogger('cards').info('cards.changed', extra={
        'action': 'api_create', 'rows': 1, 'duplicates': 0,
    })
    return result


@app.put('/api/cards/{card_id}')
def card_update(brand: Term, card_id: int, card: CardInput) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        try:
            result = cards_store.save_card(db, key, {**card.model_dump(exclude_none=True), 'id': card_id})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    logging.getLogger('cards').info('cards.changed', extra={
        'action': 'api_update', 'rows': 1, 'duplicates': 0,
    })
    return result


@app.delete('/api/cards/{card_id}')
def card_delete(brand: Term, card_id: int) -> dict[str, bool]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        if not cards_store.delete_card(db, key, card_id):
            raise HTTPException(404, 'Карточка не найдена')
    logging.getLogger('cards').info('cards.changed', extra={
        'action': 'api_delete', 'rows': 1, 'duplicates': 0,
    })
    return {'deleted': True}


@app.post('/api/cards/import')
def card_import(brand: Term, payload: CardImport) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        result = cards_store.import_cards(db, key, payload.csv)
    logging.getLogger('cards').info('cards.changed', extra={
        'action': 'api_import', 'rows': sum(result.values()), 'duplicates': 0,
    })
    return result


class AlertRuleInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: int | None = None
    kind: Literal['new_mention', 'keyword', 'negative', 'run_error']
    value: str = Field('', max_length=200)
    channel: Literal['telegram'] = 'telegram'
    destination: str = Field(min_length=1, max_length=200)
    enabled: bool = True


@app.get('/api/alerts')
def alert_list(brand: Term) -> list[dict]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        return alerts_store.list_rules(db, key)


@app.post('/api/alerts', status_code=201)
def alert_create(brand: Term, rule: AlertRuleInput) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        try:
            return alerts_store.save_rule(db, key, rule.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


@app.put('/api/alerts/{rule_id}')
def alert_update(brand: Term, rule_id: int, rule: AlertRuleInput) -> dict:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        try:
            return alerts_store.save_rule(db, key, {**rule.model_dump(), 'id': rule_id})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


@app.delete('/api/alerts/{rule_id}')
def alert_delete(brand: Term, rule_id: int) -> dict[str, bool]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        if not alerts_store.delete_rule(db, key, rule_id):
            raise HTTPException(404, 'Правило не найдено')
    return {'deleted': True}


@app.post('/api/alerts/deliver')
def alert_deliver(brand: Term) -> dict[str, int]:
    key = _normalize(brand)
    with closing(_connection()) as db:
        _require_topic(db, key)
        result = alerts_store.deliver(db, alerts_store.telegram_transport, brand=key)
    logging.getLogger('alerts').info('alerts.delivered', extra={
        'sent': result['sent'], 'failed': result['failed'], 'skipped': result['skipped'],
    })
    return result


def _profile_response(platform: str) -> dict:
    source = get_source(platform)
    status = browser_profiles_store.profile_status(source['key'])
    return {**source, 'profile': {key: value for key, value in status.items()
                                  if key != 'profile_dir'}}


@app.get('/api/browser-profiles')
def browser_profile_list() -> list[dict]:
    return browser_profiles_store.profile_overview()


@app.post('/api/browser-profiles/{platform}/login')
def browser_profile_login(platform: str) -> dict:
    try:
        browser_profiles_store.enroll_profile(platform)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    logging.getLogger('browser_profiles').info('browser.profile.changed', extra={
        'action': 'api_login', 'state': 'ready', 'platform': platform,
    })
    return _profile_response(platform)


@app.delete('/api/browser-profiles/{platform}')
def browser_profile_clear(platform: str, confirm: bool = Query(False)) -> dict[str, bool]:
    if not confirm:
        raise HTTPException(422, 'Подтвердите удаление профиля')
    try:
        existed = browser_profiles_store.clear_profile(platform, confirm=True)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    logging.getLogger('browser_profiles').info('browser.profile.changed', extra={
        'action': 'api_clear', 'state': 'missing', 'platform': platform,
    })
    return {'cleared': existed}


_public = Path(__file__).resolve().parents[1] / 'web/.output/public'
if (_public / 'index.html').is_file():
    app.mount('/', StaticFiles(directory=_public, html=True))
