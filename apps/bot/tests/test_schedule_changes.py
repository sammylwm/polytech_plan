import asyncio
import unittest
from datetime import date, time
from unittest.mock import AsyncMock, patch

from shared.schemas.schedule import SCHEDULE_CHANGES, Lesson, PairTime, ScheduleChanges

from schedule_changes import consume_changes, messages


class ChangeTests(unittest.IsolatedAsyncioTestCase):
    async def test_delivery(self) -> None:
        lesson = Lesson(
            subject="Физика",
            pair=1,
            pair_time=PairTime(start=time(9), end=time(10)),
            date_lesson=date(2026, 12, 21),
            rooms=["101"],
        )
        event = ScheduleChanges(
            recipients=[11, 12],
            removed=[lesson, lesson.model_copy(update={"pair": 2})],
            added=[
                lesson.model_copy(update={"rooms": ["202"]}),
                lesson.model_copy(update={"pair": 3}),
            ],
        )
        redis = AsyncMock()
        redis.blpop.side_effect = [
            (SCHEDULE_CHANGES, "bad"),
            (SCHEDULE_CHANGES, event.model_dump_json()),
            asyncio.CancelledError(),
        ]
        bot = AsyncMock()
        with (
            patch("schedule_changes.asyncio.sleep"),
            self.assertRaises(asyncio.CancelledError),
        ):
            await consume_changes(redis, bot)
        self.assertEqual(
            [x.args[0] for x in bot.send_message.await_args_list], [11, 12]
        )
        text = bot.send_message.await_args.args[1]
        for word in (
            "Было",
            "Стало",
            "101",
            "202",
            "Отменено",
            "Добавлено",
            "21.12.2026",
            "Физика",
        ):
            self.assertIn(word, text)
        event.added = [lesson] * 200
        parts = messages(event)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(part) <= 4096 for part in parts))
