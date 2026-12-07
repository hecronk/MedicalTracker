"""Обработчики для добавления лекарств."""
from datetime import time, datetime

import pytz
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext

from bot.states.medication_states import MedicationStates
from bot.keyboards.inline import (
    get_frequency_keyboard,
    get_confirmation_keyboard,
    get_cancel_keyboard,
    get_end_date_keyboard,
    get_intake_time_keyboard,
)

from bot.utils.validators import validate_time, validate_dose, validate_interval, validate_end_date
from database.base import async_session_maker
from database.models import User
from services.medication_service import MedicationService

router = Router()
MAX_INTAKE_TIMES = 24
END_DATE_PROMPT = (
    "📆 Введите дату окончания (ДД.ММ.ГГГГ) или срок, например 14 дней или 2 месяца. "
    "Первый день входит в срок. Можно указать «бессрочно»."
)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    """Отмена текущей операции."""
    if await state.get_state() is None:
        await message.answer("Нет активных операций для отмены.")
        return

    await state.clear()
    await message.answer("❌ Операция отменена.")


@router.message(Command("add_medication"))
@router.message(F.text == "💊 Добавить лекарство")
async def cmd_add_medication(message: Message, state: FSMContext):
    """Начать процесс добавления лекарства."""
    await state.clear()
    await state.set_state(MedicationStates.waiting_for_name)
    await message.answer(
        "💊 Давайте добавим новое лекарство!\n\n"
        "📝 Введите название препарата:",
        reply_markup=get_cancel_keyboard()
    )


@router.message(MedicationStates.waiting_for_name, F.text, ~F.text.startswith("/"))
async def process_name(message: Message, state: FSMContext):
    """Обработка названия препарата."""
    if message.text == "❌ Отменить":
        await state.clear()
        await message.answer("❌ Операция отменена.")
        return
    
    name = message.text.strip()
    if not 1 <= len(name) <= 255:
        await message.answer("❌ Введите название длиной от 1 до 255 символов:")
        return
    
    await state.update_data(name=name)
    await state.set_state(MedicationStates.waiting_for_description)
    await message.answer(
        "📋 Введите описание приема (или отправьте /skip, чтобы пропустить):",
        reply_markup=get_cancel_keyboard()
    )


@router.message(MedicationStates.waiting_for_description, F.text, (F.text == "/skip") | ~F.text.startswith("/"))
async def process_description(message: Message, state: FSMContext):
    """Обработка описания приема."""
    if message.text == "❌ Отменить":
        await state.clear()
        await message.answer("❌ Операция отменена.")
        return
    
    description = message.text.strip()
    if len(description) > 1000:
        await message.answer("❌ Описание должно быть не длиннее 1000 символов:")
        return

    if description == "/skip" or not description:
        description = None
    await state.update_data(description=description)
    await ask_frequency(message, state)


async def ask_frequency(event: Message | CallbackQuery, state: FSMContext):
    await state.set_state(MedicationStates.waiting_for_frequency)
    text = "📅 Выберите периодичность приема:"
    if isinstance(event, CallbackQuery):
        prompt = await event.message.edit_text(text, reply_markup=get_frequency_keyboard())
    else:
        prompt = await event.answer(text, reply_markup=get_frequency_keyboard())
    await state.update_data(frequency_message_id=prompt.message_id)


@router.callback_query(F.data.in_({"frequency:daily", "frequency:interval"}), MedicationStates.waiting_for_frequency)
async def process_frequency(callback: CallbackQuery, state: FSMContext):
    """Обработка выбора периодичности."""
    if callback.message.message_id != (await state.get_data()).get("frequency_message_id"):
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    frequency_type = callback.data.split(":", 1)[1]
    await state.update_data(frequency_type=frequency_type, interval_days=None)
    
    if frequency_type == "interval":
        await state.set_state(MedicationStates.waiting_for_interval)
        await callback.message.edit_text(
            "📅 Введите интервал в днях (например, 2 для приема через каждые 2 дня):",
            reply_markup=get_cancel_keyboard()
        )
    else:
        await show_time_selection(callback, state, [])
    
    await callback.answer()


@router.message(MedicationStates.waiting_for_interval, F.text, ~F.text.startswith("/"))
async def process_interval(message: Message, state: FSMContext):
    """Обработка интервала дней."""
    if message.text == "❌ Отменить":
        await state.clear()
        await message.answer("❌ Операция отменена.")
        return
    
    is_valid, interval, error_msg = validate_interval(message.text)
    if not is_valid:
        await message.answer(error_msg + "\n\nПопробуйте снова:")
        return
    
    await state.update_data(interval_days=interval)
    await show_time_selection(message, state, [])


def format_intake_times(times: list[time]) -> str:
    return ", ".join(intake_time.strftime("%H:%M") for intake_time in sorted(times))


