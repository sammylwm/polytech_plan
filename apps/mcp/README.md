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
2. В личном чате с ботом выполни /login и /mcp. Храни полученный токен в защищённых настройках клиента. Команда /mcp_rotate заменяет токен, /mcp_revoke отзывает его. При выходе из аккаунта токен удаляется.
3. При запуске через uv выбери Streamable HTTP, URL `http://127.0.0.1:8001/mcp` и заголовок `Authorization: Bearer <токен>`. Токен не передавай в URL, аргументах инструментов или сообщениях модели. OAuth не реализован.
4. Для удалённого доступа настрой HTTPS на обратном прокси. Проксируй только /mcp с исходными Host, Origin и Authorization, без записи токенов в логи. Не открывай внутренние маршруты API по tg_uid. Добавь свой домен в apps/mcp/src/settings/.env по образцу ниже и пересоздай контейнер. Если клиент отправляет Origin, укажи его точное доверенное значение.

```dotenv
APP__APP__ALLOWED_HOSTS=["mcp.example.org"]
APP__APP__ALLOWED_ORIGINS=["https://mcp.example.org"]
```

На каждом запросе сервер передаёт Bearer в POST /api/mcp/verify/ для проверки хеша. API возвращает tg_uid владельца. Изменения действуют с последующего запроса. При ошибке авторизации MCP отвечает 401, при недоступности проверки 503.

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
