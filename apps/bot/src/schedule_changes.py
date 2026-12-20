import asyncio
import logging
from collections import defaultdict
from datetime import date

from aiogram import Bot
from redis.asyncio import Redis
from redis.exceptions import RedisError
from shared.lib import AppHTTPException
from shared.schemas.schedule import SCHEDULE_CHANGES, Lesson, ScheduleChanges

from broadcast import deliver

logger = logging.getLogger(__name__)


def by_slot(lessons: list[Lesson]) -> dict[tuple[date, int], list[str]]:
    slots: dict[tuple[date, int], list[str]] = defaultdict(list)
    for lesson in lessons:
        if lesson.date_lesson is None:
            raise ValueError("Нет даты занятия")
        hours = lesson.pair_time
        details = [
            f"{hours.start:%H:%M}-{hours.end:%H:%M}",
            lesson.subject,
            lesson.type,
            lesson.teacher,
            ", ".join(lesson.groups),
            ", ".join(lesson.rooms),
            lesson.link,
        ]
        slots[lesson.date_lesson, lesson.pair].append(" · ".join(filter(None, details)))
    return slots


def messages(event: ScheduleChanges) -> list[str]:
    before, after = by_slot(event.removed), by_slot(event.added)
    header = "🔔 Изменения в расписании"
    result = []
    text = header
    for slot in sorted(before.keys() | after.keys()):
        day, pair = slot
        lines = [f"{day:%d.%m.%Y}, {pair}-я пара"]
        if slot in before:
            label = "Было" if slot in after else "Отменено"
            lines.extend(f"{label}: {item}" for item in before[slot])
        if slot in after:
            label = "Стало" if slot in before else "Добавлено"
            lines.extend(f"{label}: {item}" for item in after[slot])
        block = "\n".join(lines)
        if len(text) + len(block) + 2 > 4000 and text != header:
            result.append(text)
            text = header
        while len(block) > 3900:
            result.append(f"{header}\n\n{block[:3900]}")
            block = block[3900:]
        text += "\n\n" + block
    if text != header:
        result.append(text)
    return result


async def consume_changes(redis: Redis, bot: Bot) -> None:
    while True:
        try:
            item = await redis.blpop(SCHEDULE_CHANGES, timeout=5)
            if item is None:
                continue
            event = ScheduleChanges.model_validate_json(item[1])
            parts = messages(event)
        except RedisError as exc:
            logger.warning("Ошибка Redis (%s)", type(exc).__name__)
            await asyncio.sleep(5)
            continue
        except (ValueError, AppHTTPException):
            logger.warning("Некорректное уведомление об изменении расписания")
            continue
        for recipient in event.recipients:
            for part in parts:
                if not await deliver(bot, recipient, part):
                    logger.warning("Не удалось отправить изменения расписания")
                    break
                await asyncio.sleep(0.06)
