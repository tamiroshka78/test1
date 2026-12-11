"""
CS2 Arena — тестовый бот турниров по CS2 (демо для заказчика).
Все платежи и база данных — ЗАГЛУШКИ (данные хранятся в памяти до перезапуска).

Установка:  pip install aiogram==3.*
Запуск:     python cs2_tournament_bot.py
"""

import asyncio
import logging
import secrets
from dataclasses import dataclass, field

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

# ======================= НАСТРОЙКИ =======================
# ВНИМАНИЕ: токен в коде только для демо. В проде — переменные окружения.
BOT_TOKEN = "9152170081:AAF8TFTVJrt9gh7aS_kfo6iluLt73n31WHM"

# Telegram ID владельца/админов. Узнать свой ID можно у @userinfobot.
# Для всех остальных команда /admin молча игнорируется — владелец нигде не светится.
ADMIN_IDS: set[int] = {123456789}

SERVICE_NAME = "CS2 Arena"
CURRENCY = "₽"

PREMIUM_EMOJI_ID = "5458603043203327669"
PREMIUM_EMOJI_FALLBACK = "🏆"  # показывается, если премиум-эмодзи недоступен
# ========================================================


def premium_emoji() -> str:
    return f'<tg-emoji emoji-id="{PREMIUM_EMOJI_ID}">{PREMIUM_EMOJI_FALLBACK}</tg-emoji>'


# ------------------- ЗАГЛУШКА "БАЗЫ ДАННЫХ" -------------------
@dataclass
class Tournament:
    id: int
    name: str
    deposit: float
    prize: float
    connect_link: str
    paid_users: set[int] = field(default_factory=set)


class FakeDB:
    def __init__(self):
        self.users: set[int] = set()
        self.tournaments: dict[int, Tournament] = {}
        self._next_id = 1

    def add_tournament(self, name: str, deposit: float, prize: float, link: str) -> Tournament:
        t = Tournament(self._next_id, name, deposit, prize, link)
        self.tournaments[t.id] = t
        self._next_id += 1
        return t


db = FakeDB()


# ------------------- ЗАГЛУШКА ПЛАТЁЖКИ -------------------
async def fake_payment(user_id: int, amount: float) -> bool:
    """Здесь будет интеграция с реальной платёжкой (ЮKassa, CryptoBot и т.д.)."""
    await asyncio.sleep(1)  # имитация проверки платежа
    return True


def generate_match_code() -> str:
    return f"CS2-{secrets.token_hex(3).upper()}"


# ------------------- FSM -------------------
class CreateTournament(StatesGroup):
    deposit = State()
    prize = State()
    name = State()
    link = State()


router = Router()


def fmt_money(value: float) -> str:
    return f"{value:g} {CURRENCY}"


# ------------------- КЛАВИАТУРЫ -------------------
def main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 Активные турниры", callback_data="list")],
        [InlineKeyboardButton(text="ℹ️ Как это работает", callback_data="how")],
    ])


def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Запустить турнир", callback_data="adm_new")],
        [InlineKeyboardButton(text="📋 Турниры", callback_data="adm_list")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="adm_stats")],
    ])


def cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="adm_cancel")]
    ])


def join_kb(t: Tournament) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"✅ Участвовать — {fmt_money(t.deposit)}",
                              callback_data=f"join_{t.id}")]
    ])


# ======================= ПОЛЬЗОВАТЕЛИ =======================
@router.message(CommandStart())
async def cmd_start(message: Message):
    db.users.add(message.from_user.id)
    await message.answer(
        f"👋 Добро пожаловать в <b>{SERVICE_NAME}</b>!\n\n"
        "Это платформа турниров по <b>Counter-Strike 2</b> на реальные призы.\n\n"
        "⚔️ Форматы: 1×1, 2×2 Wingman, 5×5\n"
        "💰 Вносишь депозит — играешь — забираешь выигрыш\n"
        "🔐 После оплаты бот автоматически пришлёт код подключения к матчу\n\n"
        "О новых турнирах ты узнаешь первым — уведомления приходят прямо сюда.",
        reply_markup=main_kb(),
    )


