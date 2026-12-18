from datetime import datetime
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy import select

from core.models import User, db_helper
from lib.alerts import report


async def get_reminders(redis: Redis) -> list[int]:
    try:
        return await enqueue_reminders(redis)
    except Exception as exc:
        await report(redis, "Планировщик", type(exc).__name__)
        raise


async def enqueue_reminders(redis: Redis) -> list[int]:
    async with db_helper.session_factory() as session:
        now_minute = (
            datetime.now(ZoneInfo("Europe/Moscow"))
            .time()
            .replace(second=0, microsecond=0)
        )
        stmt = select(User.tg_uid).where(
            User.reminder_enabled == True, User.reminder_time == now_minute
        )
        users = list((await session.scalars(stmt)).all())
    if users:
        await redis.rpush("tg:reminders", *users)
    return users
