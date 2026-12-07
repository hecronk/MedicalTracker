"""Ежедневные напоминания о журнале калорий."""
import logging
from datetime import datetime, time, timedelta, timezone

import pytz
from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession

from bot.keyboards.inline import get_calorie_menu_keyboard
from database.activity_repository import CalorieRepository

logger = logging.getLogger(__name__)


class CalorieReminderService:
    def __init__(self, session: AsyncSession, bot: Bot):
        self.repository = CalorieRepository(session)
        self.bot = bot

    async def send_due_reminders(self, now: datetime | None = None) -> None:
        if now is None:
            now = datetime.now(timezone.utc)

        for user in await self.repository.get_reminder_subscribers():
            try:
                user_tz = pytz.timezone(user.timezone)
            except pytz.UnknownTimeZoneError:
                logger.warning("Неизвестный часовой пояс пользователя %s: %s", user.id, user.timezone)
                continue

            local_now = now.astimezone(user_tz)
            today = local_now.date()
            if user.calorie_reminder_time is None or local_now.time() < user.calorie_reminder_time:
                continue
            if user.calorie_reminder_checked_on is not None and user.calorie_reminder_checked_on >= today:
                continue

            start = user_tz.localize(datetime.combine(today, time.min))
            end = user_tz.localize(datetime.combine(today + timedelta(days=1), time.min))
            if not await self.repository.claim_reminder(user, today, start, end):
                continue

            try:
                await self.bot.send_message(
                    chat_id=user.id,
                    text="🍽 Сегодня в журнале ещё нет записей. Запишите калории, когда будет удобно.",
                    reply_markup=get_calorie_menu_keyboard(),
                )
            except Exception:
                logger.exception("Не удалось отправить напоминание о калориях пользователю %s", user.id)
