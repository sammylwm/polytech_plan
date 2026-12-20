import unittest
from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

from shared.schemas.schedule import SCHEDULE_CHANGES, Lesson, PairTime, ScheduleChanges

from routers.schedule import crud
from scheduler import check_schedules


class ScheduleTests(unittest.IsolatedAsyncioTestCase):
    async def test_refresh(self) -> None:
        monday = date(2026, 12, 14)
        today = date(2026, 12, 15)
        following = date(2026, 12, 21)
        lesson = Lesson(
            subject="А",
            pair=1,
            pair_time=PairTime(start=time(9), end=time(10)),
            date_lesson=today,
            rooms=["1", "2"],
        )
        other = lesson.model_copy(update={"subject": "Б"})
        fresh = lesson.model_copy(update={"rooms": ["3"]})
        past = lesson.model_copy(update={"date_lesson": monday})
        future = lesson.model_copy(update={"date_lesson": following})
        source = [other, fresh, future]
        with (
            patch.object(crud, "_fetch_group", return_value=source),
            patch.object(crud, "_load_weeks", return_value={}) as load,
            patch.object(crud, "_save_week") as save,
            patch.object(crud, "_save_subjects"),
        ):
            db = AsyncMock()
            self.assertEqual(await crud.refresh_schedule(db, "A-1", today), ([], []))
            self.assertEqual(save.await_count, 2)
            load.return_value = {monday: [past, lesson, other], following: []}
            self.assertEqual(
                await crud.refresh_schedule(db, "A-1", today),
                ([lesson], [fresh, future]),
            )
            load.return_value = {
                monday: [fresh, other.model_copy(update={"rooms": ["2", "1"]})],
                following: [future],
            }
            self.assertEqual(await crud.refresh_schedule(db, "A-1", today), ([], []))

    async def test_enqueue(self) -> None:
        redis = AsyncMock()
        lesson = Lesson(
            subject="А",
            pair=1,
            pair_time=PairTime(start=time(9), end=time(10)),
            date_lesson=date(2026, 12, 21),
        )
        with (
            patch("scheduler.db_helper") as helper,
            patch(
                "scheduler.refresh_schedule",
                side_effect=[ValueError(), ([lesson], []), ([], [])],
            ) as refresh,
        ):
            db = MagicMock()
            db.execute = AsyncMock(
                return_value=[("bad", 10), ("a", 11), ("a", 12), ("b", 13)]
            )
            helper.session_factory.return_value.__aenter__.return_value = db
            await check_schedules(redis)
            self.assertEqual(refresh.await_count, 3)
            redis.rpush.assert_awaited_once()
            key, raw = redis.rpush.await_args.args
            self.assertEqual(key, SCHEDULE_CHANGES)
            self.assertEqual(
                ScheduleChanges.model_validate_json(raw),
                ScheduleChanges(recipients=[11, 12], removed=[lesson], added=[]),
            )
