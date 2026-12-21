import logging

import httpx
from aiogram.types import ErrorEvent, Message, Update
from shared.api import ApiError, AppApiError

logger = logging.getLogger(__name__)


def _message_from(update: Update) -> Message | None:
    if update.message is not None:
        return update.message
    callback = update.callback_query
    if callback is not None and isinstance(callback.message, Message):
        return callback.message
    return None


async def on_error(event: ErrorEvent) -> bool:
    exc = event.exception
    message = _message_from(event.update)

    if isinstance(exc, AppApiError):
        if message is None:
            return True
        if exc.name == "USER_NOT_FOUND":
            await message.answer(
                "Войди через /login или укажи группу через /guest для просмотра расписания и дедлайнов."
            )
            return True
        await message.answer(exc.detail, parse_mode=None)
        return True
    if isinstance(exc, ApiError):
        logger.warning("API error %s: %s", exc.status_code, exc.detail)
        if message is not None:
            await message.answer("Не получилось, попробуй позже")
        return True

    if isinstance(exc, httpx.HTTPError):
        logger.warning("HTTP error: %s", exc)
        if message is not None:
            await message.answer("Нет связи с сервисом, попробуй позже")
        return True

    logger.error("Unhandled update error", exc_info=exc)
    if message is not None:
        await message.answer("Что-то пошло не так, попробуй позже")
    return True
