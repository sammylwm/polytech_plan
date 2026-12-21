import asyncio
import json
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

import httpx
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendRichMessage
from aiogram.types import Update
from shared.api import ApiClient, AppApiError

from commands import collect_commands
from error import on_error
from handlers import router
from midleware import ApiMiddleware

DRAFT = {"subject": "Физика", "date": "2026-12-18", "homework": "Сдать лабораторную"}
FILE = {"file_id": "doc", "file_unique_id": "unique-doc"}
PHOTO = [{"file_id": "pic", "file_unique_id": "unique-pic", "height": 20, "width": 20}]


class DeadlineTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.dp = Dispatcher()
        cls.dp.include_router(router)
        cls.dp.errors.register(on_error)

    async def asyncSetUp(self):
        self.bot = Bot("100:offline")
        self.addAsyncCleanup(self.bot.session.close)
        self.telegram = self.enterContext(
            patch.object(Bot, "__call__", new_callable=AsyncMock)
        )
        self.requests = []
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.respond))
        self.addAsyncCleanup(client.aclose)
        self.dp.update.outer_middleware.register(
            ApiMiddleware(ApiClient("http://test", client))
        )
        self.addCleanup(
            self.dp.update.outer_middleware.unregister,
            self.dp.update.outer_middleware[-1],
        )
        self.guest = False
        self.results = []

    def respond(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/auth/guest/":
            self.assertEqual(request.method, "POST")
            self.assertIn("x-bot-secret", request.headers)
            body = json.loads(request.content)
            self.requests.append(body)
            self.guest = True
            return httpx.Response(
                200,
                json={
                    **body,
                    "id": 1,
                    "fio": "Гость",
                    "is_guest": True,
                    "reminder_enabled": True,
                    "reminder_time": "08:00",
                },
            )
        if request.method == "GET":
            self.assertEqual(request.content, b"")
            if request.url.path == "/api/schedule/":
                return httpx.Response(200, json={"lessons": []})
            if request.url.path == "/api/user/get/":
                return httpx.Response(
                    200,
                    json={
                        "id": 1,
                        "tg_uid": 42,
                        "group": "221-361",
                        "fio": "Тест",
                        "is_guest": self.guest,
                        "reminder_enabled": True,
                        "reminder_time": "08:00",
                    },
                )
            self.assertEqual(request.url.path, "/api/deadlines/")
            self.requests.append(dict(request.url.params))
            return httpx.Response(200, json=self.results)
        if request.method == "DELETE":
            self.assertEqual(request.url.params["tg_uid"], "42")
            self.requests.append(("DELETE", request.url.path))
            for task in self.results:
                if request.url.path == f"/api/deadlines/{task['id']}/":
                    self.results.remove(task)
                    return httpx.Response(204)
            return httpx.Response(
                404, json={"name": "DEADLINE_NOT_FOUND", "detail": "Удалено"}
            )
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url.params["tg_uid"], "42")
        body = json.loads(request.content)
        self.requests.append((request.url.path, body))
        if request.url.path == "/api/deadlines/parse/":
            if body["text"] == "?":
                return httpx.Response(
                    422, json={"name": "SUBJECT_REQUIRED", "detail": "Укажи предмет"}
                )
            if body["text"] == "без группы":
                return httpx.Response(
                    422,
                    json={
                        "name": "DEADLINE_GROUP_REQUIRED",
                        "detail": "Укажите группу",
                    },
                )
            if body["text"] == "221-361 физика":
                return httpx.Response(200, json={**DRAFT, "group": "221-361"})
            if body.get("session"):
                return httpx.Response(200, json={**DRAFT, "session": True})
            return httpx.Response(200, json=DRAFT)
        return httpx.Response(201, json={"id": 1, **body})

    async def send(self, callback=None, uid=42, mid=1, **fields):
        user = {"id": uid, "is_bot": False, "first_name": "Тест"}
        message = {
            "message_id": mid,
            "date": 1,
            "chat": {"type": "group", "id": -5},
            "from": user,
            **fields,
        }
        if callback:
            payload = {
                "callback_query": {
                    "id": str(mid),
                    "from": user,
                    "chat_instance": "a",
                    "message": message,
                    "data": callback,
                }
            }
        else:
            payload = {"message": message}
        update = Update.model_validate({"update_id": mid, **payload})
        await self.dp.feed_update(self.bot, update)

    def buttons(self):
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertEqual(blocks[2].text, DRAFT["homework"])
        return [b.callback_data for b in blocks[-1].buttons]

    async def test_guest_mode(self) -> None:
        await self.send(text="/guest")
        await self.send(text="12345")
        self.assertIn("формат", self.telegram.call_args.args[0].text)
        self.assertFalse(self.requests)
        await self.send(text="221-361")
        self.assertEqual(self.requests, [{"tg_uid": 42, "group": "221-361"}])
        self.assertIn("Гостевой режим", self.telegram.call_args.args[0].text)
        for command in ("/deadline", "/session_add"):
            await self.send(text=command)
            self.assertIn("/login", self.telegram.call_args.args[0].text)
        await self.send(text="/all_deadlines")
        self.assertEqual(self.requests[-1]["tg_uid"], "42")
        await self.send(text="/guest 222-1234")
        self.assertEqual(self.requests[-1]["group"], "222-1234")
        with patch("handlers.auth.start_web_login") as login:
            await self.send(text="/login")
            login.assert_awaited_once()

    async def test_help_during_deadline_input(self) -> None:
        await self.send(text="/deadline")
        await self.send(text="/help")
        help_text = self.telegram.call_args.args[0].rich_message.markdown
        menu = {c.command: c.description for c in collect_commands(self.dp)}
        self.assertIn("help", menu)
        self.assertEqual(menu["week"], "Расписание на неделю")
        for command in menu:
            self.assertIn(f"/{command}", help_text)
        self.assertIn("/week 2026-12-16", help_text)
        self.assertEqual(help_text.count("/cancel"), 1)
        self.assertIn("ввод нового времени", help_text)
        self.assertIn("создание задания", help_text)
        await self.send(text="/cancel")
        self.assertEqual(
            self.telegram.call_args.args[0].text, "Добавление дедлайна отменено."
        )

    async def test_session_add(self) -> None:
        await self.send(text="/session_add")
        await self.send(document=FILE)
        await self.send(text="физика")
        self.assertEqual(
            self.requests,
            [("/api/deadlines/parse/", {"text": "физика", "session": True})],
        )
        yes, _ = self.buttons()
        await self.send(yes)
        self.assertEqual(
            self.requests[-1],
            (
                "/api/deadlines/",
                {**DRAFT, "session": True, "attachments": ["document:doc"]},
            ),
        )

    async def test_session_deadlines(self) -> None:
        self.results = [
            {"id": 1, **DRAFT, "session": True},
            {"id": 2, **DRAFT, "session": True, "subject": "Алгебра"},
            {"id": 3, **DRAFT, "session": True, "date": "2026-12-01"},
        ]
        await self.send(text="/session_deadlines")
        self.assertEqual(
            self.requests,
            [
                {
                    "tg_uid": "42",
                    "session": "true",
                    "start": "0001-01-01",
                    "end": "9999-12-31",
                }
            ],
        )
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertEqual([blocks[i].text for i in (1, 3)], ["Алгебра", "Физика"])
        self.assertTrue(blocks[4].text.startswith("01.12.2026"))
        self.assertTrue(blocks[5].text.startswith("18.12.2026"))

    async def test_confirmation(self):
        await self.send(text="/deadline")
        self.assertIn(
            ("deadline", "Добавить дедлайн"),
            [(c.command, c.description) for c in collect_commands(self.dp)],
        )
        await self.send(text="физика")
        yes, _ = self.buttons()
        await self.send(yes, uid=43)
        self.assertEqual(self.requests, [("/api/deadlines/parse/", {"text": "физика"})])
        await asyncio.gather(self.send(yes), self.send(yes))
        self.assertEqual(
            self.requests[1:], [("/api/deadlines/", {**DRAFT, "attachments": []})]
        )

    async def test_teacher_group(self) -> None:
        await self.send(text="/deadline")
        await self.send(document=FILE, caption="без группы")
        self.assertIn("Укажите группу", self.telegram.call_args.args[0].text)
        await self.send(text="221-361 физика")
        self.assertIn(
            "221-361", self.telegram.call_args.args[0].rich_message.blocks[1].text
        )
        yes, _ = self.buttons()
        await self.send(yes)
        self.assertEqual(
            self.requests[-1],
            (
                "/api/deadlines/",
                {**DRAFT, "group": "221-361", "attachments": ["document:doc"]},
            ),
        )

    async def test_album(self):
        await self.send(text="/deadline")
        await asyncio.gather(
            self.send(mid=3, document=FILE, media_group_id="a"),
            self.send(mid=2, photo=PHOTO, caption="физика", media_group_id="a"),
        )
        yes, _ = self.buttons()
        await self.send(yes)
        self.assertEqual(
            self.requests,
            [
                ("/api/deadlines/parse/", {"text": "физика"}),
                (
                    "/api/deadlines/",
                    {**DRAFT, "attachments": ["photo:pic", "document:doc"]},
                ),
            ],
        )

    async def test_retry(self):
        await self.send(text="/deadline")
        await self.send(document=FILE)
        await self.send(document=FILE)
        self.assertFalse(self.requests)
        await self.send(text="?")
        await self.send(text="физика")
        yes, _ = self.buttons()
        await self.send(yes)
        self.assertEqual(self.requests[-1][1]["attachments"], ["document:doc"])

    async def test_cancel(self):
        await self.send(text="/deadline")
        await self.send(text="физика")
        old, no = self.buttons()
        await self.send(no)
        await self.send(text="/deadline")
        await self.send(text="новое задание")
        yes, _ = self.buttons()
        await self.send(old)
        await self.send(text="/cancel")
        await self.send(yes)
        self.assertEqual(
            [path for path, _ in self.requests], ["/api/deadlines/parse/"] * 2
        )

    async def test_week(self):
        with patch("handlers.get_deadlines.datetime") as clock:
            clock.now.return_value = datetime(2027, 1, 3)
            await self.send(text="/get_deadlines")
        self.assertEqual(
            self.requests,
            [{"start": "2026-12-28", "end": "2027-01-03", "tg_uid": "42"}],
        )
        self.assertEqual(
            self.telegram.call_args.args[0].rich_message.blocks[-1].text,
            "Дедлайнов нет.",
        )

    async def test_all(self):
        self.results = [
            {"id": 1, **DRAFT},
            {"id": 2, **DRAFT, "subject": "Алгебра", "homework": "Тест"},
            {"id": 3, **DRAFT, "date": "2025-01-01", "homework": "Практика"},
        ]
        await self.send(text="/all_deadlines")
        self.assertEqual(
            self.requests,
            [{"start": "0001-01-01", "end": "9999-12-31", "tg_uid": "42"}],
        )
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertEqual(
            [b.text for b in blocks[1:]],
            [
                "Алгебра",
                "18.12.2026 - Тест",
                "Физика",
                "01.01.2025 - Практика",
                "18.12.2026 - Сдать лабораторную",
            ],
        )

    async def test_missing_profile(self):
        with patch("shared.api.DeadlineApi.get_deadlines") as fetch:
            fetch.side_effect = AppApiError(404, "Нет профиля", "USER_NOT_FOUND")
            await self.send(text="/get_deadlines")
        self.telegram.assert_awaited_once()
        self.assertIn("/login", self.telegram.call_args.args[0].text)

    def schedule_button(self) -> str:
        button = self.telegram.call_args.args[0].reply_markup.inline_keyboard[0][0]
        self.assertEqual(button.text, "Показать дедлайны")
        return button.callback_data

    async def test_day_files(self):
        with patch("handlers.week.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 17)
            await self.send(text="/day")
            today = self.schedule_button()
            await self.send(text="/nextday")
            tomorrow = self.schedule_button()
        await self.send(today, uid=43)
        self.assertFalse(self.requests)
        await self.send(today)
        self.assertEqual(
            self.requests[-1],
            {"start": "2026-12-17", "end": "2026-12-17", "tg_uid": "42"},
        )
        self.results = [
            {"id": 1, **DRAFT, "attachments": ["photo:pic", "document:doc"]}
        ]
        await self.send(tomorrow)
        self.assertEqual(
            self.requests[-1],
            {"start": "2026-12-18", "end": "2026-12-18", "tg_uid": "42"},
        )
        self.assert_rich_files()

    def assert_rich_files(self):
        message = self.telegram.call_args.args[0]
        self.assertIsInstance(message, SendRichMessage)
        files = {}
        payload = self.bot.session.prepare_value(
            message.rich_message, bot=self.bot, files=files
        )
        self.assertFalse(files)
        blocks = json.loads(payload)["blocks"]
        self.assertIn(DRAFT["homework"], blocks[-3]["text"])
        self.assertEqual(blocks[-2]["photo"]["media"], "pic")
        self.assertEqual(blocks[-1]["document"]["media"], "doc")

    async def test_rich_files_in_both_lists(self):
        self.results = [
            {"id": 1, **DRAFT, "attachments": ["photo:pic", "document:doc"]}
        ]
        for command in ("/get_deadlines", "/all_deadlines"):
            self.telegram.reset_mock()
            await self.send(text=command)
            self.telegram.assert_awaited_once()
            self.assert_rich_files()

    async def test_rejected_rich_media(self):
        self.results = [
            {"id": 1, **DRAFT, "attachments": ["photo:pic", "document:doc"]}
        ]
        rejected = TelegramBadRequest(method=AsyncMock(), message="Bad media")
        self.telegram.side_effect = [rejected, True, True, True]
        await self.send(text="/get_deadlines")
        _, text, photo, document = [
            call.args[0] for call in self.telegram.await_args_list
        ]
        self.assertIn(DRAFT["homework"], text.rich_message.blocks[-1].text)
        self.assertEqual(photo.photo, "pic")
        self.assertEqual(document.document, "doc")

    async def test_week_navigation_deadlines(self):
        await self.send(text="/week 2026-12-31")
        await self.send(self.schedule_button())
        await self.send("week:42:2026-12-28:day4")
        await self.send(self.schedule_button())
        await self.send("week:42:2026-12-28:next")
        await self.send(self.schedule_button())
        self.assertEqual(
            self.requests,
            [
                {"start": "2026-12-28", "end": "2027-01-02", "tg_uid": "42"},
                {"start": "2027-01-01", "end": "2027-01-01", "tg_uid": "42"},
                {"start": "2027-01-04", "end": "2027-01-09", "tg_uid": "42"},
            ],
        )

    async def test_delete_deadline(self) -> None:
        self.results = [
            {"id": i, **DRAFT, "group": "221-361", "homework": "Текст " * 100}
            for i in range(1, 6)
        ]
        await self.send(text="/delete_deadline")
        self.assertEqual(self.requests[0]["deletable_only"], "true")
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertIn("1 из 2", blocks[1].text)
        await self.send(blocks[-1].buttons[0].callback_data)
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertIn("2 из 2", blocks[1].text)
        ask = blocks[-3].buttons[0].callback_data
        await self.send(ask)
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertIn("221-361", blocks[2].text)
        self.assertEqual(blocks[3].text, "Текст " * 100)
        cancel, yes = [button.callback_data for button in blocks[-1].buttons]
        await self.send(cancel)
        self.assertIn(
            "2 из 2", self.telegram.call_args.args[0].rich_message.blocks[1].text
        )
        await self.send(ask)
        await self.send(yes, uid=43)
        self.assertTrue(self.telegram.call_args.args[0].show_alert)
        self.assertEqual(len(self.results), 5)
        await self.send(yes)
        self.assertEqual(self.requests[-2], ("DELETE", "/api/deadlines/5/"))
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertIn("удалён", blocks[1].text)
        self.assertIn("1 из 1", blocks[2].text)
        await self.send(yes)
        self.assertIn(
            "уже удалён", self.telegram.call_args.args[0].rich_message.blocks[1].text
        )
        self.assertEqual(len(self.results), 4)

    async def test_delete_empty(self) -> None:
        await self.send(text="/delete_deadline")
        blocks = self.telegram.call_args.args[0].rich_message.blocks
        self.assertIn("Нет доступных", blocks[-1].text)
