import re
from datetime import date, datetime, time, timedelta
from typing import Any

from bs4 import BeautifulSoup
from pydantic import ValidationError
from shared.schemas.schedule import Lesson, PairTime
from shared.status import END_AFTER_START, INVALID_SCHEDULE

PAIR_TIMES: dict[int, dict[int, tuple[str, str]]] = {
    0: {
        1: ("09:00", "10:30"),
        2: ("10:40", "12:10"),
        3: ("12:20", "13:50"),
        4: ("14:30", "16:00"),
        5: ("16:10", "17:40"),
        6: ("17:50", "19:20"),
        7: ("19:30", "21:00"),
    },
    1: {
        1: ("09:00", "10:30"),
        2: ("10:40", "12:10"),
        3: ("12:20", "13:50"),
        4: ("14:30", "16:00"),
        5: ("16:10", "17:40"),
        6: ("18:20", "19:40"),
        7: ("19:50", "21:10"),
    },
    2: {
        1: ("09:00", "10:30"),
        2: ("10:40", "12:10"),
        3: ("12:20", "13:50"),
        4: ("14:30", "16:00"),
        5: ("16:10", "17:40"),
        6: ("18:30", "20:00"),
        7: ("20:10", "21:40"),
    },
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SPACES_RE = re.compile(r"\s+")
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y")
YEARS_RE = re.compile(r"(\d{4})\s*-\s*(\d{4})")
TIME_RE = re.compile(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})")
TYPE_RE = re.compile(r"^(.*?)\s*\(([^()]*)\)$")
SHORT_DATE_RE = re.compile(r"(\d{1,2})\s+([А-Яа-яЁё]+)")
MONTHS = {
    "янв": 1,
    "фев": 2,
    "мар": 3,
    "апр": 4,
    "май": 5,
    "мая": 5,
    "июн": 6,
    "июл": 7,
    "авг": 8,
    "сен": 9,
    "окт": 10,
    "ноя": 11,
    "дек": 12,
}
AUTUMN_START = 8
LESSON_ERRORS = (
    AttributeError,
    TypeError,
    ValueError,
    KeyError,
    ValidationError,
    IndexError,
)


def parse_grid(data: dict[str, Any]) -> list[Lesson]:
    grid = data.get("grid")
    if not isinstance(grid, dict):
        raise INVALID_SCHEDULE
    evening = _evening(data)
    lessons: list[Lesson] = []
    try:
        for day_key, pairs in grid.items():
            lesson_date, weekday = _day(day_key)
            for pair_key, items in _pairs(pairs):
                pair = int(pair_key)
                pair_time = _pair_time(pair, evening)
                for item in items or []:
                    lesson = _lesson(item, pair, pair_time, lesson_date, weekday)
                    if lesson is not None:
                        lessons.append(lesson)
    except LESSON_ERRORS as exc:
        raise INVALID_SCHEDULE from exc
    return lessons


def parse_teacher(html: str) -> list[Lesson]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.grid")
    if table is None:
        raise INVALID_SCHEDULE
    first_year = _first_year(table)
    times = _teacher_times(table)
    lessons: list[Lesson] = []
    try:
        for cell in table.select("td.grid__lessons"):
            weekday = int(cell["data-day-id"])
            pair = int(cell["data-time-id"])
            pair_time = times.get(pair) or _pair_time(pair, 0)
            for block in cell.select("div.lesson"):
                lesson = _teacher_lesson(block, pair, pair_time, weekday, first_year)
                if lesson is not None:
                    lessons.append(lesson)
    except LESSON_ERRORS as exc:
        raise INVALID_SCHEDULE from exc
    return lessons


def expand(lessons: list[Lesson], start: date, end: date) -> list[Lesson]:
    if end < start:
        raise END_AFTER_START
    result: list[Lesson] = []
    for lesson in lessons:
        if lesson.date_lesson is not None:
            if start <= lesson.date_lesson <= end:
                result.append(lesson)
            continue
        if lesson.weekday is None:
            continue
        lower = max(start, lesson.date_from or start)
        upper = min(end, lesson.date_to or end)
        if lower > upper:
            continue
        day = lower + timedelta(days=(lesson.weekday - 1 - lower.weekday()) % 7)
        while day <= upper:
            result.append(lesson.model_copy(update={"date_lesson": day}))
            day += timedelta(days=7)
    result.sort(key=lambda lesson: (lesson.date_lesson or date.min, lesson.pair))
    return result


def _evening(data: dict[str, Any]) -> int:
    group = data.get("group")
    if not isinstance(group, dict):
        raise INVALID_SCHEDULE
    evening = group.get("evening")
    if evening is None:
        return 0
    evening = int(evening)
    if evening not in PAIR_TIMES:
        raise INVALID_SCHEDULE
    return evening


