import asyncio
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, call, patch
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendRichMessage
from redis.asyncio import Redis
from redis.exceptions import ConnectionError
from shared.api import ApiError, ScheduleApi
from shared.schemas.schedule import ScheduleRequest, ScheduleResponse

from reminders import consume_reminders, send_reminder


class ReminderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.bot = AsyncMock(spec=Bot)
        self.api = AsyncMock(spec=ScheduleApi)
        self.api.get_schedule.return_value = ScheduleResponse(lessons=[])

    async def test_queue(self) -> None:
        redis = AsyncMock(spec=Redis)
        redis.blpop = AsyncMock(
            side_effect=[
                ConnectionError(),
                None,
                ("tg:reminders", "bad"),
                ("tg:reminders", "-10"),
                ("tg:reminders", "11"),
                ("tg:reminders", "22"),
                ("tg:reminders", "33"),
                asyncio.CancelledError(),
            ]
        )
        self.api.get_schedule.side_effect = [
            ApiError(404, "missing"),
            ScheduleResponse(lessons=[]),
            ScheduleResponse(lessons=[]),
        ]
        self.bot.send_rich_message.side_effect = [
            TelegramForbiddenError(
                method=AsyncMock(spec=SendRichMessage), message="blocked"
            ),
            None,
        ]
        day = datetime.now(ZoneInfo("Europe/Moscow")).date()
        with (
            patch("reminders.asyncio.sleep") as sleep,
            self.assertLogs("reminders", level="WARNING"),
            self.assertRaises(asyncio.CancelledError),
        ):
            await consume_reminders(redis, self.bot, self.api)
        sleep.assert_awaited_once_with(5)
        redis.blpop.assert_awaited_with("tg:reminders", timeout=5)
        self.assertEqual(
            self.api.get_schedule.await_args_list,
            [
                call(ScheduleRequest(start=day, end=day), tg_uid=uid)
                for uid in (11, 22, 33)
            ],
        )
        sent = self.bot.send_rich_message.await_args_list
        self.assertEqual([item.kwargs["chat_id"] for item in sent], [22, 33])
        message = sent[-1].kwargs
        self.assertIn("занятий нет", message["rich_message"].markdown)
        self.assertEqual(
            message["reply_markup"].inline_keyboard[0][0].callback_data,
            f"schedule_tasks:33:{day}:{day}",
        )

    async def test_rate_limit(self) -> None:
        self.bot.send_rich_message.side_effect = [
            TelegramRetryAfter(
                method=AsyncMock(spec=SendRichMessage), message="wait", retry_after=3
            ),
            None,
        ]
        with patch("reminders.asyncio.sleep") as sleep:
            await send_reminder(self.bot, self.api, 11)
        sleep.assert_awaited_once_with(3)
        self.assertEqual(self.bot.send_rich_message.await_count, 2)
        self.api.get_schedule.assert_awaited_once()