def toggle_intake_time(times: list[time], intake_time: time) -> list[time] | None:
    if intake_time in times:
        return [selected for selected in times if selected != intake_time]
    elif len(times) < MAX_INTAKE_TIMES:
        return [*times, intake_time]
    else:
        return None


async def show_time_selection(event: Message | CallbackQuery, state: FSMContext, times: list[time]):
    selected = format_intake_times(times) or "пока ничего"
    text = (
        "⏰ Выберите одно или несколько времён приема. Своё время можно отправить "
        "сообщением в формате ЧЧ:ММ. Повторите выбор, чтобы убрать время.\n\n"
        f"Выбрано: {selected}"
    )
    keyboard = get_intake_time_keyboard(times)
    if isinstance(event, CallbackQuery):
        prompt = await event.message.edit_text(text, reply_markup=keyboard)
    else:
        prompt = await event.answer(text, reply_markup=keyboard)
    await state.update_data(times=times, time_message_id=prompt.message_id)
    await state.set_state(MedicationStates.waiting_for_time)


@router.message(MedicationStates.waiting_for_time, F.text, ~F.text.startswith("/"))
async def process_time(message: Message, state: FSMContext):
    """Обработка времени приема."""
    if message.text == "❌ Отменить":
        await state.clear()
        await message.answer("❌ Операция отменена.")
        return
    
    is_valid, intake_time, error_msg = validate_time(message.text)
    if not is_valid:
        await message.answer(error_msg + "\n\nПопробуйте снова:")
        return
    
    times = toggle_intake_time((await state.get_data())["times"], intake_time)
    if times is None:
        await message.answer(f"❌ Можно выбрать до {MAX_INTAKE_TIMES} времён за один раз.")
        return

    await show_time_selection(message, state, times)


