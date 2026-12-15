from pydantic import TypeAdapter

from shared.schemas.deadline import (
    DeadlineCreate,
    DeadlineParse,
    DeadlineParsed,
    DeadlineRead,
    DeadlineRequest,
)

from .api import BaseApi


class DeadlineApi(BaseApi):
    prefix = "/deadlines"

    async def get_deadlines(
        self, body: DeadlineRequest, tg_uid: int
    ) -> list[DeadlineRead]:
        data = await self.request("GET", "/", tg_uid=tg_uid, params=body)
        return TypeAdapter(list[DeadlineRead]).validate_python(data)

    async def create_deadline(self, body: DeadlineCreate, tg_uid: int) -> DeadlineRead:
        return await self.request(
            "POST",
            "/",
            response_model=DeadlineRead,
            tg_uid=tg_uid,
            json=body,
            json_exclude_none=True,
        )

    async def parse_deadline(self, body: DeadlineParse, tg_uid: int) -> DeadlineParsed:
        return await self.request(
            "POST",
            "/parse/",
            response_model=DeadlineParsed,
            timeout=45.0,
            tg_uid=tg_uid,
            json=body,
        )

    async def delete_deadline(self, deadline_id: int, tg_uid: int) -> None:
        await self.request("DELETE", f"/{deadline_id}/", tg_uid=tg_uid)
