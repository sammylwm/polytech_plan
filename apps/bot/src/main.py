import asyncio
import logging

import httpx
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums.parse_mode import ParseMode
from aiogram.types import ErrorEvent
from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.api import ApiClient, ApiError, ScheduleApi
from shared.schemas.admin import STREAM

from broadcast import consume_broadcasts
from commands import collect_commands
from error import on_error
from handlers import router
from midleware import ApiMiddleware
from reminders import consume_reminders
from schedule_changes import consume_changes
from settings.config import settings

dp = Dispatcher()
dp.include_router(router)


@dp.errors()
async def on_error_handler(event: ErrorEvent, redis: Redis) -> None:
    exc = event.exception
    if not isinstance(exc, ApiError) or exc.status_code >= 500:
        try:
            async with asyncio.timeout(1):
                await redis.xadd(
                    STREAM,
                    {"source": "Бот", "error": type(exc).__name__},
                    maxlen=100,
                    approximate=False,
                )
        except (TimeoutError, RedisError):
            logging.getLogger(__name__).warning(
                "Не удалось записать ошибку мониторинга"
            )
    await on_error(event)


async def main() -> None:
    bot = Bot(
        settings.app.token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    config = settings.core.redis
    async with (
        bot,
        httpx.AsyncClient() as http_client,
        Redis(
            host=config.host,
            port=config.port,
            password=config.password.get_secret_value(),
            decode_responses=True,
            socket_timeout=10,
        ) as redis,
    ):
        api_client = ApiClient(base_url=settings.core.api.path, client=http_client)
        dp.update.outer_middleware(ApiMiddleware(api_client))
        await bot.set_my_commands(collect_commands(dp))
        await bot.send_message(chat_id=8364931329, text="Бот успешно запущен")
        async with asyncio.TaskGroup() as tasks:
            broadcasts = tasks.create_task(consume_broadcasts(redis, bot))
            changes = tasks.create_task(consume_changes(redis, bot))
            worker = tasks.create_task(
                consume_reminders(redis, bot, ScheduleApi(api_client))
            )
            try:
                await dp.start_polling(bot, redis=redis, close_bot_session=False)
            finally:
                worker.cancel()
                broadcasts.cancel()
                changes.cancel()


if __name__ == "__main__":
    asyncio.run(main())
