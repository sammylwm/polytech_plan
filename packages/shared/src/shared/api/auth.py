from pydantic import SecretStr

from shared.schemas.auth import (
    AuthInLk,
    AuthResponse,
    LoginCreate,
    LoginLink,
    LoginStatus,
    LoginSubmit,
)
from shared.schemas.user import GuestRequest, UserResponse

from .api import ApiClient, BaseApi


class AuthApi(BaseApi):
    prefix = "/auth"

    def __init__(self, api: ApiClient, *, bot_secret: SecretStr) -> None:
        super().__init__(api)
        self._bot_secret = bot_secret

    async def check_data(self, body: AuthInLk) -> AuthResponse:
        return await self.request("POST", "/", response_model=AuthResponse, json=body)

    async def login_guest(self, body: GuestRequest) -> UserResponse:
        return await self.request(
            "POST",
            "/guest/",
            response_model=UserResponse,
            headers={"x-bot-secret": self._bot_secret.get_secret_value()},
            json=body,
        )

    async def create_session(self, body: LoginCreate) -> LoginLink:
        return await self.request(
            "POST",
            "/sessions/",
            response_model=LoginLink,
            headers={"x-bot-secret": self._bot_secret.get_secret_value()},
            json=body,
        )

    async def get_login_session(self, link_id: str) -> LoginStatus:
        return await self.request(
            "GET",
            f"/sessions/{link_id}/",
            response_model=LoginStatus,
            headers={"x-bot-secret": self._bot_secret.get_secret_value()},
        )

    async def submit_login(self, body: LoginSubmit) -> LoginStatus:
        return await self.request(
            "POST", "/login/", response_model=LoginStatus, json=body
        )
