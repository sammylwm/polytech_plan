import re
from datetime import time

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichMessage,
    Message,
    RichMessageButton,
)
from shared.api import UserApi
from shared.schemas.user import UserRemindersRequest, UserResponse

router = Router()


class Profile(StatesGroup):
    waiting_for_time = State()


@router.message(Command("profile"))
async def profile(ms: Message, user_api: UserApi):
    """Мой профиль

    Показывает имя и группу. Здесь можно включить или отключить напоминания и задать время по Москве, например 09:30.
    """
    user = await user_api.get_user(ms.from_user.id)
    await ms.answer_rich(render_profile(user))


def render_profile(user: UserResponse) -> InputRichMessage:
    return InputRichMessage(
        blocks=[
            InputRichBlockSectionHeading(text="👤 Твой профиль", size=1),
            InputRichBlockParagraph(
                text="Гостевой режим. Смена группы - /guest"
                if user.is_guest
                else f"Имя: {user.fio}"
            ),
            InputRichBlockParagraph(text=f"🎓 Группа: {user.group}"),
            InputRichBlockParagraph(
                text=(
                    f"⏰ Расписание в {user.reminder_time:%H:%M} по Москве, кроме воскресенья. Изменения проверяем ежедневно в 06:00."
                    if user.reminder_enabled
                    else "🔕 Напоминания отключены."
                )
            ),
            InputRichBlockButtons(
                buttons=[
                    RichMessageButton(
                        text="🔐 выйти из аккаунта",
                        callback_data=f"profile:group:{user.tg_uid}",
                    ),
                ]
            ),
            InputRichBlockButtons(
                buttons=[
                    RichMessageButton(
                        text=f"⏰ Время: {user.reminder_time:%H:%M}",
                        callback_data=f"profile:time:{user.tg_uid}",
                    ),
                    RichMessageButton(
                        text="🔔 Включено" if user.reminder_enabled else "🔕 Выключено",
                        callback_data=f"profile:{'off' if user.reminder_enabled else 'on'}:{user.tg_uid}",
                    ),
                ]
            ),
        ]
    )


@router.callback_query(F.data.startswith("profile:"))
async def profile_action(cb: CallbackQuery, state: FSMContext, user_api: UserApi):
    _, action, _ = (cb.data or "").split(":", 2)
    if not isinstance(cb.message, Message):
        await cb.answer()
        return
    if await state.get_state() is not None:
        await cb.answer(
            "Сначала заверши текущий ввод или отправь /cancel.", show_alert=True
        )
        return
    if action == "group":
        await cb.answer()
        await user_api.delete_user(cb.from_user.id)
        await cb.message.answer("Вы успешно вышли. Для входа отправьте /login")
    elif action == "time":
        await state.set_state(Profile.waiting_for_time)
        await cb.answer()
        await cb.message.answer(
            "Отправь время уведомления в формате hh:mm, например 09:30. Часовой пояс: Москва. Отмена: /cancel"
        )
    elif action in ("on", "off"):
        user = await user_api.patch_user(
            UserRemindersRequest(reminder_enabled=action == "on"),
            tg_uid=cb.from_user.id,
        )
        await cb.answer("Настройка сохранена")
        await cb.message.answer_rich(render_profile(user))
    else:
        await cb.answer()


@router.message(Profile.waiting_for_time, Command("cancel"))
async def cancel_time_change(ms: Message, state: FSMContext) -> None:
    """Отменить ввод

    При настройке напоминаний отменяет ввод нового времени.
    """
    await state.clear()
    await ms.answer("Изменение времени отменено. Настройки: /profile")


@router.message(Profile.waiting_for_time)
async def change_time(ms: Message, state: FSMContext, user_api: UserApi):
    value = (ms.text or "").strip()
    if re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value) is None:
        await ms.answer(
            "Введи время в формате hh:mm от 00:00 до 23:59, например 09:30. Отмена: /cancel"
        )
        return
    reminder_time = time.fromisoformat(value)
    user = await user_api.patch_user(
        UserRemindersRequest(reminder_time=reminder_time), tg_uid=ms.from_user.id
    )
    await state.clear()
    await ms.answer_rich(render_profile(user))
