import hmac
import json
import time
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

import httpx
from aiogram import Bot, Dispatcher
from aiogram.types import Message, Update
from pydantic import ValidationError
from shared.schemas.admin import Backup, Table

from backups import MSK, nightly_backup
from handlers import make_router
from main import create_app
from settings.config import Settings

TOKEN = "123:test"
CONFIG = Settings.model_validate(
    {
        "app": {
            "token": TOKEN,
            "owner_id": 42,
            "public_url": "https://example.org/monitor",
        },
        "core": {"api_secret": "a" * 32},
    }
)
USER = {
    "id": 1,
    "tg_uid": 42,
    "group": "123-456",
    "fio": "Тест",
    "reminder_time": "08:00:00",
    "reminder_enabled": True,
}
FILE = {"table": "users", "version": 1, "rows": [USER]}


def signed(uid: int = 42, age: int = 0) -> str:
    fields = {
        "user": json.dumps({"id": uid, "first_name": "Test"}),
        "auth_date": str(int(time.time()) - age),
    }
    key = hmac.digest(b"WebAppData", TOKEN.encode(), "sha256")
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    fields["hash"] = hmac.digest(key, check.encode(), "sha256").hex()
    return urlencode(fields)


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        app = create_app(CONFIG)
        self.api = app.state.api = AsyncMock()
        self.redis = app.state.redis = AsyncMock()
        self.bot = app.state.bot = AsyncMock()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://test",
            headers={"X-Telegram-Init-Data": signed()},
        )
        self.addAsyncCleanup(self.client.aclose)

    async def test_access(self) -> None:
        for raw in (
            "",
            signed(43),
            signed(age=910),
            signed(age=-100),
            signed() + "0",
            signed() + "&user=x",
        ):
            response = await self.client.get(
                "/api/counts", headers={"X-Telegram-Init-Data": raw}
            )
            self.assertEqual(response.status_code, 403)
        self.api.counts.assert_not_called()
        self.api.counts.return_value = {"users": 3}
        response = await self.client.get("/api/counts")
        self.assertEqual(response.json(), {"users": 3})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(
            (await self.client.get("/api/rows/mcp_tokens")).status_code, 422
        )

    async def test_transfer(self) -> None:
        for data in (
            {**FILE, "table": "login_sessions"},
            {**FILE, "rows": [USER, USER]},
            {**FILE, "rows": [{**USER, "extra": 1}]},
        ):
            self.assertEqual(
                (await self.client.post("/api/preview", json=data)).status_code, 422
            )
        self.api.export.return_value = FILE
        await self.client.post("/api/export/users")
        self.assertEqual(self.bot.send_document.await_args.args[0], 42)
        response = await self.client.post(
            "/api/preview", content=self.bot.send_document.await_args.args[1].data
        )
        self.api.restore.assert_not_awaited()
        ticket = {"X-Ticket": response.json()["ticket"]}
        self.api.restore.return_value = {"added": 1}
        self.assertEqual(
            (await self.client.post("/api/import", headers=ticket)).json(), {"added": 1}
        )
        self.assertEqual(
            (await self.client.post("/api/import", headers=ticket)).status_code, 409
        )
        self.api.restore.assert_awaited_once()

    async def test_backup(self) -> None:
        tables = [
            FILE,
            *[
                {"version": 1, "table": t, "rows": []}
                for t in Table
                if t != Table.USERS
            ],
        ]
        self.api.backup.return_value = Backup.model_validate(
            {"version": 1, "tables": tables}
        )
        response = await self.client.post("/api/export/all")
        self.assertEqual(response.json(), {"sent": 1})
        owner, file = self.bot.send_document.await_args.args
        self.assertEqual(owner, 42)
        self.assertTrue(file.filename.endswith(".json"))
        result = (await self.client.post("/api/preview", content=file.data)).json()
        self.assertEqual(result["table"], "all")
        self.assertEqual(result["sample"]["users"], 1)
        self.api.restore.assert_not_awaited()
        self.api.restore.return_value = {"added": 1}
        await self.client.post("/api/import", headers={"X-Ticket": result["ticket"]})
        self.api.restore.assert_awaited_once_with(file.data)
        for invalid in [tables[:-1], [*tables[:-1], FILE]]:
            response = await self.client.post(
                "/api/preview", json={"version": 1, "tables": invalid}
            )
            self.assertEqual(response.status_code, 422)

    async def test_nightly_backup(self) -> None:
        now = datetime(2026, 12, 22, 3, tzinfo=MSK)
        self.api.backup.return_value = Backup.model_validate(
            {
                "version": 1,
                "tables": [{"version": 1, "table": t, "rows": []} for t in Table],
            }
        )
        self.redis.set.side_effect = [True, True, None]
        for hour in (2, 3, 4, 6):
            await nightly_backup(
                self.redis, self.api, self.bot, 42, now.replace(hour=hour)
            )
        self.assertEqual(self.redis.set.await_count, 3)
        self.assertTrue(self.redis.set.await_args_list[0].kwargs["nx"])
        self.assertEqual(
            self.redis.set.await_args_list[1].args,
            ("admin:backup:42:2026-12-22", "sent"),
        )
        self.bot.send_document.assert_awaited_once()
        self.assertEqual(self.bot.send_document.await_args.args[0], 42)

    async def test_backup_retry(self) -> None:
        self.api.backup.side_effect = httpx.ReadTimeout("test")
        await nightly_backup(
            self.redis, self.api, self.bot, 42, datetime(2026, 12, 22, 3, tzinfo=MSK)
        )
        self.bot.send_document.assert_not_awaited()
        self.bot.send_message.assert_awaited_once()
        self.assertEqual(self.redis.set.await_args_list[0].kwargs["ex"], 600)
        self.assertNotIn(
            "sent", [call.args[1] for call in self.redis.set.await_args_list]
        )

    async def test_personal_chat(self) -> None:
        dp = Dispatcher()
        dp.include_router(make_router(CONFIG.app))
        with patch.object(Message, "answer", new_callable=AsyncMock) as reply:
            async with Bot(TOKEN) as bot:
                for uid, kind in [(43, "private"), (42, "group"), (42, "private")]:
                    update = Update.model_validate(
                        {
                            "update_id": 1,
                            "message": {
                                "message_id": 1,
                                "chat": {"type": kind, "id": uid},
                                "from": {
                                    "id": uid,
                                    "is_bot": False,
                                    "first_name": "Test",
                                },
                                "text": "/start",
                                "date": 1,
                            },
                        }
                    )
                    await dp.feed_update(bot, update)
                    self.assertEqual(
                        reply.await_count, int(uid == 42 and kind == "private")
                    )

            keyboard = reply.await_args.kwargs["reply_markup"]
            self.assertEqual(
                keyboard.inline_keyboard[0][0].web_app.url,
                "https://example.org/monitor/",
            )

    def test_public_url(self) -> None:
        for url in ("https://example.org/", "https://example.org/monitor/"):
            config = Settings.model_validate(
                {
                    "app": {**CONFIG.app.model_dump(), "public_url": url},
                    "core": CONFIG.core,
                }
            )
            self.assertEqual(str(config.app.public_url), url)
        for url in (
            "http://example.org/monitor/",
            "https://example.org/monitor/?q=1",
            "https://example.org/monitor/#test",
            "https://user:pass@example.org/monitor/",
        ):
            with self.assertRaises(ValidationError):
                Settings.model_validate(
                    {
                        "app": {**CONFIG.app.model_dump(), "public_url": url},
                        "core": CONFIG.core,
                    }
                )

    async def test_delivery(self) -> None:
        import asyncio

        from alerts import CURSOR, notify

        redis = AsyncMock()
        redis.get.return_value = None
        redis.xread.return_value = [
            ["admin:errors", [("1000-0", {"source": "API", "error": "RuntimeError"})]]
        ]
        redis.set.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await notify(redis, self.bot, 42)
        redis.set.assert_awaited_once_with(CURSOR, "1000-0")
        self.assertEqual(self.bot.send_message.await_args.args[0], 42)
        self.assertIn("RuntimeError", self.bot.send_message.await_args.args[1])

    async def test_broadcast(self) -> None:
        from shared.schemas.admin import BROADCAST, Audience, Broadcast

        self.api.audience.return_value = Audience(recipients=[42, 43])
        path = "/api/broadcast"
        for text in ("   ", "x" * 4097):
            self.assertEqual(
                (await self.client.post(path + "/preview", content=text)).status_code,
                422,
            )
        response = await self.client.post(path + "/preview", content="Привет <всем>")
        self.assertEqual(response.json()["count"], 2)
        self.redis.set.assert_not_called()
        headers = {"X-Ticket": response.json()["ticket"]}
        self.redis.set.return_value = True
        self.assertEqual(
            (await self.client.post(path, headers=headers)).status_code, 200
        )
        self.assertEqual(
            (await self.client.post(path, headers=headers)).status_code, 409
        )
        self.redis.set.assert_awaited_once()
        key, body = self.redis.set.await_args.args
        self.assertEqual(key, BROADCAST)
        job = Broadcast.model_validate_json(body)
        self.assertEqual(job.recipients, [42, 43])
        self.assertEqual(job.text, "Привет <всем>")
        self.redis.get.return_value = body
        self.redis.hgetall.return_value = {}
        self.assertEqual(
            (await self.client.get(path)).json(),
            {"active": True, "sent": 0, "failed": 0, "total": 2},
        )
