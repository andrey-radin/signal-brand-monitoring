import io
import json
import logging
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import patch

from tests.support import attach
from tests.support import evidence
from fastapi.testclient import TestClient

from src.api import app
from src.discovery import _store_news, direct_news, discover
from src.schedule import _init, _run_topic, run_due


class Wave2ApiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / 'topics.db'
        database = patch('src.api.DATABASE', str(self.path))
        database.start()
        self.addCleanup(database.stop)
        scheduler = patch.object(app.state, 'scheduler_ok', True, create=True)
        scheduler.start()
        self.addCleanup(scheduler.stop)
        with closing(sqlite3.connect(self.path)) as db:
            _init(db)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        for name in ('Orbit', 'Other', 'Quiet'):
            self.client.post('/api/topics', json={'name': name}).raise_for_status()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany('INSERT INTO sources(domain,name) VALUES(?,?)',
                           [('press.example', '<script>alert(1)</script>'), ('vk:1', 'VK')])
            # An older unscored archive must not exhaust the annotation batch
            # before the current period's mentions are reached.
            db.executemany('''INSERT INTO mentions(brand,url,domain,title,found_at)
                              VALUES('orbit',?,'press.example','Плохой сервис',datetime('now','-60 days'))''',
                           [(f'https://press.example/archive/{i}',) for i in range(501)])
            db.executemany('''INSERT INTO mentions(brand,url,domain,title,found_at)
                              VALUES(?,?,?,?,datetime('now',?))''', [
                ('orbit', 'https://press.example/a', 'press.example', 'Отличная доставка', '-2 hours'),
                ('orbit', 'https://vk.com/wall1_1', 'vk:1', 'Ужасное качество', '-2 days'),
                ('other', 'https://press.example/a', 'press.example', 'Плохой сервис', '-2 hours')])
            db.executemany('''INSERT INTO runs(brand,platform,started,finished,added,error)
                              VALUES(?,'news',unixepoch('now',?),unixepoch('now',?),?,?)''', [
                ('orbit', '-2 days', '-2 days', 0, 'timeout'),
                ('orbit', '-3 days', None, 0, None),
                ('orbit', '-2 hours', '-2 hours', 2, None),
                ('other', '-60 days', '-60 days', 9, 'old failure'),
                ('other', '-2 hours', '-2 hours', 1, None)])

    def test_overview_period_isolation_attention_and_archive_backlog(self):
        attach(logging.getLogger('overview'), expectation='EXP-DISC-041', anchor='src/api.py#overview')
        response = self.client.get('/api/overview', params={'days': 7})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual({key: data[key] for key in
                          ('days', 'topics', 'total', 'new', 'negative', 'errors', 'unfinished')},
                         {'days': 7, 'topics': 3, 'total': 3, 'new': 2, 'negative': 2,
                          'errors': 1, 'unfinished': 1})
        self.assertEqual([row['brand'] for row in data['rows']], ['orbit', 'other', 'quiet'])
        rows = {row['brand']: row for row in data['rows']}
        self.assertEqual(tuple(rows['orbit'][key] for key in ('total', 'new', 'negative', 'errors', 'unfinished')),
                         (2, 1, 1, 1, 1))
        self.assertEqual(tuple(rows['other'][key] for key in ('total', 'new', 'negative', 'errors', 'unfinished')),
                         (1, 1, 1, 0, 0))
        self.assertEqual(rows['quiet']['attention'], 0)
        self.assertIsNone(rows['quiet']['last_started'])
        self.assertIsInstance(rows['orbit']['last_started'], int)
        evidence.assert_ok('EXP-DISC-041', predicate=lambda r: r['proof']['total'] == 3
                           and r['proof']['topics'] == 3 and r['proof']['errors'] == 2)

        narrow = self.client.get('/api/overview', params={'days': 1}).json()
        self.assertEqual((narrow['total'], narrow['negative'], narrow['errors'], narrow['unfinished']), (2, 1, 0, 0))
        self.assertEqual([row['brand'] for row in narrow['rows']], ['other', 'orbit', 'quiet'])
        self.assertEqual(self.client.get('/api/overview?days=0').status_code, 422)

    def test_compare_empty_unknown_and_explicit_selection(self):
        attach(logging.getLogger('compare'), expectation='EXP-DISC-042', anchor='src/api.py#compare')
        for params in ({}, {'brands': ''}, {'brands': ' , '}, {'brands': 'missing'}):
            with self.subTest(params=params):
                response = self.client.get('/api/compare', params=params)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {'days': 30, 'total': 0, 'topics': []})
        response = self.client.get('/api/compare', params={
            'brands': ' Other,missing, ORBIT,orbit,Quiet ', 'days': 7})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual((data['days'], data['total']), (7, 3))
        self.assertEqual([row['brand'] for row in data['topics']], ['other', 'orbit', 'quiet'])
        other, orbit, quiet = data['topics']
        self.assertEqual([row['total'] for row in data['topics']], [1, 2, 0])
        self.assertAlmostEqual(other['share'], 1 / 3)
        self.assertAlmostEqual(orbit['share'], 2 / 3)
        self.assertEqual(quiet['share'], 0)
        self.assertAlmostEqual(sum(row['share'] for row in data['topics']), 1)
        self.assertEqual(orbit['by_platform'], {'news': 1, 'vk': 1})
        self.assertEqual(orbit['sentiment'], {'positive': 1, 'neutral': 0, 'negative': 1})
        self.assertEqual(other['sentiment'], {'positive': 0, 'neutral': 0, 'negative': 1})
        evidence.assert_ok('EXP-DISC-042', predicate=lambda r: r['proof']['total'] == 3
                           and r['proof']['topics'] == 3 and r['proof']['days'] == 7)
        only = self.client.get('/api/compare', params={'brands': 'other', 'days': 7}).json()
        self.assertEqual((only['total'], len(only['topics']), only['topics'][0]['share']), (1, 1, 1))
        self.assertEqual(self.client.get('/api/compare?days=3651').status_code, 422)

    def test_compare_repeated_topics_preserve_comma_names_and_selection(self):
        attach(logging.getLogger('compare'), expectation='EXP-DISC-042', anchor='src/api.py#compare')
        for name in ('North, South', 'North', 'South'):
            self.client.post('/api/topics', json={'name': name}).raise_for_status()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany('''INSERT INTO mentions(brand,url,domain,title,found_at)
                              VALUES(?,?,'press.example','Новость',datetime('now','-2 hours'))''',
                           [('north, south', 'https://press.example/combined'),
                            ('north', 'https://press.example/north'),
                            ('south', 'https://press.example/south')])
        response = self.client.get('/api/compare', params=[
            ('topics', 'North, South'), ('topics', 'Orbit'), ('topics', 'missing'),
            ('brands', 'North,South'), ('days', '7')])
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual((data['days'], data['total']), (7, 3))
        self.assertEqual([row['brand'] for row in data['topics']], ['north, south', 'orbit'])
        self.assertEqual([row['total'] for row in data['topics']], [1, 2])
        self.assertAlmostEqual(data['topics'][0]['share'], 1 / 3)
        self.assertAlmostEqual(data['topics'][1]['share'], 2 / 3)
        evidence.assert_ok('EXP-DISC-042', predicate=lambda r: r['proof']['total'] == 3
                           and r['proof']['topics'] == 2 and r['proof']['days'] == 7)
        empty = self.client.get('/api/compare', params=[
            ('topics', ''), ('brands', 'North,South'), ('days', '7')])
        self.assertEqual(empty.status_code, 200, empty.text)
        self.assertEqual(empty.json(), {'days': 7, 'total': 0, 'topics': []})

    def test_reports_html_json_topic_and_period_isolation(self):
        attach(logging.getLogger('reports'), expectation='EXP-DISC-044', anchor='src/api.py#report')
        response = self.client.get('/api/reports', params={'brand': ' ORBIT ', 'days': 7, 'format': 'json'})
        self.assertEqual(response.status_code, 200, response.text)
        exported = response.json()
        self.assertEqual(exported['filename'], 'signal-orbit-7d.json')
        self.assertEqual(exported['content_type'], 'application/json; charset=utf-8')
        data = json.loads(exported['content'])
        self.assertEqual((data['brand'], data['days'], data['total']), ('orbit', 7, 2))
        self.assertEqual(data['by_platform'], {'news': 1, 'vk': 1})
        self.assertEqual(sum(row['total'] for row in data['by_day']), 2)
        self.assertEqual(sum(row['mentions'] for row in data['top_sources']), 2)
        self.assertEqual(data['sentiment'], {'positive': 1, 'neutral': 0, 'negative': 1})
        self.assertEqual(data['aspects'], {'delivery': 1, 'quality': 1})
        self.assertEqual([(row['attempts'], row['ok'], row['added']) for row in data['health']], [(3, 1, 2)])
        page = self.client.get('/api/reports', params={'brand': 'orbit', 'days': 7, 'format': 'html'})
        self.assertEqual(page.status_code, 200, page.text)
        document = page.json()
        self.assertEqual(document['content_type'], 'text/html; charset=utf-8')
        self.assertIn('<!DOCTYPE html>', document['content'])
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', document['content'])
        self.assertNotIn('<script>', document['content'])
        evidence.assert_ok('EXP-DISC-044', predicate=lambda r: r['proof']['brand'] == 'orbit'
                           and r['proof']['days'] == 7 and r['proof']['rows'] == 2
                           and r['proof']['format'] == 'html')
        narrow = self.client.get('/api/reports', params={'brand': 'orbit', 'days': 1, 'format': 'json'})
        self.assertEqual(json.loads(narrow.json()['content'])['sentiment'],
                         {'positive': 1, 'neutral': 0, 'negative': 0})
        self.assertEqual(self.client.get('/api/reports?brand=missing').status_code, 404)
        self.assertEqual(self.client.get('/api/reports?brand=orbit&format=pdf').status_code, 422)
        self.assertEqual(self.client.get('/api/reports?brand=orbit&days=0').status_code, 422)

    def test_report_export_stays_in_export_folder_and_never_overwrites(self):
        attach(logging.getLogger('reports'), expectation='EXP-DISC-044', anchor='src/api.py#export_report_file')
        dangerous = '../escape\\<topic>'
        self.client.post('/api/topics', json={'name': dangerous}).raise_for_status()
        # Relocate the application's root for this test while exercising the
        # real exporter and its exclusive file creation.
        with patch('src.api.__file__', str(self.folder / 'src' / 'api.py')):
            folder = self.folder / '.anchor7' / 'reports'
            for fmt in ('html', 'json'):
                payload = {'brand': dangerous, 'days': 7, 'format': fmt}
                first = self.client.post('/api/reports/export', json=payload)
                self.assertEqual(first.status_code, 200, first.text)
                original = Path(first.json()['path'])
                before = original.read_bytes()
                second = self.client.post('/api/reports/export', json=payload)
                self.assertEqual(second.status_code, 200, second.text)
                duplicate = Path(second.json()['path'])
                self.assertNotEqual(original, duplicate)
                self.assertEqual(original.read_bytes(), before)
                for response, path in ((first, original), (second, duplicate)):
                    self.assertEqual(path.resolve().parent, folder.resolve())
                    self.assertEqual(response.json()['filename'], path.name)
                    self.assertEqual(path.suffix, '.' + fmt)
                    self.assertTrue(path.is_file())
                if fmt == 'json':
                    self.assertEqual(json.loads(duplicate.read_text(encoding='utf-8'))['brand'], dangerous)
                else:
                    self.assertIn('&lt;topic&gt;', duplicate.read_text(encoding='utf-8'))
            before = {path.name: path.read_bytes() for path in folder.iterdir()}
            for payload, code in (({'brand': 'missing'}, 404),
                                  ({'brand': 'orbit', 'format': 'pdf'}, 422),
                                  ({'brand': 'orbit', 'days': 0}, 422),
                                  ({'brand': 'orbit', 'out_dir': str(self.folder)}, 422)):
                response = self.client.post('/api/reports/export', json=payload)
                self.assertEqual(response.status_code, code, response.text)
            self.assertEqual({path.name: path.read_bytes() for path in folder.iterdir()}, before)
        evidence.assert_ok('EXP-DISC-044', predicate=lambda r: r['proof']['brand'] == dangerous
                           and r['proof']['format'] == 'json')

    def test_triage_scoping_exact_tags_and_workspace_filters(self):
        proof_logger = logging.getLogger('triage_api_verified')
        attach(proof_logger, expectation='EXP-DISC-045', anchor='src/api.py#triage_set')
        url = 'https://press.example/a'
        payload = {'url': url, 'status': 'done', 'tags': [' News ', 'NEWS', 'priority'], 'note': 'Проверено'}
        response = self.client.put('/api/triage', params={'brand': ' ORBIT '}, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()['status'], response.json()['tags'], response.json()['note']),
                         ('done', ['news', 'priority'], 'Проверено'))
        other = self.client.put('/api/triage', params={'brand': 'other'}, json={
            'url': url, 'status': 'ignored', 'tags': ['newsletter'], 'note': 'Другая тема'})
        self.assertEqual(other.status_code, 200, other.text)
        for brand, body, code in (
                ('other', {**payload, 'url': 'https://vk.com/wall1_1'}, 422),
                ('orbit', {**payload, 'url': 'https://press.example/missing'}, 422),
                ('missing', payload, 404), ('orbit', {**payload, 'status': 'invalid'}, 422)):
            failed = self.client.put('/api/triage', params={'brand': brand}, json=body)
            self.assertEqual(failed.status_code, code, failed.text)
        rows = self.client.get('/api/triage', params={'brand': 'orbit', 'status': 'done', 'tag': ' NEWS '})
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertEqual([(row['url'], row['note']) for row in rows.json()], [(url, 'Проверено')])
        self.assertEqual(self.client.get('/api/triage', params={'brand': 'other', 'tag': 'news'}).json(), [])
        for params, total, expected in (
                ({'status': 'done', 'tag': ' NEWS '}, 1, url),
                ({'status': 'done', 'tag': 'new'}, 0, None),
                ({'status': 'new', 'platform': 'vk'}, 1, 'https://vk.com/wall1_1'),
                ({'status': 'in_progress'}, 0, None),
                ({'status': 'ignored'}, 0, None),
                ({'tag': 'newsletter'}, 0, None),
                ({'status': 'done', 'sentiment': 'negative'}, 0, None)):
            with self.subTest(params=params):
                workspace = self.client.get('/api/workspace', params={'brand': 'orbit', **params})
                self.assertEqual(workspace.status_code, 200, workspace.text)
                data = workspace.json()
                self.assertEqual(data['total'], total)
                self.assertEqual([row['url'] for row in data['mentions']], [expected] if expected else [])
                if params.get('status') == 'done' and total:
                    self.assertEqual(data['mentions'][0]['triage_status'], 'done')
                    self.assertEqual(data['mentions'][0]['triage_tags'], ['news', 'priority'])
                    self.assertEqual(data['mentions'][0]['triage_note'], 'Проверено')
        foreign = self.client.get('/api/workspace', params={'brand': 'other', 'status': 'ignored', 'tag': 'newsletter'})
        self.assertEqual(foreign.json()['total'], 1)
        self.assertEqual(foreign.json()['mentions'][0]['triage_note'], 'Другая тема')
        self.assertEqual(self.client.get('/api/workspace?brand=orbit&status=invalid').status_code, 422)
        self.assertEqual(self.client.get('/api/triage?brand=missing').status_code, 404)
        proof_logger.info('triage.api_verified', extra={
            'brand': response.json()['brand'], 'triage_status': response.json()['status'],
            'tags': len(response.json()['tags']), 'scoped': True, 'filters_verified': True,
        })
        evidence.assert_ok('EXP-DISC-045', predicate=lambda r: r['proof']['brand'] == 'orbit'
                           and r['proof']['triage_status'] == 'done' and r['proof']['tags'] == 2
                           and r['proof']['scoped'] is True and r['proof']['filters_verified'] is True)


