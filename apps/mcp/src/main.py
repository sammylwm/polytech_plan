from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from shared.api import ApiClient
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.routing import Mount

from auth import BearerMiddleware
from settings.config import settings
from tools import deadline, schedule, user


def create_app(transport: httpx.AsyncBaseTransport | None = None) -> Starlette:
    server = FastMCP(
        "Polytech Plan",
        log_level="WARNING",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=settings.app.allowed_hosts,
            allowed_origins=settings.app.allowed_origins,
        ),
    )
    schedule.register(server)
    deadline.register(server)
    user.register(server)
    http_app = server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with (
            httpx.AsyncClient(
                transport=transport, timeout=30, trust_env=False
            ) as client,
            server.session_manager.run(),
        ):
            app.state.api = ApiClient(settings.core.api.path, client)
            yield

    return Starlette(
        routes=[Mount("/", app=http_app)],
        middleware=[Middleware(BearerMiddleware)],
        lifespan=lifespan,
    )


app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host=settings.app.host, port=settings.app.port, access_log=False)
