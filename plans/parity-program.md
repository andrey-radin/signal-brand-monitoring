# Signal Parity Program

Цель: довести «Сигнал» до функционального паритета с рынком мониторинга брендов,
отзывов и локального присутствия — в локальном, приватном, single-user варианте.

## Позиционирование и ограничения

- Local-first: SQLite, FastAPI, Nuxt, без обязательного облака.
- Только публичные источники; никакого обхода капчи и защит.
- Внешняя площадка работает в двух режимах: offline fixture для тестов и live
  только при явно заданном ключе/разрешении.
- Честные даты, периоды и ошибки: не выдавать оценку за измерение.
- ANCHOR7: каждое новое поведение = REQ + EXP + INV в заголовке модуля +
  regression evidence + verdict в review.
- Один шаг = один PR-размер и один владелец файлов. Общие файлы
  (`src/api.py`, `web/app/app.vue`, `web/app/style.css`, `anchor/*.xml`)
  редактирует только интегратор (я), чтобы агенты не конфликтовали.

## Целевая информационная архитектура

```
Обзор            dashboard: сегодня/неделя, площадки, ошибки, новые упоминания
Входящие         единая лента: фильтры, saved views, теги, статусы, заметки
Отзывы           отзывы по площадкам: Яндекс, 2ГИС, Avito; ответы/черновики
Карточки         компании и филиалы: адреса, телефоны, ссылки, рейтинги, дубли
Источники        издания, площадки, покрытие, пауза, добавление
Аналитика        период, тональность, аспекты, площадки, источники, сравнение тем
Отчёты           CSV/JSON/HTML, шаблоны, регулярная выгрузка
Настройки        темы, расписание, оповещения, интеграции, данные
```

Тема выбирается в шапке (селектор), а не занимает левую колонку.
Левая колонка — разделы + сохранённые представления.

## Дизайн-направление

- «Аналитическая консоль, а не лендинг»: плотная, спокойная, сканируемая.
- Три уровня иерархии: объект (тема/карточка) → поток → срез.
- Действия прикреплены к записи: скрыть, тег, статус, ответ, открыть источник.
- Палитра: нейтральная база + один брендовый акцент + семантические
  positive/neutral/negative + тона площадок. Не одна зелёная гамма.
- Табличные числа: tabular-nums, выравнивание по правому краю.
- Плотность: компактный режим по умолчанию для списков, воздушный для форм.
- Мобильный: контент в первом экране, второстепенные панели сворачиваются,
  горизонтальные полосы скроллятся локально и не расширяют документ.

## Команда и роли

- Интегратор (я): архитектура, общие файлы, ANCHOR7, приёмка, ревью.
- Агент-домен: один модуль + его тесты, только свои файлы.
- Агент-ревьюер: независимый UX/a11y/код-ревью без правок.
- Агент-документатор: документация и acceptance-отчёт (в отдельной волне).

---

## Статус на 2026-12-17

- Wave 0: done (`REQ-DISC-034…038`, tools, токены).
- Wave 1: done. P10 sentiment, P11 cards, P12 2GIS, P13 Avito, P14 alerts —
  все модули и тесты зелёные (49 новых тестов, всего 110).
- Интеграция Wave 2 (частично): API + UI для тональности, карточек и
  оповещений; 2ГИС и Avito подключены в `monitor` и доступны как площадки;
  в ленте есть фильтр тональности, бейджи и аспекты.
- Wave 2: реализованы P21 shell, P26 сравнение выбранной группы,
  P27 saved views/URL-state, P28 сводка по всем проектам, ручные HTML/JSON
  отчёты из P29, статусы/теги/заметки и фильтры из P30.
  Требования и наблюдаемые критерии: REQ/EXP-DISC-041…046.
- Сводка проверена на портфеле из более 100 искусственных проектов:
  поиск, фильтры внимания, переход в проект. В сравнении выбираются до шести
  проектов; выбранная группа хранится в URL, включая намеренно пустую.
