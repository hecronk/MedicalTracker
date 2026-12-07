"""Состояния ввода в журнал тренировок и калорий."""
from aiogram.fsm.state import State, StatesGroup


class WorkoutStates(StatesGroup):
    waiting_for_exercise = State()
    waiting_for_sets = State()
    confirming_delete = State()


class CalorieStates(StatesGroup):
    waiting_for_entry = State()
    waiting_for_reminder_time = State()
