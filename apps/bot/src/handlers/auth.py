from aiogram import Router
from aiogram.filters import Command
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichMessage,
    Message,
)

from core.api import AppApiError
from core.auth import AuthApi
from core.user import UserApi

from .web_login import start_web_login

router = Router()


DELETE_ACCOUNT = "account:delete"


def delete_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="выйти из аккаунта", callback_data=DELETE_ACCOUNT
                )
            ]
        ]
    )


@router.message(Command("login"))
async def login(ms: Message, user_api: UserApi, auth_api: AuthApi):
    """Войти в личный кабинет

    Нажми «Войти в ЛК» и введи логин и пароль на открывшейся странице. Не отправляй их в чат.
    """
    try:
        await user_api.get_user(ms.from_user.id)

    except AppApiError as exc:
        if exc.name != "USER_NOT_FOUND":
            raise
        await ms.answer_rich(
            InputRichMessage(
                markdown=(
                    "# 🎓 Давай познакомимся!\n\n"
                    "Войди в личный кабинет, чтобы продолжить. "
                    "Логин и пароль не нужно отправлять в чат."
                )
            )
        )
        await start_web_login(ms, auth_api)
