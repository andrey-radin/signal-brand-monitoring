# Локальный релиз Windows

Релиз предназначен для одного локального пользователя: один процесс API на `127.0.0.1`. Архив содержит исходники, тестовые fixtures, настройки сборки, `web/package-lock.json`, `requirements-runtime.lock`, документацию и реестры ANCHOR7. Это исходный релиз: зависимости и статический интерфейс устанавливаются и собираются после распаковки. Python lock фиксирует версии проверенного окружения Windows / Python 3.13; npm использует сохранённый lock. Это фиксация версий, а не гарантия побайтовой идентичности сборок. ANCHOR7 устанавливается отдельно из официального тега `v0.5.0`.

## Снимок текущей рабочей папки

Из корня проекта, когда редактирование завершено:

```powershell
.\scripts\New-Release.ps1 -Name signal-20261216
```

Если локальная Execution Policy блокирует `.ps1`, запустите отдельный процесс без изменения постоянной политики: `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/New-Release.ps1 -Name signal-20261216`.

Результат: `.anchor7/releases/signal-20261216/signal-20261216.zip` и соседний `signal-20261216.manifest.json`. Повторное имя отклоняется. Скрипт не создаёт коммиты. Он читает текущие байты файлов, включая staged и untracked файлы из явного allowlist; если индекс отличается от рабочей копии, берётся рабочая копия. Метаданные `git_head` — базовый SHA, а `dirty=true` и `snapshot_kind=dirty-workspace-snapshot` прямо показывают незакоммиченный снимок. Точное содержимое идентифицируют SHA256 каждого файла, `source_sha256` и SHA256 ZIP; `git_head` не заменяет их.

Перед распаковкой можно выполнить `.\.venv\Scripts\python.exe scripts/verify_release.py .anchor7/releases/signal-20261216/signal-20261216.manifest.json`: проверяются SHA256 ZIP и файлов, точный состав manifest, отсутствие исторического состояния и пустой шаблон ревью. Проверка ничего не распаковывает и не устанавливает.

Allowlist задан в скрипте: корневые файлы запуска, requirements, `CHANGELOG.md`, `Dockerfile`, `.dockerignore`, `ruff.toml` и `requirements-dev.txt`, `src`, `tests`, `docs`, `anchor`, `scripts`, `.github/workflows`, `web/app`, `web/public` и четыре файла конфигурации web, с ограничением расширений. Исключены `.git`, `.venv`, `node_modules`, `.nuxt`, `.output`, `.anchor7`, кэши, сборки, БД, `.env*`, файлы credentials/secrets/tokens/session и приватные ключи. Исторические `anchor/review.xml`, `anchor/evidence.jsonl`, `anchor/regression.json`, `anchor/review_final.json` и `anchor/graph.json` также исключены. Вместо прежнего ревью архив содержит `anchor/review-template.xml` без verdict, candidate_id и run. Исходное ревью и журнал в рабочем проекте не изменяются. Ссылки и junctions отклоняются; output внутри входных деревьев запрещён. Секреты нельзя встраивать в исходники: allowlist не является анализатором содержимого. Дополнительные файлы нужно осознанно добавить в allowlist. Во время снимка остановите редактирование; обнаруженное изменение входного файла прервёт выпуск без готового manifest.

## Проверка в новой папке

Нужны Windows, Git, Python 3.13 и Node.js 22 с npm. Выберите **несуществующую** папку, отдельную от проекта и действующей установки. Перед распаковкой проверьте SHA256:

```powershell
$bundle = Resolve-Path '.anchor7/releases/signal-20261216'
$manifest = Get-Content "$bundle/signal-20261216.manifest.json" -Raw | ConvertFrom-Json
if ((Get-FileHash "$bundle/$($manifest.archive.path)" -Algorithm SHA256).Hash -ne $manifest.archive.sha256) { throw 'ZIP checksum mismatch' }
$destination = 'C:\Signal\releases\signal-20261216'
if (Test-Path $destination) { throw 'Choose a new empty release path' }
Expand-Archive -LiteralPath "$bundle/$($manifest.archive.path)" -DestinationPath $destination
foreach ($file in $manifest.files) {
    if ((Get-FileHash -LiteralPath (Join-Path $destination $file.path) -Algorithm SHA256).Hash -ne $file.sha256) { throw "Checksum mismatch: $($file.path)" }
}
Set-Location $destination
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install uv -r requirements-runtime.lock -r requirements-api.txt -r requirements-telegram.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency install failed' }
$env:PATH = "$PWD\.venv\Scripts;$env:PATH"
npm.cmd --prefix web ci
if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
npm.cmd --prefix web run check
if ($LASTEXITCODE -ne 0) { throw 'Typecheck failed' }
npm.cmd --prefix web run build
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
uv run --no-project --python .venv python -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
$env:DISCOVERY_DB = Join-Path $destination 'release-check.sqlite3'
.\.venv\Scripts\python.exe -m uvicorn src.api:app --host 127.0.0.1 --port 8001
```

