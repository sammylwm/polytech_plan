from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from core.user import UserApi

router = Router()


@router.message(Command("exit"))
async def exit_account(ms: Message, user_api: UserApi):
    """Выход из аккаунта

    Сразу удаляет профиль в боте и завершает сеанс. Чтобы войти снова, отправь /login.
    """
    await user_api.delete_user(ms.from_user.id)
    await ms.answer("Ты вышел из личного кабинета. Для входа отправь /login")
