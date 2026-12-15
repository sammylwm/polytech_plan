from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

import httpx
from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from shared.api import ApiError, AppApiError
from shared.lib import AppHTTPException
from shared.status import ERRORS_BY_NAME
from starlette.requests import Request

from auth import Access

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
CREATE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
)
CHANGE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False
)


@contextmanager
def access(ctx: Context) -> Iterator[Access]:
    request = ctx.request_context.request
    if not isinstance(request, Request) or not isinstance(
        getattr(request.state, "access", None), Access
    ):
        raise ToolError("Требуется авторизация")
    try:
        yield request.state.access
    except AppApiError as exc:
        error = ERRORS_BY_NAME.get(exc.name or "")
        raise ToolError(error.detail if error else "Запрос отклонён API") from exc
    except AppHTTPException as exc:
        raise ToolError(exc.detail) from exc
    except (ApiError, httpx.HTTPError, ValueError) as exc:
        raise ToolError("Не удалось получить ответ от API") from exc


def period_end(start: date, end: date | None) -> date:
    end = end or start
    if (end - start).days > 365:
        raise ToolError("За один запрос можно получить не более 366 дней")
    return end
