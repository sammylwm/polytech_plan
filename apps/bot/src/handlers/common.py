from aiogram import Dispatcher, Router
from aiogram.filters import Command
from aiogram.types import InputRichMessage, Message

from commands import render_help

router = Router()

START_MESSAGE = """# 🎓 Твой учебный помощник

Здесь можно смотреть расписание, добавлять задания и настраивать напоминания.

Для входа в личный кабинет отправь /login.
Для просмотра расписания и дедлайнов без входа отправь /guest.
Все команды и примеры - в /help.
"""


@router.message(Command("start"))
async def start(ms: Message) -> None:
    """Начать работу с ботом

    Показывает приветствие и подсказывает, как войти в личный кабинет.
    """
    await ms.answer_rich(InputRichMessage(markdown=START_MESSAGE))


@router.message(Command("help"))
async def show_help(ms: Message, dispatcher: Dispatcher) -> None:
    """Справка по командам

    Показывает все команды бота с описаниями и примерами.
    """
    await ms.answer_rich(InputRichMessage(markdown=render_help(dispatcher)))
