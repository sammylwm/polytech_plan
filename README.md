# Polytech Plan

Telegram-бот для студентов Московского Политеха показывает расписание на день и неделю. После входа через личный кабинет бот получает группу из профиля. API также хранит дедлайны группы и умеет извлекать задания и сроки из текста.

| Каталог | Назначение |
|---|---|
| [apps/backend](apps/backend/README.md) | FastAPI, работа с личным кабинетом и расписанием, PostgreSQL, миграции Alembic и планировщик |
| [apps/bot](apps/bot/README.md) | Telegram-бот на aiogram |
| [apps/mcp](apps/mcp/README.md) | MCP-сервер для ИИ-клиентов, Streamable HTTP и Bearer-токены |
| [packages/shared](packages/shared/src/shared) | HTTP-клиент, модели Pydantic и ошибки API |

## Настройка

Выполняйте команды из корня репозитория. Скопируйте шаблоны для нужных сервисов. Флаг `-n` сохраняет существующие настройки.

```bash
cp -n apps/backend/src/settings/envs/{template.env,.env}
cp -n apps/bot/src/settings/{template.env,.env}
```

В файле API задайте пользователя, пароль и имя базы в `APP__CORE__DATABASE__USER`, `APP__CORE__DATABASE__PASSWORD` и `APP__CORE__DATABASE__DATABASE`. Для разбора дедлайнов через языковую модель укажите `APP__CORE__AI__TOKEN`.

Следующие значения должны совпадать в обоих файлах.

| Значение | API | Бот |
|---|---|---|
| Токен Telegram | `APP__CORE__AUTH__BOT_TOKEN` | `APP__APP__TOKEN` |
| Отдельный непустой секрет для запросов бота | `APP__CORE__AUTH__BOT_SECRET` | `APP__CORE__API__BOT_SECRET` |
| Пароль Redis | `APP__CORE__REDIS__PASSWORD` | `APP__CORE__REDIS__PASSWORD` |

Для входа через Telegram задайте в API `APP__CORE__AUTH__PUBLIC_URL` с публичным HTTPS-адресом без пути. Через обратный прокси откройте только `GET /login` и `POST /api/auth/login/`. Остальные маршруты оставьте во внутренней сети. Для рабочего окружения установите `APP__APP__DEBUG=false`.

**Перед запуском бота** проверьте `chat_id` в [main.py](apps/bot/src/main.py). Бот отправляет сообщение о запуске на указанный в коде адрес до начала опроса Telegram. Если отправка завершится ошибкой, бот не начнёт принимать команды.

## Запуск через Docker Compose

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f api bot mcp
```

Compose запускает PostgreSQL 17, Redis 7.4, API, бота и MCP. Контейнер API применяет миграции перед запуском Uvicorn. Бот и MCP обращаются к API по адресу `http://api:8000`. На хосте откройте [Swagger UI](http://127.0.0.1:8000/docs) или [ReDoc](http://127.0.0.1:8000/redoc). Для остановки выполните `docker compose down`.

## Деплой через GitHub Actions

При push в `main` или ручном запуске CI/CD на `main` GitHub Actions собирает и проверяет образы API, основного бота, MCP и мониторинга, затем публикует их в GHCR. Для pull request выполняются только сборка и проверки. В [compose.ghcr.yaml](compose.ghcr.yaml) к имени репозитория добавляются суффиксы `-api`, `-bot`, `-mcp` и `-monitor`. Тег содержит SHA коммита, ID запуска и номер попытки.

Для первого деплоя проверьте следующие условия.

- У репозитория есть доступ на запись ко всем четырём пакетам GHCR. Для новых пакетов workflow использует встроенный `GITHUB_TOKEN` с правом `packages: write`.
- В окружении GitHub `envs` заданы переменные `DEPLOY_HOST`, `DEPLOY_PATH`, при необходимости `DEPLOY_USER` и `DEPLOY_PORT`, а также секреты `DEPLOY_SSH_KEY` и `DEPLOY_KNOWN_HOSTS`.
- На сервере Linux amd64 установлены Docker и Compose v2, доступен ghcr.io. В каталоге `DEPLOY_PATH` подготовлены файлы `.env` для API и основного бота и чистая ветка `main` с доступом к origin.

Для автоматического запуска мониторинга заполните `apps/admin/src/settings/.env` и задайте секрет API по [инструкции](apps/admin/README.md). Если файл отсутствует или пуст, деплой пропускает `monitor` и обновляет остальные сервисы.

Сервер получает временный токен с правом чтения пакетов по SSH, выполняет `docker compose pull` для выбранных сервисов и запускает сервисы с `--no-build`. Временный каталог авторизации Docker удаляется при выходе. Для повторного деплоя запустите CI/CD на `main` через Actions.

После успешного `docker compose up --wait` сервер записывает тег в локальную настройку Git `polytech.lastSuccessfulTag`. Первый запуск только запоминает версию. Со второго успешного деплоя с новым тегом сервер сохраняет текущую и предыдущую успешную версии обновляемых сервисов. Очистка пропускает теги, используемые контейнерами, и теги вне формата CI. Она затрагивает только локальные образы этих сервисов. Пакеты в GHCR и тома Docker сохраняются.

## Локальная разработка

Для запуска приложений на хосте нужны Python 3.13 и uv. В обоих файлах укажите `APP__CORE__REDIS__HOST=127.0.0.1`, в API задайте `APP__CORE__DATABASE__HOST=127.0.0.1`, а в боте `APP__CORE__API__PATH=http://127.0.0.1:8000`.

```bash
uv sync --locked --all-packages
docker compose -f compose.dev.yaml up -d --wait db redis
cd apps/backend
PYTHONPATH=src uv run --locked alembic upgrade head
uv run --locked uvicorn main:app --app-dir src --reload
```

Файл `compose.dev.yaml` также содержит сервис API. Выбор только `db redis` оставляет порт 8000 свободным для Uvicorn. PostgreSQL и Redis доступны на портах 5432 и 6379 локального интерфейса.

Во втором терминале из корня запустите бота.

```bash
uv run --locked --package bot python apps/bot/src/main.py
```

Для проверки отправьте боту `/login`, завершите вход и запросите `/day`. Для остановки контейнеров разработки выполните из корня `docker compose -f compose.dev.yaml down`.

## Личный мониторинг

[Настройка отдельного Telegram-бота и Mini App](apps/admin/README.md) для просмотра БД, уведомлений об ошибках и переноса JSON.