@router.callback_query(F.data == "how")
async def cb_how(call: CallbackQuery):
    await call.message.answer(
        "<b>Как это работает:</b>\n\n"
        "1. Выбери турнир из списка\n"
        "2. Оплати депозит\n"
        "3. Получи код и ссылку для подключения\n"
        "4. Победи и забери приз 🏆"
    )
    await call.answer()


@router.callback_query(F.data == "list")
async def cb_list(call: CallbackQuery):
    if not db.tournaments:
        await call.answer("Сейчас нет активных турниров", show_alert=True)
        return
    for t in db.tournaments.values():
        await call.message.answer(
            f"🎯 <b>{t.name}</b>\n💵 Депозит: {fmt_money(t.deposit)}\n"
            f"🏆 Выигрыш: {fmt_money(t.prize)}",
            reply_markup=join_kb(t),
        )
    await call.answer()


@router.callback_query(F.data.startswith("join_"))
async def cb_join(call: CallbackQuery):
    t = db.tournaments.get(int(call.data.split("_")[1]))
    if not t:
        await call.answer("Турнир не найден", show_alert=True)
        return
    if call.from_user.id in t.paid_users:
        await call.answer("Ты уже участвуешь в этом турнире", show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"💳 Оплатить {fmt_money(t.deposit)} (ТЕСТ)",
                              callback_data=f"pay_{t.id}")]
    ])
    await call.message.answer(
        f"Оплата участия в турнире <b>{t.name}</b>\nСумма: {fmt_money(t.deposit)}\n\n"
        "<i>⚠️ Тестовый режим: реальное списание не производится.</i>",
        reply_markup=kb,
    )
    await call.answer()


@router.callback_query(F.data.startswith("pay_"))
async def cb_pay(call: CallbackQuery):
    t = db.tournaments.get(int(call.data.split("_")[1]))
    if not t:
        await call.answer("Турнир не найден", show_alert=True)
        return
    if call.from_user.id in t.paid_users:
        await call.answer("Оплата уже получена", show_alert=True)
        return

    await call.answer("⏳ Проверяем оплату...")
    if not await fake_payment(call.from_user.id, t.deposit):
        await call.message.answer("❌ Оплата не прошла. Попробуй ещё раз.")
        return

    t.paid_users.add(call.from_user.id)
    await call.message.edit_reply_markup(reply_markup=None)
    await call.message.answer(
        f"✅ Оплата получена! Ты в турнире <b>{t.name}</b>.\n\n"
        f"🔑 Код матча: <code>{generate_match_code()}</code>\n"
        f"🔗 Подключение: {t.connect_link}\n\n"
        "Удачи на сервере! 🔥",
        disable_web_page_preview=True,
    )


# ======================= АДМИН-ПАНЕЛЬ =======================
# ДЕМО-РЕЖИМ: админка доступна всем пользователям.
# Перед боевым запуском поставить False — тогда доступ только у ADMIN_IDS.
DEMO_ADMIN_FOR_ALL = True


def is_admin(user_id: int) -> bool:
    return DEMO_ADMIN_FOR_ALL or user_id in ADMIN_IDS


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return  # молча игнорируем — посторонние не узнают о существовании панели
    await state.clear()
    await message.answer("🛠 <b>Панель управления</b>", reply_markup=admin_kb())


