from datetime import time

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from shared.api import UserApi
from shared.schemas.user import UserRemindersRequest, UserResponse

from dependencies import CHANGE, READ, access


def register(server: FastMCP) -> None:
    @server.tool(
        annotations=READ,
        description="Профиль текущего пользователя, группа и настройки напоминаний.",
    )
    async def get_profile(ctx: Context) -> UserResponse:
        with access(ctx) as user:
            return await UserApi(user.api).get_user(user.tg_uid)

    @server.tool(
        annotations=CHANGE,
        description="Изменить напоминания по просьбе пользователя. Время в формате HH:MM по Москве.",
    )
    async def update_reminders(
        ctx: Context, enabled: bool | None = None, reminder_time: time | None = None
    ) -> UserResponse:
        if enabled is None and reminder_time is None:
            raise ToolError("Укажи enabled или reminder_time")
        if reminder_time and (
            reminder_time.tzinfo or reminder_time.second or reminder_time.microsecond
        ):
            raise ToolError("Укажи время по Москве в формате HH:MM")
        with access(ctx) as user:
            body = UserRemindersRequest(
                reminder_enabled=enabled, reminder_time=reminder_time
            )
            return await UserApi(user.api).patch_user(body, user.tg_uid)
