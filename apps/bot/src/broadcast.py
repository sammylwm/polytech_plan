import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import AiogramError, TelegramRetryAfter
from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.schemas.admin import BROADCAST, BROADCAST_STATUS, Broadcast


async def deliver(bot: Bot, recipient: int, text: str) -> bool:
    while True:
        try:
            await bot.send_message(recipient, text, parse_mode=None)
            return True
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)
        except AiogramError:
            return False


async def process(redis: Redis, bot: Bot, job: Broadcast) -> None:
    status = await redis.hgetall(BROADCAST_STATUS)
    sent = failed = 0
    if status.get("job_id") == job.job_id:
        sent = int(status["sent"])
        failed = int(status["failed"])
    else:
        await redis.hset(
            BROADCAST_STATUS,
            mapping={
                "job_id": job.job_id,
                "total": len(job.recipients),
                "sent": 0,
                "failed": 0,
            },
        )
    for recipient in job.recipients[sent + failed :]:
        if await deliver(bot, recipient, job.text):
            sent += 1
        else:
            failed += 1
        await redis.hset(BROADCAST_STATUS, mapping={"sent": sent, "failed": failed})
        await asyncio.sleep(0.06)
    await redis.delete(BROADCAST)


async def consume_broadcasts(redis: Redis, bot: Bot) -> None:
    while True:
        try:
            payload = await redis.get(BROADCAST)
            if payload:
                await process(redis, bot, Broadcast.model_validate_json(payload))
        except (RedisError, ValueError) as exc:
            logging.getLogger(__name__).warning(
                "Ошибка рассылки (%s)", type(exc).__name__
            )
        await asyncio.sleep(2)
