from shared.schemas.schedule import ScheduleRequest, ScheduleResponse

from .api import BaseApi


class ScheduleApi(BaseApi):
    prefix = "/schedule"

    async def get_schedule(
        self,
        body: ScheduleRequest,
        tg_uid: int,
    ) -> ScheduleResponse:
        return await self.request(
            "GET",
            "/",
            response_model=ScheduleResponse,
            tg_uid=tg_uid,
            params=body,
        )
