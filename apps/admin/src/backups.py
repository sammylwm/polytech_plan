import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.exceptions import AiogramError
from aiogram.types import BufferedInputFile
from httpx import HTTPError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.api import ApiError
from shared.lib import AppHTTPException

from core.api import AdminApi

MSK = timezone(timedelta(hours=3))
logger = logging.getLogger(__name__)


async def send_backup(api: AdminApi, bot: Bot, owner: int) -> int:
    data = await api.backup()
    stamp = datetime.now(MSK).strftime("%Y-%m-%d_%H-%M")
    file = BufferedInputFile(
        data.model_dump_json().encode(), filename=f"polytech_plan_{stamp}.json"
    )
    await bot.send_document(
        owner, file, caption=f"Общий бэкап Polytech Plan · {data.count} записей"
    )
    return data.count


async def nightly_backup(
    redis: Redis, api: AdminApi, bot: Bot, owner: int, now: datetime
) -> None:
    if not 3 <= now.hour < 6:
        return
    key = f"admin:backup:{owner}:{now.date()}"
    if not await redis.set(key, "sending", nx=True, ex=600):
        return
    try:
        await send_backup(api, bot, owner)
    except (
        HTTPError,
        ApiError,
        AppHTTPException,
        ValueError,
        AiogramError,
        TimeoutError,
    ) as exc:
        logger.warning("Ошибка ночного бэкапа (%s)", type(exc).__name__)
        if await redis.set(key + ":alert", "1", nx=True, ex=86400):
            await bot.send_message(
                owner,
                "Не удалось отправить ночной бэкап. Повторы каждые 10 минут до 06:00 МСК. Бэкап также доступен вручную в мониторинге.",
            )
        return
    await redis.set(key, "sent", ex=86400)


async def schedule_backups(redis: Redis, api: AdminApi, bot: Bot, owner: int) -> None:
    while True:
        try:
            await nightly_backup(redis, api, bot, owner, datetime.now(MSK))
        except (RedisError, AiogramError, TimeoutError) as exc:
            logger.warning("Сбой планировщика бэкапов (%s)", type(exc).__name__)
        await asyncio.sleep(60)