Откройте `http://127.0.0.1:8001/` и `/docs`. Проверьте загрузку интерфейса, создание тестовой темы, ленту и историю сборов; сетевой сбор зависит от доступности площадок. Используется новая проверочная БД. Остановите сервер через Ctrl+C. Не переносите в тест рабочие токены и не запускайте `install-monitor.ps1`: эта проверка не требует задач Планировщика Windows.

Для ANCHOR7-проверок в распакованной копии установите ANCHOR7 0.5.0 в окружение проверяющего отдельно (команда установки не входит в публичный репозиторий) и инициализируйте пустое локальное ревью. Если `review.xml` уже существует, остановитесь и выясните его происхождение; перезаписывать существующее ревью нельзя:

```powershell
if (Test-Path 'anchor/review.xml') { throw 'Review already exists; use a fresh extraction' }
Copy-Item -LiteralPath 'anchor/review-template.xml' -Destination 'anchor/review.xml'
```

Затем создайте локальную Git-базу (`git init`, `git add .`, `git -c user.name=ReleaseCheck -c user.email=release-check@localhost commit -m 'Extracted release baseline'`). Это отдельный проверочный репозиторий; исходный проект не изменяется. Выполняйте по одной команде и останавливайтесь при ненулевом коде: `anchor7 doctor`, `anchor7 maps --write`, `anchor7 regression`, `anchor7 smoke`, всегда через `.\.venv\Scripts\python.exe -m anchor7`. `regression` запускает команду из `anchor/tests.toml` из корня проекта и создаёт свежий локальный журнал. Завершите автоматическую проверку командой ниже, явно пропуская импорт семантического ревью и требуя ноль ошибок и предупреждений:

```powershell
$rawCheck = & .\.venv\Scripts\python.exe -m anchor7 --format json check --no-review
if ($LASTEXITCODE -ne 0) { throw 'Automated check failed' }
$check = ($rawCheck -join "`n") | ConvertFrom-Json
if (-not $check.ok -or $check.counts.fail -ne 0 -or $check.counts.warn -ne 0) {
    throw 'Automated check must have zero errors and warnings'
}
```

В ANCHOR7 0.5.0 `--no-review` нельзя совмещать с `--strict` или режимом CI; поэтому предупреждения проверяются явно в JSON. Это проверка установки, не семантическая приёмка и не независимая аттестация. Обычный `--strict check` с пустым шаблоном должен отклонить отсутствующие verdict (V12). После актуального ревью всех ожиданий, включая ручную проверку интерфейса, выполните полный `--strict check` и `accept` с актуальными candidate_id/run. CI приёмку не имитирует; описанная в конце цепочка CI относится к исходному checkout с рабочим ревью, а не к чистому ZIP.

## Замена версии и откат

Перед заменой остановите действующий API и сборщики штатно, дождитесь завершения процесса и сделайте проверенную резервную копию БД по инструкции проекта. Сохраните старый архив, manifest и backup отдельно от рабочей папки. Не копируйте открытую SQLite-базу как обычный файл: используйте SQLite backup либо полностью остановите все пишущие процессы перед копированием. Учитывайте WAL при резервном копировании. Токены и окружение хранятся отдельно от релиза.

Проверьте новую версию в отдельной папке с копией backup. Для переключения остановите старый процесс и запустите проверенную новую папку одним процессом на `127.0.0.1:8000`, явно задав `DISCOVERY_DB`. Автозапуск, если он ранее настроен, переключается оператором отдельно после проверки.

Для отката остановите новую версию, распакуйте **предыдущий** ZIP в ещё одну новую папку, проверьте manifest, установите зависимости и соберите web теми же командами. Восстановите **предрелизный backup** в новый путь данных; не открывайте изменённую новой версией БД старым кодом. Укажите новый путь через `DISCOVERY_DB` и запустите предыдущую версию на loopback. Проверьте темы, архив и расписания, затем продолжите работу. Записи после backup при таком откате не сохраняются. Скрипт релиза не выполняет restore и никогда не перезаписывает живые файлы.

CI `.github/workflows/checks.yml` запускает Windows, ставит зависимости из `requirements-runtime.lock` и `requirements-dev.txt`, выполняет npm ci → typecheck → build → ruff → unittest. Тесты не требуют приватного ANCHOR7: при его отсутствии используется публичный fallback из `tests/support.py`; ANCHOR7-проверки остаются локальными для разработчика. Каждый этап останавливает цепочку при ошибке. CI проверяет содержимое GitHub checkout; локальные незакоммиченные файлы доступны только в вашем ZIP и не попадут в CI до отдельной публикации изменений.
