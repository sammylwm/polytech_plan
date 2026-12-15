from html import escape

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from shared.api import AppApiError, McpTokenApi
from shared.schemas.mcp import McpConnection, McpTokenResponse

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user)


async def send_token(message: Message, result: McpTokenResponse) -> None:
    await message.answer(
        "Сохрани MCP-токен. Он даёт доступ к профилю, расписанию, дедлайнам и напоминаниям. "
        "Передавай его только в настройках доверенного клиента.\n\n"
        f"<code>{escape(result.token)}</code>\n\n"
        "Заголовок подключения - Authorization: Bearer &lt;токен&gt;\n"
        "Перевыпустить - /mcp_rotate, отозвать - /mcp_revoke.",
        parse_mode="HTML",
        protect_content=True,
    )


@router.message(Command("mcp"))
async def show_mcp(message: Message) -> None:
    """Подключить Polytech Plan к ChatGPT или Codex CLI"""
    await message.answer(
        "<b>Как подключить Polytech Plan?</b>\n\n"
        "В ChatGPT подтверди вход через Telegram. Для Codex CLI в терминале понадобится личный токен.\n\n"
        "После подключения ИИ сможет читать профиль и расписание, менять напоминания, создавать и удалять дедлайны группы.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="ChatGPT", callback_data="mcp:gpt")],
                [
                    InlineKeyboardButton(
                        text="Терминал · Codex CLI", callback_data="mcp:cli"
                    )
                ],
            ]
        ),
    )


def chatgpt_guide(connection: McpConnection) -> str:
    if not connection.oauth_enabled or not connection.url:
        return "Вход через ChatGPT пока не настроен. Для подключения через терминал выбери Codex CLI в /mcp."
    return (
        "<b>Подключение в ChatGPT</b>\n\n"
        "1. В браузере открой ChatGPT → Plugins → + → Add custom MCP server. "
        "Если пункта нет, проверь доступ к пользовательским MCP в своём аккаунте.\n\n"
        "2. Укажи имя <code>Polytech Plan</code> и адрес сервера\n"
        f"<code>{escape(connection.url)}</code>\n\n"
        "3. Выбери OAuth и динамическую регистрацию (DCR). Оставь Client ID и Client Secret пустыми. "
        "Подтверди добавление.\n\n"
        "4. На странице Polytech Plan нажми «Открыть Telegram». Если бот попросит, войди в ЛК. "
        "Нажми «Разрешить» и введи 8 цифр из бота на странице Polytech Plan. "
        "Не отправляй код в ChatGPT.\n\n"
        "5. Выбери Polytech Plan в чате и спроси «Какие у меня завтра пары?»\n\n"
        "Отключить все подключения ChatGPT - /oauth_revoke."
    )


def terminal_guide(connection: McpConnection) -> str:
    url = escape(connection.url) if connection.url else "MCP_URL"
    missing = (
        ""
        if connection.url
        else "Публичный адрес не настроен. Замени MCP_URL в команде на адрес сервера с путём /mcp.\n\n"
    )
    return (
        "<b>Подключение в Codex CLI</b>\n\n"
        "1. Если у тебя ещё нет токена, войди через /login и нажми «Получить токен» ниже.\n\n"
        "2. В терминале выполни одну команду для своей оболочки. Вставь токен без слова Bearer и нажми Enter. "
        "Ввод скрыт.\n\n"
        "Fish\n<pre>read -gx -s -P 'Token: ' POLYTECH_MCP_TOKEN</pre>\n"
        "Bash\n<pre>read -rs -p 'Token: ' POLYTECH_MCP_TOKEN &amp;&amp; export POLYTECH_MCP_TOKEN</pre>\n"
        "3. Один раз добавь сервер в том же терминале.\n"
        f"{missing}<pre>codex mcp add polytech-plan --url {url} --bearer-token-env-var POLYTECH_MCP_TOKEN</pre>\n"
        "4. Запусти <code>codex</code> и проверь подключение через <code>/mcp</code> внутри Codex. "
        "В новом терминале повтори шаг 2 перед запуском.\n\n"
        "Заменить токен - /mcp_rotate. Отозвать - /mcp_revoke."
    )


@router.callback_query(F.data.in_({"mcp:gpt", "mcp:cli", "mcp:token"}))
async def mcp_action(callback: CallbackQuery, mcp_api: McpTokenApi) -> None:
    message = callback.message
    if (
        not isinstance(message, Message)
        or message.chat.type != ChatType.PRIVATE
        or message.chat.id != callback.from_user.id
    ):
        await callback.answer("Открой /mcp в личном чате с ботом.", show_alert=True)
        return
    await callback.answer()
    if callback.data == "mcp:token":
        try:
            token = await mcp_api.create(callback.from_user.id)
        except AppApiError as exc:
            if exc.name != "MCP_TOKEN_ALREADY_EXISTS":
                raise
            await message.answer(
                "У тебя уже есть токен. Если потерял его, отправь /mcp_rotate. Старый токен перестанет работать."
            )
            return
        await send_token(message, token)
        return
    connection = await mcp_api.connection()
    if callback.data == "mcp:gpt":
        await message.answer(chatgpt_guide(connection), parse_mode="HTML")
        return
    await message.answer(
        terminal_guide(connection),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Получить токен", callback_data="mcp:token")]
            ]
        ),
    )


@router.message(Command("mcp_rotate"))
async def rotate_token(message: Message, mcp_api: McpTokenApi) -> None:
    """Заменить MCP-токен и отключить старый"""
    if message.from_user:
        await send_token(message, await mcp_api.rotate(message.from_user.id))


@router.message(Command("mcp_revoke"))
async def revoke_token(message: Message, mcp_api: McpTokenApi) -> None:
    """Отозвать MCP-токен"""
    if message.from_user:
        await mcp_api.revoke(message.from_user.id)
        await message.answer("MCP-токен отозван.")
