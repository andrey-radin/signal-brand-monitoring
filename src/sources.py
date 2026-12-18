# <anchor7 module="sources" layer="domain" domain="discovery"
#          classifiers="LAYER-DOMAIN, DOMAIN-DISCOVERY" tools="sources.catalog"
#          summary="Describe monitored platforms, honest access modes and default source packages.">
#   <invariant id="INV-DISC-050" requirement="REQ-DISC-047" checks="EXP-DISC-047"
#              accepts="sources, get_source, packages, default_package, configured_package" proof="log" logs="sources.loaded">EXP-DISC-047 The source catalog lists Russian social networks, messengers, video, review and local platforms with honest access modes and connected or planned status, exposes core/reviews/commerce/longtail/global default packages, and keeps planned platforms out of the configured default while every package member exists in the catalog</invariant>
# </anchor7>
"""Каталог площадок, способов доступа и пакетов источников по умолчанию.

Каталог — справочник, а не обещание, что коннектор уже собирает данные:
``connected`` означает наличие коннектора в текущем мониторинге, ``planned`` —
запланированную интеграцию. Способы доступа перечисляют реальные маршруты:
официальный API, публичный веб, отдельный браузерный профиль, платный API или
лицензированный провайдер.
"""

import logging

_LOGGER = logging.getLogger('sources')

