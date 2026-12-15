from fastapi import APIRouter, Depends, Response, status
from shared.lib import build_responses
from shared.mcp import McpTokenResponse
from shared.status import (
    BOT_FORBIDDEN,
    MCP_TOKEN_ALREADY_EXISTS,
    MCP_TOKEN_NOT_FOUND,
    USER_NOT_FOUND,
)

from lib.deps import SessionDep, UserDep, require_bot

from . import crud

router = APIRouter(tags=["mcp"], dependencies=[Depends(require_bot)])


@router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    responses=build_responses(BOT_FORBIDDEN, USER_NOT_FOUND, MCP_TOKEN_ALREADY_EXISTS),
)
async def create_mcp(
    user: UserDep, session: SessionDep, response: Response
) -> McpTokenResponse:
    response.headers["Cache-Control"] = "no-store"
    return McpTokenResponse(token=await crud.create_token(user, session))


@router.patch(
    "/",
    responses=build_responses(BOT_FORBIDDEN, USER_NOT_FOUND, MCP_TOKEN_NOT_FOUND),
)
async def update_mcp(
    user: UserDep, session: SessionDep, response: Response
) -> McpTokenResponse:
    response.headers["Cache-Control"] = "no-store"
    return McpTokenResponse(token=await crud.update_token(user, session))


@router.delete(
    "/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_responses(BOT_FORBIDDEN, USER_NOT_FOUND, MCP_TOKEN_NOT_FOUND),
)
async def delete_mcp(user: UserDep, session: SessionDep) -> None:
    await crud.delete_token(user, session)