class WorkspaceTest(unittest.TestCase):
    def test_health_ready_and_scheduler_failure(self):
        attach(logging.getLogger('health'), expectation='EXP-DISC-029', anchor='src/api.py#health')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'private-topics.db')) as path, \
                patch.object(app.state, 'scheduler_ok', True, create=True):
            with closing(sqlite3.connect(path)) as db:
                _init(db)
            client = TestClient(app)
            ready = client.get('/api/health')
            self.assertEqual(ready.status_code, 200, ready.text)
            self.assertEqual(ready.json(), {'status': 'ready', 'database': True, 'scheduler': True})
            evidence.assert_ok('EXP-DISC-029', predicate=lambda r: r['proof']['ready'] is True
                               and r['proof']['database'] is True and r['proof']['scheduler'] is True)
            app.state.scheduler_ok = False
            failed = client.get('/api/health')
            self.assertEqual(failed.status_code, 503, failed.text)
            self.assertEqual(failed.json(), {'detail': {'status': 'unavailable', 'database': True, 'scheduler': False}})
            self.assertNotIn(path, ready.text + failed.text)
            self.assertNotIn('private-topics.db', ready.text + failed.text)
            evidence.assert_ok('EXP-DISC-029', predicate=lambda r: r['proof']['database'] is True
                               and r['proof']['scheduler'] is False)

    def test_health_rejects_missing_uninitialized_and_corrupt_database(self):
        attach(logging.getLogger('health'), expectation='EXP-DISC-029', anchor='src/api.py#health')
        with tempfile.TemporaryDirectory() as folder, patch.object(app.state, 'scheduler_ok', True, create=True):
            client = TestClient(app)
            for case in ('missing', 'empty', 'corrupt', 'topics', 'jobs', 'mentions'):
                with self.subTest(case=case):
                    path = Path(folder) / f'private-{case}.db'
                    if case == 'corrupt':
                        path.write_bytes(b'not a SQLite database')
                    elif case != 'missing':
                        with closing(sqlite3.connect(path)) as db:
                            if case != 'empty':
                                _init(db)
                                db.execute(f'DROP TABLE {case}')
                                db.commit()
                    before = path.read_bytes() if path.exists() else None
                    with patch('src.api.DATABASE', str(path)):
                        response = client.get('/api/health')
                    self.assertEqual(response.status_code, 503, response.text)
                    self.assertEqual(response.json(), {'detail': {'status': 'unavailable', 'database': False, 'scheduler': True}})
                    self.assertNotIn(str(path), response.text)
                    self.assertNotIn(path.name, response.text)
                    if case == 'missing':
                        self.assertFalse(path.exists(), 'Health must not create a missing database')
                    else:
                        self.assertEqual(path.read_bytes(), before, 'Health must not change the database')
                    evidence.assert_ok('EXP-DISC-029', predicate=lambda r: r['proof']['ready'] is False
                                       and r['proof']['database'] is False and r['proof']['scheduler'] is True)

    def test_coverage(self):
        attach(logging.getLogger('coverage'), expectation='EXP-DISC-017', anchor='src/api.py#publisher_coverage')
        cases = {'scanned': ('rss', 4, None), 'empty': ('sitemap', 0, None), 'missing': ('discovery', None, None),
                 'error': ('sitemap', 1, 'timeout'), 'paused': ('rss', 2, None)}
        hosts = {name + '.example': (name, '') for name in [*cases, 'waiting']}
        with tempfile.TemporaryDirectory() as folder, patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.api.PUBLISHERS', hosts), TestClient(app) as client, closing(sqlite3.connect(path)) as db:
            for name in ('Orbit', 'Other'):
                client.post('/api/topics', json={'name': name})
            with db:
                db.executemany('INSERT INTO publisher_checks VALUES(?,?,?,?,?,?)',
                               [('orbit', name + '.example', 100, *values) for name, values in cases.items()])
            url = '/api/publishers?brand=orbit'
            switch = url + '&domain=paused.example'
            self.assertEqual(client.put(switch, json={'paused': True}).json()['coverage'], 'paused')
            rows = client.get(url).json()
            self.assertEqual({r['domain']: r['coverage'] for r in rows}, {host: name for host, (name, _) in hosts.items()})
            self.assertTrue(all(r['mentions'] == 0 for r in rows))
            evidence.assert_ok('EXP-DISC-017', predicate=lambda r: r['proof']['counts'] == dict.fromkeys([*cases, 'waiting'], 1))
            self.assertEqual(client.put(switch, json={'paused': False}).json()['coverage'], 'scanned')
            self.assertEqual({r['coverage'] for r in client.get('/api/publishers?brand=other').json()}, {'waiting'})

    def test_manual_publishers(self):
        attach(logging.getLogger('manual'), expectation='EXP-DISC-016', anchor='src/api.py#add_publisher')
        documents = {
            'https://press.example/': b'<link rel="alternate" type="application/rss+xml" href="/news">',
            'https://map.example/': b'<html></html>',
            **{f'https://map.example/{path}': b'<html/>' for path in ('rss', 'rss.xml', 'feed/', 'rss/', 'atom.xml')},
            'https://map.example/sitemap.xml': b'''<urlset xmlns:n="http://www.google.com/schemas/sitemap-news/0.9">
                <url><loc>https://map.example/story</loc><n:news><n:title>Orbit</n:title></n:news></url></urlset>''',
        }
        for host in ('press.example', 'direct.example'):
            documents[f'https://{host}/news'] = (
                f'<rss><channel><item><link>https://{host}/1</link><title>Orbit</title></item></channel></rss>'.encode())

        with tempfile.TemporaryDirectory() as folder, patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.discovery.PUBLISHERS', {}), patch('src.api.PUBLISHERS', {}), \
                patch('src.discovery._publisher_bytes', side_effect=lambda host, url, limit: documents[url]) as read, \
                TestClient(app) as client:
            for name in ('Orbit', 'Other'):
                client.post('/api/topics', json={'name': name})
            url = '/api/publishers?brand=orbit'
            other = '/api/publishers?brand=other'
            for address in ('127.0.0.1', 'http://press.example', 'https://user@press.example/'):
                self.assertEqual(client.post(url, json={'address': address}).status_code, 422)
            read.assert_not_called()
            self.assertEqual(client.post(url, json={'address': 'map.example/sitemap.xml'}).status_code, 422)
            self.assertEqual(client.get(url).json(), [])
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("INSERT INTO sitemap_visits VALUES('orbit','map.example',unixepoch(),'active')")
            for address, method in [('Press.example', 'rss'), ('https://direct.example/news', 'rss'), ('map.example', 'sitemap')]:
                response = client.post(url, json={'address': address})
                self.assertEqual(response.status_code, 201, response.text)
                row = response.json()
                self.assertEqual((row['mentions'], row['method'], row['checked']), (0, method, None))
                evidence.assert_ok('EXP-DISC-016', predicate=lambda r: r['proof']['method'] == method
                                   and r['proof']['mentions'] == 0 and r['proof']['publisher'] == row['domain'])
            self.assertEqual(client.post(url, json={'address': 'press.example/news'}).status_code, 409)
            control = url + '&domain=direct.example'
            self.assertTrue(client.put(control, json={'paused': True}).json()['paused'])
            read.reset_mock()
            with closing(sqlite3.connect(path)) as db:
                direct_news(db, 'Orbit', ['Orbit'])
                self.assertEqual(len(read.call_args_list), 2)
                self.assertEqual([r['mentions'] for r in client.get(url).json()], [1, 1, 0])
                self.assertFalse(client.put(control, json={'paused': False}).json()['paused'])
                direct_news(db, 'Orbit', ['Orbit'])
                self.assertEqual([r['mentions'] for r in client.get(url).json()], [1, 1, 1])
                read.reset_mock()
                direct_news(db, 'Other', ['Orbit'])
                read.assert_not_called()
                self.assertEqual(client.get(other).json(), [])
                date = 'Mon, 14 Dec 2026 12:00:00 GMT'
                with db:
                    for key in ('orbit', 'other'):
                        _store_news(db, key, 'https://map.example/a', 'map.example', 'Story', date)
                        added = _store_news(db, key, 'https://news.google.com/a', 'map.example', 'Story', date)
                        self.assertEqual(added, int(key == 'other'))

    def test_publisher_controls(self):
        attach(logging.getLogger('publishers'), expectation='EXP-DISC-015', anchor='src/api.py#publishers')
        feeds = {'press.example': ('Press', 'https://press.example/rss'),
                 'offline.example': ('Offline', 'https://offline.example/rss')}
        def read(url, timeout):
            if 'offline' in url:
                raise TimeoutError('timeout')
            return io.BytesIO(b'''<rss><channel><item><title>Orbit launch</title>
                <link>https://press.example/1</link></item><item><title>Else</title>
                <link>https://press.example/2</link></item></channel></rss>''')

        google = b'''<rss><channel><item><title>Orbit update</title><source url="https://press.example">Press</source>
            <link>https://news.google.com/2</link></item></channel></rss>'''
        with tempfile.TemporaryDirectory() as folder, patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.discovery.PUBLISHERS', feeds), patch('src.api.PUBLISHERS', feeds), \
                patch('src.discovery.urlopen', side_effect=read) as fetch, TestClient(app) as client, \
                closing(sqlite3.connect(path)) as db:
            for name in ('Orbit', 'Other'):
                client.post('/api/topics', json={'name': name})
            url = '/api/publishers?brand=orbit'
            control = url + '&domain=press.example'
            self.assertEqual(client.put(url+'&domain=missing', json={'paused': True}).status_code, 404)
            direct_news(db, 'Orbit', ['Orbit'])
            press, offline = client.get(url).json()
            self.assertEqual((press['mentions'], press['scanned'], press['method']), (1, 2, 'rss'))
            self.assertGreater(press['checked'], 0)
            self.assertEqual(offline['error'], 'timeout')
            self.assertTrue(client.put(control, json={'paused': True}).json()['paused'])
            fetch.reset_mock()
            direct_news(db, 'Orbit', ['Orbit', 'Else'])
            self.assertEqual([call.args[0] for call in fetch.call_args_list], ['https://offline.example/rss'] * 2)
            self.assertEqual(discover(db, 'Orbit', google), (0, 0))
            self.assertEqual(discover(db, 'Orbit', google, topic='Other'), (0, 1))
            self.assertEqual(client.get(url).json()[0]['mentions'], 1)
            evidence.assert_ok('EXP-DISC-015', predicate=lambda r: r['proof']['paused'] == 1
                               and r['proof']['mentions'] == 1 and r['proof']['errors'] == 1)
            self.assertFalse(client.put(control, json={'paused': False}).json()['paused'])
            self.assertEqual(discover(db, 'Orbit', google), (0, 1))
            direct_news(db, 'Orbit', ['Orbit', 'Else'])
            self.assertEqual(client.get(url).json()[0]['mentions'], 3)
            self.assertEqual(client.get('/api/workspace?brand=orbit&domain=offline.example').json()['total'], 0)
            evidence.assert_ok('EXP-DISC-015', predicate=lambda r: r['proof']['paused'] == 0
                               and r['proof']['mentions'] == 3 and r['proof']['scanned'] == 2)

    def test_automatic_collection(self):
        attach(logging.getLogger('automation'), expectation='EXP-DISC-010', anchor='src/api.py#configure_schedule')
        checked = Event()

        def tick(db, *, embedded):
            result = run_due(db, Path('tests'), embedded=embedded)
            checked.set()
            return result

        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.api.time', return_value=1000), patch('src.schedule.time') as clock, \
                patch('src.api.run_due', side_effect=tick):
            clock.return_value = 1000
            url = '/api/schedule?brand=orbit'
            with TestClient(app) as client:
                for name in ('Orbit', 'Other'):
                    topic = client.post('/api/topics', json={'name': name}).json()
                    self.assertFalse(topic['automatic'])
                    self.assertIsNone(topic['next_due'])
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(run_due(db, Path('tests')), (0, 0, 0))
                self.assertEqual(client.put(url, json={'automatic': True, 'minutes': 0}).status_code, 422)
                for minutes in (60, 2):
                    updated = client.put(url, json={'automatic': True, 'minutes': minutes}).json()
                    self.assertEqual(updated['next_due'], 1000 + minutes * 60)
                clock.return_value = 1119
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(run_due(db, Path('tests'), embedded=True), (0, 0, 0))
            checked.clear()
            clock.return_value = 1120
            with TestClient(app) as client:
                self.assertTrue(checked.wait(5))
                other, orbit = client.get('/api/topics').json()
                self.assertEqual((other['total'], orbit['total'], orbit['next_due']), (0, 2, 1240))
                self.assertTrue(orbit['scheduler_ok'])
                disabled = client.put(url, json={'automatic': False, 'minutes': 2}).json()
                self.assertIsNone(disabled['next_due'])
                clock.return_value = 1500
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(run_due(db, Path('tests'), embedded=True), (0, 0, 0))
                with patch('src.api._run_topic', side_effect=lambda db, key, manual: _run_topic(db, key, Path('tests'), manual=manual)):
                    self.assertEqual(client.post('/api/runs?brand=Orbit').status_code, 202)
                runs = client.get('/api/workspace?brand=orbit').json()['runs']
                self.assertEqual([run['added'] for run in runs], [0, 2])
                evidence.assert_ok('EXP-DISC-010', predicate=lambda r: r['proof']['automatic'] is False)

    def test_shared_claim(self):
        attach(logging.getLogger('claims'), expectation='EXP-DISC-009', anchor='src/schedule.py#claim_topic')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.api.run_due'), TestClient(app) as client, closing(sqlite3.connect(path)) as db:
            for name in ('Orbit', 'Other'):
                client.post('/api/topics', json={'name': name, 'minutes': 1}).raise_for_status()
                with patch('src.api.time', return_value=1):
                    client.put('/api/schedule', params={'brand': name}, json={'automatic': True, 'minutes': 1}).raise_for_status()

            def scheduled(*args, **kwargs):
                self.assertTrue(client.get('/api/topics').json()[1]['running'])
                self.assertEqual(client.post('/api/runs?brand=Orbit').status_code, 409)
                self.assertGreater(db.execute("SELECT due FROM jobs WHERE brand='orbit'").fetchone()[0], 0)
                return 0, {}

            with patch('src.schedule.monitor', side_effect=scheduled):
                self.assertEqual(run_due(db, only='orbit'), (1, 0, 0))
            evidence.assert_ok('EXP-DISC-009', predicate=lambda r: r['proof']['acquired'] is False)

            def manual(*args, **kwargs):
                result = subprocess.run([sys.executable, '-m', 'src.schedule', '--db', path,
                                         'run', '--fixtures', 'tests'], check=True, capture_output=True,
                                        timeout=15)
                self.assertIn(b'checked=1 ', result.stdout)
                self.assertIn(b'Other news', result.stdout)
                return 0, {}

            with patch('src.schedule.time', return_value=1), patch('src.schedule.monitor', side_effect=manual):
                self.assertEqual(client.post('/api/runs?brand=Orbit').status_code, 202)
            self.assertFalse(client.get('/api/topics').json()[1]['running'])
            self.assertEqual(db.execute('SELECT brand FROM runs ORDER BY id').fetchall(),
                             [('orbit',), ('orbit',), ('other',)])
            evidence.assert_ok('EXP-DISC-009', predicate=lambda r: r['proof']['acquired'] is True)

    def test_topic_collection(self):
        attach(logging.getLogger('workspace'), expectation='EXP-DISC-008', anchor='src/api.py#workspace')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')), \
                patch('src.api._run_topic', side_effect=lambda db, key, manual: _run_topic(db, key, Path('tests'), manual=manual)), \
                TestClient(app) as client:
            create = '/api/topics'
            self.assertEqual(client.post(create, json={'name': ' '}).status_code, 422)
            self.assertEqual(client.post(create, json={'name': 'Other', 'aliases': ['Orbit']}).status_code, 201)
            topic = {'name': 'Орбит', 'aliases': ['Orbit'], 'platforms': ['news', 'vk']}
            self.assertEqual(client.post(create, json=topic).status_code, 201)
            self.assertEqual(client.post(create, json={'name': ' орбит '}).status_code, 409)
            for _ in range(2):
                self.assertEqual(client.post('/api/runs', params={'brand': 'Орбит'}).status_code, 202)
            self.assertEqual(client.get('/api/workspace?brand=other').json()['runs'], [])
            self.assertEqual(client.get('/api/workspace?brand=missing').status_code, 404)
            feed = '/api/workspace?brand=орбит'
            item = client.get(feed, params={'platform': 'vk', 'brand': 'орбит'}).json()
            self.assertEqual([m['url'] for m in item['mentions']],
                             ['https://vk.com/wall-17_8?reply=41', 'https://vk.com/wall-17_8'])
            self.assertEqual(client.get(feed + '&source=Газета&q=ЦЕНЫ').json()['total'], 1)
            result = client.get(feed + '&limit=2').json()
            self.assertEqual((result['total'], len(result['mentions'])), (4, 2))
            self.assertEqual([r['added'] for r in result['runs']], [0, 0, 2, 2])
            self.assertEqual([t['total'] for t in client.get(create).json()], [4, 0])
            evidence.assert_ok('EXP-DISC-008', predicate=lambda r: r['proof']['total'] == 4)
            with closing(sqlite3.connect(Path(folder) / 'topics.db')) as db, db:
                db.execute('INSERT INTO news_excerpts VALUES(?,?,?,?)',
                           ('орбит', 'https://example.org/a', 'body', 'Партнёр Орбит открыл филиал'))
            filtered = client.get(feed + '&q=ПАРТНЕР').json()
            self.assertEqual(filtered['total'], 1)
            match = filtered['mentions'][0]
            self.assertEqual((match['url'], match['matched_in'], match['excerpt']),
                             ('https://example.org/a', 'body', 'Партнёр Орбит открыл филиал'))
            evidence.assert_ok('EXP-DISC-008', predicate=lambda r: r['proof']['total'] == 1)

    def test_hidden_mentions(self):
        attach(logging.getLogger('mention'), expectation='EXP-DISC-021', anchor='src/api.py#hide_mention')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')), TestClient(app) as client:
            client.post('/api/topics', json={'name': 'Орбит', 'platforms': ['news']}).raise_for_status()
            client.post('/api/topics', json={'name': 'Другой'}).raise_for_status()
            with closing(sqlite3.connect(Path(folder) / 'topics.db')) as db, db:
                db.execute("INSERT INTO sources(domain,name) VALUES('example.org','Газета')")
                db.executemany('INSERT INTO mentions(brand,url,domain,title) VALUES(?,?,?,?)',
                               [('орбит', 'https://example.org/a', 'example.org', 'Орбит'),
                                ('орбит', 'https://example.org/b', 'example.org', 'Орбит'),
                                ('другой', 'https://example.org/a', 'example.org', 'Другой')])
            feed = '/api/workspace?brand=орбит'
            hide = '/api/mentions/hidden'
            self.assertEqual(client.get(feed).json()['total'], 2)
            self.assertTrue(client.put(hide, json={'brand': 'орбит', 'url': 'https://example.org/a'}).json())
            self.assertEqual(client.get(feed).json()['total'], 1)
            self.assertEqual(client.get(feed).json()['hidden_total'], 1)
            hidden = client.get(feed + '&hidden=true').json()
            self.assertEqual([(m['url'], m['hidden']) for m in hidden['mentions']],
                             [('https://example.org/a', True)])
            self.assertEqual(client.get('/api/workspace?brand=другой').json()['total'], 1)
            self.assertEqual(client.put(hide, json={'brand': 'орбит', 'url': 'example.org/a'}).status_code, 422)
            self.assertFalse(client.put(hide, json={'brand': 'орбит', 'url': 'https://example.org/a',
                                                   'hidden': False}).json())
            evidence.assert_ok('EXP-DISC-021', predicate=lambda r: r['proof']['hidden'] is False)
            self.assertEqual(client.get(feed).json()['total'], 2)
            self.assertEqual(client.get(feed).json()['hidden_total'], 0)

    def test_analytics(self):
        attach(logging.getLogger('analytics'), expectation='EXP-DISC-025', anchor='src/api.py#analytics')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')), TestClient(app) as client:
            client.post('/api/topics', json={'name': 'Орбит', 'platforms': ['news']}).raise_for_status()
            client.post('/api/topics', json={'name': 'Другой'}).raise_for_status()
            with closing(sqlite3.connect(Path(folder) / 'topics.db')) as db, db:
                db.execute("INSERT INTO sources(domain,name) VALUES('example.org','Газета')")
                db.executemany('INSERT INTO mentions(brand,url,domain,title,found_at) VALUES(?,?,?,?,?)',
                               [('орбит', 'https://example.org/a', 'example.org', 'Орбит А', '2026-12-14 10:00:00'),
                                ('орбит', 'https://example.org/b', 'example.org', 'Орбит А', '2026-12-15 10:00:00'),
                                ('орбит', 'https://example.org/c', 'example.org', 'Орбит Ц', '2026-12-15 11:00:00'),
                                ('другой', 'https://example.org/d', 'example.org', 'Другой', '2026-12-15 11:00:00')])
                db.execute('INSERT INTO hidden_mentions VALUES(?,?)', ('орбит', 'https://example.org/c'))
                db.execute('INSERT INTO runs(brand,platform,started,finished,added,error) VALUES(?,?,?,?,?,?)',
                           ('орбит', 'news', 1797300000, 1797300100, 2, None))
                db.execute('INSERT INTO runs(brand,platform,started,finished,added,error) VALUES(?,?,?,?,?,?)',
                           ('орбит', 'news', 1797300200, 1797300300, 0, 'timeout'))
            data = client.get('/api/analytics?brand=орбит&days=30').json()
            self.assertEqual((data['name'], data['total'], data['hidden']), ('Орбит', 3, 1))
            self.assertEqual(data['by_platform'], {'news': 3})
            self.assertEqual(data['by_day'][-1], {'day': '2026-12-15', 'platform': 'news', 'total': 2, 'hidden': 1})
            self.assertEqual(data['top_sources'][0]['mentions'], 3)
            self.assertEqual(data['repeats'], 1)
            self.assertEqual(data['matched_in'], {'not_recorded': 3})
            self.assertEqual(data['excerpt_coverage'], 0)
            self.assertEqual([(h['attempts'], h['ok'], h['unfinished'], h['added']) for h in data['health']],
                             [(2, 1, 0, 2)])
            self.assertEqual(client.get('/api/analytics?brand=другой').json()['total'], 1)
            self.assertEqual(client.get('/api/analytics?brand=орбит&days=0').status_code, 422)
            evidence.assert_ok('EXP-DISC-025', predicate=lambda r: r['proof']['total'] == 1)

    def test_analytics_window_applies_to_all_fields(self):
        attach(logging.getLogger('analytics'), expectation='EXP-DISC-025', anchor='src/api.py#analytics')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.api.run_due'), TestClient(app) as client, closing(sqlite3.connect(path)) as db:
            for name in ('Orbit', 'Other'):
                client.post('/api/topics', json={'name': name}).raise_for_status()
            rows = [
                ('orbit', 'https://press.example/a', 'press.example', 'Orbit update', '-2 days'),
                ('orbit', 'https://press.example/b', 'press.example', 'ORBIT update', '-3 days'),
                ('orbit', 'https://vk.com/wall1_1', 'vk:1', 'Orbit video', '-2 days'),
                ('orbit', 'https://old.example/a', 'old.example', 'Orbit update', '-60 days'),
                ('orbit', 'https://old.example/b', 'old.example', 'Old repeat', '-60 days'),
                ('orbit', 'https://old.example/c', 'old.example', 'Old repeat', '-60 days'),
                ('orbit', 'https://old.example/d', 'old.example', 'Old extra', '-60 days'),
                ('other', 'https://press.example/a', 'press.example', 'Orbit update', '-2 days'),
            ]
            with db:
                db.executemany('INSERT INTO sources(domain,name) VALUES(?,?)',
                               [('press.example', 'Press'), ('vk:1', 'VK'), ('old.example', 'Old')])
                db.executemany('''INSERT INTO mentions(brand,url,domain,title,found_at)
                                  VALUES(?,?,?,?,datetime('now',?))''', rows)
                for brand, url, _, _, _ in rows:
                    if url != 'https://press.example/b':
                        db.execute('INSERT INTO news_excerpts VALUES(?,?,?,?)', (brand, url, 'body', 'Orbit excerpt'))
                    if url != 'https://vk.com/wall1_1':
                        db.execute('INSERT INTO hidden_mentions VALUES(?,?)', (brand, url))
                db.executemany('''INSERT INTO runs(brand,platform,started,finished,added)
                                  VALUES(?, 'news', unixepoch('now',?), unixepoch('now',?), ?)''',
                               [('orbit', '-2 days', '-2 days', 3), ('orbit', '-60 days', '-60 days', 9),
                                ('other', '-2 days', '-2 days', 5)])
            response = client.get('/api/analytics?brand=orbit&days=7')
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual((data['total'], data['hidden'], data['repeats']), (3, 2, 1))
            self.assertEqual(data['by_platform'], {'news': 2, 'vk': 1})
            self.assertEqual(sum(day['total'] for day in data['by_day']), 3)
            self.assertEqual(sum(day['hidden'] for day in data['by_day']), 2)
            self.assertEqual({row['domain']: (row['mentions'], row['hidden']) for row in data['top_sources']},
                             {'press.example': (2, 2), 'vk:1': (1, 0)})
            self.assertEqual(data['matched_in'], {'body': 2, 'not_recorded': 1})
            self.assertAlmostEqual(data['excerpt_coverage'], 2 / 3)
            self.assertLessEqual(data['excerpt_coverage'], 1)
            self.assertEqual([(run['attempts'], run['added']) for run in data['health']], [(1, 3)])
            empty = client.get('/api/analytics?brand=orbit&days=1').json()
            self.assertEqual((empty['total'], empty['hidden'], empty['repeats'], empty['excerpt_coverage']), (0, 0, 0, 0))
            for field in ('by_platform', 'by_day', 'top_sources', 'matched_in', 'health'):
                self.assertFalse(empty[field], field)
            evidence.assert_ok('EXP-DISC-025', predicate=lambda r: r['proof']['total'] == 0
                               and r['proof']['days'] == 1)

    def test_analytics_date_field_hidden_toggle_and_stories(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')), TestClient(app) as client:
            client.post('/api/topics', json={'name': 'Orbit', 'platforms': ['news', 'vk']}).raise_for_status()
            with closing(sqlite3.connect(Path(folder) / 'topics.db')) as db, db:
                db.execute("INSERT INTO sources(domain,name) VALUES('press.example','Press')")
                rows = [
                    ('orbit', 'https://press.example/a', 'press.example', 'Orbit update', '-2 days', '-2 days'),
                    ('orbit', 'https://press.example/b', 'press.example', 'Orbit update', None, '-2 days'),
                    ('orbit', 'https://press.example/c', 'press.example', 'Orbit old', '-400 days', '-2 days'),
                    ('orbit', 'https://vk.com/wall1_1', 'vk:1', '', '-1 days', '-2 days'),
                    ('orbit', 'https://press.example/d', 'press.example', 'Orbit hidden', None, '-2 days'),
                ]
                for brand, url, domain, title, published, found in rows:
                    db.execute('''INSERT INTO mentions(brand,url,domain,title,published,found_at)
                                  VALUES(?,?,?,?,CASE WHEN ? IS NULL THEN NULL ELSE datetime('now',?) END,
                                         datetime('now',?))''',
                               (brand, url, domain, title, published, published, found))
                db.execute('INSERT INTO hidden_mentions VALUES(?,?)', ('orbit', 'https://press.example/d'))
                db.execute('''INSERT INTO runs(brand,platform,started,finished,added,error)
                              VALUES('orbit','news',unixepoch('now')-100,unixepoch('now')-90,1,NULL)''')
                db.execute('''INSERT INTO runs(brand,platform,started,finished,added,error)
                              VALUES('orbit','news',unixepoch('now')-80,unixepoch('now')-70,0,'timeout')''')
            data = client.get('/api/analytics?brand=orbit&days=30').json()
            self.assertEqual((data['date_field'], data['include_hidden']), ('found', True))
            self.assertEqual((data['total'], data['hidden'], data['stories'], data['repeats'], data['undated']),
                             (5, 1, 4, 1, 2))
            health = data['health'][0]
            self.assertEqual((health['attempts'], health['ok']), (2, 1))
            self.assertIsNotNone(health['last_ok'])
            self.assertLess(health['last_ok'], health['last_finished'])
            visible = client.get('/api/analytics?brand=orbit&days=30&include_hidden=false').json()
            self.assertEqual((visible['include_hidden'], visible['total'], visible['hidden'], visible['stories'],
                              visible['repeats']), (False, 4, 1, 3, 1))
            published = client.get('/api/analytics?brand=orbit&days=30&date_field=published').json()
            self.assertEqual((published['date_field'], published['total'], published['hidden'],
                              published['stories'], published['undated']), ('published', 2, 0, 2, 2))
            self.assertEqual(client.get('/api/analytics?brand=orbit&date_field=bad').status_code, 422)

    def test_workspace_filters_by_day_date_field_and_match_location(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')), TestClient(app) as client:
            client.post('/api/topics', json={'name': 'Orbit', 'platforms': ['news']}).raise_for_status()
            with closing(sqlite3.connect(Path(folder) / 'topics.db')) as db, db:
                db.execute("INSERT INTO sources(domain,name) VALUES('press.example','Press')")
                db.executemany('''INSERT INTO mentions(brand,url,domain,title,published,found_at)
                                  VALUES(?,?,?,?,?,?)''', [
                    ('orbit', 'https://press.example/a', 'press.example', 'Orbit A',
                     '2026-01-02 10:00:00', '2026-01-05 10:00:00'),
                    ('orbit', 'https://press.example/b', 'press.example', 'Orbit B',
                     '2026-01-03 10:00:00', '2026-01-05 11:00:00'),
                    ('orbit', 'https://press.example/c', 'press.example', 'Orbit C',
                     None, '2026-01-06 10:00:00'),
                ])
                db.executemany('INSERT INTO news_excerpts VALUES(?,?,?,?)', [
                    ('orbit', 'https://press.example/a', 'body', 'Orbit A excerpt'),
                    ('orbit', 'https://press.example/c', 'page', 'Orbit C excerpt'),
                ])
            def urls(**query):
                response = client.get('/api/workspace', params={'brand': 'orbit', **query})
                self.assertEqual(response.status_code, 200, response.text)
                return {item['url'] for item in response.json()['mentions']}
            self.assertEqual(len(urls()), 3)
            self.assertEqual(urls(day='2026-01-05'), {'https://press.example/a', 'https://press.example/b'})
            self.assertEqual(urls(day='2026-01-03', date_field='published'), {'https://press.example/b'})
            self.assertEqual(urls(day='2026-01-05', date_field='published'), set())
            self.assertEqual(urls(matched_in='body'), {'https://press.example/a'})
            self.assertEqual(urls(matched_in='page'), {'https://press.example/c'})
            self.assertEqual(urls(matched_in='not_recorded'), {'https://press.example/b'})
            self.assertEqual(client.get('/api/workspace', params={
                'brand': 'orbit', 'day': '05.01.2026'}).status_code, 422)
            self.assertEqual(client.get('/api/workspace', params={
                'brand': 'orbit', 'date_field': 'bad'}).status_code, 422)

    def test_all_six_platforms_create_and_edit(self):
        attach(logging.getLogger('topics'), expectation='EXP-DISC-026', anchor='src/api.py#edit_topic')
        platforms = ['news', 'youtube', 'vk', 'telegram', 'dzen', 'yandex']
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, \
                patch('src.api.run_due'), TestClient(app) as client, closing(sqlite3.connect(path)) as db:
            created = client.post('/api/topics', json={'name': 'Orbit', 'platforms': platforms})
            self.assertEqual(created.status_code, 201, created.text)
            self.assertEqual(set(created.json()['platforms']), set(platforms))
            self.assertEqual(client.post('/api/topics', json={'name': 'Empty', 'platforms': []}).status_code, 422)
            with db:
                db.executemany("UPDATE jobs SET due=?, cursor=? WHERE brand='orbit' AND platform=?",
                               [(1000 + index, f'cursor-{platform}', platform) for index, platform in enumerate(platforms)])
            before = db.execute("SELECT platform,due,cursor FROM jobs WHERE brand='orbit' ORDER BY platform").fetchall()
            settings = {'platforms': platforms, 'minutes': 30, 'aliases': ['Orbital'], 'exclusions': ['Jobs']}
            updated = client.put('/api/topics?brand=orbit', json=settings)
            self.assertEqual(updated.status_code, 200, updated.text)
            self.assertEqual(set(updated.json()['platforms']), set(platforms))
            self.assertEqual((updated.json()['aliases'], updated.json()['exclusions']), (['Orbital'], ['jobs']))
            self.assertEqual(db.execute("SELECT platform,due,cursor FROM jobs WHERE brand='orbit' ORDER BY platform").fetchall(), before)
            self.assertEqual(client.put('/api/topics?brand=orbit', json={**settings, 'platforms': []}).status_code, 422)
            self.assertEqual(db.execute("SELECT platform,due,cursor FROM jobs WHERE brand='orbit' ORDER BY platform").fetchall(), before)
            evidence.assert_ok('EXP-DISC-026', predicate=lambda r: r['proof']['platforms'] == 6)

    def test_topic_settings(self):
        attach(logging.getLogger('topics'), expectation='EXP-DISC-026', anchor='src/api.py#edit_topic')
        with tempfile.TemporaryDirectory() as folder, \
                patch('src.api.DATABASE', str(Path(folder) / 'topics.db')) as path, TestClient(app) as client:
            client.post('/api/topics', json={'name': 'Орбит', 'platforms': ['news', 'vk'], 'minutes': 60}).raise_for_status()
            client.post('/api/topics', json={'name': 'Другой'}).raise_for_status()
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("UPDATE jobs SET due=1234, cursor='press.example' WHERE brand='орбит' AND platform='news'")
            edit = '/api/topics?brand=орбит'
            topic = next(t for t in client.get('/api/topics').json() if t['brand'] == 'орбит')
            self.assertEqual((topic['aliases'], topic['exclusions'], topic['platforms'], topic['minutes'], topic['enabled']),
                             ([], [], ['news', 'vk'], 60, True))
            self.assertEqual(client.put(edit, json={'platforms': []}).status_code, 422)
            unknown = {'platforms': ['news'], 'minutes': 60}
            self.assertEqual(client.put('/api/topics?brand=missing', json=unknown).status_code, 404)
            updated = client.put(edit, json={'aliases': ['Orbit'], 'exclusions': ['Вакансия'], 'platforms': ['news', 'yandex'],
                                             'minutes': 30, 'enabled': False}).json()
            self.assertEqual((updated['aliases'], updated['exclusions']), (['Orbit'], ['вакансия']))
            self.assertEqual((updated['platforms'], updated['minutes'], updated['enabled']), (['news', 'yandex'], 30, False))
            self.assertEqual(client.post('/api/runs?brand=орбит').status_code, 409)
            with closing(sqlite3.connect(path)) as db:
                jobs = dict(db.execute("SELECT platform, due FROM jobs WHERE brand='орбит'"))
            self.assertEqual(jobs, {'news': 1234, 'yandex': 0})
            resumed = client.put(edit, json={'aliases': [], 'exclusions': [], 'platforms': ['news'], 'minutes': 30,
                                             'enabled': True}).json()
            self.assertTrue(resumed['enabled'])
            with patch('src.api._run_topic'):
                self.assertEqual(client.post('/api/runs?brand=орбит').status_code, 202)
            other = next(t for t in client.get('/api/topics').json() if t['brand'] == 'другой')
            self.assertEqual((other['platforms'], other['minutes'], other['enabled']), (['news'], 60, True))
            evidence.assert_ok('EXP-DISC-026', predicate=lambda r: r['proof']['enabled'] is True)
