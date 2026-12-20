from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.lib import AppHTTPException
from shared.schemas.schedule import SCHEDULE_CHANGES, ScheduleChanges
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from core.models import User, db_helper
from lib.alerts import report
from routers.schedule.crud import refresh_schedule


async def get_reminders(redis: Redis) -> list[int]:
    try:
        return await enqueue_reminders(redis)
    except Exception as exc:
        await report(redis, "Планировщик", type(exc).__name__)
        raise


async def enqueue_reminders(redis: Redis) -> list[int]:
    now = datetime.now(ZoneInfo("Europe/Moscow"))

    if now.isoweekday() == 7:
        return []

    now_minute = now.time().replace(second=0, microsecond=0)

    async with db_helper.session_factory() as session:
        stmt = select(User.tg_uid).where(
            User.reminder_enabled.is_(True),
            User.reminder_time == now_minute,
        )
        users = list((await session.scalars(stmt)).all())

    if users:
        await redis.rpush("tg:reminders", *users)

    return users


async def check_schedules(redis: Redis) -> None:
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    recipients: dict[str, list[int]] = defaultdict(list)
    async with db_helper.session_factory() as session:
        rows = await session.execute(
            select(User.group, User.tg_uid).where(User.reminder_enabled.is_(True))
        )
        for owner, uid in rows:
            recipients[owner].append(uid)

    for owner, users in recipients.items():
        try:
            async with db_helper.session_factory.begin() as session:
                removed, added = await refresh_schedule(session, owner, today)
                if removed or added:
                    event = ScheduleChanges(
                        recipients=users, removed=removed, added=added
                    )
                    await redis.rpush(SCHEDULE_CHANGES, event.model_dump_json())
        except (
            AppHTTPException,
            RedisError,
            SQLAlchemyError,
            ValueError,
            TimeoutError,
            OSError,
        ) as exc:
            await report(redis, "Проверка расписания", type(exc).__name__)