@router.callback_query(F.data == "adm_cancel")
async def adm_cancel(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    await state.clear()
    await call.message.edit_text("Создание турнира отменено.")
    await call.answer()


@router.callback_query(F.data == "adm_new")
async def adm_new(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    await state.set_state(CreateTournament.deposit)
    await call.message.answer("💵 Введите сумму депозита для входа в турнир:",
                              reply_markup=cancel_kb())
    await call.answer()


@router.message(CreateTournament.deposit)
async def adm_deposit(message: Message, state: FSMContext):
    try:
        deposit = float(message.text.replace(",", ".").strip())
        if deposit <= 0:
            raise ValueError
    except (ValueError, AttributeError):
        await message.answer("❗ Введите положительное число, например: 500")
        return
    await state.update_data(deposit=deposit)
    await state.set_state(CreateTournament.prize)
    await message.answer("🏆 Введите сумму выигрыша:", reply_markup=cancel_kb())


@router.message(CreateTournament.prize)
async def adm_prize(message: Message, state: FSMContext):
    try:
        prize = float(message.text.replace(",", ".").strip())
        if prize <= 0:
            raise ValueError
    except (ValueError, AttributeError):
        await message.answer("❗ Введите положительное число, например: 900")
        return
    await state.update_data(prize=prize)
    await state.set_state(CreateTournament.name)
    await message.answer("📝 Введите название турнира (например: 2х2 wingman inferno):",
                         reply_markup=cancel_kb())


@router.message(CreateTournament.name)
async def adm_name(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("❗ Отправьте название текстом.")
        return
    await state.update_data(name=message.text.strip())
    await state.set_state(CreateTournament.link)
    await message.answer("🔗 Отправьте ссылку для подключения к турниру:",
                         reply_markup=cancel_kb())


@router.message(CreateTournament.link)
async def adm_link(message: Message, state: FSMContext, bot: Bot):
    if not message.text:
        await message.answer("❗ Отправьте ссылку текстом.")
        return
    data = await state.get_data()
    await state.clear()
    t = db.add_tournament(data["name"], data["deposit"], data["prize"], message.text.strip())

    sent, failed = await broadcast_tournament(bot, t)
    await message.answer(
        f"✅ Турнир <b>{t.name}</b> создан (ID {t.id}).\n"
        f"📨 Рассылка: доставлено {sent}, ошибок {failed}.",
        reply_markup=admin_kb(),
    )


async def broadcast_tournament(bot: Bot, t: Tournament) -> tuple[int, int]:
    text_premium = (
        f"{premium_emoji()} <b>Новый турнир!</b>\n\n"
        f"🎯 <b>{t.name}</b>\n"
        f"💵 Депозит: <b>{fmt_money(t.deposit)}</b>\n"
        f"🏆 Выигрыш: <b>{fmt_money(t.prize)}</b>\n\n"
        "Успей занять место 👇"
    )
    text_plain = text_premium.replace(premium_emoji(), PREMIUM_EMOJI_FALLBACK)

    sent = failed = 0
    for uid in list(db.users):
        try:
            try:
                await bot.send_message(uid, text_premium, reply_markup=join_kb(t))
            except TelegramBadRequest:
                # если боту недоступны кастомные эмодзи — шлём обычный
                await bot.send_message(uid, text_plain, reply_markup=join_kb(t))
            sent += 1
        except TelegramForbiddenError:
            db.users.discard(uid)  # пользователь заблокировал бота
            failed += 1
        except Exception as e:
            logging.warning("Broadcast error %s: %s", uid, e)
            failed += 1
        await asyncio.sleep(0.05)  # защита от флуд-лимитов Telegram
    return sent, failed


@router.callback_query(F.data == "adm_list")
async def adm_list(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    if not db.tournaments:
        text = "Турниров пока нет."
    else:
        text = "\n".join(
            f"#{t.id} <b>{t.name}</b> — {fmt_money(t.deposit)}, участников: {len(t.paid_users)}"
            for t in db.tournaments.values()
        )
    await call.message.answer(text)
    await call.answer()


@router.callback_query(F.data == "adm_stats")
async def adm_stats(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    total_paid = sum(t.deposit * len(t.paid_users) for t in db.tournaments.values())
    await call.message.answer(
        f"👥 Пользователей: {len(db.users)}\n"
        f"🎮 Турниров: {len(db.tournaments)}\n"
        f"💰 Оплачено депозитов (тест): {fmt_money(total_paid)}"
    )
    await call.answer()


# ======================= ЗАПУСК =======================
async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