@router.callback_query(F.data.startswith("intake_time:"), MedicationStates.waiting_for_time)
async def process_time_choice(callback: CallbackQuery, state: FSMContext):
    selection = await state.get_data()
    if callback.message.message_id != selection["time_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    choice = callback.data.split(":", 1)[1]
    times = selection["times"]
    if choice == "done":
        if not times:
            await callback.answer("Выберите хотя бы одно время.")
            return
        await state.set_state(MedicationStates.waiting_for_dose)
        await callback.message.edit_text(
            "💊 Сколько препарата нужно принять за один приём?",
            reply_markup=get_cancel_keyboard()
        )
    else:
        is_valid, intake_time, error_msg = validate_time(choice)
        if not is_valid:
            await callback.answer(error_msg)
            return
        times = toggle_intake_time(times, intake_time)
        if times is None:
            await callback.answer(f"Можно выбрать до {MAX_INTAKE_TIMES} времён за один раз.")
            return

        await show_time_selection(callback, state, times)
    await callback.answer()


@router.message(MedicationStates.waiting_for_dose, F.text, ~F.text.startswith("/"))
async def process_dose(message: Message, state: FSMContext):
    """Обработка количества препарата."""
    if message.text == "❌ Отменить":
        await state.clear()
        await message.answer("❌ Операция отменена.")
        return
    
    is_valid, dose, error_msg = validate_dose(message.text)
    if not is_valid:
        await message.answer(error_msg + "\n\nПопробуйте снова:")
        return
    
    await state.update_data(dose=dose)
    
    await state.set_state(MedicationStates.waiting_for_end_date)
    prompt = await message.answer(
        END_DATE_PROMPT,
        reply_markup=get_end_date_keyboard()
    )
    await state.update_data(end_date_message_id=prompt.message_id)


@router.callback_query(F.data.startswith("end_date:"), MedicationStates.waiting_for_end_date)
async def process_end_date_choice(callback: CallbackQuery, state: FSMContext):
    """Обработка выбора даты окончания."""
    if callback.message.message_id != (await state.get_data()).get("end_date_message_id"):
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    choice = callback.data.split(":")[1]
    
    if choice == "never":
        await state.update_data(end_date=None, end_date_input=None)
        await show_confirmation(callback, state)
    elif choice == "specific":
        await callback.message.edit_text(
            END_DATE_PROMPT,
            reply_markup=get_cancel_keyboard()
        )
    
    await callback.answer()


@router.message(MedicationStates.waiting_for_end_date, F.text, ~F.text.startswith("/"))
async def process_end_date(message: Message, state: FSMContext, db_user: User):
    """Обработка ввода даты окончания."""
    if message.text == "❌ Отменить":
        await state.clear()
        await message.answer("❌ Операция отменена.")
        return
    
    assert message.text is not None
    today = datetime.now(pytz.timezone(db_user.timezone)).date()
    is_valid, end_date, error_message = validate_end_date(message.text, today)
    if not is_valid:
        await message.answer(error_message)
        return

    await state.update_data(end_date=end_date, end_date_input=message.text)
    await show_confirmation(message, state)


async def show_confirmation(event: Message | CallbackQuery, state: FSMContext):
    """Показать подтверждение добавления лекарства."""
    data = await state.get_data()
    
    frequency_text = "Каждый день" if data['frequency_type'] == 'daily' else f"Через каждые {data.get('interval_days', 'N/A')} дней"
    time_str = format_intake_times(data["times"])
    end_date_text = "Бессрочно" if data.get('end_date') is None else data['end_date'].strftime("%d.%m.%Y")
    description = f"📝 Описание: {data['description']}\n" if data.get("description") else ""
    
    confirmation_text = (
        "📋 Проверьте введенные данные:\n\n"
        f"💊 Название: {data['name']}\n"
        f"{description}"
        f"⏰ Периодичность: {frequency_text}\n"
        f"🕐 Время приема: {time_str}\n"
        f"💊 Количество за один приём: {data['dose']}\n"
        f"📆 Дата окончания: {end_date_text}\n\n"
        "Подтвердите добавление:"
    )
    
    if isinstance(event, CallbackQuery):
        prompt = await event.message.edit_text(
            confirmation_text,
            reply_markup=get_confirmation_keyboard()
        )
    else:
        prompt = await event.answer(
            confirmation_text,
            reply_markup=get_confirmation_keyboard()
        )
    await state.update_data(confirmation_message_id=prompt.message_id)
    await state.set_state(MedicationStates.waiting_for_confirmation)


@router.callback_query(F.data == "confirm:yes", MedicationStates.waiting_for_confirmation)
async def confirm_medication(callback: CallbackQuery, state: FSMContext, db_user: User):
    """Подтверждение и сохранение лекарства."""
    data = await state.get_data()
    if callback.message.message_id != data["confirmation_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    today = datetime.now(pytz.timezone(db_user.timezone)).date()
    if data.get("end_date_input") is not None:
        is_valid, end_date, error_message = validate_end_date(data["end_date_input"], today)
        if not is_valid:
            await state.set_state(MedicationStates.waiting_for_end_date)
            await state.update_data(end_date_message_id=callback.message.message_id)
            await callback.message.edit_text(f"{error_message}\n\n{END_DATE_PROMPT}", reply_markup=get_end_date_keyboard())
            await callback.answer()
            return
        if end_date != data["end_date"]:
            await state.update_data(end_date=end_date)
            await callback.message.edit_text("Дата окончания пересчитана. Проверьте её перед подтверждением.")
            await show_confirmation(callback.message, state)
            await callback.answer()
            return

    schedule_values = {
        "frequency_type": data["frequency_type"],
        "dose": data["dose"],
        "times": data["times"],
        "start_date": today,
        "interval_days": data.get("interval_days"),
        "end_date": data["end_date"],
    }
    async with async_session_maker() as session:
        service = MedicationService(session)
        if "medication_id" in data:
            medication = await service.get_medication_by_id(data["medication_id"], for_update=True)
            if not medication or medication.user_id != db_user.id or not medication.is_active:
                await state.clear()
                await callback.message.edit_text("❌ Лекарство не найдено.")
                await callback.answer()
                return
            if medication.schedules:
                await state.clear()
                await callback.message.edit_text("❌ Расписание уже добавлено. Откройте редактирование заново.")
                await callback.answer()
                return
            await service.add_schedules(medication.id, **schedule_values)
            await session.commit()
        else:
            medication, _ = await service.add_medication_with_schedules(
                user_id=db_user.id,
                name=data["name"],
                description=data.get("description"),
                **schedule_values,
            )

    await state.clear()
    await callback.message.edit_text(
        "✅ Расписание сохранено!\n\n"
        f"💊 {medication.name}\n"
        f"⏰ Время приема: {format_intake_times(data['times'])}\n"
        f"💊 Количество за один приём: {data['dose']}"
    )
    await callback.answer()


@router.callback_query(F.data == "confirm:no", MedicationStates.waiting_for_confirmation)
async def cancel_medication(callback: CallbackQuery, state: FSMContext):
    """Отмена добавления лекарства."""
    if callback.message.message_id != (await state.get_data())["confirmation_message_id"]:
        await callback.answer("Используйте последнюю клавиатуру.")
        return
    await state.clear()
    await callback.message.edit_text("❌ Добавление расписания отменено.")
    await callback.answer("Отменено")


@router.callback_query(F.data == "cancel")
async def cancel_operation(callback: CallbackQuery, state: FSMContext):
    """Отмена операции."""
    await state.clear()
    await callback.message.edit_text("❌ Операция отменена.")
    await callback.answer("Отменено")
