"""Репозитории журнала тренировок и калорий."""
from datetime import datetime

from sqlalchemy import select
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