- Браузерные проверки свежей сборки: 375/768/1440 px без переполнения,
  первая запись на mobile начинается на 712 px, навигация остаётся одной
  прокручиваемой строкой; reload, Back/Forward, saved views и triage проходят.
  Актуальное описание продукта и операций: `README.md`, `docs/operations.md`.
- Остаток Wave 2 закрыт 2026-12-18: P23 отдельный экран отзывов, P29 регулярная локальная выгрузка отчётов через планировщик, P30 черновики ответов на упоминания. Требования: REQ/EXP-DISC-060…062, INV-DISC-064…066. Доставка отчётов и публикация ответов на площадках остаются вне объёма.
- Приёмка Wave 1: regression `run-20261216T214907-ae0522af416a5a75414e7698`,
  smoke ок, strict accept exit 0, candidate
  `449b8ac7ca902fe54d826bfada986cf02991a7a1d1b229850429e932f2ff0833`,
  review `d5f1b6f7c02163169462ad691b03646714a060f00d25901cc484211c4a8e60e2`.
- Platform parity P0 (2026-12-17): добавлен честный каталог источников
  (`sources.py`: соцсети, мессенджеры, видео, отзывы, локальные площадки,
  маркетплейсы и глобальный хвост с режимами доступа и статусами
  connected/planned), совместимая миграция записей v2 (`records.py`:
  native_id, kind, author, body, media, metrics, rating, reply, deleted,
  source_method, provenance) и хранилище отдельных браузерных профилей
  (`browser_profiles.py`: metadata-only, состояния missing/needs_login/ready/
  expired/blocked, запуск только готового профиля через инжектируемый starter).
  Требования: REQ/EXP-DISC-047…049, INV-DISC-050…052. Тесты:
  `tests/test_sources.py`, `tests/test_records.py`, `tests/test_browser_profiles.py`.
- Platform parity P1 (частично, 2026-12-17): установлен Playwright 1.66.0
  (requirements-browser.txt, автовыбор Chrome/Edge/Chromium, явный
  `SIGNAL_BROWSER_CHANNEL`), добавлены CLI `python -m src.browser_profiles
  status|login|clear` и раздел UI «Подключения» с локальным API списка,
  входа через видимое окно и подтверждаемого удаления профиля. Требования:
  REQ/EXP-DISC-050…051, INV-DISC-053…055. Добавлен публичный коннектор
  Rutube (`src/rutube.py`, `tests/test_rutube.py`, `tests/rutube.json`):
  видео и комментарии без входа, метаданные v2 и provenance, дедуп, лимиты
  страниц, явные ошибки блокировки. Требование: REQ/EXP-DISC-052, INV-DISC-056.
- Platform parity P1 (next): VK полный API/браузерный fallback, Telegram
  каналы/комментарии, Дзен поиск статей/видео, OK/TenChat/MAX через профиль,
  затем Яндекс/2ГИС/Google Maps/Flamp/Zoon/Yell/Отзовик/IRecommend/
  Avito-отзывы. Автоматическое включение Rutube в пакет по умолчанию и
  подключение профилей к сборщику — следующий шаг после проверки коннектора.

# Волны

## Wave 0 — Foundations (serial, integrator)

| ID | Шаг | Файлы | Выход |
|---|---|---|---|
| P00 | Реестр требований 034–038 | `anchor/codes.xml`, `anchor/expectations.xml` | REQ/EXP для первой волны |
| P01 | Контракт модулей | `plans/parity-program.md` | владение файлами и интерфейсы |
| P02 | Tool contracts | `anchor/tools.xml` | tools для новых модулей |
| P03 | Дизайн-токены и shell-контракт | `web/app/style.css` | палитра, плотность, брейкпоинты |

## Wave 1 — Independent domain modules (parallel, 5 agents)

Каждый агент создаёт только свои новые файлы. Общие файлы не трогает.
Каждый модуль пишет свой лог через `logging`, чтобы ANCHOR7 получил evidence.
После каждого агента: `python -m unittest tests.test_<module> -v`.

