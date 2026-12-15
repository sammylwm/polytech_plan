import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.filters import CommandObject
from shared.api import ScheduleApi, UserApi
from shared.schemas.schedule import Lesson, ScheduleRequest, ScheduleResponse

from handlers.week import command_session


class SessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.ms = AsyncMock()
        self.ms.from_user = SimpleNamespace(id=42)
        self.users = AsyncMock(spec=UserApi)
        self.users.get_user.return_value = SimpleNamespace(group="241-361")
        self.api = AsyncMock(spec=ScheduleApi)
        self.api.get_schedule.return_value = ScheduleResponse(lessons=[])

    async def session(self, args: str | None = None) -> None:
        await command_session(
            self.ms, CommandObject(command="session", args=args), self.api, self.users
        )

    async def test_schedule(self) -> None:
        start = date(2026, 12, 12)
        self.api.get_schedule.return_value = ScheduleResponse(
            lessons=[
                Lesson.model_validate(
                    {
                        "subject": "Математика",
                        "type": "Экзамен",
                        "pair": 1,
                        "pair_time": {"start": "09:00", "end": "10:30"},
                        "date_lesson": day,
                    }
                )
                for day in [date(2027, 1, 18), date(2027, 1, 17)]
            ]
        )
        await self.session(start.isoformat())
        self.api.get_schedule.assert_awaited_once_with(
            ScheduleRequest(session=True, start=start, end=start + timedelta(days=89)),
            tg_uid=42,
        )
        blocks = self.ms.answer_rich.await_args.args[0].blocks
        self.assertIn("17.01", blocks[2].summary)
        self.assertIn("18.01", blocks[3].summary)
        self.assertIn("Математика (Экзамен)", blocks[3].blocks[1].text.text)

    async def test_empty(self) -> None:
        await self.session()
        self.assertTrue(self.api.get_schedule.await_args.args[0].session)
        self.assertIn(
            "нет записей", self.ms.answer_rich.await_args.args[0].blocks[-1].text
        )

    async def test_invalid_date(self) -> None:
        await self.session("2027-02-30")
        self.assertIn("/session", self.ms.answer.await_args.args[0])
        self.api.get_schedule.assert_not_awaited()

    async def test_teacher(self) -> None:
        self.users.get_user.return_value.group = "123"
        await self.session()
        self.ms.answer.assert_awaited_once()
        self.api.get_schedule.assert_not_awaited()
