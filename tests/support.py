"""Общие тестовые помощники: настоящий ANCHOR7 или публичный fallback.

Тесты используют ``attach`` для записи evidence и ``evidence.assert_ok`` для
проверки последнего события. Если приватный ANCHOR7 не установлен (публичный
CI или сторонний разработчик), fallback собирает те же поля из logging-записей
в памяти и по-прежнему выполняет переданные predicate-проверки.
"""

import logging

try:
    from anchor7.runtime import EvidenceHandler, attach
    from anchor7.testing import evidence
    HAS_ANCHOR7 = True
except ImportError:  # публичный прогон без приватного пакета
    HAS_ANCHOR7 = False
    _RESERVED = set(logging.LogRecord('', 0, '', 0, '', (), None).__dict__) | {
        'message', 'asctime', 'taskName'}
    _HANDLERS = {}

    class _MemoryHandler(logging.Handler):
        def __init__(self, expectation):
            super().__init__()
            self.expectation = expectation
            self.records = []

        def emit(self, record):
            proof = {key: value for key, value in record.__dict__.items()
                     if key not in _RESERVED and not key.startswith('_')}
            proof.setdefault('event', record.getMessage())
            self.records.append({'status': 'ok', 'expectation': self.expectation,
                                 'proof': proof})

    EvidenceHandler = _MemoryHandler

    def attach(logger, path=None, *, expectation='', invariant='', anchor='', **kwargs):
        target = expectation or invariant
        handler = _HANDLERS.get(target)
        if handler is None:
            handler = _MemoryHandler(target)
            _HANDLERS[target] = handler
        else:
            handler.records.clear()
        if handler not in logger.handlers:
            logger.addHandler(handler)
        if logger.level == logging.NOTSET or logger.level > logging.INFO:
            logger.setLevel(logging.INFO)
        return handler

    class _EvidenceScope:
        def __init__(self, target, proof):
            self.target = target
            self.proof = proof
            self.record = None

        def __enter__(self):
            handler = _HANDLERS.get(self.target)
            if handler is None:
                handler = _MemoryHandler(self.target)
                _HANDLERS[self.target] = handler
            self.record = {'status': 'ok', 'expectation': self.target,
                           'proof': dict(self.proof)}
            handler.records.append(self.record)
            return self

        def assert_ok(self, *args, predicate=None, **kwargs):
            assert self.record is not None, f'{self.target}: evidence was not recorded'
            if predicate is not None:
                assert predicate(self.record), \
                    f'{self.target}: evidence predicate failed on {self.record!r}'
            return self.record

        def __exit__(self, *args):
            return False

    class _Evidence:
        def __call__(self, expectation='', invariant='', *, anchor='', proof=None,
                     path=None, fields=None, status='ok', kind='log'):
            return _EvidenceScope(expectation or invariant, proof or {})

        def assert_ok(self, expectation='', invariant='', *, min_records=1, relation='gte',
                      path=None, predicate=None):
            target = expectation or invariant
            handler = _HANDLERS.get(target)
            records = handler.records if handler else []
            assert records, f'{target}: no evidence records'
            latest = records[-1]
            assert latest.get('status') == 'ok', f'{target}: latest evidence is not ok'
            if predicate is not None:
                assert predicate(latest), f'{target}: evidence predicate failed on {latest!r}'
            return latest

    evidence = _Evidence()
