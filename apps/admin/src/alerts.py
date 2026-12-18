import asyncio
import logging
from datetime import UTC, datetime
from typing import cast

from aiogram import Bot
from aiogram.exceptions import AiogramError, TelegramRetryAfter
from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.schemas.admin import STREAM

CURSOR = "admin:cursor"


def event(entry: str, fields: dict[str, str]) -> dict[str, str]:
    timestamp = int(entry.split("-")[0]) / 1000
    return {
        "time": datetime.fromtimestamp(timestamp, UTC).isoformat(),
        "source": fields["source"],
        "error": fields["error"],
    }


async def notify(redis: Redis, bot: Bot, owner: int) -> None:
    while True:
        try:
            cursor = await redis.get(CURSOR) or "0-0"
            streams = cast(
                list[tuple[str, list[tuple[str, dict[str, str]]]]],
                await redis.xread({STREAM: cursor}, count=10, block=5000),
            )
            for _, items in streams:
                lines = []
                for entry, fields in items:
                    item = event(entry, fields)
                    lines.append(
                        f"{item['time'][11:19]} UTC · {item['source']} · {item['error']}"
                    )
                await bot.send_message(
                    owner, "Ошибки Polytech Plan\n" + "\n".join(lines)
                )
                await redis.set(CURSOR, items[-1][0])
                await asyncio.sleep(2)
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)
        except (RedisError, AiogramError) as exc:
            logging.getLogger(__name__).warning(
                "Доставка уведомлений прервана (%s)", type(exc).__name__
            )
            await asyncio.sleep(10)
