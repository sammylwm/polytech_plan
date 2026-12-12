from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    InputRichBlockButtons,
    InputRichBlockDivider,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockUnion,
    InputRichMessage,
    Message,
    RichMessageButton,
)
from pydantic import Field
from shared.deadline import DeadlineRead, DeadlineRequest

from core import DeadlineApi
from core.api import AppApiError

router = Router()
PAGE_SIZE = 4


class DeleteAction(CallbackData, prefix="del"):
    owner: int
    page: int = Field(ge=0)
    action: Literal["page", "ask", "yes"] = "page"
    task_id: int = Field(default=0, ge=0, lt=2**63)


def task_blocks(task: DeadlineRead, *, full: bool) -> list[InputRichBlockUnion]:
    details = [f"📅 {task.date:%d.%m.%Y}"]
    if task.session:
        details.append("Сессия")
    if task.group:
        details.append(f"Группа {task.group}")
    if task.attachments:
        details.append(f"📎 {len(task.attachments)}")
    text = task.homework
    if not full and len(text) > 200:
        text = text[:199].rstrip() + "…"
    return [
        InputRichBlockSectionHeading(text=task.subject, size=2),
        InputRichBlockParagraph(text=" · ".join(details)),
        InputRichBlockParagraph(text=text),
    ]


def confirmation(task: DeadlineRead, owner: int, page: int) -> InputRichMessage:
    return InputRichMessage(
        blocks=[
            InputRichBlockSectionHeading(text="Удалить дедлайн?", size=1),
            *task_blocks(task, full=True),
            InputRichBlockDivider(),
            InputRichBlockParagraph(
                text="Задание исчезнет у всех, кто его видит. Отменить удаление нельзя."
            ),
            InputRichBlockButtons(
                buttons=[
                    RichMessageButton(
                        text="Отмена",
                        callback_data=DeleteAction(owner=owner, page=page).pack(),
                    ),
                    RichMessageButton(
                        text="Удалить",
                        style="danger",
                        callback_data=DeleteAction(
                            owner=owner, page=page, action="yes", task_id=task.id
                        ).pack(),
                    ),
                ]
            ),
        ]
    )


def render_list(
    tasks: list[DeadlineRead], owner: int, page: int, notice: str = ""
) -> InputRichMessage:
    blocks: list[InputRichBlockUnion] = [
        InputRichBlockSectionHeading(text="🗑 Удаление дедлайнов", size=1)
    ]
    if notice:
        blocks.append(InputRichBlockParagraph(text=notice))
    if not tasks:
        blocks.append(
            InputRichBlockParagraph(text="Нет доступных для удаления дедлайнов.")
        )
        return InputRichMessage(blocks=blocks)
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    tasks.sort(
        key=lambda t: (t.date < today, abs((t.date - today).days), t.subject, t.id)
    )
    pages = (len(tasks) + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(page, pages - 1)
    blocks.append(
        InputRichBlockParagraph(
            text=f"Всего заданий: {len(tasks)} · Страница {page + 1} из {pages}"
        )
    )
    start = page * PAGE_SIZE
    for task in tasks[start : start + PAGE_SIZE]:
        blocks.append(InputRichBlockDivider())
        blocks.extend(task_blocks(task, full=False))
        action = DeleteAction(owner=owner, page=page, action="ask", task_id=task.id)
        blocks.append(
            InputRichBlockButtons(
                buttons=[
                    RichMessageButton(
                        text="Удалить", style="danger", callback_data=action.pack()
                    )
                ]
            )
        )
    if pages > 1:
        buttons = [
            RichMessageButton(
                text=label, callback_data=DeleteAction(owner=owner, page=index).pack()
            )
            for index, label in ((page - 1, "‹ Назад"), (page + 1, "Далее ›"))
            if 0 <= index < pages
        ]
        blocks.extend(
            [
                InputRichBlockDivider(),
                InputRichBlockButtons(buttons=buttons, align="center"),
            ]
        )
    return InputRichMessage(blocks=blocks)


async def available(api: DeadlineApi, owner: int) -> list[DeadlineRead]:
    period = DeadlineRequest(start=date.min, end=date.max, deletable_only=True)
    return await api.get_deadlines(period, owner)


@router.message(Command("delete_deadline"))
async def delete_deadline(ms: Message, deadline_api: DeadlineApi) -> None:
    """Выбрать и удалить дедлайн

    Выбери задание, нажми «Удалить» и подтверди удаление для всех. Студенты могут удалять задания студентов своей группы, преподаватели - только свои.
    """
    if ms.from_user is None:
        return
    owner = ms.from_user.id
    await ms.answer_rich(render_list(await available(deadline_api, owner), owner, 0))


@router.callback_query(DeleteAction.filter())
async def delete_action(
    cb: CallbackQuery, callback_data: DeleteAction, deadline_api: DeadlineApi
) -> None:
    owner = cb.from_user.id
    if callback_data.owner != owner or not isinstance(cb.message, Message):
        await cb.answer("Открой свой список через /delete_deadline.", show_alert=True)
        return
    await cb.answer()
    notice = ""
    if callback_data.action == "yes":
        try:
            await deadline_api.delete_deadline(callback_data.task_id, owner)
            notice = "✓ Дедлайн удалён."
        except AppApiError as exc:
            if exc.name != "DEADLINE_NOT_FOUND":
                raise
            notice = "Дедлайн уже удалён или недоступен."
    tasks = await available(deadline_api, owner)
    page = callback_data.page
    if callback_data.action == "ask":
        task = next((t for t in tasks if t.id == callback_data.task_id), None)
        if task:
            rich = confirmation(task, owner, page)
        else:
            rich = render_list(tasks, owner, page, "Дедлайн уже удалён или недоступен.")
    else:
        rich = render_list(tasks, owner, page, notice)
    try:
        await cb.message.edit_text(rich_message=rich)
    except TelegramBadRequest as exc:
        if "message is not modified" not in exc.message:
            await cb.message.answer_rich(rich)
