import hashlib
import hmac
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl

import httpx
from shared.lib import AppHTTPException
from shared.schemas.auth import LoginCreate, LoginLink, LoginStatus, LoginSubmit
from shared.status import (
    INIT_DATA_INVALID,
    LK_UNAVAILABLE,
    LOGIN_NOT_FOUND,
    TOO_MANY_ATTEMPTS,
)
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import LoginSession, User
from lib.token import token_hash
from settings.config import settings

from .crud import check_login_with_passord_crud

auth = settings.core.auth


def init_data_user(init_data: str) -> int:
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    received = fields.pop("hash", "")
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.new(
        b"WebAppData", auth.bot_token.get_secret_value().encode(), hashlib.sha256
    ).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not received or not hmac.compare_digest(expected, received):
        raise INIT_DATA_INVALID
    try:
        auth_date = int(fields["auth_date"])
        user_id = int(json.loads(fields["user"])["id"])
    except (KeyError, ValueError, TypeError):
        raise INIT_DATA_INVALID from None
    if time.time() - auth_date > auth.init_data_ttl:
        raise INIT_DATA_INVALID
    return user_id


async def create_login(db: AsyncSession, data: LoginCreate) -> LoginLink:
    now = datetime.now(UTC)
    await db.execute(delete(LoginSession).where(LoginSession.expires_at < now))
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=token_hash(token),
            owner=data.owner,
            user_id=data.user_id,
            status="pending",
            attempts=0,
            expires_at=now + timedelta(seconds=auth.session_ttl),
        )
    )
    await db.commit()
    return LoginLink(
        id=token,
        login_url=f"{auth.public_url.rstrip('/')}/login?s={token}",
        expires_in=auth.session_ttl,
    )


async def login_status(db: AsyncSession, token: str) -> LoginStatus:
    session = await db.scalar(
        select(LoginSession)
        .where(LoginSession.token_hash == token_hash(token))
        .with_for_update()
    )
    if session is None:
        raise LOGIN_NOT_FOUND
    if session.status == "pending" and session.expires_at < datetime.now(UTC):
        await db.delete(session)
        await db.commit()
        return LoginStatus(status="expired")
    result = LoginStatus.model_validate(session, from_attributes=True)
    if session.status != "pending":
        await db.delete(session)
        await db.commit()
    return result


async def submit_login(db: AsyncSession, data: LoginSubmit) -> LoginStatus:
    session = await db.scalar(
        select(LoginSession)
        .where(LoginSession.token_hash == token_hash(data.sid))
        .with_for_update()
    )
    if (
        session is None
        or session.status != "pending"
        or session.expires_at < datetime.now(UTC)
    ):
        raise LOGIN_NOT_FOUND
    user_id = init_data_user(data.init_data)
    if session.user_id is not None and user_id != session.user_id:
        raise INIT_DATA_INVALID
    session.attempts += 1
    if session.attempts > auth.max_attempts:
        session.status = "failed"
        await db.commit()
        raise TOO_MANY_ATTEMPTS
    await db.commit()

    try:
        result = await check_login_with_passord_crud(data.login, data.password)
    except AppHTTPException:
        raise
    except httpx.HTTPError:
        raise LK_UNAVAILABLE from None

    session = await db.scalar(
        select(LoginSession)
        .where(LoginSession.id == session.id, LoginSession.status == "pending")
        .with_for_update()
    )
    if session is None:
        raise LOGIN_NOT_FOUND
    user = await db.scalar(select(User).where(User.tg_uid == user_id))
    if user is None:
        user = User(tg_uid=user_id, group=result.group, fio=result.fio)
        db.add(user)
    else:
        user.is_guest = False
        user.group = result.group
        user.fio = result.fio
    session.status = "ready"
    session.fio = result.fio
    session.group = result.group
    await db.commit()
    return LoginStatus(status="ready", fio=result.fio, group=result.group)
