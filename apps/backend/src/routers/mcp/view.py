from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.lib import build_responses
from shared.schemas.mcp import McpConnection, McpIdentity, McpTokenResponse
from shared.status import (
    BOT_FORBIDDEN,
    MCP_TOKEN_ALREADY_EXISTS,
    MCP_TOKEN_INVALID,
    MCP_TOKEN_NOT_FOUND,
    USER_NOT_FOUND,
)

from lib.deps import SessionDep, UserDep, require_bot
from routers.oauth import crud as oauth

from . import crud

router = APIRouter(tags=["mcp"])


@router.get(
    "/connection/",
    dependencies=[Depends(require_bot)],
    responses=build_responses(BOT_FORBIDDEN),
)
async def connection() -> McpConnection:
    return McpConnection(
        url=oauth.resource() if oauth.config.issuer else None,
        oauth_enabled=oauth.config.enabled,
    )


@router.post("/verify/", responses=build_responses(MCP_TOKEN_INVALID))
async def verify_mcp(
    request: Request,
    session: SessionDep,
    response: Response,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> McpIdentity:
    if credentials is None:
        raise MCP_TOKEN_INVALID.fresh()
    response.headers["Cache-Control"] = "no-store"
    if (
        credentials.credentials.startswith("oa1_")
        and len(credentials.credentials) == 47
    ):
        return McpIdentity(
            tg_uid=await oauth.verify(
                request.app.state.redis, session, credentials.credentials
            )
        )
    return McpIdentity(tg_uid=await crud.verify_token(credentials.credentials, session))


@router.post(
    "/",
    dependencies=[Depends(require_bot)],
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
    dependencies=[Depends(require_bot)],
    responses=build_responses(BOT_FORBIDDEN, USER_NOT_FOUND, MCP_TOKEN_NOT_FOUND),
)
async def update_mcp(
    user: UserDep, session: SessionDep, response: Response
) -> McpTokenResponse:
    response.headers["Cache-Control"] = "no-store"
    return McpTokenResponse(token=await crud.update_token(user, session))


@router.delete(
    "/",
    dependencies=[Depends(require_bot)],
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_responses(BOT_FORBIDDEN, USER_NOT_FOUND, MCP_TOKEN_NOT_FOUND),
)
async def delete_mcp(user: UserDep, session: SessionDep) -> None:
    await crud.delete_token(user, session)
