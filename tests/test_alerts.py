import logging
import os
import sqlite3
import unittest
from unittest.mock import patch

from anchor7.runtime import attach
from src.alerts import (delete_rule, deliver, evaluate, init_alerts, list_rules,
                        save_rule, telegram_transport)


class AlertsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init_alerts(self.db)
        attach(logging.getLogger('alerts'), expectation='EXP-DISC-038',
               anchor='src/alerts.py#deliver')

    def _rule(self, brand='Орбита', **data):
        return save_rule(self.db, brand, {'kind': 'new_mention', 'destination': 'chat-1', **data})

    def _outbox(self):
        return self.db.execute('SELECT text, status, attempts, response FROM alert_outbox ORDER BY id').fetchall()

    def test_rule_saved_listed_updated_and_deleted(self):
        rule = self._rule(kind='keyword', value='Orbit')
        self.assertEqual((rule['brand'], rule['kind'], rule['value'], rule['channel'], rule['enabled']),
                         ('орбита', 'keyword', 'Orbit', 'telegram', True))
        self.assertEqual([row['id'] for row in list_rules(self.db, 'Орбита')], [rule['id']])

        updated = save_rule(self.db, 'Орбита', {'id': rule['id'], 'kind': 'negative',
                                               'destination': 'chat-2', 'enabled': False})
        self.assertEqual((updated['id'], updated['kind'], updated['destination'], updated['enabled']),
                         (rule['id'], 'negative', 'chat-2', False))
        self.assertEqual(len(list_rules(self.db, 'орбита')), 1)

        with self.assertRaises(ValueError):
            save_rule(self.db, 'Другая', {'id': rule['id'], 'kind': 'new_mention',
                                          'destination': 'chat-3'})
        self.assertEqual(list_rules(self.db, 'орбита')[0], updated)

        self.assertTrue(delete_rule(self.db, 'Орбита', rule['id']))
        self.assertEqual(list_rules(self.db, 'орбита'), [])
        self.assertFalse(delete_rule(self.db, 'Орбита', rule['id']))

    def test_rule_validation(self):
        for data in ({'kind': 'unknown', 'destination': 'chat'},
                     {'kind': 'new_mention'},
                     {'kind': 'new_mention', 'destination': 'chat', 'channel': 'email'},
                     {'kind': 'new_mention', 'destination': 'chat', 'enabled': 1}):
            with self.assertRaises(ValueError):
                save_rule(self.db, 'Орбита', data)
        self.assertEqual(list_rules(self.db, 'орбита'), [])

    def test_disabled_rule_adds_nothing(self):
        self._rule(enabled=False)
        added = evaluate(self.db, 'Орбита', [{'kind': 'new_mention', 'text': 'Новый отзыв', 'key': 'm1'}])
        self.assertEqual(added, 0)
        self.assertEqual(self._outbox(), [])

    def test_other_topic_rule_adds_nothing(self):
        self._rule(brand='Орбита')
        added = evaluate(self.db, 'Другая', [{'kind': 'new_mention', 'text': 'Новый отзыв', 'key': 'm1'}])
        self.assertEqual(added, 0)
        self.assertEqual(self._outbox(), [])

    def test_evaluate_deduplicates_events(self):
        rule = self._rule()
        events = [{'kind': 'new_mention', 'text': 'Упоминание', 'key': 'url-1'}]
        self.assertEqual(evaluate(self.db, 'Орбита', events), 1)
        self.assertEqual(evaluate(self.db, 'Орбита', events), 0)
        event_key, rule_id = self.db.execute('SELECT event_key, rule_id FROM alert_outbox').fetchone()
        self.assertEqual(rule_id, rule['id'])
        for part in ('орбита', str(rule['id']), 'url-1'):
            self.assertIn(part, event_key)

    def test_keyword_rule_matches_its_value(self):
        self._rule(kind='keyword', value='Orbit')
        self.assertEqual(evaluate(self.db, 'Орбита', [{'kind': 'keyword', 'text': 'Новый Orbit', 'key': 'k1'}]), 1)
        self.assertEqual(evaluate(self.db, 'Орбита', [{'kind': 'keyword', 'text': 'Другое', 'key': 'k2'}]), 0)

    def test_deliver_sends_pending_and_marks_sent(self):
        self._rule()
        evaluate(self.db, 'Орбита', [{'kind': 'new_mention', 'text': 'Упоминание', 'key': 'm1'}])
        calls = []

        def transport(destination, text):
            calls.append((destination, text))
            return 'ok'

        self.assertEqual(deliver(self.db, transport), {'sent': 1, 'failed': 0, 'skipped': 0})
        self.assertEqual(calls, [('chat-1', 'Упоминание')])
        self.assertEqual(self._outbox(), [('Упоминание', 'sent', 1, 'ok')])

    def test_transport_failure_is_recorded(self):
        self._rule()
        evaluate(self.db, 'Орбита', [{'kind': 'new_mention', 'text': 'Упоминание', 'key': 'm1'}])

        def broken(destination, text):
            raise RuntimeError('telegram недоступен')

        self.assertEqual(deliver(self.db, broken), {'sent': 0, 'failed': 1, 'skipped': 0})
        text, status, attempts, response = self._outbox()[0]
        self.assertEqual((text, status, attempts), ('Упоминание', 'failed', 1))
        self.assertIn('telegram недоступен', response)

    def test_deliver_brand_touches_only_its_topic(self):
        for brand, chat in (('Орбита', 'chat-a'), ('Другая', 'chat-b')):
            self._rule(brand=brand, destination=chat)
            evaluate(self.db, brand, [{'kind': 'new_mention', 'text': brand, 'key': 'm1'}])
        calls = []

        def transport(destination, text):
            calls.append((destination, text))
            return 'ok'

        self.assertEqual(deliver(self.db, transport, brand='орбита'),
                         {'sent': 1, 'failed': 0, 'skipped': 0})
        self.assertEqual(calls, [('chat-a', 'Орбита')])
        self.assertEqual(dict(self.db.execute('SELECT text, status FROM alert_outbox').fetchall()),
                         {'Орбита': 'sent', 'Другая': 'pending'})

    def test_disabled_pending_rule_is_skipped(self):
        rule = self._rule()
        evaluate(self.db, 'Орбита', [{'kind': 'new_mention', 'text': 'Упоминание', 'key': 'm1'}])
        save_rule(self.db, 'Орбита', {'id': rule['id'], 'kind': 'new_mention',
                                      'destination': 'chat-1', 'enabled': False})
        self.assertEqual(deliver(self.db, lambda destination, text: 'ok'),
                         {'sent': 0, 'failed': 0, 'skipped': 1})
        self.assertEqual(self._outbox()[0][1], 'pending')

    def test_delivery_is_logged(self):
        self._rule()
        evaluate(self.db, 'Орбита', [{'kind': 'new_mention', 'text': 'Упоминание', 'key': 'm1'}])
        with self.assertLogs('alerts', level='INFO') as logs:
            deliver(self.db, lambda destination, text: 'ok')
        record = logs.records[0]
        self.assertEqual(record.getMessage(), 'alerts.delivered')
        self.assertEqual((record.sent, record.failed, record.skipped), (1, 0, 0))

    def test_telegram_transport_needs_token_before_network(self):
        with patch.dict(os.environ, {'TELEGRAM_BOT_TOKEN': ''}):
            with self.assertRaises(ValueError):
                telegram_transport('chat-1', 'Упоминание')


if __name__ == '__main__':
    unittest.main()
