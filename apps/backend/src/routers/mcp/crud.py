from asyncpg.exceptions import UniqueViolationError
from shared.status import (
    MCP_TOKEN_ALREADY_EXISTS,
    MCP_TOKEN_INVALID,
    MCP_TOKEN_NOT_FOUND,
)
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.mcp_tokens import McpToken
from core.models.user import User
from lib.token import generate_token, token_hash


async def create_token(user: User, session: AsyncSession) -> str:
    token = generate_token()
    mcp_token = McpToken(
        user_id=user.id,
        token_hash=token_hash(token),
    )
    session.add(mcp_token)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        error = exc.driver_exception
        if (
            isinstance(error, UniqueViolationError)
            and getattr(error, "constraint_name", None) == "uq_mcp_tokens_user_id"
        ):
            raise MCP_TOKEN_ALREADY_EXISTS.fresh() from exc
        raise
    return token


async def update_token(user: User, session: AsyncSession) -> str:
    token = generate_token()
    token_id = await session.scalar(
        update(McpToken)
        .where(McpToken.user_id == user.id)
        .values(token_hash=token_hash(token), created_at=func.now())
        .returning(McpToken.id)
    )
    if token_id is None:
        raise MCP_TOKEN_NOT_FOUND.fresh()
    await session.commit()
    return token


async def delete_token(user: User, session: AsyncSession) -> None:
    token_id = await session.scalar(
        delete(McpToken).where(McpToken.user_id == user.id).returning(McpToken.id)
    )
    if token_id is None:
        raise MCP_TOKEN_NOT_FOUND.fresh()
    await session.commit()


async def verify_token(token: str, session: AsyncSession) -> int:
    tg_uid = await session.scalar(
        select(User.tg_uid)
        .join(McpToken, McpToken.user_id == User.id)
        .where(McpToken.token_hash == token_hash(token))
    )
    if tg_uid is None:
        raise MCP_TOKEN_INVALID.fresh()
    return tg_uid
