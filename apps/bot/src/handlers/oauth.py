import re

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from shared.api import ApiError, AppApiError, AuthApi, McpTokenApi, UserApi
from shared.schemas.auth import AuthResponse
from shared.schemas.mcp import OAuthDecision

from .web_login import start_web_login

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)


async def consent(message: Message, identifier: str) -> None:
    await message.answer(
        "Подключить ChatGPT к Polytech Plan?\n\n"
        "ChatGPT получит доступ к профилю и расписанию, сможет создавать и удалять задания группы и изменять напоминания. "
        "Подтверждай только собственный запрос. Отозвать доступ можно через /oauth_revoke.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Разрешить", callback_data=f"oauth:yes:{identifier}"
                    ),
                    InlineKeyboardButton(
                        text="Отмена", callback_data=f"oauth:no:{identifier}"
                    ),
                ]
            ]
        ),
    )


@router.message(
    Command(re.compile("^start$"), magic=F.args.regexp(r"^oauth_[a-f0-9]{32}$"))
)
async def start_oauth(
    message: Message, command: CommandObject, user_api: UserApi, auth_api: AuthApi
) -> None:
    if not message.from_user or not command.args:
        return
    identifier = command.args.removeprefix("oauth_")
    try:
        await user_api.get_user(message.from_user.id)
    except AppApiError as exc:
        if exc.name != "USER_NOT_FOUND":
            raise

        async def after_login(sent: Message, result: AuthResponse) -> None:
            await consent(sent, identifier)

        await start_web_login(message, auth_api, on_success=after_login)
        return
    await consent(message, identifier)


@router.callback_query(F.data.regexp(r"^oauth:(yes|no):[a-f0-9]{32}$"))
async def confirm(callback: CallbackQuery, mcp_api: McpTokenApi) -> None:
    message = callback.message
    if (
        not isinstance(message, Message)
        or message.chat.type != ChatType.PRIVATE
        or message.chat.id != callback.from_user.id
        or not callback.data
    ):
        await callback.answer(
            "Подтверждение доступно только в своём личном чате.", show_alert=True
        )
        return
    _, choice, identifier = callback.data.split(":")
    await callback.answer()
    try:
        result = await mcp_api.decide_oauth(
            callback.from_user.id,
            OAuthDecision(identifier=identifier, allow=choice == "yes"),
        )
    except ApiError as exc:
        if exc.status_code != 400:
            raise
        await message.edit_text(
            "Запрос истёк или уже обработан. Начни подключение заново в ChatGPT."
        )
        return
    if not result.pin:
        await message.edit_text("Подключение отменено.")
        return
    await message.answer(
        f"Код подключения <code>{result.pin}</code>\n\nВведи его только на открытой тобой странице Polytech Plan. Не отправляй код в ChatGPT или другим людям.",
        parse_mode="HTML",
        protect_content=True,
    )
    await message.edit_text(
        "Для завершения подключения вернись на страницу Polytech Plan."
    )


@router.message(Command("oauth_revoke"))
async def revoke(message: Message, mcp_api: McpTokenApi) -> None:
    """Отозвать все подключения ChatGPT через OAuth"""
    if message.from_user:
        await mcp_api.revoke_oauth(message.from_user.id)
        await message.answer("Доступ ChatGPT через OAuth отозван. Токен /mcp сохранён.")
