import json
import logging
import sqlite3
import unittest
from unittest.mock import patch

from anchor7.runtime import attach
from anchor7.testing import evidence
from src.monitor import monitor
from src.social import collect_public


class PublicTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        attach(logging.getLogger('social'), expectation='EXP-DISC-020', anchor='src/social.py#collect_public')

    @patch.dict('os.environ', {'YOUTUBE_API_KEY': '', 'VK_ACCESS_TOKEN': '', 'TELEGRAM_API_ID': ''})
    def test_public_collection(self):
        owner = {'text': 'Test', 'navigationEndpoint': {'browseEndpoint': {'browseId': 'UC' + 'a' * 22}}}
        video = {'videoId': '01234567890', 'title': {'runs': [{'text': 'Orbit video'}]},
                 'ownerText': {'runs': [owner]}}
        pages = {
            'qegg.example': b'<a href="https://vk.com/td_qegg">VK</a><a href="https://t.me/td_qegg">Telegram</a>',
            'www.youtube.com': json.dumps({'videoRenderer': video}).encode(),
            'vk.com': b'<a class="wcommunity_post_date" href="/wall-61344912_2"></a>'
                      b'<div class="wall_post_text">Other</div>'
                      b'<a class="wcommunity_post_date" href="/wall-15111376_1"></a>'
                      b'<div class="wall_post_text">Orbit<br>launch</div>'
                      b'<a class="wcommunity_post_date" href="/wall-90_1"></a>'
                      b'<div class="wall_post_text">Orbit other</div>',
            't.me': b'<div data-post="retail_ru/42"><div class="tgme_widget_message_text">Orbit</div>'
                    b'<time datetime="2026-12-14T11:00:00+00:00"></time></div>'
                    b'<div data-post="retail_ru/43"><div class="tgme_widget_message_text">Orbit skip</div></div>'
                    b'<div data-post="vcnews/11"><div class="tgme_widget_message_text">Other</div></div>',
        }
        args = self.db, 'Mars', ['Mars', 'Orbit', 'qegg.example'], ['vk', 'telegram', 'youtube']
        with patch('src.social._publisher_request', return_value=b''), \
                patch('src.social._publisher_bytes', side_effect=lambda host, url, size: pages[host]), \
                patch('src.social._archive_rows', return_value=[('https://dzen.ru/news/story/story-1', 'Orbit', 'date')]) as archive:
            for count in (1, 0):
                for platform in args[-1]:
                    self.assertEqual(monitor(*args[:3], [platform], exclusions=('skip',)), (count, {}))
                    evidence.assert_ok('EXP-DISC-020', predicate=lambda r: r['proof']['platform'] == platform
                                       and r['proof']['new_mentions'] == count)
                self.assertEqual(collect_public(self.db, 'mars', 'dzen', ['Orbit'], ('skip',)), '')
                evidence.assert_ok('EXP-DISC-020', predicate=lambda r: r['proof']['platform'] == 'dzen'
                                   and r['proof']['new_mentions'] == count)
            self.assertEqual([call.args[0] for call in archive.call_args_list], [1, 2])
            self.assertEqual(set(self.db.execute('SELECT platform, source FROM social_sources')),
                             {('vk', 'td_qegg'), ('telegram', 'td_qegg')})
            self.assertEqual(dict(self.db.execute('SELECT url,title FROM mentions')), {
                'https://vk.com/wall-15111376_1': 'Orbit launch', 'https://t.me/retail_ru/42': 'Orbit',
                'https://www.youtube.com/watch?v=01234567890': 'Orbit video',
                'https://dzen.ru/news/story/story-1': 'Orbit'})
            pages['www.youtube.com'] = b'<html>unavailable</html>'
            self.assertIn('youtube', monitor(self.db, 'Mars', ['Mars'], ['youtube'])[1])
            evidence.assert_ok('EXP-DISC-020', predicate=lambda r: r['proof']['failed'])
            pages['vk.com'] = pages['vk.com'].replace(b'61344912', b'90').replace(b'15111376_1', b'15111376_2')

            def read(host, url, size):
                if 'gid=61344912' in url:
                    raise OSError('offline')
                return pages[host]

            with patch('src.social._publisher_bytes', side_effect=read), \
                    patch('src.social._publisher_request', return_value=b''):
                added, errors = monitor(self.db, 'Mars', ['Orbit'], ['vk'])
            self.assertEqual(added, 1)
            self.assertIn('61344912', errors['vk'])
