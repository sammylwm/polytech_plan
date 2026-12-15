from datetime import date

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from shared.api import DeadlineApi
from shared.schemas.deadline import (
    DeadlineCreate,
    DeadlineParse,
    DeadlineParsed,
    DeadlineRead,
    DeadlineRequest,
)

from dependencies import CHANGE, CREATE, READ, access, period_end


def register(server: FastMCP) -> None:
    @server.tool(
        annotations=READ,
        description="Дедлайны текущего пользователя за день или период включительно. Группа определяется автоматически по профилю, не спрашивай её. session=true для сессии, false для семестра, без фильтра оба. deletable_only=true для доступных к удалению.",
    )
    async def get_deadlines(
        ctx: Context,
        start: date,
        end: date | None = None,
        session: bool | None = None,
        deletable_only: bool = False,
    ) -> list[DeadlineRead]:
        with access(ctx) as user:
            body = DeadlineRequest(
                start=start,
                end=period_end(start, end),
                session=session,
                deletable_only=deletable_only,
            )
            return await DeadlineApi(user.api).get_deadlines(body, user.tg_uid)

    @server.tool(
        annotations=READ,
        description="Разобрать текст задания через ИИ бэкенда и получить черновик без сохранения. Группа студента берётся из профиля. Для преподавателя в тексте нужна одна целевая группа.",
    )
    async def parse_deadline(ctx: Context, request: DeadlineParse) -> DeadlineParsed:
        with access(ctx) as user:
            return await DeadlineApi(user.api).parse_deadline(request, user.tg_uid)

    @server.tool(
        annotations=CREATE,
        description="Создать дедлайн для группы после подтверждения пользователем. Для студента не спрашивай и не передавай group, группа берётся из профиля. Для преподавателя укажи целевую group. Для сессии укажи session=true. Не выдумывай идентификаторы вложений.",
    )
    async def create_deadline(
        ctx: Context, request: DeadlineCreate, confirmed: bool = False
    ) -> DeadlineRead:
        if not confirmed:
            raise ToolError(
                "Покажи задание пользователю и получи подтверждение создания"
            )
        with access(ctx) as user:
            return await DeadlineApi(user.api).create_deadline(request, user.tg_uid)

    @server.tool(
        annotations=CHANGE,
        description="Удалить дедлайн по ID из get_deadlines(deletable_only=true). Сначала уточни у пользователя, какое задание удалить, и запроси подтверждение.",
    )
    async def delete_deadline(
        ctx: Context, deadline_id: int, confirmed: bool = False
    ) -> str:
        if not confirmed:
            raise ToolError("Запроси подтверждение удаления у пользователя")
        with access(ctx) as user:
            await DeadlineApi(user.api).delete_deadline(deadline_id, user.tg_uid)
            return "Дедлайн удалён"
