import hmac
from typing import Annotated

from fastapi import Depends, Header, Query
from shared.status import BOT_FORBIDDEN, USER_NOT_FOUND
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import User, db_helper
from settings.config import settings


def require_bot(x_bot_secret: Annotated[str, Header()] = "") -> None:
    expected = settings.core.auth.bot_secret.get_secret_value()
    if not expected or not hmac.compare_digest(
        expected.encode(), x_bot_secret.encode()
    ):
        raise BOT_FORBIDDEN


SessionDep = Annotated[AsyncSession, Depends(db_helper.session_getter)]


async def get_user(
    session: Annotated[AsyncSession, Depends(db_helper.session_getter)],
    tg_uid: int = Query(...),
) -> User:
    user = await session.scalar(select(User).where(User.tg_uid == tg_uid))
    if user is None:
        raise USER_NOT_FOUND
    return user


UserDep = Annotated[User, Depends(get_user)]
