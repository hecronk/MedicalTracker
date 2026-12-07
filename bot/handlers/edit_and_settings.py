# -*- coding: utf-8 -*-
"""Обработчики для редактирования лекарств и настроек пользователя."""
from datetime import date, datetime, timedelta
import pytz
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext

from bot.states.medication_states import EditMedicationStates, UserSettingsStates
from bot.handlers.medication import ask_frequency
from bot.keyboards.inline import (
    get_medications_list_keyboard,
    get_edit_fields_keyboard,
    get_edit_schedule_keyboard,
    get_edit_confirmation_keyboard,
    get_edit_medication_keyboard,
    get_settings_keyboard,
    get_timezone_keyboard,
    get_cancel_keyboard,
    get_frequency_keyboard,
    get_intake_time_keyboard,
)
from bot.keyboards.reply import get_main_menu_keyboard
from bot.utils.validators import validate_time, validate_dose, validate_interval
from database.base import async_session_maker
from database.models import Medication, MedicationSchedule, User
from services.medication_service import MedicationService
from database.repository import NotificationRepository, UserRepository

router = Router()

EDIT_FIELDS = {
    "name": ("Название", "Введите новое название препарата:"),
    "description": ("Описание", "Введите описание препарата или отправьте /skip, чтобы убрать его:"),
    "time": ("Время приема", "Выберите новое время или отправьте его в формате ЧЧ:ММ:"),
    "dose": ("Количество", "Введите количество препарата за этот приём:"),
    "frequency": ("Периодичность", "Выберите периодичность для этого приёма:"),
    "end_date": ("Дата окончания", "Введите дату окончания в формате ДД.ММ.ГГГГ или «бессрочно»:"),
    "instructions": ("Инструкция", "Введите инструкцию для этого приёма или отправьте /skip, чтобы убрать её:"),
    "copy": ("Новый приём", "Выберите время нового приёма или отправьте его в формате ЧЧ:ММ:"),
    "remove": ("Удалить приём", ""),
}


@router.message(Command("edit_medication"))
@router.message(F.text == "✏️ Редактировать лекарство")
async def cmd_edit_medication(message: Message, state: FSMContext):
    """Начать процесс редактирования лекарства."""
    async with async_session_maker() as session:
        service = MedicationService(session)
        medications = await service.get_user_medications(message.from_user.id)
        
        if not medications:
            await message.answer(
                "📋 У вас нет добавленных лекарств.\n\n"
                "Сначала добавьте лекарство командой /add_medication",
                reply_markup=get_main_menu_keyboard()
            )
            return
        
        await state.clear()
        await state.set_state(EditMedicationStates.choosing_medication)
        await message.answer(
            "💊 Выберите лекарство для редактирования:",
            reply_markup=get_medications_list_keyboard(medications, "edit")
        )


@router.callback_query(F.data.regexp(r"^edit_med:[0-9]+$"))
async def choose_medication_to_edit(callback: CallbackQuery, state: FSMContext, db_user: User):
    """Обработка выбора лекарства для редактирования."""
    medication_id = int(callback.data.split(":")[1])
    async with async_session_maker() as session:
        service = MedicationService(session)
        medication = await service.get_medication_by_id(medication_id)
    if not medication or medication.user_id != db_user.id or not medication.is_active:
        await callback.answer("Лекарство не найдено.")
        return

    await state.clear()
    await show_edit_fields(callback, state, medication)
    await callback.answer()


async def show_edit_fields(callback: CallbackQuery, state: FSMContext, medication: Medication):
    await state.set_data({
        "medication_id": medication.id,
        "editor_message_id": callback.message.message_id,
    })
    await state.set_state(EditMedicationStates.choosing_field)
    description = f"\n📝 {medication.description}" if medication.description else ""
    await callback.message.edit_text(
        f"💊 {medication.name}{description}\n\n"
        "Выберите поле или приём. В меню приёма можно добавить ещё одно время на те же дни.",
        reply_markup=get_edit_fields_keyboard(medication.schedules),
    )


