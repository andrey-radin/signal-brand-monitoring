# Folder map: src

This file is context for an agent that is about to edit this folder.  The
generated block below is rendered from the module headers; edit text outside
the block, then run `anchor7 maps --write` using the project interpreter and workflow in [../AGENTS.md](../AGENTS.md).

<!-- ANCHOR7-GENERATED:BEGIN -->
<!-- ANCHOR7-MAP: generated from module headers; run `anchor7 maps --write` after editing a header -->
| Module | File | Layer | Invariants | Summary |
| --- | --- | --- | --- | --- |
| `alerts` | `src/alerts.py` | domain | `INV-DISC-038` | Store topic alert rules and deliver matching events from an outbox. |
| `api` | `src/api.py` | api | `INV-DISC-008`, `INV-DISC-010`, `INV-DISC-015`, `INV-DISC-016`, `INV-DISC-017`, `INV-DISC-021`, `INV-DISC-025`, `INV-DISC-026`, `INV-DISC-029`, `INV-DISC-039`, `INV-DISC-040`, `INV-DISC-041`, `INV-DISC-045`, `INV-DISC-046`, `INV-DISC-047`, `INV-DISC-053`, `INV-DISC-065`, `INV-DISC-070`, `INV-DISC-071`, `INV-DISC-072`, `INV-DISC-074`, `INV-DISC-075`, `INV-DISC-076`, `INV-DISC-077` | Serve topics, publisher controls, linked mentions and run outcomes. |
| `avito` | `src/avito.py` | domain | `INV-DISC-037` | Read public Avito listings for a brand without bypassing protection. |
| `browser_profiles` | `src/browser_profiles.py` | data | `INV-DISC-052`, `INV-DISC-054` | Store dedicated browser profiles and run read-only collection only after explicit login. |
| `cards` | `src/cards.py` | data | `INV-DISC-035` | Store company cards and detect duplicate locations per topic. |
| `compare` | `src/compare.py` | domain | `INV-DISC-042` | Compare topics by period totals, share of voice and sentiment. |
| `discovery` | `src/discovery.py` | domain | `INV-DISC-001`, `INV-DISC-004`, `INV-DISC-011`, `INV-DISC-012`, `INV-DISC-013`, `INV-DISC-018`, `INV-DISC-019` | Check manual and discovered publishers for headline, RSS, sitemap and article matches. |
| `dzen` | `src/dzen.py` | domain | `INV-DISC-057` | Search public Dzen articles and videos through a browser session or offline fixture. |
| `google_maps` | `src/google_maps.py` | domain | `INV-DISC-069` | Collect public Google Maps place cards for a brand through a browser session or offline fixture. |
| `habr` | `src/habr.py` | domain | `INV-DISC-061` | Collect public Habr search results from the RSS feed. |
| `irecommend` | `src/irecommend.py` | domain | `INV-DISC-063` | Collect public IRecommend review teasers for a brand through a browser session or offline fixture. |
| `maintenance` | `src/maintenance.py` | domain | `INV-DISC-027` | Create checked SQLite backups and restore into a new database file. |
| `media` | `src/media.py` | domain | `INV-DISC-014` | Scan a separate Dzen archive file for matching headlines. |
| `monitor` | `src/monitor.py` | domain | `INV-DISC-006`, `INV-DISC-032` | Collect brand variants across platforms into a single topic. |
| `ok` | `src/ok.py` | domain | `INV-DISC-058` | Read public OK group walls through a browser session or offline fixture. |
| `otzovik` | `src/otzovik.py` | domain | `INV-DISC-062` | Collect public Otzovik reviews for a brand through a browser session or offline fixture. |
| `pikabu` | `src/pikabu.py` | domain | `INV-DISC-059` | Collect public Pikabu stories by brand through a browser session or offline fixture. |
| `pilot` | `src/pilot.py` | domain | `INV-DISC-028` | Measure pilot run reliability without changing the archive. |
| `records` | `src/records.py` | data | `INV-DISC-051` | Migrate legacy mentions to record v2 metadata and preserve provenance. |
| `reports` | `src/reports.py` | domain | `INV-DISC-043`, `INV-DISC-066` | Build standalone HTML and JSON reports for one topic and period. |
| `reviews` | `src/reviews.py` | domain | `INV-DISC-024` | Read public Yandex Maps organization reviews for a brand. |
| `rutube` | `src/rutube.py` | domain | `INV-DISC-056` | Collect public Rutube videos and comments by brand without login. |
| `schedule` | `src/schedule.py` | domain | `INV-DISC-007`, `INV-DISC-009`, `INV-DISC-073` | Persist topics and schedule discovery and source revisits. |
| `sentiment` | `src/sentiment.py` | domain | `INV-DISC-034` | Score Russian mention text and extract product aspects. |
| `social` | `src/social.py` | domain | `INV-DISC-020` | Read public social posts, video titles and rotating Dzen archive files. |
| `sources` | `src/sources.py` | domain | `INV-DISC-050` | Describe monitored platforms, honest access modes and default source packages. |
| `telegram` | `src/telegram.py` | domain | `INV-DISC-005` | Discover public Telegram broadcast channels without paid search. |
| `tenchat` | `src/tenchat.py` | domain | `INV-DISC-060` | Search TenChat publications through a ready browser profile or offline fixture. |
| `triage` | `src/triage.py` | domain | `INV-DISC-044`, `INV-DISC-064` | Store per-mention triage status, tags and notes scoped to a topic. |
| `twogis` | `src/twogis.py` | domain | `INV-DISC-036` | Read public 2GIS organization reviews for a brand. |
| `vk` | `src/vk.py` | domain | `INV-DISC-003` | Discover public VK communities and store brand matches from their walls. |
| `vkauth` | `src/vkauth.py` | domain | `INV-DISC-023` | Authorize VK ID locally and refresh short-lived user tokens. |
| `yandex_business` | `src/yandex_business.py` | domain | `INV-DISC-067` | Read the Yandex Business review inbox and publish replies through a ready browser profile. |
| `yell` | `src/yell.py` | domain | `INV-DISC-068` | Collect public Yell company reviews for a brand through a browser session or offline fixture. |
| `youtube` | `src/youtube.py` | domain | `INV-DISC-002` | Discover channels and match public video metadata and comments by brand. |
<!-- ANCHOR7-GENERATED:END -->
