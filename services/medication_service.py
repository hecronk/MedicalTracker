"""Сервис для работы с лекарствами."""
from typing import Optional, List
from datetime import date, time
from sqlalchemy.ext.asyncio import AsyncSession

from database.repository import (
    MedicationRepository,
    ScheduleRepository,
    UserRepository
)
from database.models import Medication, MedicationSchedule


class MedicationService:
    """Сервис для управления лекарствами."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
        self.medication_repo = MedicationRepository(session)
        self.schedule_repo = ScheduleRepository(session)
        self.user_repo = UserRepository(session)
    
    async def add_medication(
        self,
        user_id: int,
        name: str,
        description: Optional[str],
        frequency_type: str,
        dose: float,
        time: time,
        start_date: date,
        interval_days: Optional[int] = None,
        end_date: Optional[date] = None
    ) -> tuple[Medication, MedicationSchedule]:
        medication, schedules = await self.add_medication_with_schedules(
            user_id, name, description, frequency_type, dose, [time],
            start_date, interval_days, end_date,
        )
        return medication, schedules[0]

    async def add_medication_with_schedules(
        self,
        user_id: int,
        name: str,
        description: Optional[str],
        frequency_type: str,
        dose: float,
        times: list[time],
        start_date: date,
        interval_days: Optional[int] = None,
        end_date: Optional[date] = None,
    ) -> tuple[Medication, list[MedicationSchedule]]:
        if not times:
            raise ValueError("Укажите хотя бы одно время приема.")

        medication = await self.medication_repo.create(
            user_id=user_id,
            name=name,
            description=description
        )
        schedules = await self.add_schedules(
            medication.id, frequency_type, dose, times, start_date, interval_days, end_date
        )
        await self.session.commit()
        return medication, schedules

    async def add_schedules(
        self,
        medication_id: int,
        frequency_type: str,
        dose: float,
        times: list[time],
        start_date: date,
        interval_days: Optional[int],
        end_date: Optional[date],
    ) -> list[MedicationSchedule]:
        schedules = []
        for intake_time in sorted(set(times)):
            schedules.append(await self.schedule_repo.create(
                medication_id=medication_id,
                frequency_type=frequency_type,
                dose=dose,
                time=intake_time,
                start_date=start_date,
                interval_days=interval_days,
                end_date=end_date,
            ))
        return schedules

    async def copy_schedule(self, schedule: MedicationSchedule, intake_time: time) -> None:
        await self.schedule_repo.create(
            medication_id=schedule.medication_id,
            frequency_type=schedule.frequency_type,
            dose=schedule.dose,
            time=intake_time,
            start_date=schedule.start_date,
            interval_days=schedule.interval_days,
            end_date=schedule.end_date,
            instructions=schedule.instructions,
        )
    
    async def get_user_medications(
        self,
        user_id: int,
        active_only: bool = True
    ) -> List[Medication]:
        """Получить все лекарства пользователя."""
        return await self.medication_repo.get_by_user(user_id, active_only)
    
    async def get_medication_by_id(
        self, medication_id: int, *, for_update: bool = False
    ) -> Optional[Medication]:
        """Получить лекарство по ID."""
        return await self.medication_repo.get_by_id(medication_id, for_update=for_update)
    
    async def delete_medication(self, medication_id: int) -> bool:
        """Удалить лекарство (каскадно удалит расписания)."""
        return await self.medication_repo.delete(medication_id)
    
    async def deactivate_medication(self, medication_id: int) -> bool:
        """Деактивировать лекарство."""
        return await self.medication_repo.deactivate(medication_id)

