import asyncio
import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.schemas.admin import STREAM


async def report(redis: Redis, source: str, error: str) -> None:
    try:
        async with asyncio.timeout(1):
            await redis.xadd(
                STREAM,
                {"source": source, "error": error},
                maxlen=100,
                approximate=False,
            )
    except (TimeoutError, RedisError):
        logging.getLogger(__name__).warning("Не удалось записать ошибку мониторинга")
