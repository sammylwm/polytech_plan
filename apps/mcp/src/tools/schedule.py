from datetime import date

from mcp.server.fastmcp import Context, FastMCP
from shared.api import ScheduleApi
from shared.schemas.schedule import ScheduleRequest, ScheduleResponse

from dependencies import READ, access, period_end


def register(server: FastMCP) -> None:
    @server.tool(
        annotations=READ,
        description="Расписание текущего пользователя за день или период включительно. Группа определяется автоматически по профилю, не спрашивай её. Даты YYYY-MM-DD. Для экзаменов и зачётов укажи session=true.",
    )
    async def get_schedule(
        ctx: Context, start: date, end: date | None = None, session: bool = False
    ) -> ScheduleResponse:
        with access(ctx) as user:
            body = ScheduleRequest(
                start=start, end=period_end(start, end), session=session
            )
            return await ScheduleApi(user.api).get_schedule(body, user.tg_uid)
