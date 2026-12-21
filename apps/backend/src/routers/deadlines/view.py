from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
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
    GUEST_FORBIDDEN,
    INVALID_AI_RESPONSE,
    INVALID_SCHEDULE,
    SCHEDULE_NOT_READY,
    SUBJECT_NOT_FOUND,
    SUBJECT_REQUIRED,
    TEACHER_NOT_FOUND,
    UPSTREAM_UNAVAILABLE,
)

from core.models import User
from lib.deps import SessionDep, UserDep

from . import crud

router = APIRouter(tags=["Deadline"])


def require_editor(user: UserDep) -> User:
    if user.is_guest:
        raise GUEST_FORBIDDEN
    return user


EditorDep = Annotated[User, Depends(require_editor)]


@router.get("/", responses=build_responses(END_AFTER_START, GUEST_FORBIDDEN))
async def deadline_list(
    filters: Annotated[DeadlineRequest, Query()],
    db: SessionDep,
    user: UserDep,
) -> list[DeadlineRead]:
    if filters.deletable_only:
        require_editor(user)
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
        GUEST_FORBIDDEN,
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
    user: EditorDep,
) -> DeadlineParsed:
    return await crud.parse_deadline(db, user.group, body.text, session=body.session)


@router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    responses=build_responses(
        GUEST_FORBIDDEN,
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
    user: EditorDep,
) -> DeadlineRead:
    return await crud.create_deadline(db, user.group, body)


@router.delete(
    "/{deadline_id}/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_responses(GUEST_FORBIDDEN, DEADLINE_NOT_FOUND),
)
async def deadline_delete(
    deadline_id: int,
    user: EditorDep,
    db: SessionDep,
) -> None:
    await crud.delete_deadline(db, deadline_id, user.group)
