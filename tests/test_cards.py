import logging
import sqlite3
import unittest

from anchor7.runtime import attach
from src.cards import (COLUMNS, delete_card, detect_duplicates, export_cards,
                       import_cards, init_cards, list_cards, save_card)


class CardsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init_cards(self.db)
        attach(logging.getLogger('cards'), expectation='EXP-DISC-035',
               anchor='src/cards.py#save_card')

    def card(self, brand='Орбита', **values):
        return save_card(self.db, brand, values)

    def test_create_list_update_delete(self):
        card = self.card(name='Орбита', address='Ленина 1', phone='+7 900 000-00-00',
                         platform='yandex', platform_id='42')
        self.assertIsInstance(card['id'], int)
        self.assertEqual((card['brand'], card['status']), ('Орбита', 'active'))
        self.assertEqual(list_cards(self.db, 'Орбита'), [card])

        updated = save_card(self.db, 'Орбита', {'id': card['id'], 'name': 'Орбита-2',
                                                'status': 'paused', 'rating': 4.5})
        self.assertEqual(updated['id'], card['id'])
        self.assertEqual((updated['name'], updated['status'], updated['rating']),
                         ('Орбита-2', 'paused', 4.5))
        self.assertEqual(updated['phone'], '+7 900 000-00-00')

        with self.assertRaises(ValueError):
            save_card(self.db, 'Орбита', {'id': card['id'], 'status': 'unknown'})
        self.assertEqual(list_cards(self.db, 'Орбита')[0]['status'], 'paused')

        self.assertTrue(delete_card(self.db, 'Орбита', card['id']))
        self.assertFalse(delete_card(self.db, 'Орбита', card['id']))
        self.assertEqual(list_cards(self.db, 'Орбита'), [])

    def test_filters_query_and_status(self):
        first = self.card(name='Орбита', address='ул. Ленина 1', phone='+7 900 111-22-33',
                          website='https://orbit.example', status='active')
        second = self.card(name='Спутник', address='Мира 2', phone='+7 900 444-55-66',
                           website='https://sputnik.example', status='paused')
        third = self.card(name='Орбита-Юг', address='Ленина 9', phone='+7 900 777-88-99')

        self.assertEqual([c['id'] for c in list_cards(self.db, 'Орбита', query='ОРБИТА')],
                         [first['id'], third['id']])
        self.assertEqual([c['id'] for c in list_cards(self.db, 'Орбита', query='ленина')],
                         [first['id'], third['id']])
        self.assertEqual([c['id'] for c in list_cards(self.db, 'Орбита', query='111')],
                         [first['id']])
        self.assertEqual([c['id'] for c in list_cards(self.db, 'Орбита', query='SPUTNIK')],
                         [second['id']])
        self.assertEqual([c['id'] for c in list_cards(self.db, 'Орбита', status='paused')],
                         [second['id']])
        self.assertEqual([c['id'] for c in list_cards(self.db, 'Орбита', query='орбита',
                                                     status='active')], [first['id'], third['id']])
        self.assertEqual(list_cards(self.db, 'Другая'), [])

    def test_topics_are_isolated(self):
        own = self.card('Орбита', name='Своя')
        foreign = self.card('Другая', name='Чужая')

        self.assertEqual([c['id'] for c in list_cards(self.db, 'Орбита')], [own['id']])
        self.assertFalse(delete_card(self.db, 'Орбита', foreign['id']))
        with self.assertRaises(ValueError):
            save_card(self.db, 'Орбита', {'id': foreign['id'], 'name': 'Захват'})
        self.assertEqual([c['name'] for c in list_cards(self.db, 'Другая')], ['Чужая'])

    def test_detect_duplicates_by_phone_and_address(self):
        phone_a = self.card(name='A', phone='+7 (900) 123-45-67', address='Ленина 1')
        phone_b = self.card(name='B', phone='7-900-123-45-67', address='Мира 2')
        address_a = self.card(name='C', phone='+7 900 000-00-01', address='Пушкина 5 кв 1')
        address_b = self.card(name='D', phone='+7 900 000-00-02', address=' пушкина  5  КВ 1 ')
        self.card(name='E', phone='+7 900 000-00-03', address='Гагарина 7')
        self.card('Другая', name='F', phone='+7 (900) 123-45-67')

        pairs = detect_duplicates(self.db, 'Орбита')
        self.assertEqual([(p['left']['id'], p['right']['id'], p['reason']) for p in pairs],
                         [(phone_a['id'], phone_b['id'], 'phone'),
                          (address_a['id'], address_b['id'], 'address')])

    def test_csv_export_import_round_trip(self):
        self.card(name='Орбита', address='Ленина 1', phone='+7 900 111-22-33',
                  website='https://orbit.example', platform='yandex', platform_id='1',
                  status='active', rating=4.5, reviews=10, checked=123,
                  note='магазин; основной')
        self.card(name='Орбита-2', address='Мира 2', platform='vk', platform_id='2',
                  status='paused', note='кавычка " и перенос\nстроки')
        rows = list_cards(self.db, 'Орбита')
        text = export_cards(rows)
        self.assertTrue(text.startswith('id;brand;name;'))

        self.assertEqual(import_cards(self.db, 'Другая', text),
                         {'added': 2, 'updated': 0, 'skipped': 0})
        imported = list_cards(self.db, 'Другая')
        for source, target in zip(rows, imported):
            self.assertEqual({key: target[key] for key in COLUMNS if key not in ('id', 'brand')},
                             {key: source[key] for key in COLUMNS if key not in ('id', 'brand')})

        self.assertEqual(import_cards(self.db, 'Другая', text),
                         {'added': 0, 'updated': 2, 'skipped': 0})
        self.assertEqual(len(list_cards(self.db, 'Другая')), 2)
        self.assertEqual(len(list_cards(self.db, 'Орбита')), 2)

    def test_import_skips_broken_rows(self):
        empty = [''] * len(COLUMNS)
        good = ['', 'Орбита', 'Хорошая', '', '', '', 'yandex', '1', 'active', '', '', '', '']
        bad_status = ['', 'Орбита', 'Плохой статус', '', '', '', 'yandex', '2', 'broken',
                      '', '', '', '']
        bad_reviews = ['', 'Орбита', 'Плохие отзывы', '', '', '', 'yandex', '3', 'active',
                       '', 'много', '', '']
        extra = ['', 'Орбита', 'Лишняя колонка', '', '', '', 'yandex', '4', 'active',
                 '', '', '', '', 'лишнее']
        lines = [';'.join(COLUMNS)] + [';'.join(row) for row in (good, bad_status, bad_reviews,
                                                               extra, empty)]

        self.assertEqual(import_cards(self.db, 'Орбита', '\n'.join(lines)),
                         {'added': 1, 'updated': 0, 'skipped': 4})
        self.assertEqual([c['name'] for c in list_cards(self.db, 'Орбита')], ['Хорошая'])

    def test_mutations_log_cards_changed(self):
        with self.assertLogs('cards', level='INFO') as captured:
            card = self.card(name='A', phone='+7 900 000-00-00')
        record = captured.records[-1]
        self.assertEqual(record.getMessage(), 'cards.changed')
        self.assertEqual((record.action, record.rows, record.duplicates), ('save', 1, 0))

        with self.assertLogs('cards', level='INFO') as captured:
            self.card(name='B', phone='+7 900 000-00-00')
        self.assertEqual(captured.records[-1].duplicates, 1)

        with self.assertLogs('cards', level='INFO') as captured:
            self.assertTrue(delete_card(self.db, 'Орбита', card['id']))
        self.assertEqual((captured.records[-1].action, captured.records[-1].rows), ('delete', 1))

        with self.assertLogs('cards', level='INFO') as captured:
            import_cards(self.db, 'Орбита', export_cards(list_cards(self.db, 'Орбита')))
        self.assertEqual(captured.records[-1].action, 'import')


if __name__ == '__main__':
    unittest.main()