| ID | Модуль | Файлы | Зависит | Владелец |
|---|---|---|---|---|
| P10 | Sentiment + aspects | `src/sentiment.py`, `tests/test_sentiment.py` | P00 | Agent A |
| P11 | Company cards | `src/cards.py`, `tests/test_cards.py` | P00 | Agent B |
| P12 | 2GIS reviews | `src/twogis.py`, `tests/test_twogis.py`, `tests/twogis.json` | P00 | Agent C |
| P13 | Avito mentions | `src/avito.py`, `tests/test_avito.py`, `tests/avito.html` | P00 | Agent D |
| P14 | Alerts + outbox | `src/alerts.py`, `tests/test_alerts.py` | P00 | Agent E |

### P10 Sentiment and aspects

- Контракт: `analyze(text: str) -> dict` с полями `label`
  (`positive|neutral|negative`), `score` (целое в границах), `aspects`
  (отсортированный список ключей).
- Аспекты v1: `price`, `quality`, `delivery`, `staff`, `assortment`,
  `freshness`, `service`, `taste`.
- Учитывать отрицание (`не`, `ни`, `без`, `нет`) и усилители (`очень`,
  `супер`, `крайне`, `ужасно`).
- `analyze_many(texts)` для пакета; пустой текст → neutral, 0, [].
- Лог: `sentiment.scored` с `label`, `score`, `aspects`.
- Тесты: positive, negative, neutral, negation, intensifier, aspects,
  empty, unicode, детерминизм.
- Приёмка: `python -m unittest tests.test_sentiment -v` зелёный.

### P11 Company cards

- Хранилище на переданном `sqlite3.Connection`, таблицы создаёт сам модуль
  (`init_cards`), `src/schedule.py` не трогать.
- Поля карточки: `id`, `brand`, `name`, `address`, `phone`, `website`,
  `platform`, `platform_id`, `status` (`active|paused|duplicate`), `rating`,
  `reviews`, `checked`, `note`.
- Функции: `init_cards`, `list_cards`, `save_card`, `delete_card`,
  `detect_duplicates`, `export_cards`, `import_cards`.
- Дубли: совпадение нормализованного телефона или адреса в пределах темы.
- CSV: стабильные колонки, кавычки, round-trip.
- Лог: `cards.changed` с `action`, `rows`, `duplicates`.
- Тесты: CRUD, фильтры, изоляция тем, дубли, CSV round-trip, delete.
- Приёмка: `python -m unittest tests.test_cards -v` зелёный.

### P12 2GIS reviews

- Смотреть `src/reviews.py` (Яндекс.Карты) и `tests/test_reviews.py`.
- Ключ: `TWOGIS_KEY`; без ключа и без fixture — явная ошибка
  «Задайте TWOGIS_KEY», не сетевой запрос.
- Fixture: JSON 2GIS-подобного ответа; пагинация с жёстким пределом.
- Домен источника: `2gis:<id>`; URL отзыва уникальный; дедуп через
  `INSERT OR IGNORE`.
- Лог: `twogis.completed` с `organizations`, `scanned`, `new_mentions`,
  `failed`.
- Тесты: fixture, replay=0, пагинация, чужая организация игнорируется,
  нет ключа, ошибка ответа.
- Приёмка: `python -m unittest tests.test_twogis -v` зелёный.

### P13 Avito mentions

- Смотреть `src/vk.py`/`src/telegram.py` по стилю и `tests/test_vk.py`.
- Live-режим только при `AVITO_LIVE=1`; по умолчанию fixture HTML.
- Парсить публичные карточки объявлений: заголовок, URL, дата (если есть).
- Уважать блокировку: капча/403/429 → явная ошибка, без обхода.
- Ограничение частоты и максимальное число страниц.
- Домен источника: `avito:<seller-or-id>`; дедуп по URL.
- Лог: `avito.completed` с `scanned`, `new_mentions`, `failed`.
- Тесты: fixture, excluded term, replay=0, captcha/403, нет live без opt-in.
- Приёмка: `python -m unittest tests.test_avito -v` зелёный.

