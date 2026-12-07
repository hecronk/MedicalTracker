# -*- coding: utf-8 -*-
"""Простые утилиты."""
from datetime import datetime
import pytz
from aiogram import Router, F
from aiogram.types import Message
from aiogram.filters import Command

from bot.handlers.schedule import get_intakes_for_date
from database.base import async_session_maker
from services.medication_service import MedicationService

router = Router()


@router.message(Command("quick_schedule"))
@router.message(F.text == "📅 Быстрый план")
async def cmd_quick_schedule(message: Message, db_user):
    """Быстрый план на сегодня."""
    try:
        async with async_session_maker() as session:
            service = MedicationService(session)
            medications = await service.get_user_medications(db_user.id, active_only=True)
        
        if not medications:
            await message.answer(
                "📋 У вас нет добавленных лекарств.\n\n"
                "Используйте /add_medication, чтобы добавить первое лекарство."
            )
            return
        
        user_tz = pytz.timezone(db_user.timezone)
        now_utc = datetime.now(pytz.UTC)
        now_user_tz = now_utc.astimezone(user_tz)
        today = now_user_tz.date()
        
        intakes = get_intakes_for_date(medications, today)
        if not intakes:
            await message.answer(
                f"✅ На {today.strftime('%d.%m.%Y')} нет запланированных приемов лекарств!\n"
                "Отличная работа! 🎉"
            )
            return
        
        heading = f"📅 План приема на {today:%d.%m.%Y} · Сейчас {now_user_tz:%H:%M}\n\n"
        text = heading
        for medication, schedule in intakes:
            line = f"💊 {schedule.time:%H:%M} — {medication.name} ({schedule.dose})\n"
            if len(text) + len(line) > 3700:
                await message.answer(text)
                text = heading
            text += line
        await message.answer(text)
    
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")
