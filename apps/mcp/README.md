# Polytech Plan MCP

MCP связывает ИИ-ассистента с API Polytech Plan. После авторизации пользователь может спросить в ChatGPT, какие у него завтра пары или что нужно сдать на этой неделе. Ассистент запрашивает данные от имени пользователя и использует ответ API.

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
