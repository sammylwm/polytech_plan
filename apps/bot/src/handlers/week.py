import logging
import re
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.types import (
    CallbackQuery,
    InputRichBlockButtons,
    InputRichBlockDetails,
    InputRichBlockDivider,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichMessage,
    Message,
    RichMessageButton,
    RichTextBold,
)
from shared.api import ScheduleApi, UserApi
from shared.schemas.schedule import Lesson, ScheduleRequest, ScheduleResponse

from .get_deadlines import deadlines_keyboard

router = Router()
logger = logging.getLogger(__name__)


WEEKDAYS = (
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
)
WEEK_NAMES = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота")
WEEK_SHORT = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб")


def week_dates(day: date) -> list[date]:
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=offset) for offset in range(6)]


def lesson_day(lesson: Lesson, days: Sequence[date]) -> date | None:
    if lesson.date_lesson is not None:
        return lesson.date_lesson
    if lesson.weekday is not None and 1 <= lesson.weekday <= len(days):
        return days[lesson.weekday - 1]
    return None


async def get_week_schedule(
    schedule_api: ScheduleApi,
    tg_uid: int,
    days: Sequence[date],
) -> dict[date, list[Lesson]]:
    schedule = await schedule_api.get_schedule(
        ScheduleRequest(start=days[0], end=days[-1]), tg_uid=tg_uid
    )
    by_date: dict[date, list[Lesson]] = {day: [] for day in days}
    for lesson in schedule.lessons:
        day = lesson_day(lesson, days)
        if day is not None and day in by_date:
            by_date[day].append(lesson)
    return by_date


def lesson_blocks(lessons: list[Lesson]) -> list:
    contents = []
    for index, lesson in enumerate(lessons):
        if index:
            contents.append(InputRichBlockDivider())
        time_range = f"{lesson.pair_time.start:%H:%M} - {lesson.pair_time.end:%H:%M}"
        contents.append(
            InputRichBlockSectionHeading(
                text=RichTextBold(text=f"🕒 {time_range}"), size=3
            )
        )
        subject = lesson.subject + (f" ({lesson.type})" if lesson.type else "")
        contents.append(InputRichBlockParagraph(text=RichTextBold(text=subject)))
        if lesson.teacher:
            contents.append(
                InputRichBlockParagraph(text=f"👤 Преподаватель: {lesson.teacher}")
            )
        if lesson.groups:
            contents.append(
                InputRichBlockParagraph(text=f"👥 Группы: {', '.join(lesson.groups)}")
            )
        if lesson.rooms:
            contents.append(
                InputRichBlockParagraph(
                    text=RichTextBold(text=f"📍 Аудитория: {', '.join(lesson.rooms)}")
                )
            )
        if lesson.link and lesson.link.startswith(("https://", "http://")):
            contents.append(
                InputRichBlockButtons(
                    buttons=[RichMessageButton(text="Подключиться", url=lesson.link)]
                )
            )
    if not lessons:
        contents.append(InputRichBlockParagraph(text="☕ Занятий нет"))
    return contents


