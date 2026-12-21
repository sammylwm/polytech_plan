import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4
from weakref import WeakValueDictionary

from aiogram import BaseMiddleware, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import (
    CallbackQuery,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichMessage,
    Message,
    RichMessageButton,
    TelegramObject,
)
from pydantic import ValidationError
from shared.api import AppApiError, DeadlineApi, UserApi
from shared.schemas.deadline import DeadlineCreate, DeadlineParse
from shared.status import GUEST_FORBIDDEN

router = Router()
MAX_FILES = 5


class AddDeadline(StatesGroup):
    collecting = State()
    confirming = State()


class DeadlineMiddleware(BaseMiddleware):
    def __init__(self) -> None:
        self.albums: dict[tuple[StorageKey, str], list[Message]] = {}
        self.locks: WeakValueDictionary[StorageKey, asyncio.Lock] = (
            WeakValueDictionary()
        )

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        state: FSMContext | None = data.get("state")
        if state is None:
            return await handler(event, data)
        key = state.key
        album_key = None
        if isinstance(event, Message) and event.media_group_id:
            if data.get("raw_state") != AddDeadline.collecting.state:
                return await handler(event, data)
            album_key = (key, event.media_group_id)
            if album_key in self.albums:
                self.albums[album_key].append(event)
                return None
            self.albums[album_key] = [event]
        try:
            async with self.locks.setdefault(key, asyncio.Lock()):
                if album_key:
                    await asyncio.sleep(1)
                    data["album"] = sorted(
                        self.albums.pop(album_key), key=lambda ms: ms.message_id
                    )
                data["raw_state"] = await state.get_state()
                return await handler(event, data)
        finally:
            if album_key:
                self.albums.pop(album_key, None)


middleware = DeadlineMiddleware()
router.message.outer_middleware(middleware)
router.callback_query.outer_middleware(middleware)


@router.message(Command("deadline"), StateFilter(None, AddDeadline))
async def command_deadline(ms: Message, state: FSMContext, user_api: UserApi) -> None:
    """Добавить дедлайн

    Отправь задание, например «Сдать лабораторную по физике до пятницы». Преподавателю нужно указать одну группу. Можно приложить до пяти фото или документов. Проверь данные и подтверди сохранение.
    """
    await start_deadline(ms, state, user_api, session=False)


@router.message(Command("session_add"), StateFilter(None, AddDeadline))
async def command_session_add(
    ms: Message, state: FSMContext, user_api: UserApi
) -> None:
    """Добавить дедлайн на сессию

    Укажи предмет сессии и задание. Можно приложить до пяти фото или документов. Без даты используется ближайшее занятие сессии по предмету.
    """
    await start_deadline(ms, state, user_api, session=True)


async def start_deadline(
    ms: Message, state: FSMContext, user_api: UserApi, *, session: bool
) -> None:
    await state.clear()
    if not ms.from_user:
        return
    if (await user_api.get_user(ms.from_user.id)).is_guest:
        await ms.answer(GUEST_FORBIDDEN.detail)
        return
    await state.set_state(AddDeadline.collecting)
    await state.update_data(session=session)
    intro = (
        "Отправь задание на сессию, например «Физика, подготовить ответы на билеты». Без даты возьму ближайшее занятие сессии по предмету."
        if session
        else "Отправь задание, например «Сдать лабораторную по физике до пятницы»."
    )
    await ms.answer(
        f"{intro}\n"
        "Преподавателям нужно указать одну группу, например «221-361, физика, сдать лабораторную до пятницы».\n"
        f"Можно добавить до {MAX_FILES} фото или документов, в том числе альбомом. "
        "Напиши задание в подписи или отдельным сообщением после файлов.\n"
        "Отмена /cancel"
    )


@router.message(StateFilter(AddDeadline), Command("cancel"))
async def cancel_deadline(ms: Message, state: FSMContext) -> None:
    """Отменить ввод

    При добавлении дедлайна отменяет создание задания.
    """
    await state.clear()
    await ms.answer("Добавление дедлайна отменено.")


