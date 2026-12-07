"""Журнал тренировок."""
from datetime import datetime, timezone

import pytz
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.inline import (
    get_workout_menu_keyboard,
    get_workout_exercise_keyboard,
    get_workout_navigation_keyboard,
)
from bot.states.activity_states import WorkoutStates
from bot.utils.validators import validate_workout_sets
from database.activity_repository import WorkoutRepository
from database.base import async_session_maker
from database.models import User, Workout, WorkoutExercise

router = Router()
router.callback_query.filter(F.message.func(lambda message: isinstance(message, Message)))
SETS_PROMPT = (
    "Введите вес в кг и число повторений. По одному подходу на строку или через «;».\n"
    "Например: 40 12; 42,5 10. Для упражнения без дополнительного веса укажите 0."
)


async def show_workout_menu(event: Message | CallbackQuery, workout: Workout | None, notice: str = ""):
    if workout is None:
        text = "🏋️ Тренировки\n\nЗаписывайте упражнения, вес и повторения."
        keyboard = get_workout_menu_keyboard(None)
    else:
        performed = sum(bool(exercise.sets) for exercise in workout.exercises)
        skipped = len(workout.exercises) - performed
        text = f"🏋️ Тренировка начата.\n\nВыполнено упражнений: {performed}. Пропущено: {skipped}."
        keyboard = get_workout_menu_keyboard(workout.id, has_sets=performed > 0)
    if notice:
        text = f"{notice}\n\n{text}"
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, reply_markup=keyboard)
    else:
        await event.answer(text, reply_markup=keyboard)


@router.message(Command("workout"))
async def cmd_workout(message: Message, state: FSMContext, db_user: User):
    await state.clear()
    async with async_session_maker() as session:
        workout = await WorkoutRepository(session).get_active(db_user.id)
    await show_workout_menu(message, workout)


@router.callback_query(F.data.in_({"workout:menu", "workout:start"}))
async def open_workout(callback: CallbackQuery, state: FSMContext, db_user: User):
    await state.clear()
    async with async_session_maker() as session:
        repository = WorkoutRepository(session)
        if callback.data == "workout:start":
            workout = await repository.start(db_user.id)
        else:
            workout = await repository.get_active(db_user.id)
    await show_workout_menu(callback, workout)
    await callback.answer()


@router.callback_query(F.data.regexp(r"^workout:add:[0-9]+$"))
async def begin_exercise(callback: CallbackQuery, state: FSMContext, db_user: User):
    workout_id = int(callback.data.split(":")[-1])
    async with async_session_maker() as session:
        workout = await WorkoutRepository(session).get_by_id(db_user.id, workout_id)
    if workout is None or workout.finished_at is not None:
        await callback.answer("Эта тренировка уже недоступна.")
        return

    await callback.message.edit_text(
        "Как называется упражнение?", reply_markup=get_workout_navigation_keyboard()
    )
    await state.set_data({"workout_id": workout.id})
    await state.set_state(WorkoutStates.waiting_for_exercise)
    await callback.answer()


@router.message(WorkoutStates.waiting_for_exercise, F.text, ~F.text.startswith("/"))
async def process_exercise_name(message: Message, state: FSMContext):
    name = " ".join(message.text.split())
    if not 1 <= len(name) <= 120:
        await message.answer("Введите название длиной от 1 до 120 символов.")
        return

    prompt = await message.answer(f"🏋️ {name}\n\n{SETS_PROMPT}", reply_markup=get_workout_exercise_keyboard())
    await state.update_data(exercise_name=name, sets_message_id=prompt.message_id)
    await state.set_state(WorkoutStates.waiting_for_sets)


@router.message(WorkoutStates.waiting_for_sets, F.text, ~F.text.startswith("/"))
async def process_workout_sets(message: Message, state: FSMContext, db_user: User):
    assert message.text is not None
    sets = validate_workout_sets(message.text)
    if sets is None:
        await message.answer(f"❌ Проверьте вес и количество повторений (до 20 подходов).\n\n{SETS_PROMPT}")
        return

    await save_exercise(message, state, db_user, sets)


