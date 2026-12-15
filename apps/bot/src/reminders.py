import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from aiogram import Bot
from aiogram.exceptions import AiogramError, TelegramRetryAfter
from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.api import ApiError, ScheduleApi
from shared.lib import AppHTTPException

from handlers.get_deadlines import deadlines_keyboard
from handlers.week import day_message

logger = logging.getLogger(__name__)


async def send_reminder(bot: Bot, schedule_api: ScheduleApi, tg_uid: int) -> None:
    day = datetime.now(ZoneInfo("Europe/Moscow")).date()
    message = await day_message(schedule_api, tg_uid, day)
    keyboard = deadlines_keyboard(tg_uid, day, day)
    for attempt in range(2):
        try:
            await bot.send_rich_message(
                chat_id=tg_uid, rich_message=message, reply_markup=keyboard
            )
            return
        except TelegramRetryAfter as exc:
            if attempt:
                raise
            await asyncio.sleep(exc.retry_after)


async def consume_reminders(redis: Redis, bot: Bot, schedule_api: ScheduleApi) -> None:
    while True:
        try:
            item = await redis.blpop("tg:reminders", timeout=5)
        except (RedisError, UnicodeDecodeError) as exc:
            logger.warning("Ошибка чтения очереди напоминаний (%s)", type(exc).__name__)
            await asyncio.sleep(5)
            continue
        if item is None:
            continue
        _, raw_id = item
        if (
            not raw_id.isdecimal()
            or len(raw_id) > 16
            or not 0 < (tg_uid := int(raw_id)) < 2**52
        ):
            logger.warning("Некорректный Telegram ID в очереди напоминаний")
            continue
        try:
            await send_reminder(bot, schedule_api, tg_uid)
        except (
            ApiError,
            httpx.HTTPError,
            AppHTTPException,
            ValueError,
            AiogramError,
        ) as exc:
            logger.warning("Не удалось отправить расписание (%s)", type(exc).__name__)