def render_preview(draft: DeadlineCreate, token: str) -> InputRichMessage:
    title = f"{draft.subject} · {draft.date:%d.%m.%Y}"
    if draft.group:
        title = f"Группа {draft.group} · {title}"
    return InputRichMessage(
        blocks=[
            InputRichBlockSectionHeading(
                text="Сохранить дедлайн на сессию?"
                if draft.session
                else "Сохранить дедлайн?",
                size=1,
            ),
            InputRichBlockParagraph(text=title),
            InputRichBlockParagraph(text=draft.homework),
            InputRichBlockParagraph(text=f"Вложений: {len(draft.attachments)}"),
            InputRichBlockButtons(
                buttons=[
                    RichMessageButton(
                        text="Да, сохранить", callback_data=f"deadline:yes:{token}"
                    ),
                    RichMessageButton(
                        text="Отмена", callback_data=f"deadline:no:{token}"
                    ),
                ]
            ),
        ]
    )


@router.message(AddDeadline.collecting, ~F.text.startswith("/"))
async def receive_deadline(
    ms: Message,
    state: FSMContext,
    deadline_api: DeadlineApi,
    album: list[Message] | None = None,
) -> None:
    if ms.from_user is None:
        return
    data = await state.get_data()
    attachments = dict(data.get("attachments", {}))
    parts: list[str] = []
    for item in album or [ms]:
        if item.document:
            attachments[item.document.file_unique_id] = (
                f"document:{item.document.file_id}"
            )
        elif item.photo:
            photo = item.photo[-1]
            attachments[photo.file_unique_id] = f"photo:{photo.file_id}"
        elif not item.text:
            await ms.answer("Отправь текст, фото или документ.")
            return
        if text := (item.text or item.caption or "").strip():
            parts.append(text)
    if len(attachments) > MAX_FILES:
        await ms.answer(
            f"Можно приложить до {MAX_FILES} файлов. Последняя отправка не добавлена."
        )
        return
    await state.update_data(attachments=attachments)
    if not parts:
        await ms.answer(
            f"Вложений: {len(attachments)}. Добавь ещё файлы или отправь текст задания."
        )
        return
    text = "\n".join(parts)
    if len(text) > 2000:
        await ms.answer("Сократи задание до 2000 символов. Вложения сохранены.")
        return
    try:
        parsed = await deadline_api.parse_deadline(
            DeadlineParse(text=text, session=data.get("session", False)),
            ms.from_user.id,
        )
        draft = DeadlineCreate(
            **parsed.model_dump(), attachments=list(attachments.values())
        )
    except AppApiError as exc:
        if exc.name not in {
            "DEADLINE_GROUP_REQUIRED",
            "GROUP_NOT_FOUND",
            "SUBJECT_REQUIRED",
            "SUBJECT_NOT_FOUND",
            "DATE_OR_TASK_REQUIRED",
        }:
            raise
        await ms.answer(
            f"{exc.detail}\nОтправь задание заново или нажми /cancel.",
            parse_mode=None,
        )
        return
    except ValidationError:
        await ms.answer(
            "Не удалось разобрать ответ. Переформулируй задание или отправь /cancel."
        )
        return
    token = uuid4().hex
    await ms.answer_rich(render_preview(draft, token))
    await state.set_data({"draft": draft.model_dump(mode="json"), "token": token})
    await state.set_state(AddDeadline.confirming)


@router.callback_query(F.data.startswith("deadline:"))
async def confirm_deadline(
    cb: CallbackQuery, state: FSMContext, deadline_api: DeadlineApi
) -> None:
    data = await state.get_data()
    token = data.get("token")
    if (
        not isinstance(cb.message, Message)
        or await state.get_state() != AddDeadline.confirming.state
        or not token
        or cb.data not in (f"deadline:yes:{token}", f"deadline:no:{token}")
    ):
        await cb.answer("Это подтверждение недоступно.", show_alert=True)
        return
    await cb.answer()
    if cb.data == f"deadline:no:{token}":
        await state.clear()
        await cb.message.answer("Добавление дедлайна отменено.")
        return
    draft = DeadlineCreate.model_validate(data["draft"])
    await deadline_api.create_deadline(draft, cb.from_user.id)
    await state.clear()
    await cb.message.answer(
        "Дедлайн на сессию сохранён." if draft.session else "Дедлайн сохранён."
    )