### P14 Alerts and outbox

- Таблицы создаёт сам модуль (`init_alerts`), `src/schedule.py` не трогать.
- Правило: `brand`, `kind` (`new_mention|keyword|negative|run_error`),
  `value`, `channel` (`telegram`), `destination`, `enabled`.
- Outbox: событие + статус (`pending|sent|failed`) + попытки + ответ.
- `evaluate(db, brand, events)` создаёт записи outbox без дублей.
- `deliver(db, transport)` отправляет pending; транспорт инъектируется.
- Telegram-транспорт: токен из `TELEGRAM_BOT_TOKEN`, без сети в тестах.
- Лог: `alerts.delivered` с `sent`, `failed`, `skipped`.
- Тесты: правило, disabled, другая тема, дедуп, успех, ошибка транспорта.
- Приёмка: `python -m unittest tests.test_alerts -v` зелёный.

## Wave 2 — Integration and UI (after Wave 1)

| ID | Шаг | Файлы | Зависит |
|---|---|---|---|
| P20 | API-эндпоинты: sentiment/cards/2gis/avito/alerts | `src/api.py` | P10–P14 |
| P21 | UI shell: разделы, селектор темы, плотность | `web/app/app.vue`, `web/app/style.css` | P03 |
| P22 | Карточки UI | `web/app/components/Cards.vue` | P20, P21 |
| P23 | Отзывы UI (Яндекс/2ГИС/Avito) | `web/app/components/Reviews.vue` | P20, P21 |
| P24 | Тональность/аспекты в ленте и аналитике | `web/app/app.vue` | P10, P20, P21 |
| P25 | Оповещения UI | `web/app/components/Alerts.vue` | P14, P20, P21 |
| P26 | Сравнение тем / доля голоса | `src/compare.py`, `web/app/components/Compare.vue` | P20, P21 |
| P27 | Saved views + URL state | `web/app/app.vue` | P21 |
| P28 | Обзорный дашборд | `web/app/components/Overview.vue` | P21 |
| P29 | Отчёты HTML/JSON + регулярная выгрузка | `src/reports.py`, UI | P20 |
| P30 | Triage: статусы, теги, заметки, ответы-черновики | `src/triage.py`, UI | P20 |
| P31 | ANCHOR7: tools, maps, regression, smoke, review, accept | `anchor/*`, `tests/workspace-browser.js` | P20–P30 |

## Wave 3 — Hardening and docs

| ID | Шаг | Выход |
|---|---|---|
| P40 | Browser acceptance: 375/768/1440, keyboard, a11y | `tests/workspace-browser.js` |
| P41 | Документация: ключи, запуск, ограничения | `docs/access-keys.md`, `README.md` |
| P42 | Пилот: покрытие, точность, надёжность | `docs/pilot-*.md` |
| P43 | Release rehearsal | `docs/release.md`, новый portable архив |

---

# Протокол приёмки волны

1. `anchor7 doctor`
2. `anchor7 maps --write`
3. `npm.cmd --prefix web run check && npm.cmd --prefix web run build`
4. `anchor7 regression`
5. `anchor7 smoke`
6. `anchor7 --strict check`
7. `anchor7 --strict --format json accept --compact`
8. Обновить review: candidate_id, run, evidence_ref текущих прогонов, verdicts.
9. Повторить accept до exit 0.
10. `anchor7 handoff save default ...` и `resume` до `current`.

# Риски

- Avito/2GIS могут блокировать или требовать ключ → фикстуры + явные ошибки,
  без обхода защит.
- Sentiment без AI будет грубым → честно называть «правила», не «точность»;
  предусмотреть место для будущей модели.
- Новые таблицы в SQLite → только `CREATE TABLE IF NOT EXISTS` из своего
  модуля, миграции совместимы со старыми базами.
- Расширение UI может снова переполнить мобильный экран → измерять
  `documentElement.scrollWidth` на 375/768/1440 в каждом шаге.
- ANCHOR7: не мутировать существующие EXP; новое поведение только через новые
  REQ/EXP/INV.
