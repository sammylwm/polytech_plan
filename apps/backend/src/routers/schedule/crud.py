import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta

from shared.lib import AppHTTPException
from shared.schemas.schedule import Lesson, ScheduleResponse
from shared.status import GROUP_NOT_FOUND, SCHEDULE_NOT_READY
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import OwnerSubjects, ScheduleKind, WeekSchedule

from .client import fetch_group, fetch_teacher
from .parser import expand, parse_grid, parse_teacher

WEEK = timedelta(days=7)
SUBJECTS_TTL = timedelta(days=1)
GROUP_KINDS = (ScheduleKind.STUDENT, ScheduleKind.SESSION)
TEACHER_KINDS = (ScheduleKind.TEACHER,)
TEACHER_ID = re.compile(r"[0-9]+")
OPTIONAL_ERRORS = (SCHEDULE_NOT_READY, GROUP_NOT_FOUND)

Fetcher = Callable[[], Awaitable[list[Lesson]]]


def is_teacher(owner: str) -> bool:
    return TEACHER_ID.fullmatch(owner) is not None


async def get_schedule(
    db: AsyncSession, owner: str, start: date, end: date, session: bool = False
) -> ScheduleResponse:
    if is_teacher(owner):
        return await get_schedule_teacher(db, owner, start, end)
    if session:
        return await get_schedule_session(db, owner, start, end)
    return await get_schedule_student(db, owner, start, end)


async def get_schedule_student(
    db: AsyncSession, group: str, start: date, end: date
) -> ScheduleResponse:
    return await _cached(
        db, group, ScheduleKind.STUDENT, start, end, lambda: _fetch_group(group, False)
    )


async def get_schedule_session(
    db: AsyncSession, group: str, start: date, end: date
) -> ScheduleResponse:
    return await _cached(
        db, group, ScheduleKind.SESSION, start, end, lambda: _fetch_group(group, True)
    )


async def get_schedule_teacher(
    db: AsyncSession, teacher_id: str, start: date, end: date
) -> ScheduleResponse:
    return await _cached(
        db,
        teacher_id,
        ScheduleKind.TEACHER,
        start,
        end,
        lambda: _fetch_teacher(teacher_id),
    )


async def get_lessons(
    group: str, start: date, end: date, session: bool = False
) -> list[Lesson]:
    return expand(await _fetch_group(group, session), start, end)


async def _cached(
    db: AsyncSession,
    owner: str,
    kind: ScheduleKind,
    start: date,
    end: date,
    fetch: Fetcher,
) -> ScheduleResponse:
    weeks = _weeks(start, end)
    cached = await _load_weeks(db, owner, kind, weeks)
    if any(week not in cached for week in weeks):
        lessons = await fetch()
        await _save_subjects(db, owner, {kind: _subject_names(lessons)}, merge=True)
        for week in weeks:
            if week in cached:
                continue
            cached[week] = expand(lessons, week, week + WEEK - timedelta(days=1))
            await _save_week(db, owner, kind, week, cached[week], replace=False)
        await db.commit()
    return ScheduleResponse(
        lessons=[
            lesson
            for week in weeks
            for lesson in cached[week]
            if lesson.date_lesson and start <= lesson.date_lesson <= end
        ]
    )


async def get_subjects(
    db: AsyncSession, owner: str, *, session: bool = False
) -> list[str]:
    kinds = TEACHER_KINDS if is_teacher(owner) else GROUP_KINDS
    row = await db.scalar(select(OwnerSubjects).where(OwnerSubjects.owner == owner))
    expired = datetime.now(UTC) - SUBJECTS_TTL
    if (
        row is None
        or row.updated_at <= expired
        or any(kind not in row.subjects for kind in kinds)
    ):
        subjects = {kind: await _fetch_subjects(owner, kind) for kind in kinds}
        await _save_subjects(db, owner, subjects, merge=False)
        await db.commit()
    else:
        subjects = row.subjects
    if session:
        return sorted(subjects[ScheduleKind.SESSION])
    return sorted({name for kind in kinds for name in subjects[kind]})