# Поля: name, category, packages, access, status, kinds, capabilities, login_url, note.
_SOURCES = {
    'news': {
        'name': 'СМИ', 'category': 'media', 'packages': ['core', 'social'],
        'access': ['rss', 'public_web'], 'status': 'connected',
        'kinds': ['article'], 'capabilities': ['search', 'dates'],
        'login_url': None, 'note': 'Google News RSS, прямые ленты и карты сайтов.',
    },
    'vk': {
        'name': 'ВКонтакте', 'category': 'social', 'packages': ['core', 'social'],
        'access': ['api', 'public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['post', 'comment', 'video'], 'capabilities': ['search', 'comments', 'metrics'],
        'login_url': 'https://vk.com/', 'note': 'Поиск API требует одобренного доступа; публичный виджет ограничен.',
    },
    'telegram': {
        'name': 'Telegram', 'category': 'messenger', 'packages': ['core', 'social'],
        'access': ['api', 'public_web'], 'status': 'connected',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'comments', 'metrics'],
        'login_url': 'https://web.telegram.org/', 'note': 'Пользовательская MTProto-сессия или публичные страницы t.me.',
    },
    'youtube': {
        'name': 'YouTube', 'category': 'video', 'packages': ['core', 'social'],
        'access': ['api', 'public_web'], 'status': 'connected',
        'kinds': ['video', 'comment'], 'capabilities': ['search', 'comments', 'metrics'],
        'login_url': 'https://www.youtube.com/', 'note': 'Data API v3 с дневной квотой; без ключа только заголовки публичного поиска.',
    },
    'dzen': {
        'name': 'Дзен', 'category': 'blog', 'packages': ['core', 'social', 'longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['article', 'video'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://dzen.ru/', 'note': 'Публичный поиск статей и видео через браузер; готовый профиль используется для входа.',
    },
    'ok': {
        'name': 'Одноклассники', 'category': 'social', 'packages': ['core', 'social'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['post', 'comment', 'video'], 'capabilities': ['search', 'comments', 'metrics'],
        'login_url': 'https://ok.ru/', 'note': 'Публичные стены групп читаются через браузер; поиск по контенту требует входа в профиль.',
    },
    'rutube': {
        'name': 'Rutube', 'category': 'video', 'packages': ['core', 'social'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['video', 'comment'], 'capabilities': ['search', 'comments', 'metrics'],
        'login_url': 'https://rutube.ru/', 'note': 'Публичный поиск видео и комментарии через JSON API; вход не требуется.',
    },
    'tenchat': {
        'name': 'TenChat', 'category': 'social', 'packages': ['core', 'social'],
        'access': ['browser_profile'], 'status': 'connected',
        'kinds': ['post', 'story'], 'capabilities': ['search'],
        'login_url': 'https://tenchat.ru/', 'note': 'Поиск работает только через готовый браузерный профиль; без входа явная ошибка.',
    },
    'max': {
        'name': 'MAX', 'category': 'messenger', 'packages': ['core', 'social'],
        'access': ['browser_profile'], 'status': 'planned',
        'kinds': ['post', 'comment', 'channel'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://web.max.ru/', 'note': 'Веб-версия требует входа; отдельный профиль и осторожные лимиты.',
    },
    'yandex': {
        'name': 'Яндекс.Карты', 'category': 'local', 'packages': ['core', 'reviews'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://yandex.ru/maps/', 'note': 'Публичная страница организации; полный inbox ответов — в развитии.',
    },
    '2gis': {
        'name': '2ГИС', 'category': 'local', 'packages': ['core', 'reviews'],
        'access': ['paid_api', 'public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://2gis.ru/', 'note': 'Официальный API требует TWOGIS_KEY; публичные отзывы — по карточке.',
    },
    'google_maps': {
        'name': 'Google Maps', 'category': 'local', 'packages': ['core', 'reviews'],
        'access': ['api', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://www.google.com/maps', 'note': 'Places API отдаёт до пяти отзывов; полный сбор — через профиль или одобренный API.',
    },
    'avito': {
        'name': 'Avito', 'category': 'reviews', 'packages': ['core', 'reviews', 'commerce'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['listing', 'review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://www.avito.ru/', 'note': 'Сейчас собираются объявления; отзывы продавца — отдельный маршрут.',
    },
    'otzovik': {
        'name': 'Отзовик', 'category': 'reviews', 'packages': ['core', 'reviews'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['review'], 'capabilities': ['search', 'rating'],
        'login_url': 'https://otzovik.com/', 'note': 'Публичный поиск товаров и отзывов через браузер; вход не требуется для чтения.',
    },
    'irecommend': {
        'name': 'IRecommend', 'category': 'reviews', 'packages': ['core', 'reviews'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['review'], 'capabilities': ['search', 'rating'],
        'login_url': 'https://www.irecommend.ru/', 'note': 'Публичный поиск отзывов через браузер; анонсы отзывов сохраняются из выдачи.',
    },
    'flamp': {
        'name': 'Flamp', 'category': 'local', 'packages': ['core', 'reviews'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://flamp.ru/', 'note': 'Локальные отзывы и рейтинги; нужен коннектор.',
    },
    'zoon': {
        'name': 'Zoon', 'category': 'local', 'packages': ['core', 'reviews'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://zoon.ru/', 'note': 'Локальные организации и отзывы; нужен коннектор.',
    },
    'yell': {
        'name': 'Yell', 'category': 'local', 'packages': ['core', 'reviews'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['review'], 'capabilities': ['search', 'rating'],
        'login_url': 'https://www.yell.ru/', 'note': 'Публичный поиск компаний и отзывов через браузер; город задаётся YELL_CITY.',
    },
    'yandex_uslugi': {
        'name': 'Яндекс Услуги', 'category': 'local', 'packages': ['reviews'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://uslugi.yandex.ru/', 'note': 'Отзывы исполнителей и компаний; нужен коннектор.',
    },
    'yandex_business': {
        'name': 'Яндекс Бизнес', 'category': 'local', 'packages': ['reviews'],
        'access': ['browser_profile'], 'status': 'connected',
        'kinds': ['review'], 'capabilities': ['rating', 'replies'],
        'login_url': 'https://business.yandex.ru/sprav/', 'note': 'Inbox отзывов и публикация ответов через готовый браузерный профиль; без входа явная ошибка.',
    },
    'tbank': {
        'name': 'Т-Банк Отзывы', 'category': 'reviews', 'packages': ['reviews', 'vertical'],
        'access': ['browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://www.tbank.ru/', 'note': 'Финансовые отзывы; нужен профиль и проверка публичных страниц.',
    },
    'prodoctorov': {
        'name': 'ПроДокторов', 'category': 'reviews', 'packages': ['reviews', 'vertical'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://prodoctorov.ru/', 'note': 'Медицинские отзывы; подключать для клиник.',
    },
    'napopravku': {
        'name': 'НаПоправку', 'category': 'reviews', 'packages': ['reviews', 'vertical'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://napopravku.ru/', 'note': 'Медицинские отзывы; подключать для клиник.',
    },
    'sberhealth': {
        'name': 'СберЗдоровье', 'category': 'reviews', 'packages': ['reviews', 'vertical'],
        'access': ['browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://sberhealth.ru/', 'note': 'Медицинские отзывы; нужен профиль и проверка доступа.',
    },
    'doctu': {
        'name': 'Докту', 'category': 'reviews', 'packages': ['vertical'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating'],
        'login_url': 'https://doctu.ru/', 'note': 'Медицинский отзывный агрегатор; позднее расширение.',
    },
    'dreamjob': {
        'name': 'Dreamjob', 'category': 'reviews', 'packages': ['reviews', 'vertical'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://dreamjob.ru/', 'note': 'Отзывы сотрудников и соискателей; HR-сценарий.',
    },
    'banki': {
        'name': 'Banki.ru', 'category': 'reviews', 'packages': ['reviews', 'vertical'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://www.banki.ru/', 'note': 'Банковские отзывы и рейтинги; финансовый сценарий.',
    },
    'wildberries': {
        'name': 'Wildberries', 'category': 'marketplace', 'packages': ['reviews', 'commerce'],
        'access': ['browser_profile', 'api'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://www.wildberries.ru/', 'note': 'Отзывы о товарах; API кабинета продавца — для своих карточек.',
    },
    'ozon': {
        'name': 'Ozon', 'category': 'marketplace', 'packages': ['reviews', 'commerce'],
        'access': ['browser_profile', 'api'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://www.ozon.ru/', 'note': 'Отзывы о товарах; API кабинета продавца — для своих карточек.',
    },
    'yandex_market': {
        'name': 'Яндекс Маркет', 'category': 'marketplace', 'packages': ['reviews', 'commerce'],
        'access': ['browser_profile', 'api'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating', 'replies'],
        'login_url': 'https://market.yandex.ru/', 'note': 'Отзывы о товарах; API кабинета продавца — для своих карточек.',
    },
    'megamarket': {
        'name': 'Мегамаркет', 'category': 'marketplace', 'packages': ['commerce'],
        'access': ['browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating'],
        'login_url': 'https://megamarket.ru/', 'note': 'Отзывы о товарах; расширение товарного пакета.',
    },
    'lamoda': {
        'name': 'Lamoda', 'category': 'marketplace', 'packages': ['commerce'],
        'access': ['browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['search', 'rating'],
        'login_url': 'https://www.lamoda.ru/', 'note': 'Отзывы о товарах; расширение товарного пакета.',
    },
    'google_play': {
        'name': 'Google Play', 'category': 'appstore', 'packages': ['reviews', 'commerce'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['rating', 'replies'],
        'login_url': 'https://play.google.com/store', 'note': 'Отзывы о мобильных приложениях; нужен коннектор.',
    },
    'app_store': {
        'name': 'App Store', 'category': 'appstore', 'packages': ['reviews', 'commerce'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['rating', 'replies'],
        'login_url': 'https://apps.apple.com/', 'note': 'Отзывы о мобильных приложениях; нужен коннектор.',
    },
    'rustore': {
        'name': 'RuStore', 'category': 'appstore', 'packages': ['reviews', 'commerce'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['rating', 'replies'],
        'login_url': 'https://www.rustore.ru/', 'note': 'Российский магазин приложений; нужен коннектор.',
    },
    'appgallery': {
        'name': 'AppGallery', 'category': 'appstore', 'packages': ['commerce'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['review'], 'capabilities': ['rating'],
        'login_url': 'https://appgallery.huawei.com/', 'note': 'Магазин приложений Huawei; позднее расширение.',
    },
    'pikabu': {
        'name': 'Pikabu', 'category': 'forum', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['post'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://pikabu.ru/', 'note': 'Публичный поиск историй через браузер; готовый профиль используется при наличии.',
    },
    'livejournal': {
        'name': 'LiveJournal', 'category': 'blog', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['article', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.livejournal.com/', 'note': 'Блоги; длинный хвост RuNet.',
    },
    'habr': {
        'name': 'Habr', 'category': 'blog', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'connected',
        'kinds': ['article'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://habr.com/', 'note': 'Публичный RSS-поиск статей через браузер или RSS; вход не требуется.',
    },
    'drive2': {
        'name': 'Drive2', 'category': 'blog', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.drive2.ru/', 'note': 'Автомобильные блоги; длинный хвост.',
    },
    'fishki': {
        'name': 'Fishki', 'category': 'blog', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://fishki.net/', 'note': 'Развлекательные публикации; длинный хвост.',
    },
    'babyblog': {
        'name': 'BabyBlog', 'category': 'blog', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.babyblog.ru/', 'note': 'Материнские сообщества; длинный хвост.',
    },
    'woman': {
        'name': 'Woman.ru', 'category': 'forum', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.woman.ru/', 'note': 'Женские форумы; длинный хвост.',
    },
    'otvet_mail': {
        'name': 'Ответы Mail.ru', 'category': 'forum', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search'],
        'login_url': 'https://otvet.mail.ru/', 'note': 'Вопросы и ответы; длинный хвост.',
    },
    '4pda': {
        'name': '4PDA', 'category': 'forum', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search'],
        'login_url': 'https://4pda.to/forum/', 'note': 'Технический форум; длинный хвост.',
    },
    'sports_ru': {
        'name': 'Sports.ru', 'category': 'forum', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['article', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.sports.ru/', 'note': 'Спортивные блоги и комментарии; длинный хвост.',
    },
    'yappy': {
        'name': 'Yappy', 'category': 'social', 'packages': ['longtail', 'global'],
        'access': ['browser_profile'], 'status': 'planned',
        'kinds': ['video'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://yappy.media/', 'note': 'Короткие видео; появляется в обзорах Brand Analytics.',
    },
    'mirtesen': {
        'name': 'МирТесен', 'category': 'blog', 'packages': ['longtail'],
        'access': ['public_web', 'browser_profile'], 'status': 'planned',
        'kinds': ['article', 'post'], 'capabilities': ['search'],
        'login_url': 'https://mirtesen.ru/', 'note': 'Блоги и сообщества; длинный хвост.',
    },
    'reddit': {
        'name': 'Reddit', 'category': 'forum', 'packages': ['global', 'longtail'],
        'access': ['api', 'public_web'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.reddit.com/', 'note': 'Глобальные обсуждения; API и публичный веб.',
    },
    'tiktok': {
        'name': 'TikTok', 'category': 'video', 'packages': ['global'],
        'access': ['licensed_provider', 'browser_profile'], 'status': 'planned',
        'kinds': ['video', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.tiktok.com/', 'note': 'Публичный API ограничен; предпочтителен лицензированный провайдер.',
    },
    'x_twitter': {
        'name': 'X (Twitter)', 'category': 'microblog', 'packages': ['global'],
        'access': ['paid_api', 'licensed_provider'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://x.com/', 'note': 'Требует платный API или провайдера; не скрейпить без прав.',
    },
    'bluesky': {
        'name': 'Bluesky', 'category': 'microblog', 'packages': ['global'],
        'access': ['api', 'public_web'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://bsky.app/', 'note': 'Открытый API; глобальный пакет.',
    },
    'threads': {
        'name': 'Threads', 'category': 'microblog', 'packages': ['global'],
        'access': ['licensed_provider'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search'],
        'login_url': 'https://www.threads.net/', 'note': 'Meta; только легальный провайдер или официальный доступ.',
    },
    'instagram': {
        'name': 'Instagram', 'category': 'social', 'packages': ['global'],
        'access': ['licensed_provider'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.instagram.com/', 'note': 'Meta; только легальный провайдер, без тихого скрейпинга.',
    },
    'facebook': {
        'name': 'Facebook', 'category': 'social', 'packages': ['global'],
        'access': ['licensed_provider'], 'status': 'planned',
        'kinds': ['post', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.facebook.com/', 'note': 'Meta; только легальный провайдер, без тихого скрейпинга.',
    },
    'twitch': {
        'name': 'Twitch', 'category': 'video', 'packages': ['global'],
        'access': ['api'], 'status': 'planned',
        'kinds': ['video', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://www.twitch.tv/', 'note': 'Публичный API; глобальный пакет.',
    },
    'vimeo': {
        'name': 'Vimeo', 'category': 'video', 'packages': ['global'],
        'access': ['api', 'public_web'], 'status': 'planned',
        'kinds': ['video', 'comment'], 'capabilities': ['search', 'metrics'],
        'login_url': 'https://vimeo.com/', 'note': 'Публичный API/веб; глобальный пакет.',
    },
}

_PACKAGES = {
    'core': ('news', 'vk', 'telegram', 'youtube', 'dzen', 'ok', 'rutube', 'tenchat', 'max',
             'yandex', '2gis', 'google_maps', 'avito', 'otzovik', 'irecommend', 'flamp', 'zoon', 'yell'),
    'reviews': ('yandex', '2gis', 'google_maps', 'avito', 'otzovik', 'irecommend', 'flamp',
                'zoon', 'yell', 'yandex_uslugi', 'yandex_business', 'tbank', 'prodoctorov',
                'napopravku', 'sberhealth', 'doctu', 'dreamjob', 'banki', 'google_play',
                'app_store', 'rustore', 'wildberries', 'ozon', 'yandex_market'),
    'commerce': ('avito', 'wildberries', 'ozon', 'yandex_market', 'megamarket', 'lamoda',
                 'google_play', 'app_store', 'rustore', 'appgallery'),
    'longtail': ('dzen', 'pikabu', 'livejournal', 'habr', 'drive2', 'fishki', 'babyblog',
                 'woman', 'otvet_mail', '4pda', 'sports_ru', 'mirtesen', 'yappy', 'reddit'),
    'global': ('youtube', 'tiktok', 'x_twitter', 'bluesky', 'threads', 'instagram',
               'facebook', 'twitch', 'vimeo', 'reddit', 'yappy'),
}
_CORE_KEYS = set(_PACKAGES['core'])


def _copy(item: dict) -> dict:
    return {**item, 'packages': list(item['packages']), 'access': list(item['access']),
            'kinds': list(item['kinds']), 'capabilities': list(item['capabilities'])}


def sources() -> list[dict]:
    """Вернуть копии описаний всех площадок в стабильном порядке каталога."""
    rows = []
    for key, item in _SOURCES.items():
        row = _copy(item)
        row['key'] = key
        rows.append(row)
    return rows


def get_source(platform: str) -> dict:
    """Найти площадку по ключу; неизвестная площадка — явная ошибка."""
    key = str(platform or '').strip().lower()
    if key not in _SOURCES:
        raise ValueError(f'Неизвестная площадка: {platform!r}')
    row = _copy(_SOURCES[key])
    row['key'] = key
    return row


def packages() -> dict[str, list[str]]:
    """Вернуть копии всех пакетов источников."""
    return {name: list(keys) for name, keys in _PACKAGES.items()}


def default_package(package: str = 'core') -> list[str]:
    """Ключи целевого пакета площадок; все элементы должны быть в каталоге."""
    name = str(package or 'core').strip().lower()
    if name not in _PACKAGES:
        raise ValueError(f'Неизвестный пакет источников: {package!r}')
    return list(_PACKAGES[name])


def configured_package(package: str = 'core') -> list[str]:
    """Площадки пакета, для которых уже есть подключённый коннектор.

    Плановые площадки не попадают в сохранённую тему: иначе монитор пытался бы
    запускать несуществующий коннектор. Список служит входом для постепенного
    расширения значений по умолчанию по мере готовности коннекторов.
    """
    keys = default_package(package)
    configured = [key for key in keys if _SOURCES[key]['status'] == 'connected']
    _LOGGER.info('sources.loaded', extra={
        'package': str(package or 'core').strip().lower(),
        'package_size': len(keys), 'configured': len(configured),
        'planned': len(keys) - len(configured),
    })
    return configured


def _validate_catalog() -> None:
    missing = [key for keys in _PACKAGES.values() for key in keys if key not in _SOURCES]
    if missing:
        raise ValueError(f'Пакеты ссылаются на неизвестные площадки: {missing}')
    for key, item in _SOURCES.items():
        if not item['access'] or not item['kinds'] or not item['capabilities']:
            raise ValueError(f'Неполное описание площадки {key}')
        if item['status'] not in ('connected', 'planned'):
            raise ValueError(f'Недопустимый статус площадки {key}')
        if 'core' in item['packages'] and key not in _CORE_KEYS:
            raise ValueError(f'Площадка {key} заявляет core, но отсутствует в пакете')
    if any(_SOURCES[key]['status'] != 'connected' for key in _CORE_KEYS):
        if not any(_SOURCES[key]['status'] == 'connected' for key in _CORE_KEYS):
            raise ValueError('В core нет ни одного подключённого источника')


_validate_catalog()
