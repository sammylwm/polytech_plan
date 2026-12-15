from shared.schemas.user import UserRemindersRequest, UserRequest, UserResponse

from .api import BaseApi


class UserApi(BaseApi):
    prefix = "/user"

    async def get_user(self, tg_uid: int) -> UserResponse:
        return await self.request(
            "GET", "/get/", response_model=UserResponse, tg_uid=tg_uid
        )

    async def create_user(self, body: UserRequest) -> UserResponse:
        return await self.request("POST", "/", response_model=UserResponse, json=body)

    async def patch_user(self, body: UserRemindersRequest, tg_uid: int) -> UserResponse:
        return await self.request(
            "PATCH",
            "/",
            response_model=UserResponse,
            tg_uid=tg_uid,
            json=body,
            json_exclude_none=True,
            json_exclude_unset=True,
        )

    async def delete_user(self, tg_uid: int):
        await self.request("DELETE", "/", tg_uid=tg_uid)
