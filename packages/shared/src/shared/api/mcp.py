from pydantic import SecretStr

from shared.schemas.mcp import (
    McpConnection,
    McpIdentity,
    McpTokenResponse,
    OAuthDecision,
    OAuthDecisionResult,
)

from .api import ApiClient, BaseApi


class McpApi(BaseApi):
    prefix = "/mcp"

    async def verify(self, token: str) -> McpIdentity:
        return await self.request(
            "POST",
            "/verify/",
            response_model=McpIdentity,
            headers={"Authorization": f"Bearer {token}"},
        )


class McpTokenApi(BaseApi):
    prefix = "/mcp"

    def __init__(self, api: ApiClient, *, bot_secret: SecretStr) -> None:
        super().__init__(api)
        self._headers = {"X-Bot-Secret": bot_secret.get_secret_value()}

    async def connection(self) -> McpConnection:
        return await self.request(
            "GET", "/connection/", headers=self._headers, response_model=McpConnection
        )

    async def create(self, tg_uid: int) -> McpTokenResponse:
        return await self.request(
            "POST",
            "/",
            tg_uid=tg_uid,
            headers=self._headers,
            response_model=McpTokenResponse,
        )

    async def rotate(self, tg_uid: int) -> McpTokenResponse:
        return await self.request(
            "PATCH",
            "/",
            tg_uid=tg_uid,
            headers=self._headers,
            response_model=McpTokenResponse,
        )

    async def revoke(self, tg_uid: int) -> None:
        await self.request("DELETE", "/", tg_uid=tg_uid, headers=self._headers)

    async def decide_oauth(
        self, tg_uid: int, body: OAuthDecision
    ) -> OAuthDecisionResult:
        return await self.request(
            "POST",
            "/oauth/decision/",
            tg_uid=tg_uid,
            json=body,
            headers=self._headers,
            response_model=OAuthDecisionResult,
        )

    async def revoke_oauth(self, tg_uid: int) -> None:
        await self.request("DELETE", "/oauth/", tg_uid=tg_uid, headers=self._headers)