async def _fetch_subjects(owner: str, kind: ScheduleKind) -> list[str]:
    if kind == ScheduleKind.TEACHER:
        return _subject_names(await _fetch_teacher(owner))
    try:
        lessons = await _fetch_group(owner, kind == ScheduleKind.SESSION)
    except AppHTTPException as exc:
        if kind == ScheduleKind.STUDENT or exc not in OPTIONAL_ERRORS:
            raise
        lessons = []
    return _subject_names(lessons)


def _subject_names(lessons: list[Lesson]) -> list[str]:
    return sorted({lesson.subject for lesson in lessons})


async def _save_subjects(
    db: AsyncSession, owner: str, subjects: dict[str, list[str]], merge: bool
) -> None:
    stmt = insert(OwnerSubjects).values(owner=owner, subjects=subjects)
    if merge:
        set_ = {"subjects": OwnerSubjects.subjects.op("||")(stmt.excluded.subjects)}
    else:
        set_ = {"subjects": stmt.excluded.subjects, "updated_at": func.now()}
    stmt = stmt.on_conflict_do_update(index_elements=[OwnerSubjects.owner], set_=set_)
    await db.execute(stmt)


def _weeks(start: date, end: date) -> list[date]:
    week = start - timedelta(days=start.weekday())
    weeks = []
    while week <= end:
        weeks.append(week)
        week += WEEK
    return weeks


async def _load_weeks(
    db: AsyncSession, owner: str, kind: ScheduleKind, weeks: list[date]
) -> dict[date, list[Lesson]]:
    rows = await db.scalars(
        select(WeekSchedule).where(
            WeekSchedule.owner == owner,
            WeekSchedule.kind == kind,
            WeekSchedule.week_start.in_(weeks),
        )
    )
    return {
        row.week_start: [Lesson.model_validate(item) for item in row.lessons]
        for row in rows
    }


async def _save_week(
    db: AsyncSession,
    owner: str,
    kind: ScheduleKind,
    week: date,
    lessons: list[Lesson],
    *,
    replace: bool,
) -> None:
    payload = [lesson.model_dump(mode="json") for lesson in lessons]
    stmt = insert(WeekSchedule).values(
        owner=owner, kind=kind, week_start=week, lessons=payload
    )
    if not replace:
        await db.execute(stmt.on_conflict_do_nothing())
        return
    stmt = stmt.on_conflict_do_update(
        index_elements=[WeekSchedule.owner, WeekSchedule.kind, WeekSchedule.week_start],
        set_={"lessons": stmt.excluded.lessons, "updated_at": stmt.excluded.updated_at},
        where=WeekSchedule.lessons != stmt.excluded.lessons,
    )
    await db.execute(stmt)


async def _fetch_group(group: str, session: bool) -> list[Lesson]:
    return parse_grid(await fetch_group(group, session))


async def _fetch_teacher(teacher_id: str) -> list[Lesson]:
    return parse_teacher(await fetch_teacher(teacher_id))


def _upcoming(lessons: list[Lesson], today: date) -> list[Lesson]:
    return [
        lesson.model_copy(
            update={
                "weekday": None,
                "date_from": None,
                "date_to": None,
                "rooms": sorted(lesson.rooms),
                "groups": sorted(lesson.groups),
            }
        )
        for lesson in lessons
        if lesson.date_lesson and lesson.date_lesson >= today
    ]


async def refresh_schedule(
    db: AsyncSession, owner: str, today: date
) -> tuple[list[Lesson], list[Lesson]]:
    if is_teacher(owner):
        kind = ScheduleKind.TEACHER
        lessons = await _fetch_teacher(owner)
    else:
        kind = ScheduleKind.STUDENT
        lessons = await _fetch_group(owner, False)
    weeks = _weeks(today, today + WEEK)
    await _save_subjects(db, owner, {kind: _subject_names(lessons)}, merge=True)
    cached = await _load_weeks(db, owner, kind, weeks)
    removed: list[Lesson] = []
    added: list[Lesson] = []
    for week in weeks:
        current = expand(lessons, week, week + timedelta(days=6))
        if current == cached.get(week):
            continue
        await _save_week(db, owner, kind, week, current, replace=True)
        if week not in cached:
            continue
        remaining = _upcoming(cached[week], today)
        for lesson in _upcoming(current, today):
            if lesson in remaining:
                remaining.remove(lesson)
            else:
                added.append(lesson)
        removed.extend(remaining)
    return removed, added
