from html import escape

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import Message
from shared.api import McpTokenApi
from shared.schemas.mcp import McpTokenResponse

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
async def issue_token(message: Message, mcp_api: McpTokenApi) -> None:
    """Создать токен MCP в личном чате"""
    if message.from_user:
        await send_token(message, await mcp_api.create(message.from_user.id))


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
