import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from html import escape

from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)
from shared.api import AuthApi
from shared.schemas.auth import AuthResponse, LoginCreate, LoginLink, LoginStatus

pending: dict[int, asyncio.Task] = {}

OnSuccess = Callable[[Message, AuthResponse], Awaitable[None]]


def login_keyboard(link: LoginLink) -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text="🔐 Войти в ЛК", web_app=WebAppInfo(url=link.login_url)
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


async def default_success(ms: Message, result: AuthResponse) -> None:
    await ms.answer(
        f"✅ <b>Вход выполнен!</b>\n\n👤 {escape(result.fio)}\n"
        f"🎓 Твоя группа или ID: <b>{escape(str(result.group))}</b>\n\n"
        "Время и статус уведомлений можно изменить кнопками в /profile.",
        parse_mode="HTML",
    )


async def start_web_login(
    ms: Message, api: AuthApi, *, on_success: OnSuccess = default_success
) -> None:
    if not ms.from_user:
        return
    owner = ms.from_user.id
    link = await api.create_session(LoginCreate(owner=owner, user_id=owner))
    minutes = max(link.expires_in // 60, 1)
    sent = await ms.answer(
        "🔐 Нажми кнопку и введи логин и пароль от личного кабинета.\n\n"
        "Пароль вводится на защищённой странице и не попадает в переписку с ботом. "
        f"Ссылка действует {minutes} мин.",
        reply_markup=login_keyboard(link),
    )
    previous = pending.pop(owner, None)
    if previous is not None:
        previous.cancel()
    task = asyncio.create_task(
        wait_login(sent, api, link, on_success), name=f"login:{owner}"
    )
    pending[owner] = task
    task.add_done_callback(
        lambda done: pending.pop(owner, None) if pending.get(owner) is done else None
    )


async def wait_login(
    ms: Message,
    api: AuthApi,
    link: LoginLink,
    on_success: OnSuccess,
) -> None:
    result: LoginStatus = LoginStatus(status="expired")
    status = "expired"
    deadline = asyncio.get_running_loop().time() + link.expires_in + 2
    while asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(2)
        result = await api.get_login_session(link.id)
        status = result.status
        if status != "pending":
            break

    with suppress(TelegramAPIError):
        await ms.edit_reply_markup(reply_markup=None)
    if status == "ready" and result.fio is not None and result.group is not None:
        auth = AuthResponse(group=result.group, fio=result.fio)
        await on_success(ms, auth)
    elif status == "failed":
        await ms.answer("Слишком много неудачных попыток, попробуйте позже")
    else:
        await ms.answer("Время истекло. отправьте заново /login")
