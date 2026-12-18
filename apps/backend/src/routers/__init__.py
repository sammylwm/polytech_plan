from fastapi import APIRouter

from .admin.view import router as admin_router
from .auth.view import router as auth_router
from .deadlines.view import router as deadlines_router
from .mcp.view import router as mcp_router
from .schedule.view import router as schedule_router
from .user.view import router as user_router

router = APIRouter()
router.include_router(auth_router, prefix="/auth")
router.include_router(schedule_router, prefix="/schedule")
router.include_router(user_router, prefix="/user")
router.include_router(deadlines_router, prefix="/deadlines")
router.include_router(mcp_router, prefix="/mcp")
router.include_router(admin_router, prefix="/admin")