def _day(value: Any) -> tuple[date | None, int | None]:
    key = str(value).strip()
    if DATE_RE.fullmatch(key):
        return _parse_date(key), None
    weekday = int(key)
    if weekday == 0:
        return None, 7
    if not 1 <= weekday <= 7:
        raise ValueError(f"invalid weekday: {key}")
    return None, weekday


def _pairs(value: Any) -> list[tuple[str, list[Any]]]:
    if isinstance(value, list):
        return [(str(number), items) for number, items in enumerate(value, 1)]
    if not isinstance(value, dict):
        raise TypeError("pairs should be a dict or a list")
    return list(value.items())


def _pair_time(pair: int, evening: int) -> PairTime:
    start, end = PAIR_TIMES[evening][pair]
    return PairTime(start=time.fromisoformat(start), end=time.fromisoformat(end))


def _lesson(
    item: dict[str, Any],
    pair: int,
    pair_time: PairTime,
    lesson_date: date | None,
    weekday: int | None,
) -> Lesson | None:
    subject = str(item.get("sbj") or "").strip()
    if not subject:
        return None
    return Lesson(
        subject=subject,
        pair=pair,
        pair_time=pair_time,
        teacher=str(item.get("teacher") or "").strip(),
        rooms=_rooms(item),
        type=str(item.get("type") or "").strip(),
        weekday=weekday,
        date_from=_parse_date(item.get("df")),
        date_to=_parse_date(item.get("dt")),
        date_lesson=lesson_date,
        link=item.get("e_link") or None,
    )


def _first_year(table: Any) -> int:
    match = YEARS_RE.search(table.get_text(" "))
    if match:
        return int(match.group(1))
    today = date.today()
    return today.year if today.month >= AUTUMN_START else today.year - 1


def _teacher_times(table: Any) -> dict[int, PairTime]:
    times: dict[int, PairTime] = {}
    for row in table.select("tr.grid__row"):
        head = row.select_one("th.grid__time")
        cell = row.select_one("td.grid__lessons")
        if head is None or cell is None:
            continue
        match = TIME_RE.search(head.get_text())
        if match is None:
            continue
        times[int(cell["data-time-id"])] = PairTime(
            start=_clock(match.group(1)), end=_clock(match.group(2))
        )
    return times


def _clock(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def _teacher_lesson(
    block: Any, pair: int, pair_time: PairTime, weekday: int, first_year: int
) -> Lesson | None:
    title = _node_text(block.select_one(".lesson__subject"))
    if not title:
        return None
    subject, lesson_type = _split_type(title)
    dates = [
        _short_date(day, month, first_year)
        for day, month in SHORT_DATE_RE.findall(
            _node_text(block.select_one(".lesson__date"))
        )
    ]
    group = _node_text(block.select_one(".lesson__group"))
    rooms = [_node_text(room) for room in block.select(".lesson__auditory")]
    one_day = len(dates) == 1
    return Lesson(
        subject=subject,
        pair=pair,
        pair_time=pair_time,
        groups=[group] if group else [],
        rooms=[room for room in rooms if room],
        type=lesson_type,
        weekday=None if one_day else weekday,
        date_from=dates[0] if len(dates) == 2 else None,
        date_to=dates[1] if len(dates) == 2 else None,
        date_lesson=dates[0] if one_day else None,
    )


def _split_type(title: str) -> tuple[str, str]:
    match = TYPE_RE.match(title)
    if match is None or not match.group(1):
        return title, ""
    return match.group(1), match.group(2).strip()


def _short_date(day: str, month: str, first_year: int) -> date:
    number = MONTHS[month[:3].lower()]
    year = first_year if number >= AUTUMN_START else first_year + 1
    return date(year, number, int(day))


def _node_text(node: Any) -> str:
    if node is None:
        return ""
    return SPACES_RE.sub(" ", node.get_text(" ")).strip()


def _rooms(item: dict[str, Any]) -> list[str]:
    rooms = []
    for room in item.get("auditories") or []:
        title = room.get("title") if isinstance(room, dict) else room
        text = _text(title)
        if text:
            rooms.append(text)
    return rooms


def _text(value: Any) -> str:
    raw = str(value or "")
    if not raw:
        return ""
    return SPACES_RE.sub(" ", BeautifulSoup(raw, "html.parser").get_text(" ")).strip()


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    raw = str(value)[:10]
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(raw, date_format).date()
        except ValueError:
            continue
    raise ValueError(f"invalid date: {value}")
