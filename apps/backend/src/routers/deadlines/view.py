from typing import Annotated

from fastapi import APIRouter, Query, status
from shared.lib import build_responses
from shared.schemas.deadline import (
    DeadlineCreate,
    DeadlineParse,
    DeadlineParsed,
    DeadlineRead,
    DeadlineRequest,
)
from shared.status import (
    AI_NOT_CONFIGURED,
    AI_UNAVAILABLE,
    DATE_OR_TASK_REQUIRED,
    DEADLINE_GROUP_REQUIRED,
    DEADLINE_NOT_FOUND,
    END_AFTER_START,
    GROUP_NOT_FOUND,
    INVALID_AI_RESPONSE,
    INVALID_SCHEDULE,
    SCHEDULE_NOT_READY,
    SUBJECT_NOT_FOUND,
    SUBJECT_REQUIRED,
    TEACHER_NOT_FOUND,
    UPSTREAM_UNAVAILABLE,
)

from lib.deps import SessionDep, UserDep

from . import crud

router = APIRouter(tags=["Deadline"])


@router.get("/", responses=build_responses(END_AFTER_START))
async def deadline_list(
    filters: Annotated[DeadlineRequest, Query()],
    db: SessionDep,
    user: UserDep,
) -> list[DeadlineRead]:
    return await crud.list_deadlines(
        db,
        user.group,
        filters.start,
        filters.end,
        deletable_only=filters.deletable_only,
        session=filters.session,
    )


@router.post(
    "/parse/",
    responses=build_responses(
        SUBJECT_REQUIRED,
        DEADLINE_GROUP_REQUIRED,
        SUBJECT_NOT_FOUND,
        DATE_OR_TASK_REQUIRED,
        GROUP_NOT_FOUND,
        TEACHER_NOT_FOUND,
        SCHEDULE_NOT_READY,
        AI_NOT_CONFIGURED,
        AI_UNAVAILABLE,
        INVALID_AI_RESPONSE,
        UPSTREAM_UNAVAILABLE,
        INVALID_SCHEDULE,
    ),
)
async def deadline_parse(
    body: DeadlineParse,
    db: SessionDep,
    user: UserDep,
) -> DeadlineParsed:
    return await crud.parse_deadline(db, user.group, body.text, session=body.session)


@router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    responses=build_responses(
        DEADLINE_GROUP_REQUIRED,
        SUBJECT_NOT_FOUND,
        GROUP_NOT_FOUND,
        TEACHER_NOT_FOUND,
        SCHEDULE_NOT_READY,
        UPSTREAM_UNAVAILABLE,
        INVALID_SCHEDULE,
    ),
)
async def deadline_create(
    body: DeadlineCreate,
    db: SessionDep,
    user: UserDep,
) -> DeadlineRead:
    return await crud.create_deadline(db, user.group, body)


@router.delete(
    "/{deadline_id}/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_responses(DEADLINE_NOT_FOUND),
)
async def deadline_delete(
    deadline_id: int,
    user: UserDep,
    db: SessionDep,
) -> None:
    await crud.delete_deadline(db, deadline_id, user.group)
