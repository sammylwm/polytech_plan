from typing import Annotated

from fastapi import APIRouter, Query
from shared.lib import build_responses
from shared.schemas.schedule import ScheduleRequest, ScheduleResponse
from shared.status import (
    END_AFTER_START,
    GROUP_NOT_FOUND,
    INVALID_SCHEDULE,
    LESSON_REQUIRES_DATE,
    SCHEDULE_NOT_READY,
    TEACHER_NOT_FOUND,
    UPSTREAM_UNAVAILABLE,
)

from lib.deps import SessionDep, UserDep

from . import crud

router = APIRouter(tags=["Schedule"])


@router.get(
    "/",
    responses=build_responses(
        END_AFTER_START,
        LESSON_REQUIRES_DATE,
        GROUP_NOT_FOUND,
        TEACHER_NOT_FOUND,
        SCHEDULE_NOT_READY,
        UPSTREAM_UNAVAILABLE,
        INVALID_SCHEDULE,
    ),
)
async def get_schedule(
    filters: Annotated[ScheduleRequest, Query()], db: SessionDep, user: UserDep
) -> ScheduleResponse:
    return await crud.get_schedule(
        db, user.group, filters.start, filters.end, filters.session
    )
