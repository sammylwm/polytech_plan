from collections.abc import Sequence

from fastapi import APIRouter, status
from shared.lib import build_responses
from shared.schemas.user import UserRemindersRequest, UserRequest, UserResponse
from shared.status import USER_ALREADY_EXISTS, USER_NOT_FOUND

from core.models.user import User
from lib.deps import SessionDep, UserDep

from . import crud

router = APIRouter(tags=["User"])


@router.get("/all/", response_model=Sequence[UserResponse])
async def get_all_users(
    db: SessionDep,
) -> Sequence[User]:
    return await crud.get_all_users(db=db)


@router.post(
    "/", response_model=UserResponse, responses=build_responses(USER_ALREADY_EXISTS)
)
async def create_user(
    body: UserRequest,
    db: SessionDep,
) -> User:
    return await crud.create_user(
        db=db, tg_uid=body.tg_uid, group=body.group, fio=body.fio
    )


@router.patch("/", response_model=UserResponse)
async def patch_reminders(
    user: UserDep,
    data: UserRemindersRequest,
    db: SessionDep,
) -> User:
    return await crud.patch_reminders(db, user, data)


@router.get(
    "/get/", response_model=UserResponse, responses=build_responses(USER_NOT_FOUND)
)
async def get_user(
    user: UserDep,
    db: SessionDep,
) -> User:
    return user


@router.delete(
    "/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_responses(USER_NOT_FOUND),
)
async def delete_user(
    user: UserDep,
    db: SessionDep,
):
    await crud.delete_user(db=db, user=user)
