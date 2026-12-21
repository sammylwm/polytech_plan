from aiogram import F, Router
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichMessage,
    Message,
)
from pydantic import ValidationError
from shared.api import AppApiError, AuthApi, UserApi
from shared.schemas.user import GuestRequest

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
async def login(
    ms: Message, user_api: UserApi, auth_api: AuthApi, state: FSMContext
) -> None:
    """Войти в личный кабинет

    Нажми «Войти в ЛК» и введи логин и пароль на открывшейся странице. Не отправляй их в чат.
    """
    if not ms.from_user:
        return
    if await state.get_state() == Guest.group.state:
        await state.clear()
    try:
        user = await user_api.get_user(ms.from_user.id)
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
    else:
        if not user.is_guest:
            await ms.answer("Ты уже вошёл в личный кабинет. Профиль - /profile.")
            return
    await start_web_login(ms, auth_api)


class Guest(StatesGroup):
    group = State()


@router.message(Command("guest"), StateFilter(None, Guest))
async def guest(
    ms: Message, command: CommandObject, state: FSMContext, auth_api: AuthApi
) -> None:
    """Войти как гость

    Отправь /guest 221-361 или введи номер группы следующим сообщением. Повтори команду для смены группы. Доступны расписание и просмотр дедлайнов.
    """
    await state.set_state(Guest.group)
    if command.args:
        await save_guest(ms, command.args, state, auth_api)
    else:
        await ms.answer("Отправь номер группы, например 221-361. Отмена - /cancel.")


@router.message(Guest.group, Command("cancel"))
async def cancel_guest(ms: Message, state: FSMContext) -> None:
    """Отменить ввод

    Прерывает выбор группы гостя.
    """
    await state.clear()
    await ms.answer("Выбор группы отменён.")


@router.message(Guest.group, ~F.text.startswith("/"))
async def guest_group(ms: Message, state: FSMContext, auth_api: AuthApi) -> None:
    await save_guest(ms, ms.text or "", state, auth_api)


async def save_guest(
    ms: Message, value: str, state: FSMContext, auth_api: AuthApi
) -> None:
    if not ms.from_user:
        return
    try:
        body = GuestRequest(tg_uid=ms.from_user.id, group=value.strip())
    except ValidationError:
        await ms.answer(
            "Проверь формат номера группы, например 221-361. Отмена - /cancel."
        )
        return
    try:
        user = await auth_api.login_guest(body)
    except AppApiError as exc:
        if exc.name != "USER_ALREADY_EXISTS":
            raise
        await state.clear()
        await ms.answer(
            "Ты уже вошёл в личный кабинет. Чтобы перейти в гостевой режим, сначала выйди через /exit."
        )
        return
    await state.clear()
    await ms.answer(
        f"Гостевой режим - группа {user.group}.\n"
        "Расписание - /day, /nextday, /week и /session.\n"
        "Дедлайны - /get_deadlines, /all_deadlines и /session_deadlines.\n"
        "Сменить группу - /guest. Для управления дедлайнами войди через /login."
    )
