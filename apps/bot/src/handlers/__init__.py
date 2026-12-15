from aiogram import Router

from . import (
    auth,
    common,
    deadline,
    delete_deadline,
    exit,
    get_deadlines,
    mcp,
    oauth,
    profile,
    week,
)

router = Router()

router.include_routers(
    oauth.router,
    common.router,
    mcp.router,
    week.router,
    auth.router,
    profile.router,
    exit.router,
    deadline.router,
    delete_deadline.router,
    get_deadlines.router,
)
