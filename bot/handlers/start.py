"""Обработчик команды /start."""
from aiogram import Router, F
from aiogram.types import Message, ReplyKeyboardRemove
from aiogram.filters import Command

router = Router()


@router.message(Command("start"))
async def cmd_start(message: Message):
    """Обработчик команды /start."""
    welcome_text = (
        "👋 Привет! Я бот для отслеживания приема лекарств.\n\n"
        "📋 Доступные команды:\n"
        "• /add_medication - добавить новое лекарство\n"
        "• /list_medications - список ваших лекарств\n"
        "• /schedule - план приема на 7 дней\n"
        "• /quick_schedule - быстрый план на сегодня\n"
        "• /edit_medication - редактировать лекарство\n"
        "• /delete_medication - удалить лекарство\n"
        "• /settings - настройки часового пояса\n"
        "• /help - помощь\n\n"
        "💊 Я буду напоминать вам о приеме лекарств в установленное время.\n"
        "Сначала настройте свой часовой пояс в настройках!\n"
        "Начните с команды /add_medication, чтобы добавить первое лекарство!"
    )
    
    await message.answer(welcome_text, reply_markup=ReplyKeyboardRemove())


@router.message(Command("help"))
async def cmd_help(message: Message):
    """Обработчик команды /help."""
    help_text = (
        "📖 Помощь по использованию бота:\n\n"
        "🔹 Добавление лекарства:\n"
        "Используйте /add_medication и следуйте инструкциям.\n"
        "Вам нужно будет указать:\n"
        "• Название препарата\n"
        "• Описание приема (опционально)\n"
        "• Периодичность (каждый день или через X дней)\n"
        "• Одно или несколько времён приема: утро 09:00, день 15:00, вечер 20:00 или своё время\n"
        "• Количество препарата за один приём\n"
        "• Дата окончания (опционально)\n\n"
        "🔹 Управление:\n"
        "• /list_medications - список всех лекарств\n"
        "• /edit_medication - менять карточку и отдельные приёмы, добавлять и удалять время\n"
        "• /delete_medication - удалить лекарство\n"
        "• /schedule - план приема на 7 дней\n"
        "• /quick_schedule - быстрый план на сегодня\n"
        "• /settings - настройки часового пояса\n\n"
        "🔹 Уведомления:\n"
        "Бот проверяет расписание каждую минуту и отправляет уведомления "
        "в установленное время с учетом вашего часового пояса.\n\n"
        "🔹 Часовые пояса:\n"
        "Настройте свой часовой пояс в настройках, чтобы получать "
        "уведомления в правильное время."
    )
    
    await message.answer(help_text)