@router.callback_query(F.data == "workout:skip_exercise", WorkoutStates.waiting_for_sets)
async def skip_exercise(callback: CallbackQuery, state: FSMContext, db_user: User):
    if callback.message.message_id != (await state.get_data()).get("sets_message_id"):
        await callback.answer("Используйте последнюю клавиатуру.")
        return

    await save_exercise(callback, state, db_user, [])
    await callback.answer()


async def save_exercise(
    event: Message | CallbackQuery, state: FSMContext, db_user: User, sets: list[dict[str, int | float]]
):
    exercise = await state.get_data()
    async with async_session_maker() as session:
        repository = WorkoutRepository(session)
        workout = await repository.get_by_id(db_user.id, exercise["workout_id"], for_update=True)
        if workout is not None and workout.finished_at is None:
            workout.exercises.append(WorkoutExercise(name=exercise["exercise_name"], sets=sets))
            await session.commit()
            notice = "✅ Упражнение записано." if sets else "⏭ Упражнение пропущено."
        else:
            workout = await repository.get_active(db_user.id)
            notice = "Тренировка уже закрыта. Упражнение не записано."

    await state.clear()
    await show_workout_menu(event, workout, notice)


@router.callback_query(F.data.regexp(r"^workout:(finish|skip):[0-9]+$"))
async def finish_workout(callback: CallbackQuery, state: FSMContext, db_user: User):
    _, action, workout_id = callback.data.split(":")
    async with async_session_maker() as session:
        workout = await WorkoutRepository(session).get_by_id(db_user.id, int(workout_id), for_update=True)
        if workout is None or workout.finished_at is not None:
            await callback.answer("Тренировка уже закрыта или недоступна.")
            return
        if action == "finish" and not any(exercise.sets for exercise in workout.exercises):
            await callback.answer("Запишите хотя бы один подход или отметьте тренировку пропущенной.")
            return

        workout.finished_at = datetime.now(timezone.utc)
        workout.skipped = action == "skip"
        await session.commit()

    await state.clear()
    await show_workout(callback, workout, db_user)
    await callback.answer()


@router.callback_query(F.data == "workout:history")
async def workout_history(callback: CallbackQuery, state: FSMContext, db_user: User):
    await state.clear()
    async with async_session_maker() as session:
        workouts = await WorkoutRepository(session).get_history(db_user.id)
    user_tz = pytz.timezone(db_user.timezone)
    entries = [
        (workout.id, f"{workout.started_at.astimezone(user_tz):%d.%m %H:%M} · {workout_status(workout)}")
        for workout in workouts
    ]
    text = "📋 Последние тренировки" if entries else "📋 В журнале пока нет завершённых или пропущенных тренировок."
    await callback.message.edit_text(text, reply_markup=get_workout_navigation_keyboard(entries))
    await callback.answer()


@router.callback_query(F.data.regexp(r"^workout:view:[0-9]+$"))
async def view_workout(callback: CallbackQuery, state: FSMContext, db_user: User):
    workout_id = int(callback.data.split(":")[-1])
    async with async_session_maker() as session:
        workout = await WorkoutRepository(session).get_by_id(db_user.id, workout_id)
    if workout is None or workout.finished_at is None:
        await callback.answer("Тренировка не найдена в истории.")
        return

    await state.clear()
    await show_workout(callback, workout, db_user)
    await callback.answer()


def workout_status(workout: Workout) -> str:
    return "пропущена" if workout.skipped else "выполнена"


async def show_workout(callback: CallbackQuery, workout: Workout, db_user: User):
    local_start = workout.started_at.astimezone(pytz.timezone(db_user.timezone))
    heading = f"🏋️ {local_start:%d.%m.%Y %H:%M} · Тренировка {workout_status(workout)}\n\n"
    pages = []
    text = heading
    for exercise in workout.exercises:
        sets = "; ".join(f"{item['weight_kg']} кг × {item['reps']}" for item in exercise.sets)
        line = f"• {exercise.name} — {sets or 'пропущено'}\n"
        if len(text) + len(line) > 3700:
            pages.append(text)
            text = heading
        text += line
    pages.append(text)

    await callback.message.edit_text(pages[0], reply_markup=get_workout_navigation_keyboard())
    for page in pages[1:]:
        await callback.message.answer(page)