def render_week(
    group: str,
    days: list[date],
    by_date: dict[date, list[Lesson]],
    *,
    owner: int = 0,
    selected: int | None = None,
) -> InputRichMessage:
    prefix = f"week:{owner}:{days[0].isoformat()}"
    blocks = [
        InputRichBlockSectionHeading(text="🗓 Неделя", size=1),
        InputRichBlockSectionHeading(
            text=f"{days[0]:%d.%m} - {days[-1]:%d.%m.%Y}", size=2
        ),
        InputRichBlockParagraph(text=f"Группа {group}"),
    ]
    buttons = [
        RichMessageButton(
            text=f"{WEEK_SHORT[day.weekday()]} {day.day}",
            callback_data=f"{prefix}:day{index}",
            style="danger" if selected == index else None,
        )
        for index, day in enumerate(days)
    ]
    for start in range(0, len(buttons), 3):
        blocks.append(
            InputRichBlockButtons(buttons=buttons[start : start + 3], align="center")
        )
    blocks.append(
        InputRichBlockButtons(
            buttons=[
                RichMessageButton(
                    text="Вся неделя",
                    callback_data=f"{prefix}:all",
                    style="danger" if selected is None else None,
                )
            ],
            align="center",
        )
    )
    blocks.append(InputRichBlockDivider())
    for index, day in enumerate(days):
        if selected is not None and selected != index:
            continue
        lessons = sorted(
            by_date.get(day, []),
            key=lambda lesson: (lesson.pair, lesson.pair_time.start, lesson.subject),
        )
        count = f"занятий: {len(lessons)}" if lessons else "нет занятий"
        blocks.append(
            InputRichBlockDetails(
                summary=f"{WEEK_NAMES[day.weekday()]}, {day:%d.%m} · {count}",
                blocks=lesson_blocks(lessons),
                is_open=selected is not None,
            )
        )
    blocks.append(InputRichBlockDivider())
    blocks.append(
        InputRichBlockButtons(
            buttons=[
                RichMessageButton(text="‹", callback_data=f"{prefix}:prev"),
                RichMessageButton(text="Эта неделя", callback_data=f"{prefix}:today"),
                RichMessageButton(text="›", callback_data=f"{prefix}:next"),
            ],
            align="center",
        )
    )
    blocks.append(
        InputRichBlockButtons(
            buttons=[
                RichMessageButton(
                    text="Закрыть", callback_data=f"{prefix}:close", style="danger"
                )
            ],
            align="center",
        )
    )
    return InputRichMessage(blocks=blocks)


def render_day(day: date, schedule: ScheduleResponse) -> str:
    lessons = schedule.lessons
    parts = [
        "# 🗓 Твой учебный день",
        f"## {day:%d.%m.%Y} · {WEEKDAYS[day.weekday()].capitalize()}",
        f"📚 Занятий: **{len(lessons)}**",
        "---",
        "## 📚 Расписание занятий",
    ]
    if lessons:
        for index, lesson in enumerate(lessons):
            time_range = f"{lesson.pair_time.start:%H:%M}–{lesson.pair_time.end:%H:%M}"
            if index:
                parts.append("---")
            parts.extend(
                [
                    f"### {lesson.pair} пара",
                    f"🕒 **{time_range}**",
                    f"**{lesson.subject}**",
                ]
            )
            if lesson.type:
                parts.append(f"📖 {lesson.type}")
            if lesson.teacher:
                parts.append(f"👤 {lesson.teacher}")
            if lesson.groups:
                parts.append(f"👥 Группы: {', '.join(lesson.groups)}")
            rooms = ", ".join(lesson.rooms)
            parts.append(f"📍 {rooms or 'Аудитория не указана'}")
    else:
        parts.append("> ☕ На эту дату занятий нет.")
    parts.append("---")
    return "\n\n".join(parts)


async def day_message(
    schedule_api: ScheduleApi, tg_uid: int, day: date
) -> InputRichMessage:
    schedule = await schedule_api.get_schedule(
        ScheduleRequest(start=day, end=day), tg_uid=tg_uid
    )
    return InputRichMessage(markdown=render_day(day, schedule))


@router.message(Command("day", "nextday"))
async def command_day(ms: Message, command: CommandObject, schedule_api: ScheduleApi):
    """Расписание на день

    Первая команда показывает занятия на сегодня, вторая - на завтра. Нажми «Показать дедлайны», чтобы увидеть задания на этот день.
    """
    if ms.from_user is None:
        return
    day = datetime.now(ZoneInfo("Europe/Moscow")).date()
    if command.command == "nextday":
        day += timedelta(days=1)
    await ms.answer_rich(
        await day_message(schedule_api, ms.from_user.id, day),
        reply_markup=deadlines_keyboard(ms.from_user.id, day, day),
    )


async def schedule_date(ms: Message, command: CommandObject) -> date | None:
    if not command.args:
        return datetime.now(ZoneInfo("Europe/Moscow")).date()
    raw = command.args.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    await ms.answer(f"Используй /{command.command} или /{command.command} ГГГГ-ММ-ДД.")
    return None


