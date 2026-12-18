from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)
from httpx import HTTPError
from shared.api import ApiError

from core.api import AdminApi
from settings.config import AppConfig


def make_router(config: AppConfig) -> Router:
    router = Router()
    router.message.filter(
        F.chat.type == "private",
        F.from_user.id == config.owner_id,
        F.chat.id == config.owner_id,
    )
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Открыть мониторинг",
                    web_app=WebAppInfo(url=str(config.public_url)),
                )
            ]
        ]
    )

    @router.message(Command("start", "admin"))
    async def start(message: Message) -> None:
        await message.answer(
            "Polytech Plan · Мониторинг\n/status - проверить API и базу данных. Здесь будут приходить уведомления об ошибках.",
            reply_markup=keyboard,
        )

    @router.message(Command("status"))
    async def status(message: Message, api: AdminApi) -> None:
        try:
            counts = await api.counts()
            result = "API и PostgreSQL доступны\n" + "\n".join(
                f"{key} · {value}" for key, value in counts.items()
            )
        except (HTTPError, ApiError):
            result = "Не удалось получить данные API"
        await message.answer(result, reply_markup=keyboard)

    return router
