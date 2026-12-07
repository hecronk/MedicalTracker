"""Репозитории журнала тренировок и калорий."""
from datetime import date, datetime, time, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.orm import selectinload

from database.models import CalorieEntry, User, Workout
from database.repository import BaseRepository


class WorkoutRepository(BaseRepository):
    async def get_active(self, user_id: int) -> Workout | None:
        result = await self.session.execute(
            select(Workout)
            .where(Workout.user_id == user_id, Workout.finished_at.is_(None))
            .options(selectinload(Workout.exercises))
        )
        return result.scalar_one_or_none()

    async def start(self, user_id: int) -> Workout:
        # Повторное нажатие или старт из другого чата должны открыть ту же тренировку.
        await self.session.execute(select(User.id).where(User.id == user_id).with_for_update())
        workout = await self.get_active(user_id)
        if workout is None:
            workout = Workout(user_id=user_id, exercises=[])
            self.session.add(workout)
        await self.session.commit()
        return workout

    async def get_by_id(self, user_id: int, workout_id: int, *, for_update: bool = False) -> Workout | None:
        query = (
            select(Workout)
            .where(Workout.id == workout_id, Workout.user_id == user_id)
            .options(selectinload(Workout.exercises))
        )
        if for_update:
            query = query.with_for_update()
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_history(self, user_id: int) -> list[Workout]:
        result = await self.session.execute(
            select(Workout)
            .where(Workout.user_id == user_id, Workout.finished_at.is_not(None))
            .order_by(Workout.started_at.desc(), Workout.id.desc())
            .limit(7)
        )
        return list(result.scalars())


class CalorieRepository(BaseRepository):
    async def add(self, user_id: int, kcal: int, name: str | None) -> None:
        self.session.add(CalorieEntry(user_id=user_id, kcal=kcal, name=name))
        await self.session.commit()

    async def get_entries(self, user_id: int, start: datetime, end: datetime) -> list[CalorieEntry]:
        result = await self.session.execute(
            select(CalorieEntry)
            .where(CalorieEntry.user_id == user_id, CalorieEntry.recorded_at >= start, CalorieEntry.recorded_at < end)
            .order_by(CalorieEntry.recorded_at.desc(), CalorieEntry.id.desc())
        )
        return list(result.scalars())

    async def set_reminder_time(self, user_id: int, reminder_time: time | None) -> None:
        await self.session.execute(
            update(User)
            .where(User.id == user_id)
            .values(calorie_reminder_time=reminder_time, updated_at=datetime.now(timezone.utc))
        )
        await self.session.commit()

    async def get_reminder_subscribers(self) -> list[User]:
        result = await self.session.execute(select(User).where(User.calorie_reminder_time.is_not(None)))
        return list(result.scalars())

    async def claim_reminder(self, user: User, day: date, start: datetime, end: datetime) -> bool:
        has_entries = select(CalorieEntry.id).where(
            CalorieEntry.user_id == user.id,
            CalorieEntry.recorded_at >= start,
            CalorieEntry.recorded_at < end,
        ).exists()
        # Фиксируем проверку до отправки, чтобы параллельные запуски не прислали два напоминания.
        result = await self.session.execute(
            update(User)
            .where(
                User.id == user.id,
                User.timezone == user.timezone,
                User.calorie_reminder_time == user.calorie_reminder_time,
                or_(User.calorie_reminder_checked_on.is_(None), User.calorie_reminder_checked_on < day),
            )
            .values(calorie_reminder_checked_on=day, updated_at=User.updated_at)
            .returning(~has_entries)
            .execution_options(synchronize_session=False)
        )
        should_remind = result.scalar_one_or_none() is True
        await self.session.commit()
        return should_remind
