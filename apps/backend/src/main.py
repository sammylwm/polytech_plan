from contextlib import asynccontextmanager

import uvicorn
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from shared.lib import AppHTTPException
from starlette.middleware.base import RequestResponseEndpoint

from core.models import db_helper
from lib.alerts import report
from routers import router
from routers.auth.page import router as login_page_router
from routers.oauth import view as oauth
from scheduler import check_schedules, get_reminders
from settings.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis = Redis(
        host=settings.core.redis.host,
        port=settings.core.redis.port,
        db=0,
        password=settings.core.redis.password.get_secret_value(),
        decode_responses=True,
        socket_timeout=5,
    )
    await redis.ping()
    app.state.redis = redis
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow")
    scheduler.add_job(
        get_reminders,
        CronTrigger(second=0),
        args=[redis],
        id="reminders",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    scheduler.add_job(
        check_schedules,
        CronTrigger(hour=6, minute=0, timezone="Europe/Moscow"),
        args=[redis],
        id="schedule_changes",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.start()
    app.state.scheduler = scheduler
    # start
    yield
    # stop
    await redis.aclose()
    await db_helper.dispose()
    scheduler.shutdown(wait=False)


app = FastAPI(debug=settings.app.debug, lifespan=lifespan)

app.include_router(router, prefix="/api")
app.include_router(login_page_router)
app.include_router(oauth.router)
app.include_router(oauth.internal)
app.add_exception_handler(oauth.OAuthError, oauth.oauth_error)


@app.middleware("http")
async def monitor_errors(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    if not hasattr(request.app.state, "redis"):
        return await call_next(request)
    try:
        response = await call_next(request)
    except Exception as exc:
        await report(request.app.state.redis, "API", type(exc).__name__)
        raise
    if response.status_code >= 500:
        await report(request.app.state.redis, "API", f"HTTP {response.status_code}")
    return response


@app.exception_handler(AppHTTPException)
async def app_http_exception_handler(request, exc: AppHTTPException):
    if exc.status_code in (204, 304):
        return Response(status_code=exc.status_code, headers=exc.headers)
    return JSONResponse(
        {"detail": exc.detail, "name": exc.name},
        status_code=exc.status_code,
        headers=exc.headers,
    )


if __name__ == "__main__":
    uvicorn.run("main:app", host=settings.app.host, port=settings.app.port, reload=True)
