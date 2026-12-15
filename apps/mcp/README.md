# Polytech Plan MCP

Отдельный сервер Streamable HTTP для клиентов с поддержкой заголовка Authorization. Зависит от API Polytech Plan. Доступ к PostgreSQL, Redis, Telegram и ключу ИИ ему не нужен.

## Локальный запуск

Из корня репозитория при работающем API на 127.0.0.1:8000 выполни

```bash
uv sync --locked --all-packages
uv run --locked --no-sync python apps/mcp/src/main.py
```

В основном Compose сервис называется mcp. Запустить его при уже работающем API можно командой `docker compose up -d --build --no-deps mcp`. По умолчанию Compose публикует порт контейнера 8001 на `127.0.0.1:18002`. Для другого порта задай, например, `MCP_HOST_PORT=18003` в корневом `.env` рядом с `compose.yaml` и пересоздай сервис. Файл `apps/mcp/src/settings/.env` задаёт настройки приложения внутри контейнера.

Для Nginx на хосте укажи в `location = /mcp` директивы `proxy_pass http://127.0.0.1:18002;` и `proxy_set_header Host $host;`. При смене порта обнови и `proxy_pass`. Для прямого доступа к контейнеру без прокси добавь `127.0.0.1:18002` в APP__APP__ALLOWED_HOSTS и при необходимости соответствующий Origin в APP__APP__ALLOWED_ORIGINS.

## Подключение

1. Убедись, что бэкенд использует миграции с таблицей mcp_tokens и уникальностью user_id. Для команд управления токенами у бота и API должен совпадать секрет X-Bot-Secret.
2. В личном чате с ботом выполни `/login`, затем `/mcp`. Выбери «Терминал · Codex CLI» и нажми «Получить токен». Для ChatGPT выбери «ChatGPT» и следуй инструкции без постоянного токена. Храни полученный токен в защищённых настройках клиента. Команда /mcp_rotate заменяет токен, /mcp_revoke отзывает его. При выходе из аккаунта токен удаляется.
3. При запуске через uv выбери Streamable HTTP, URL `http://127.0.0.1:8001/mcp` и заголовок `Authorization: Bearer <токен>`. Токен не передавай в URL, аргументах инструментов или сообщениях модели. Для подключения ChatGPT см. раздел OAuth ниже.
4. Для удалённого доступа настрой HTTPS на обратном прокси. Для обычного Bearer-токена проксируй только /mcp с исходными Host, Origin и Authorization, без записи токенов в логи. Не открывай внутренние маршруты API по tg_uid. Добавь свой домен в apps/mcp/src/settings/.env по образцу ниже и пересоздай контейнер. Если клиент отправляет Origin, укажи его точное доверенное значение.

```dotenv
APP__APP__ALLOWED_HOSTS=["mcp.example.org"]
APP__APP__ALLOWED_ORIGINS=["https://mcp.example.org"]
```

На каждом запросе сервер передаёт Bearer в POST /api/mcp/verify/ для проверки хеша. API возвращает tg_uid владельца. Изменения действуют с последующего запроса. При ошибке авторизации MCP отвечает 401, при недоступности проверки 503.

При подтверждении входа через Telegram OAuth сохраняет внутренний ID пользователя. При проверке токена API находит по нему Telegram ID. Для расписания и дедлайнов API загружает актуальную группу из профиля по Telegram ID. Студенту не нужно сообщать группу в ChatGPT или заново подключать MCP после смены группы.

## Инструменты

| Имя | Аргументы и назначение |
| --- | --- |
| get_profile | Профиль и настройки напоминаний |
| get_schedule | start, необязательный end включительно, session=true для сессии |
| get_deadlines | start, end, фильтры session и deletable_only |
| parse_deadline | request с text и session. Отправляет текст в ИИ бэкенда для разбора без сохранения |
| create_deadline | request с subject, date, homework, при необходимости group, attachments и session. Требует confirmed=true |
| delete_deadline | deadline_id из get_deadlines, confirmed=true |
| update_reminders | enabled и/или reminder_time в формате HH:MM по Москве |

Даты задаются в формате YYYY-MM-DD. Без end возвращается один день. Максимальный период составляет 366 дней. Для преподавателя при создании задания обязательна group.

Токен разрешает и чтение, и запись от имени владельца. Включи ручное подтверждение операций записи в клиенте. Параметр confirmed передаёт сам клиент, он не доказывает согласие человека. Задания могут быть видны всей группе.