@router.callback_query(F.data.regexp(r"^edit_schedule:[0-9]+$"), EditMedicationStates.choosing_field)
@router.callback_query(F.data == "edit_schedule:back", EditMedicationStates.choosing_schedule_field)
@router.callback_query(F.data == "edit_field:add", EditMedicationStates.choosing_field)
async def choose_schedule_to_edit(callback: CallbackQuery, state: FSMContext, db_user: User):
    selection = await state.get_data()
    if callback.message.message_id != selection["editor_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    async with async_session_maker() as session:
        service = MedicationService(session)
        medication = await service.get_medication_by_id(selection["medication_id"])
    if not medication or medication.user_id != db_user.id or not medication.is_active:
        await state.clear()
        await callback.answer("Лекарство не найдено.")
        return

    if callback.data == "edit_schedule:back":
        await show_edit_fields(callback, state, medication)
    elif callback.data == "edit_field:add":
        if medication.schedules:
            await show_edit_fields(callback, state, medication)
        else:
            await state.update_data(name=medication.name, description=medication.description)
            await ask_frequency(callback, state)
    else:
        schedule_id = int(callback.data.split(":")[1])
        schedule = next((intake for intake in medication.schedules if intake.id == schedule_id), None)
        if schedule is None:
            await callback.answer("Приём не найден. Откройте редактирование заново.")
            return
        await state.update_data(schedule_id=schedule_id, schedule_time=schedule.time)
        await state.set_state(EditMedicationStates.choosing_schedule_field)
        instructions = f"\n📋 {schedule.instructions}" if schedule.instructions else ""
        await callback.message.edit_text(
            f"💊 {medication.name}\n"
            f"⏰ Приём в {schedule.time:%H:%M} · количество: {schedule.dose}{instructions}\n\n"
            "Что хотите изменить?",
            reply_markup=get_edit_schedule_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data.in_({"edit_field:name", "edit_field:description"}), EditMedicationStates.choosing_field)
@router.callback_query(
    F.data.in_({f"edit_field:{field}" for field in EDIT_FIELDS if field not in {"name", "description"}}),
    EditMedicationStates.choosing_schedule_field,
)
async def choose_field_to_edit(callback: CallbackQuery, state: FSMContext):
    if callback.message.message_id != (await state.get_data())["editor_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    field = callback.data.split(":")[1]
    await state.update_data(edit_field=field)
    if field == "remove":
        await show_edit_confirmation(callback, state, None)
    else:
        if field == "frequency":
            await state.set_state(EditMedicationStates.waiting_for_frequency)
            keyboard = get_frequency_keyboard()
        else:
            await state.set_state(EditMedicationStates.waiting_for_new_value)
            keyboard = get_intake_time_keyboard() if field in {"time", "copy"} else get_cancel_keyboard()
        await callback.message.edit_text(EDIT_FIELDS[field][1], reply_markup=keyboard)
    await callback.answer()


@router.message(
    EditMedicationStates.waiting_for_new_value, F.text, (F.text == "/skip") | ~F.text.startswith("/")
)
async def process_edit_value(message: Message, state: FSMContext, db_user: User):
    field = (await state.get_data())["edit_field"]
    new_value = message.text.strip()

    if field in {"time", "copy", "dose"}:
        validator = validate_dose if field == "dose" else validate_time
        is_valid, new_value, error_msg = validator(new_value)
        if not is_valid:
            await message.answer(error_msg + "\n\nПопробуйте снова:")
            return
    elif field == "end_date":
        if new_value.lower() == "бессрочно":
            new_value = None
        else:
            try:
                new_value = datetime.strptime(new_value, "%d.%m.%Y").date()
            except ValueError:
                await message.answer("❌ Неверный формат даты. Используйте DD.MM.YYYY или 'бессрочно':")
                return
            if new_value < datetime.now(pytz.timezone(db_user.timezone)).date():
                await message.answer("❌ Дата окончания не может быть в прошлом. Попробуйте снова:")
                return
    elif field == "name":
        if not 1 <= len(new_value) <= 255:
            await message.answer("❌ Введите название длиной от 1 до 255 символов:")
            return
    elif field in {"description", "instructions"}:
        if len(new_value) > 1000:
            await message.answer("❌ Текст должен быть не длиннее 1000 символов:")
            return
        if new_value == "/skip" or not new_value:
            new_value = None

    await show_edit_confirmation(message, state, new_value)


@router.callback_query(F.data.startswith("intake_time:"), EditMedicationStates.waiting_for_new_value)
async def process_edit_time_choice(callback: CallbackQuery, state: FSMContext):
    selection = await state.get_data()
    if callback.message.message_id != selection["editor_message_id"] or selection["edit_field"] not in {"time", "copy"}:
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    is_valid, intake_time, error_msg = validate_time(callback.data.split(":", 1)[1])
    if not is_valid:
        await callback.answer(error_msg)
        return
    await show_edit_confirmation(callback, state, intake_time)
    await callback.answer()


@router.callback_query(F.data.in_({"frequency:daily", "frequency:interval"}), EditMedicationStates.waiting_for_frequency)
async def process_edit_frequency(callback: CallbackQuery, state: FSMContext):
    """Обработка изменения периодичности."""
    if callback.message.message_id != (await state.get_data())["editor_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    if callback.data == "frequency:interval":
        await state.set_state(EditMedicationStates.waiting_for_interval)
        await callback.message.edit_text(
            "📅 Введите новый интервал в днях:",
            reply_markup=get_cancel_keyboard()
        )
    else:
        await show_edit_confirmation(callback, state, ("daily", None))
    
    await callback.answer()


@router.message(EditMedicationStates.waiting_for_interval, F.text, ~F.text.startswith("/"))
async def process_edit_interval(message: Message, state: FSMContext):
    """Обработка изменения интервала дней."""
    is_valid, interval_days, error_msg = validate_interval(message.text)
    if not is_valid:
        await message.answer(error_msg + "\n\nПопробуйте снова:")
        return

    await show_edit_confirmation(message, state, ("interval", interval_days))


async def show_edit_confirmation(event: Message | CallbackQuery, state: FSMContext, new_value):
    """Показать подтверждение редактирования."""
    data = await state.get_data()
    field = data["edit_field"]
    if field in {"description", "instructions"}:
        display_value = new_value or "Без текста"
    elif field in {"time", "copy"}:
        display_value = new_value.strftime("%H:%M")
    elif field == "frequency":
        display_value = "Каждый день" if new_value[0] == "daily" else f"Интервал: {new_value[1]} дн."
    elif field == "end_date":
        display_value = "Бессрочно" if new_value is None else new_value.strftime("%d.%m.%Y")
    elif field == "remove":
        display_value = f"приём в {data['schedule_time']:%H:%M}"
    else:
        display_value = new_value

    confirmation_text = (
        "📋 Подтвердите изменение:\n\n"
        f"🔧 {EDIT_FIELDS[field][0]}: {display_value}\n\n"
        "Сохранить изменения?"
    )
    keyboard = get_edit_confirmation_keyboard()
    if isinstance(event, CallbackQuery):
        prompt = await event.message.edit_text(confirmation_text, reply_markup=keyboard)
    else:
        prompt = await event.answer(confirmation_text, reply_markup=keyboard)
    await state.update_data(new_value=new_value, confirmation_message_id=prompt.message_id)
    await state.set_state(EditMedicationStates.edit_confirmation)


@router.callback_query(F.data == "edit_confirm:yes", EditMedicationStates.edit_confirmation)
async def confirm_edit(callback: CallbackQuery, state: FSMContext, db_user: User):
    """Подтверждение и сохранение изменений."""
    data = await state.get_data()
    if callback.message.message_id != data["confirmation_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    field = data["edit_field"]
    new_value = data["new_value"]
    async with async_session_maker() as session:
        service = MedicationService(session)
        medication = await service.get_medication_by_id(data["medication_id"], for_update=True)
        if not medication or medication.user_id != db_user.id or not medication.is_active:
            await state.clear()
            await callback.message.edit_text("❌ Лекарство не найдено.")
            await callback.answer()
            return

        if field in {"name", "description"}:
            setattr(medication, field, new_value)
        else:
            schedule = next((intake for intake in medication.schedules if intake.id == data["schedule_id"]), None)
            if schedule is None:
                await state.clear()
                await callback.message.edit_text(
                    "❌ Приём не найден.", reply_markup=get_edit_medication_keyboard(medication.id)
                )
                await callback.answer()
                return
            today = datetime.now(pytz.timezone(db_user.timezone)).date()
            error = validate_schedule_edit(medication, schedule, field, new_value, today)
            if error:
                await state.clear()
                await callback.message.edit_text(
                    error, reply_markup=get_edit_medication_keyboard(medication.id)
                )
                await callback.answer()
                return
            await update_schedule(service, schedule, field, new_value)
        await session.commit()

    await state.clear()
    await callback.message.edit_text(
        f"✅ Изменения сохранены.\n\n💊 {medication.name}",
        reply_markup=get_edit_medication_keyboard(medication.id),
    )
    await callback.answer()


def validate_schedule_edit(
    medication: Medication, schedule: MedicationSchedule, field: str, new_value, today: date
) -> str | None:
    if field == "end_date" and new_value and new_value < max(today, schedule.start_date):
        return "❌ Дата окончания не может быть раньше сегодняшней даты или начала приёма."
    if field == "copy" and schedule.end_date and schedule.end_date < today:
        return "❌ Срок приёма истёк. Сначала измените дату окончания."
    if field not in {"time", "copy", "frequency", "end_date"}:
        return None

    intake_time = new_value if field in {"time", "copy"} else schedule.time
    interval_days = new_value[1] if field == "frequency" else schedule.interval_days
    end_date = new_value if field == "end_date" else schedule.end_date
    period = interval_days or 1
    if field != "copy" and (intake_time, interval_days, end_date) == (
        schedule.time, schedule.interval_days, schedule.end_date,
    ):
        return None

    for intake in medication.schedules:
        if intake.time != intake_time or (field != "copy" and intake.id == schedule.id):
            continue
        if (intake.interval_days or 1) != period:
            continue
        if (intake.start_date - schedule.start_date).days % period:
            continue
        start = max(today, intake.start_date, schedule.start_date)
        days_until_intake = (schedule.start_date - start).days % period
        next_intake = start + timedelta(days=days_until_intake)
        if (intake.end_date and intake.end_date < next_intake) or (end_date and end_date < next_intake):
            continue
        return "❌ На это время уже есть приём с таким расписанием."
    return None


async def update_schedule(service: MedicationService, schedule: MedicationSchedule, field, new_value):
    if field == "copy":
        await service.copy_schedule(schedule, new_value)
    else:
        if field == "remove":
            schedule.is_active = False
        elif field == "frequency":
            schedule.frequency_type, schedule.interval_days = new_value
        else:
            setattr(schedule, field, new_value)

        if field in {"time", "frequency", "end_date", "remove"}:
            await NotificationRepository(service.session).cancel_pending_retries(schedule.id)


@router.callback_query(F.data == "edit_confirm:no", EditMedicationStates.edit_confirmation)
async def cancel_edit(callback: CallbackQuery, state: FSMContext):
    """Отмена редактирования."""
    data = await state.get_data()
    if callback.message.message_id != data["confirmation_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return
    await state.clear()
    await callback.message.edit_text(
        "❌ Редактирование отменено.", reply_markup=get_edit_medication_keyboard(data["medication_id"])
    )
    await callback.answer("Отменено")


# Настройки пользователя
@router.message(Command("settings"))
@router.message(F.text == "⚙️ Настройки")
async def cmd_settings(message: Message, state: FSMContext):
    """Открыть настройки."""
    await message.answer(
        "⚙️ Настройки профиля:",
        reply_markup=get_settings_keyboard()
    )


@router.callback_query(F.data == "settings:timezone")
async def settings_timezone(callback: CallbackQuery, state: FSMContext):
    """Настройки часового пояса."""
    async with async_session_maker() as session:
        user_repo = UserRepository(session)
        db_user = await user_repo.get_by_id(callback.from_user.id)
        current_timezone = db_user.timezone if db_user else 'UTC'
    
    await callback.message.edit_text(
        f"🌍 Текущий часовой пояс: {current_timezone}\n\n"
        "Выберите новый часовой пояс:",
        reply_markup=get_timezone_keyboard()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("timezone:"))
async def process_timezone_choice(callback: CallbackQuery, state: FSMContext):
    """Обработка выбора часового пояса."""
    timezone_choice = callback.data.split(":")[1]
    
    if timezone_choice == "custom":
        await callback.message.edit_text(
            "🌍 Введите ваш часовой пояс (например, Europe/Moscow, America/New_York):",
            reply_markup=get_cancel_keyboard()
        )
        await state.set_state(UserSettingsStates.waiting_for_timezone)
    else:
        # Сохраняем выбранный часовой пояс
        await save_timezone(callback.from_user.id, timezone_choice)
        await callback.message.edit_text(
            f"✅ Часовой пояс изменен на: {timezone_choice}",
            reply_markup=get_settings_keyboard()
        )

@router.message(UserSettingsStates.waiting_for_timezone, F.text, ~F.text.startswith("/"))
async def process_custom_timezone(message: Message, state: FSMContext):
    """Обработка ввода кастомного часового пояса."""
    if message.text == "❌ Отменить":
        await state.clear()
        await message.answer("❌ Операция отменена.", reply_markup=get_settings_keyboard())
        return
    
    timezone_str = message.text.strip()
    
    # Проверяем валидность часового пояса
    try:
        pytz.timezone(timezone_str)
        await save_timezone(message.from_user.id, timezone_str)
        await state.clear()
        await message.answer(
            f"✅ Часовой пояс изменен на: {timezone_str}",
            reply_markup=get_settings_keyboard()
        )
    except Exception:
        await message.answer(
            "❌ Неверный часовой пояс. Попробуйте снова (например, Europe/Moscow):",
            reply_markup=get_cancel_keyboard()
        )


async def save_timezone(user_id: int, timezone: str) -> bool:
    """Сохранение часового пояса пользователя."""
    try:
        async with async_session_maker() as session:
            user_repo = UserRepository(session)
            return await user_repo.update_timezone(user_id, timezone)
    except Exception:
        return False


@router.callback_query(F.data == "cancel")
async def cancel_operation(callback: CallbackQuery, state: FSMContext):
    """Отмена текущей операции."""
    current_state = await state.get_state()
    await state.clear()
    
    if current_state and "Settings" in current_state:
        await callback.message.edit_text("❌ Операция отменена.", reply_markup=get_settings_keyboard())
