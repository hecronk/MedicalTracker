"""Валидаторы для ввода данных."""
from datetime import time
from math import isfinite
from typing import Tuple


def validate_time(time_str: str) -> Tuple[bool, time | None, str]:
    """
    Валидация времени в формате HH:MM.
    
    Returns:
        Tuple[bool, time | None, str]: (успех, объект time, сообщение об ошибке)
    """
    try:
        parts = time_str.strip().split(':')
        if len(parts) != 2:
            return False, None, "❌ Неверный формат времени. Используйте HH:MM (например, 09:00)"
        
        hour = int(parts[0])
        minute = int(parts[1])
        
        if not (0 <= hour <= 23):
            return False, None, "❌ Часы должны быть от 0 до 23"
        
        if not (0 <= minute <= 59):
            return False, None, "❌ Минуты должны быть от 0 до 59"
        
        time_obj = time(hour=hour, minute=minute)
        return True, time_obj, ""
    
    except ValueError:
        return False, None, "❌ Неверный формат времени. Используйте HH:MM (например, 09:00)"


def validate_dose(dose_str: str) -> Tuple[bool, float | None, str]:
    """
    Валидация количества препарата.
    
    Returns:
        Tuple[bool, int | None, str]: (успех, количество, сообщение об ошибке)
    """
    try:
        dose = float(dose_str.strip().replace(",", "."))
        if not isfinite(dose) or dose <= 0:
            return False, None, "❌ Количество препарата должно быть положительным числом"
        return True, dose, ""
    
    except ValueError:
        return False, None, "❌ Введите число (например, 0.5, 1, 1.5, 2, 3)"


def validate_interval(interval_str: str) -> Tuple[bool, int | None, str]:
    """
    Валидация интервала дней.
    
    Returns:
        Tuple[bool, int | None, str]: (успех, интервал, сообщение об ошибке)
    """
    try:
        interval = int(interval_str.strip())
        if interval <= 0:
            return False, None, "❌ Интервал должен быть положительным числом"
        if interval > 365:
            return False, None, "❌ Интервал не может быть больше 365 дней"
        return True, interval, ""
    
    except ValueError:
        return False, None, "❌ Введите число дней (например, 2, 3, 7)"


def validate_workout_sets(sets_text: str) -> list[dict[str, int | float]] | None:
    lines = sets_text.replace(";", "\n").splitlines()
    lines = [line for line in lines if line.strip()]
    if not 1 <= len(lines) <= 20:
        return None

    sets = []
    try:
        for line in lines:
            weight_text, reps_text = line.split()
            weight = float(weight_text.replace(",", "."))
            reps = int(reps_text)
            if not (0 <= weight <= 10000 and 1 <= reps <= 10000):
                return None
            sets.append({"weight_kg": weight, "reps": reps})
    except ValueError:
        return None
    return sets

