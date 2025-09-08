import asyncio
import requests
import re
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, executor, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from db import (
    init_db, add_expense, add_income, add_debt, add_credit,
    get_balance, get_debts, get_credits, clear_all,
    get_stats, get_expenses, search_expenses
)
from config import API_TOKEN, ADMIN_CHAT_ID, DAILY_LIMIT, WEEKLY_LIMIT
from categories import CATEGORIES
import sqlite3

bot = Bot(token=API_TOKEN, parse_mode="HTML")
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

init_db()

# ------------------ Курсы валют ------------------
old_rates = {"USD": None, "RUB": None, "EUR": None, "CNY": None}
USD_TO_SUM, RUB_TO_SUM, EUR_TO_SUM, CNY_TO_SUM = 12600, 140, 13500, 1700

def update_rates():
    global USD_TO_SUM, RUB_TO_SUM, EUR_TO_SUM, CNY_TO_SUM, old_rates
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD")
        data = r.json()
        if "rates" in data and "UZS" in data["rates"]:
            new_usd = int(data["rates"]["UZS"])
            old_rates["USD"], USD_TO_SUM = USD_TO_SUM, new_usd
        if "rates" in data and "RUB" in data["rates"]:
            RUB_TO_SUM = round(USD_TO_SUM / data["rates"]["RUB"])
        if "rates" in data and "EUR" in data["rates"]:
            EUR_TO_SUM = round(USD_TO_SUM / data["rates"]["EUR"])
        if "rates" in data and "CNY" in data["rates"]:
            CNY_TO_SUM = round(USD_TO_SUM / data["rates"]["CNY"])
    except:
        pass

def format_rate(name, value, old_value):
    if old_value is None:
        return f"{name}: {value}"
    diff = value - old_value
    if diff > 0:
        return f"{name}: {value} (+{diff})"
    elif diff < 0:
        return f"{name}: {value} ({diff})"
    return f"{name}: {value} (0)"

# ------------------ Главное меню ------------------
def main_menu():
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("📒 Долги", callback_data="debts"),
        InlineKeyboardButton("🏦 Кредиты", callback_data="credits"),
        InlineKeyboardButton("💸 Расходы", callback_data="expenses"),
        InlineKeyboardButton("💰 Доходы", callback_data="incomes"),
        InlineKeyboardButton("👛 Кошелёк", callback_data="wallet"),
        InlineKeyboardButton("📊 Статистика", callback_data="stats"),
        InlineKeyboardButton("💱 Курсы валют", callback_data="currency"),
        InlineKeyboardButton("🧹 Очистить всё", callback_data="clear")
    )
    return kb

@dp.message_handler(commands=["start", "menu"], state="*")
async def start(msg: types.Message, state: FSMContext):
    await state.finish()
    await msg.answer("📍 Главное меню", reply_markup=main_menu())

@dp.message_handler(commands=["cancel"], state="*")
async def cancel_handler(msg: types.Message, state: FSMContext):
    await state.finish()
    await msg.answer("❌ Действие отменено", reply_markup=main_menu())

# ------------------ Баланс ------------------
@dp.callback_query_handler(lambda c: c.data == "wallet")
async def wallet(call: types.CallbackQuery):
    bal = get_balance()
    if bal < 0:
        await call.message.edit_text(f"👛 Баланс: {bal} сум ❌ Минус!\nСовет: проверь расходы!", reply_markup=main_menu())
    else:
        await call.message.edit_text(f"👛 Баланс: {bal} сум ✅", reply_markup=main_menu())

# ------------------ Курсы валют ------------------
@dp.callback_query_handler(lambda c: c.data == "currency")
async def show_currency(call: types.CallbackQuery):
    text = "💱 Курсы валют (UZS):\n\n"
    text += f"🇺🇸 {format_rate('USD', USD_TO_SUM, old_rates['USD'])}\n"
    text += f"🇷🇺 {format_rate('RUB', RUB_TO_SUM, old_rates['RUB'])}\n"
    text += f"🇪🇺 {format_rate('EUR', EUR_TO_SUM, old_rates['EUR'])}\n"
    text += f"🇨🇳 {format_rate('CNY', CNY_TO_SUM, old_rates['CNY'])}\n"
    await call.message.edit_text(text, reply_markup=main_menu())

# ------------------ Расходы ------------------
@dp.callback_query_handler(lambda c: c.data == "expenses")
async def show_expenses(call: types.CallbackQuery):
    today = get_expenses("day")
    week = get_expenses("week")
    month = get_expenses("month")

    text = "📋 Мои расходы:\n\n"
    text += f"Сегодня: {today['total']} сум\n"
    text += f"Неделя: {week['total']} сум\n"
    text += f"Месяц: {month['total']} сум\n"

    # проверка лимитов
    if today['total'] > DAILY_LIMIT:
        text += f"\n⚠️ Превышен дневной лимит {DAILY_LIMIT} сум!"
    if week['total'] > WEEKLY_LIMIT:
        text += f"\n⚠️ Превышен недельный лимит {WEEKLY_LIMIT} сум!"

    # сравнение с прошлым периодом
    if week['prev'] > 0:
        change = round(((week['total'] - week['prev']) / week['prev']) * 100, 1)
        text += f"\n📊 Сравнение с прошлой неделей: {change}%"

    await call.message.edit_text(text, reply_markup=main_menu())

# ------------------ Поиск по расходам ------------------
@dp.message_handler(lambda msg: msg.text.startswith("/find"))
async def find_expenses(msg: types.Message):
    query = msg.text.replace("/find", "").strip()
    if not query:
        await msg.answer("Использование: /find слово (например: /find такси)")
        return
    results = search_expenses(query)
    if not results:
        await msg.answer("Ничего не найдено")
        return
    text = "🔎 Найдено:\n\n"
    for amount, category, source, created_at in results:
        text += f"{created_at} — {category} {amount} ({source})\n"
    await msg.answer(text)

# ------------------ Автоотчёт ------------------
async def daily_report():
    """
    Ежедневный отчёт в 21:00
    """
    now = datetime.now()
    if now.hour == 21 and now.minute == 0:
        stats = get_stats()
        text = (f"📊 Итог за день:\n\n"
                f"💰 Доходы: {stats['incomes']}\n"
                f"💸 Расходы: {stats['expenses']}\n"
                f"👛 Баланс: {get_balance()}")
        await bot.send_message(ADMIN_CHAT_ID, text)
        await asyncio.sleep(60)

# ------------------ Планировщик ------------------
async def scheduler():
    while True:
        update_rates()
        await daily_report()
        await asyncio.sleep(60)

# ------------------ Запуск ------------------
if __name__ == "__main__":
    loop = asyncio.get_event_loop()
    update_rates()
    loop.create_task(scheduler())
    executor.start_polling
    executor.start_polling(dp, skip_updates=True, loop=loop)
