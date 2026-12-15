import json
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from shared.lib import STUDENT_GROUP
from shared.schemas.deadline import (
    AIDeadline,
    DeadlineCreate,
    DeadlineParsed,
    DeadlineRead,
)
from shared.status import (
    DATE_OR_TASK_REQUIRED,
    DEADLINE_GROUP_REQUIRED,
    DEADLINE_NOT_FOUND,
    INVALID_AI_RESPONSE,
    SUBJECT_NOT_FOUND,
    SUBJECT_REQUIRED,
)
from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import Deadline
from routers.schedule.crud import get_schedule, get_subjects, is_teacher

from .ai import complete_json
from .promt import PARSE_PROMPT

GROUP_IN_TEXT = re.compile(rf"(?<![\w-]){STUDENT_GROUP}(?![\w-])")
TIMEZONE = ZoneInfo("Europe/Moscow")
LOOKAHEAD = timedelta(days=30)

WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


async def _subjects(
    db: AsyncSession, group: str, target: str | None, session: bool
) -> list[str]:
    if not session:
        return await get_subjects(db, group)
    subjects = await get_subjects(db, target or group, session=True)
    if target:
        allowed = set(await get_subjects(db, group))
        subjects = [name for name in subjects if name in allowed]
    return subjects


async def parse_deadline(
    db: AsyncSession, group: str, text: str, *, session: bool = False
) -> DeadlineParsed:
    today = datetime.now(TIMEZONE).date()
    target = None
    if is_teacher(group):
        groups = set(GROUP_IN_TEXT.findall(text))
        if len(groups) != 1:
            raise DEADLINE_GROUP_REQUIRED
        target = groups.pop()
        text = GROUP_IN_TEXT.sub(" ", text).strip()
    subject_error = SUBJECT_NOT_FOUND if target else SUBJECT_REQUIRED
    subjects = await _subjects(db, group, target, session)
    if not subjects:
        raise subject_error
    nearest = await _nearest_lessons(db, target or group, today, session=session)
    payload = {
        "today": f"{today.isoformat()} {WEEKDAYS[today.weekday()]}",
        "subjects": [
            {"id": index, "name": name, "next": nearest.get(name)}
            for index, name in enumerate(subjects)
        ],
        "text": text,
    }
    content = await complete_json(
        PARSE_PROMPT, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )
    try:
        parsed = AIDeadline.model_validate_json(content)
    except ValidationError as exc:
        raise INVALID_AI_RESPONSE from exc
    if parsed.subject is None or not 0 <= parsed.subject < len(subjects):
        raise subject_error
    homework = parsed.homework.strip()
    if parsed.date is None or not homework:
        raise DATE_OR_TASK_REQUIRED
    return DeadlineParsed(
        subject=subjects[parsed.subject],
        date=parsed.date,
        homework=homework,
        group=target,
        session=session,
    )


async def create_deadline(
    db: AsyncSession, group: str, body: DeadlineCreate
) -> DeadlineRead:
    teacher_id = group if is_teacher(group) else None
    if teacher_id and not body.group:
        raise DEADLINE_GROUP_REQUIRED
    target = body.group if teacher_id else None
    if body.subject not in await _subjects(db, group, target, body.session):
        raise SUBJECT_NOT_FOUND
    deadline = Deadline(
        group=target or group,
        session=body.session,
        teacher_id=teacher_id,
        date=body.date,
        subject=body.subject,
        description=body.homework.strip(),
        attachments=list(dict.fromkeys(body.attachments)),
    )
    db.add(deadline)
    await db.commit()
    return _read(deadline)


def _deadline_scope(group: str, *, deletable_only: bool) -> ColumnElement[bool]:
    own_group = Deadline.group == group
    if is_teacher(group):
        return own_group | (Deadline.teacher_id == group)
    if deletable_only:
        return own_group & Deadline.teacher_id.is_(None)
    return own_group


async def list_deadlines(
    db: AsyncSession,
    group: str,
    start: date,
    end: date,
    *,
    deletable_only: bool = False,
    session: bool | None = None,
) -> list[DeadlineRead]:
    visible = _deadline_scope(group, deletable_only=deletable_only)
    query = select(Deadline).where(visible, Deadline.date.between(start, end))
    if session is not None:
        query = query.where(Deadline.session.is_(session))
    rows = await db.scalars(
        query.order_by(Deadline.date, Deadline.subject, Deadline.id)
    )
    return [_read(deadline) for deadline in rows]


def _read(deadline: Deadline) -> DeadlineRead:
    return DeadlineRead(
        id=deadline.id,
        session=deadline.session,
        group=deadline.group if deadline.teacher_id else None,
        subject=deadline.subject,
        date=deadline.date,
        homework=deadline.description,
        attachments=deadline.attachments or [],
    )


async def delete_deadline(db: AsyncSession, deadline_id: int, group: str) -> None:
    deleted = await db.scalar(
        delete(Deadline)
        .where(Deadline.id == deadline_id, _deadline_scope(group, deletable_only=True))
        .returning(Deadline.id)
    )
    if deleted is None:
        raise DEADLINE_NOT_FOUND
    await db.commit()


async def _nearest_lessons(
    db: AsyncSession, group: str, today: date, *, session: bool = False
) -> dict[str, str]:
    schedule = await get_schedule(
        db,
        group,
        today + timedelta(days=1),
        today + (timedelta(days=90) if session else LOOKAHEAD),
        session=session,
    )
    nearest: dict[str, str] = {}
    for lesson in sorted(schedule.lessons, key=lambda item: item.date_lesson or today):
        if lesson.date_lesson is not None:
            nearest.setdefault(lesson.subject, lesson.date_lesson.isoformat())
    return nearest
