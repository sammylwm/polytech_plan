import asyncio
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qsl

import httpx
import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.exceptions import AiogramError
from aiogram.types import BufferedInputFile
from aiogram.utils.web_app import safe_parse_webapp_init_data
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.api import ApiClient, ApiError
from shared.lib import AppHTTPException
from shared.schemas.admin import (
    BROADCAST,
    BROADCAST_STATUS,
    MAX_BACKUP_BYTES,
    MAX_BYTES,
    STREAM,
    TRANSFER_FILE,
    Backup,
    Broadcast,
    Table,
    Transfer,
)

from alerts import event, notify
from backups import schedule_backups, send_backup
from core.api import AdminApi
from handlers import make_router
from settings.config import Settings


def create_app(config: Settings) -> FastAPI:
    owner = config.app.owner_id
    token = config.app.token.get_secret_value()
    core = config.core
    pending: dict[str, bytes] = {}
    drafts: dict[str, Broadcast] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        dp = Dispatcher()
        dp.include_router(make_router(config.app))
        async with (
            Bot(token) as bot,
            httpx.AsyncClient(
                headers={"X-Admin-Secret": core.api_secret.get_secret_value()},
                timeout=30,
                trust_env=False,
            ) as client,
            Redis(
                host=core.redis_host,
                port=core.redis_port,
                password=core.redis_password.get_secret_value(),
                decode_responses=True,
                socket_timeout=10,
            ) as redis,
            asyncio.TaskGroup() as tasks,
        ):
            api = AdminApi(ApiClient(str(core.api_url), client))
            app.state.api = api
            app.state.bot = bot
            app.state.redis = redis
            polling = tasks.create_task(
                dp.start_polling(
                    bot, api=api, handle_signals=False, close_bot_session=False
                )
            )
            backups = tasks.create_task(schedule_backups(redis, api, bot, owner))
            alerts = tasks.create_task(notify(redis, bot, owner))
            try:
                yield
            finally:
                backups.cancel()
                alerts.cancel()
                polling.cancel()

    app = FastAPI(openapi_url=None, lifespan=lifespan)

    async def check(
        response: Response, x_telegram_init_data: Annotated[str, Header()] = ""
    ) -> None:
        raw = x_telegram_init_data
        try:
            pairs = parse_qsl(
                raw, strict_parsing=True, max_num_fields=32, keep_blank_values=True
            )
            if len(dict(pairs)) != len(pairs) or any(
                "\n" in k + v or "=" in k for k, v in pairs
            ):
                raise ValueError
            data = safe_parse_webapp_init_data(token, raw)
            if (
                not data.user
                or data.user.id != owner
                or not 0 <= time.time() - data.auth_date.timestamp() <= 900
            ):
                raise ValueError
        except (ValueError, TypeError, OverflowError, RecursionError):
            raise HTTPException(
                403, "Открой панель заново через бота владельца"
            ) from None
        response.headers["Cache-Control"] = "no-store"

    router = APIRouter(prefix="/api", dependencies=[Depends(check)])

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        reason = {
            409: "Конфликт записей. Изменения отменены",
            413: "Превышен лимит файла или записей",
            422: "Некорректные данные",
        }
        return JSONResponse(
            {"detail": reason.get(exc.status_code, "Ошибка API")},
            status_code=exc.status_code if exc.status_code in reason else 502,
        )

    async def unavailable(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            {"detail": "Сервис недоступен. Проверь состояние перед повтором"},
            status_code=503,
        )

    for error in (httpx.HTTPError, AiogramError, RedisError):
        app.add_exception_handler(error, unavailable)

    @router.get("/counts")
    async def counts() -> dict:
        return await app.state.api.counts()

    @router.get("/errors")
    async def errors() -> list[dict]:
        return [
            event(key, fields)
            for key, fields in await app.state.redis.xrevrange(STREAM, count=100)
        ]

    @router.get("/rows/{table}")
    async def rows(
        table: Table,
        page: Annotated[int, Query(ge=0, le=1000000)] = 0,
        q: Annotated[str, Query(max_length=100)] = "",
    ) -> dict:
        return await app.state.api.rows(table, page, q)

    @router.post("/export/all")
    async def backup() -> dict:
        return {"sent": await send_backup(app.state.api, app.state.bot, owner)}

    @router.post("/export/{table}")
    async def export(table: Table) -> dict:
        data = Transfer.model_validate(await app.state.api.export(table))
        file = BufferedInputFile(
            data.model_dump_json().encode(), filename=f"{table}.json"
        )
        await app.state.bot.send_document(owner, file)
        return {"sent": len(data.rows)}

    @router.post("/preview")
    async def preview(request: Request) -> dict:
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > MAX_BACKUP_BYTES:
                raise HTTPException(413, "Превышен размер общего бэкапа")
            body.extend(part)
        try:
            transfer = TRANSFER_FILE.validate_json(body, strict=True)
        except (ValueError, AppHTTPException):
            raise HTTPException(422, "Проверь формат JSON и поля записей") from None
        if isinstance(transfer, Backup):
            count = transfer.count
            table = "all"
            sample = {item.table: len(item.rows) for item in transfer.tables}
        else:
            if len(body) > MAX_BYTES:
                raise HTTPException(413, "Файл таблицы больше 8 МиБ")
            count = len(transfer.rows)
            table = transfer.table
            sample = transfer.rows[0].model_dump(mode="json") if count else {}
        if not count:
            raise HTTPException(422, "Нет записей для импорта")
        ticket = secrets.token_urlsafe(32)
        pending.clear()
        pending[ticket] = bytes(body)
        asyncio.get_running_loop().call_later(120, pending.pop, ticket, None)
        return {
            "ticket": ticket,
            "table": table,
            "count": count,
            "sample": sample,
        }

    @router.post("/import")
    async def restore(x_ticket: Annotated[str, Header()]) -> dict:
        body = pending.pop(x_ticket, None)
        if body is None:
            raise HTTPException(409, "Выбери файл заново")
        return await app.state.api.restore(body)

    @router.post("/broadcast/preview")
    async def prepare(request: Request) -> dict:
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 16384:
                raise HTTPException(422, "Слишком длинное сообщение")
            body.extend(part)
        try:
            text = body.decode().strip()
        except UnicodeDecodeError:
            raise HTTPException(422, "Нужен текст UTF-8") from None
        if not 1 <= len(text) <= 4096 or "\x00" in text:
            raise HTTPException(422, "Введите от 1 до 4096 символов")
        audience = await app.state.api.audience()
        if not audience.recipients:
            raise HTTPException(409, "Нет получателей")
        ticket = secrets.token_urlsafe(32)
        drafts.clear()
        drafts[ticket] = Broadcast(
            job_id=ticket, text=text, recipients=audience.recipients
        )
        asyncio.get_running_loop().call_later(120, drafts.pop, ticket, None)
        return {"ticket": ticket, "count": len(audience.recipients), "text": text}

    @router.post("/broadcast")
    async def publish(x_ticket: Annotated[str, Header()]) -> dict:
        job = drafts.pop(x_ticket, None)
        if job is None:
            raise HTTPException(409, "Повтори предпросмотр")
        if not await app.state.redis.set(BROADCAST, job.model_dump_json(), nx=True):
            raise HTTPException(409, "Предыдущая рассылка ещё выполняется")
        return {"count": len(job.recipients)}

    @router.get("/broadcast")
    async def progress() -> dict:
        active = await app.state.redis.get(BROADCAST)
        status = await app.state.redis.hgetall(BROADCAST_STATUS)
        if active:
            job = Broadcast.model_validate_json(active)
            if status.get("job_id") != job.job_id:
                return {
                    "active": True,
                    "total": len(job.recipients),
                    "sent": 0,
                    "failed": 0,
                }
        return {
            "active": bool(active),
            **{key: int(status.get(key, 0)) for key in ("total", "sent", "failed")},
        }

    app.include_router(router)
    app.mount("/", StaticFiles(directory=Path(__file__).with_name("static"), html=True))
    return app


if __name__ == "__main__":
    uvicorn.run(
        create_app(Settings.model_validate({})),
        host="0.0.0.0",
        port=8004,
        access_log=False,
    )