@router.message(Command("session"), StateFilter(None))
async def command_session(
    ms: Message,
    command: CommandObject,
    schedule_api: ScheduleApi,
    user_api: UserApi,
) -> None:
    """Расписание сессии

    Показывает зачёты, консультации и экзамены группы на 90 дней с сегодняшнего дня или с указанной даты, например /session 2027-01-01.
    """
    if ms.from_user is None:
        return
    start = await schedule_date(ms, command)
    if start is None:
        return
    try:
        end = start + timedelta(days=89)
    except OverflowError:
        await ms.answer("Укажи более раннюю дату начала сессии.")
        return
    owner = ms.from_user.id
    user = await user_api.get_user(owner)
    if user.group.isdecimal():
        await ms.answer("Расписание сессии доступно только для студенческих групп.")
        return
    schedule = await schedule_api.get_schedule(
        ScheduleRequest(start=start, end=end, session=True), tg_uid=owner
    )
    by_date: dict[date, list[Lesson]] = {}
    for lesson in schedule.lessons:
        if lesson.date_lesson is not None:
            by_date.setdefault(lesson.date_lesson, []).append(lesson)
    blocks = [
        InputRichBlockSectionHeading(text=f"🎓 Сессия · {user.group}", size=1),
        InputRichBlockParagraph(text=f"{start:%d.%m.%Y} - {end:%d.%m.%Y}"),
    ]
    if not by_date:
        blocks.append(
            InputRichBlockParagraph(text="На эти даты в расписании сессии нет записей.")
        )
    for day, lessons in sorted(by_date.items()):
        lessons.sort(key=lambda lesson: lesson.pair_time.start)
        subjects = ", ".join(dict.fromkeys(lesson.subject for lesson in lessons))
        blocks.append(
            InputRichBlockDetails(
                summary=f"{WEEKDAYS[day.weekday()].capitalize()}, {day:%d.%m} · {subjects}",
                blocks=lesson_blocks(lessons),
            )
        )
    await ms.answer_rich(InputRichMessage(blocks=blocks))


@router.message(Command("week"), StateFilter(None))
async def command_week(
    ms: Message,
    command: CommandObject,
    schedule_api: ScheduleApi,
    user_api: UserApi,
):
    """Расписание на неделю

    Показывает занятия с понедельника по субботу текущей недели. Для другой недели укажи дату в формате ГГГГ-ММ-ДД, например /week 2026-12-16.
    """
    if ms.from_user is None:
        return
    day = await schedule_date(ms, command)
    if day is None:
        return
    user = await user_api.get_user(ms.from_user.id)
    days = week_dates(day)
    by_date = await get_week_schedule(schedule_api, ms.from_user.id, days)
    await ms.answer_rich(
        render_week(user.group, days, by_date, owner=ms.from_user.id),
        reply_markup=deadlines_keyboard(ms.from_user.id, days[0], days[-1]),
    )


@router.callback_query(F.data.startswith("week:"))
async def week_action(
    callback: CallbackQuery,
    schedule_api: ScheduleApi,
    user_api: UserApi,
):
    if not isinstance(callback.message, Message):
        await callback.answer()
        return
    try:
        _, owner_raw, first_raw, action = (callback.data or "").split(":")
        owner = int(owner_raw)
        first = date.fromisoformat(first_raw)
        if action not in {
            "prev",
            "next",
            "today",
            "close",
            "all",
            *(f"day{i}" for i in range(6)),
        }:
            raise ValueError("Invalid action")
    except ValueError:
        await callback.answer("Некорректная кнопка.")
        return
    if owner != callback.from_user.id:
        await callback.answer("Открой своё расписание через /week.", show_alert=True)
        return
    if action == "close":
        await callback.answer()
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass
        return
    user = await user_api.get_user(owner)
    await callback.answer()

    if action == "today":
        day = datetime.now(ZoneInfo("Europe/Moscow")).date()
    elif action == "prev":
        day = first - timedelta(days=7)
    elif action == "next":
        day = first + timedelta(days=7)
    else:
        day = first

    days = week_dates(day)
    by_date = await get_week_schedule(schedule_api, owner, days)
    selected = int(action[3:]) if action.startswith("day") else None
    visible = days if selected is None else [days[selected]]
    keyboard = deadlines_keyboard(owner, visible[0], visible[-1])
    rich = render_week(
        user.group,
        days,
        by_date,
        owner=owner,
        selected=selected,
    )
    try:
        await callback.message.edit_text(rich_message=rich, reply_markup=keyboard)
    except TelegramBadRequest as exc:
        logger.warning("Не удалось обновить сообщение недели: %s", exc)
        await callback.message.answer_rich(rich, reply_markup=keyboard)
