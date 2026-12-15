from collections.abc import Sequence

from shared.schemas.user import UserRemindersRequest
from shared.status import USER_ALREADY_EXISTS
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import McpToken, User


async def patch_reminders(
    db: AsyncSession, user: User, user_model: UserRemindersRequest
) -> User:
    updates = user_model.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in updates.items():
        setattr(user, key, value)
    await db.commit()
    await db.refresh(user)
    return user


async def get_all_users(db: AsyncSession) -> Sequence[User]:
    users = await db.scalars(select(User))
    return users.all()


async def create_user(
    db: AsyncSession,
    tg_uid: int,
    group: str,
    fio: str,
) -> User:
    user = User(
        tg_uid=tg_uid,
        group=group,
        fio=fio,
    )
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
        return user
    except IntegrityError:
        await db.rollback()
        raise USER_ALREADY_EXISTS


async def delete_user(db: AsyncSession, user: User) -> None:
    await db.execute(delete(McpToken).where(McpToken.user_id == user.id))
    await db.delete(user)
    await db.commit()