## Проверки

```bash
PYTHONPATH=apps/mcp/src uv run --locked --no-sync python -m unittest discover -s apps/mcp/tests -v
```

## Подключение ChatGPT через OAuth

При пустых настройках OAuth выключен. Для существующих клиентов с токеном /mcp изменений не требуется. Ниже пример для одного домена. Используй свой HTTPS-домен без завершающего слеша и имя Telegram-бота без @.

В apps/backend/src/settings/envs/.env укажи

```dotenv
APP__CORE__OAUTH__ISSUER=https://plan.example.org
APP__CORE__OAUTH__BOT_USERNAME=MyPolytechBot
APP__CORE__OAUTH__CLIENT_SECRET=
APP__CORE__OAUTH__REDIRECT_URI=https://chatgpt.com/connector_platform_oauth_redirect
```

Сгенерируй отдельный секрет командой `openssl rand -hex 32`. Сохрани его в APP__CORE__OAUTH__CLIENT_SECRET на сервере. Для динамической регистрации не передавай этот секрет пользователям и не вводи его в ChatGPT. Существующий секрет можно оставить. Минимум 32 символа. Не используй секрет Telegram или токен пользователя. Для первого входа в ЛК должны быть настроены существующие параметры AUTH бэкенда и бота.

В apps/mcp/src/settings/.env укажи

```dotenv
APP__APP__OAUTH_ISSUER=https://plan.example.org
APP__APP__ALLOWED_HOSTS=["plan.example.org"]
APP__APP__ALLOWED_ORIGINS=["https://plan.example.org","https://chatgpt.com"]
```

В HTTPS-блоке Nginx оставь существующий location = /mcp с проксированием на 127.0.0.1:18002 и добавь публичные маршруты API. В примере backend слушает 127.0.0.1:8000. Не публикуй /api/mcp/ или весь /api/. Не записывай тела запросов и заголовки авторизации в логи.

```nginx
location ~ ^/(?:\.well-known/oauth-(?:authorization-server|protected-resource(?:/mcp)?)|oauth/(?:register|authorize|complete|token))$ {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    client_max_body_size 16k;
    access_log off;
}
```

Если OAuth уже работал, обнови backend и добавь register в правило Nginx выше. Для первой установки разверни также MCP и бота. Проверь конфигурацию Nginx и перезагрузи её.

### Динамическая регистрация ChatGPT

1. Проверь, что GET `/.well-known/oauth-authorization-server` возвращает `registration_endpoint` со значением `https://plan.example.org/oauth/register`.
2. В ChatGPT добавь пользовательский MCP-сервер с адресом `https://plan.example.org/mcp`. Выбери OAuth и динамическую регистрацию (DCR). Оставь Client ID и Client Secret пустыми. Доступность добавления серверов зависит от настроек аккаунта и рабочего пространства.
3. Проверь, что Redirect URI в ChatGPT точно совпадает с APP__CORE__OAUTH__REDIRECT_URI. Для автоматического обновления токена нужны `mcp offline_access` и grant type `refresh_token`.

ChatGPT вызывает POST `/oauth/register` без авторизации. Сервер принимает только заданный адрес возврата ChatGPT. Поддерживаются none с PKCE, client_secret_basic и client_secret_post. PKCE S256 обязателен во всех режимах. Действует общий лимит 60 регистраций за календарную минуту. Redis хранит регистрацию 180 дней с продлением при аутентификации клиента на /oauth/token. После истечения регистрации или потери Redis потребуется повторно добавить подключение. Статический клиент `polytech-chatgpt` остаётся доступен для существующих подключений.

На странице входа открой Telegram. При отсутствии профиля сначала выполни вход в ЛК. Подтверди подключение и введи код из бота на исходной странице. Не отправляй код в чат. Запрос действует 10 минут, доступно пять попыток. Для отмены вернись на страницу и нажми «Отмена».

Одноразовый код OAuth действует 60 секунд, access token 15 минут. При наличии offline_access новый refresh token действует 30 дней и заменяет предыдущий. Redis хранит состояние авторизации и хеши токенов. Потеря данных Redis потребует повторного входа. Команда /oauth_revoke отзывает OAuth-доступ во всех клиентах пользователя. Команда /mcp_revoke по-прежнему отзывает только постоянный токен.
