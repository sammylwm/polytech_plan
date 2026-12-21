from typing import Annotated

from fastapi import APIRouter, Depends
from shared.lib import build_responses
from shared.schemas.auth import (
    AuthInLk,
    AuthResponse,
    LoginCreate,
    LoginLink,
    LoginStatus,
    LoginSubmit,
)
from shared.schemas.user import GuestRequest, UserResponse
from shared.status import (
    BOT_FORBIDDEN,
    FIO_NOT_FOUND,
    GROUP_NOT_FOUND,
    INIT_DATA_INVALID,
    INVALID_CREDENTIALS,
    LK_UNAVAILABLE,
    LOGIN_NOT_FOUND,
    TOO_MANY_ATTEMPTS,
    USER_ALREADY_EXISTS,
)
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import User, db_helper
from lib.deps import require_bot

from . import crud, sessions

router = APIRouter(tags=["Auth"])
Db = Annotated[AsyncSession, Depends(db_helper.session_getter)]


@router.post(
    "/", responses=build_responses(GROUP_NOT_FOUND, FIO_NOT_FOUND, INVALID_CREDENTIALS)
)
async def check_login_with_password(data: AuthInLk) -> AuthResponse:
    return await crud.check_login_with_passord_crud(**data.model_dump())


@router.post(
    "/guest/",
    dependencies=[Depends(require_bot)],
    response_model=UserResponse,
    responses=build_responses(BOT_FORBIDDEN, USER_ALREADY_EXISTS),
)
async def login_guest(data: GuestRequest, db: Db) -> User:
    return await crud.login_guest(db, data)


@router.post(
    "/sessions/",
    dependencies=[Depends(require_bot)],
    responses=build_responses(BOT_FORBIDDEN),
)
async def create_login_session(data: LoginCreate, db: Db) -> LoginLink:
    return await sessions.create_login(db, data)


@router.get(
    "/sessions/{token}/",
    dependencies=[Depends(require_bot)],
    responses=build_responses(BOT_FORBIDDEN, LOGIN_NOT_FOUND),
)
async def get_login_session(token: str, db: Db) -> LoginStatus:
    return await sessions.login_status(db, token)


@router.post(
    "/login/",
    responses=build_responses(
        LOGIN_NOT_FOUND,
        INIT_DATA_INVALID,
        TOO_MANY_ATTEMPTS,
        INVALID_CREDENTIALS,
        GROUP_NOT_FOUND,
        FIO_NOT_FOUND,
        LK_UNAVAILABLE,
    ),
)
async def submit_login(data: LoginSubmit, db: Db) -> LoginStatus:
    return await sessions.submit_login(db, data)
