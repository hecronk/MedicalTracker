"""Журнал калорий."""
from datetime import datetime, time, timedelta

import pytz
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.inline import get_calorie_menu_keyboard, get_calorie_reminder_keyboard, get_cancel_keyboard
from bot.states.activity_states import CalorieStates
from bot.utils.validators import validate_time
from database.activity_repository import CalorieRepository
from database.base import async_session_maker
from database.models import User

router = Router()
router.callback_query.filter(F.message.func(lambda message: isinstance(message, Message)))
ENTRY_EXAMPLE = "Например: 250 овсянка. Можно ввести только число."
DEFAULT_CALORIE_REMINDER_TIME = time(20)


@router.message(Command("calories"))
async def cmd_calories(message: Message, state: FSMContext, db_user: User):
    await state.clear()
    await show_calories(message, db_user)


@router.callback_query(F.data.in_({"calories:today", "calories:week"}))
async def open_calories(callback: CallbackQuery, state: FSMContext, db_user: User):
    await state.clear()
    await show_calories(callback, db_user, weekly=callback.data == "calories:week")
    await callback.answer()


@router.callback_query(F.data.in_({"calories:reminders", "calories:reminder_on", "calories:reminder_off"}))
async def calorie_reminder_settings(callback: CallbackQuery, state: FSMContext, db_user: User):
    reminder_time = db_user.calorie_reminder_time
    if callback.data != "calories:reminders":
        reminder_time = DEFAULT_CALORIE_REMINDER_TIME if callback.data == "calories:reminder_on" else None
        async with async_session_maker() as session:
            await CalorieRepository(session).set_reminder_time(db_user.id, reminder_time)

    await state.clear()
    await show_calorie_reminder_settings(callback, db_user.timezone, reminder_time)
    await callback.answer()


@router.callback_query(F.data == "calories:reminder_time")
async def begin_calorie_reminder_time(callback: CallbackQuery, state: FSMContext, db_user: User):
    await state.clear()
    await state.set_state(CalorieStates.waiting_for_reminder_time)
    await callback.message.edit_text(
        f"Введите время напоминания в формате ЧЧ:ММ, например 20:30.\nЧасовой пояс: {db_user.timezone}.",
        reply_markup=get_cancel_keyboard(),
    )
    await callback.answer()


@router.message(CalorieStates.waiting_for_reminder_time, F.text, ~F.text.startswith("/"))
async def save_calorie_reminder_time(message: Message, state: FSMContext, db_user: User):
    assert message.text is not None
    is_valid, reminder_time, error_message = validate_time(message.text)
    if not is_valid or reminder_time is None:
        await message.answer(error_message)
        return

    async with async_session_maker() as session:
        await CalorieRepository(session).set_reminder_time(db_user.id, reminder_time)
    await state.clear()
    await show_calorie_reminder_settings(message, db_user.timezone, reminder_time)


async def show_calorie_reminder_settings(
    event: Message | CallbackQuery, user_timezone: str, reminder_time: time | None
):
    status = f"Включены на {reminder_time:%H:%M} ({user_timezone})." if reminder_time is not None else "Выключены."
    text = (
        f"🔔 Напоминания о калориях\n\n{status}\n"
        "Бот напомнит один раз за день, если в журнале ещё нет записей."
    )
    keyboard = get_calorie_reminder_keyboard(reminder_time is not None, DEFAULT_CALORIE_REMINDER_TIME)
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, reply_markup=keyboard)
    else:
        await event.answer(text, reply_markup=keyboard)


@router.callback_query(F.data == "calories:add")
async def begin_calorie_entry(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(CalorieStates.waiting_for_entry)
    await callback.message.edit_text(
        f"Введите калории и, если хотите, название еды.\n{ENTRY_EXAMPLE}",
        reply_markup=get_cancel_keyboard(),
    )
    await callback.answer()


@router.message(CalorieStates.waiting_for_entry, F.text, ~F.text.startswith("/"))
async def process_calorie_entry(message: Message, state: FSMContext, db_user: User):
    assert message.text is not None
    fields = message.text.split(maxsplit=1)
    try:
        kcal = int(fields[0]) if fields else 0
    except ValueError:
        kcal = 0
    if not 1 <= kcal <= 100000:
        await message.answer(f"❌ Укажите целое число калорий от 1 до 100 000. {ENTRY_EXAMPLE}")
        return

    name = " ".join(fields[1].split()) if len(fields) == 2 else None
    if name and len(name) > 120:
        await message.answer("❌ Название должно быть не длиннее 120 символов.")
        return

    async with async_session_maker() as session:
        await CalorieRepository(session).add(db_user.id, kcal, name)
    await state.clear()
    await show_calories(message, db_user)


async def show_calories(event: Message | CallbackQuery, db_user: User, *, weekly: bool = False):
    user_tz = pytz.timezone(db_user.timezone)
    today = datetime.now(user_tz).date()
    first_day = today - timedelta(days=6) if weekly else today
    start = user_tz.localize(datetime.combine(first_day, time.min))
    end = user_tz.localize(datetime.combine(today + timedelta(days=1), time.min))
    async with async_session_maker() as session:
        entries = await CalorieRepository(session).get_entries(db_user.id, start, end)

    if weekly:
        totals = {today - timedelta(days=offset): 0 for offset in range(7)}
        for entry in entries:
            local_date = entry.recorded_at.astimezone(user_tz).date()
            totals[local_date] += entry.kcal
        text = "🍽 Калории за последние 7 дней\n\n"
        text += "\n".join(f"{day:%d.%m} — {kcal} ккал" for day, kcal in totals.items())
    else:
        total = sum(entry.kcal for entry in entries)
        text = f"🍽 Сегодня, {today:%d.%m} — {total} ккал\n\n"
        if entries:
            text += "\n".join(f"• {entry.name or 'Без названия'} — {entry.kcal} ккал" for entry in entries[:10])
            if len(entries) > 10:
                text += f"\n\nПоказаны 10 последних из {len(entries)} записей. В сумме учтены все."
        else:
            text += "Пока нет записей."

    keyboard = get_calorie_menu_keyboard(weekly=weekly)
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, reply_markup=keyboard)
    else:
        await event.answer(text, reply_markup=keyboard)
