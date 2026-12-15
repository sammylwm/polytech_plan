import re
from dataclasses import dataclass

import httpx
from shared.api import ApiClient, ApiError, McpApi
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from settings.config import settings


@dataclass(frozen=True)
class Access:
    api: ApiClient
    tg_uid: int


class BearerMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        headers = request.headers.getlist("authorization")
        match = (
            re.fullmatch(
                r"Bearer +([A-Za-z0-9_-]{1,128})", headers[0], re.IGNORECASE | re.ASCII
            )
            if len(headers) == 1
            else None
        )
        if match:
            api: ApiClient = request.app.state.api
            try:
                identity = await McpApi(api).verify(match[1])
            except (ApiError, httpx.HTTPError, ValueError) as exc:
                if not isinstance(exc, ApiError) or exc.status_code != 401:
                    await Response(status_code=503)(scope, receive, send)
                    return
            else:
                request.state.access = Access(api, identity.tg_uid)
                await self.app(scope, receive, send)
                return
        challenge = "Bearer"
        if issuer := settings.app.oauth_issuer:
            challenge += f' resource_metadata="{issuer}/.well-known/oauth-protected-resource/mcp", scope="mcp offline_access"'
        await Response(
            status_code=401,
            headers={"WWW-Authenticate": challenge, "Cache-Control": "no-store"},
        )(scope, receive, send)
