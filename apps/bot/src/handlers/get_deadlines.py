from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaDocument,
    InputMediaPhoto,
    InputRichBlockDocument,
    InputRichBlockParagraph,
    InputRichBlockPhoto,
    InputRichBlockSectionHeading,
    InputRichBlockUnion,
    InputRichMessage,
    Message,
)
from shared.api import DeadlineApi
from shared.schemas.deadline import DeadlineRead, DeadlineRequest

router = Router()


def attachment_blocks(
    task: DeadlineRead,
) -> Iterator[InputRichBlockPhoto | InputRichBlockDocument | InputRichBlockParagraph]:
    for attachment in task.attachments:
        kind, _, file_id = attachment.partition(":")
        if kind == "photo" and file_id:
            yield InputRichBlockPhoto(photo=InputMediaPhoto(media=file_id))
        elif kind == "document" and file_id:
            yield InputRichBlockDocument(document=InputMediaDocument(media=file_id))
        else:
            yield InputRichBlockParagraph(text="Вложение недоступно.")


def render_deadlines(
    tasks: list[DeadlineRead], title: str, *, by_subject: bool
) -> Iterator[tuple[InputRichMessage, list[DeadlineRead]]]:
    header = InputRichBlockSectionHeading(text=title, size=1)
    if not tasks:
        yield (
            InputRichMessage(
                blocks=[header, InputRichBlockParagraph(text="Дедлайнов нет.")]
            ),
            [],
        )
        return

    if by_subject:
        tasks = sorted(tasks, key=lambda t: (t.subject.casefold(), t.date, t.id))
    else:
        tasks = sorted(tasks, key=lambda t: (t.date, t.subject.casefold(), t.id))

    blocks: list[InputRichBlockUnion] = [header]
    attached: list[DeadlineRead] = []
    media_count = 0
    previous = None
    length = 0
    for task in tasks:
        day = task.date.strftime("%d.%m.%Y")
        group, label = (task.subject, day) if by_subject else (day, task.subject)
        if task.session:
            label += " · Сессия"
        if task.group:
            label = f"{label} · {task.group}"
        line = f"{label} - {task.homework}"
        if (
            len(blocks) + 2 + len(task.attachments) > 40
            or length + len(group) + len(line) > 3500
            or media_count + len(task.attachments) > 10
        ):
            yield InputRichMessage(blocks=blocks), attached
            attached = []
            media_count = 0
            blocks = [header]
            length = 0
            previous = None
        if group.casefold() != previous:
            blocks.append(InputRichBlockSectionHeading(text=group, size=2))
            length += len(group)
            previous = group.casefold()
        blocks.append(InputRichBlockParagraph(text=line))
        if task.attachments:
            blocks.extend(attachment_blocks(task))
            attached.append(task)
            media_count += len(task.attachments)
        length += len(line)
    yield InputRichMessage(blocks=blocks), attached


async def send_deadlines(
    ms: Message, tasks: list[DeadlineRead], title: str, *, by_subject: bool = False
) -> None:
    for page, attached in render_deadlines(tasks, title, by_subject=by_subject):
        try:
            await ms.answer_rich(page)
        except TelegramBadRequest:
            if not attached:
                raise
            text_blocks: list[InputRichBlockUnion] = [
                block
                for block in page.blocks or []
                if not isinstance(block, (InputRichBlockPhoto, InputRichBlockDocument))
            ]
            await ms.answer_rich(InputRichMessage(blocks=text_blocks))
            await send_attachments(ms, attached)


@router.message(Command("get_deadlines"))
async def get_deadlines(ms: Message, deadline_api: DeadlineApi) -> None:
    """Дедлайны на текущую неделю

    Показывает задания по дням с понедельника по воскресенье текущей недели, включая уже прошедшие дни.
    """
    if ms.from_user is None:
        return
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    period = DeadlineRequest(start=monday, end=sunday)
    tasks = await deadline_api.get_deadlines(period, ms.from_user.id)
    title = f"Дедлайны на неделю · {monday:%d.%m} - {sunday:%d.%m.%Y}"
    await send_deadlines(ms, tasks, title)


@router.message(Command("all_deadlines"))
async def all_deadlines(ms: Message, deadline_api: DeadlineApi) -> None:
    """Все дедлайны по предметам

    Показывает прошедшие и будущие задания по предметам. Внутри каждого предмета задания отсортированы по дате.
    """
    if ms.from_user is None:
        return
    period = DeadlineRequest(start=date.min, end=date.max)
    tasks = await deadline_api.get_deadlines(period, ms.from_user.id)
    await send_deadlines(ms, tasks, "Все дедлайны", by_subject=True)


@router.message(Command("session_deadlines"))
async def session_deadlines(ms: Message, deadline_api: DeadlineApi) -> None:
    """Дедлайны сессии по предметам

    Показывает все задания, добавленные через /session_add, по предметам и датам.
    """
    if ms.from_user is None:
        return
    period = DeadlineRequest(start=date.min, end=date.max, session=True)
    tasks = await deadline_api.get_deadlines(period, ms.from_user.id)
    await send_deadlines(ms, tasks, "Дедлайны сессии", by_subject=True)


def deadlines_keyboard(owner: int, start: date, end: date) -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text="Показать дедлайны",
        callback_data=f"schedule_tasks:{owner}:{start.isoformat()}:{end.isoformat()}",
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


async def send_attachments(ms: Message, tasks: list[DeadlineRead]) -> None:
    failed = 0
    for task in tasks:
        caption = f"{task.subject} · {task.date:%d.%m.%Y}"
        if task.group:
            caption += f" · {task.group}"
        for attachment in task.attachments:
            kind, _, file_id = attachment.partition(":")
            if not file_id or kind not in {"photo", "document"}:
                failed += 1
                continue
            try:
                if kind == "photo":
                    await ms.answer_photo(file_id, caption=caption, parse_mode=None)
                else:
                    await ms.answer_document(file_id, caption=caption, parse_mode=None)
            except TelegramBadRequest:
                failed += 1
    if failed:
        await ms.answer(f"Не удалось отправить вложений: {failed}.")


@router.callback_query(F.data.startswith("schedule_tasks:"))
async def schedule_deadlines(
    callback: CallbackQuery, deadline_api: DeadlineApi
) -> None:
    ms = callback.message
    if not isinstance(ms, Message):
        await callback.answer("Сообщение недоступно.")
        return
    try:
        _, owner, first, last = (callback.data or "").split(":")
        start = date.fromisoformat(first)
        end = date.fromisoformat(last)
        if (end - start).days not in (0, 5):
            raise ValueError
    except ValueError:
        await callback.answer("Некорректный период.")
        return
    if owner != str(callback.from_user.id):
        await callback.answer(
            "Открой своё расписание через /day или /week.", show_alert=True
        )
        return
    await callback.answer()
    tasks = await deadline_api.get_deadlines(
        DeadlineRequest(start=start, end=end), callback.from_user.id
    )
    period = (
        f"{start:%d.%m.%Y}" if start == end else f"{start:%d.%m.%Y} - {end:%d.%m.%Y}"
    )
    await send_deadlines(ms, tasks, f"Дедлайны · {period}")
