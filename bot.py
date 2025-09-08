import asyncio
import requests
import re
from datetime import datetime
from aiogram import Bot, Dispatcher, executor, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from db import (
    init_db, add_expense, add_income, add_debt, add_credit,
    get_balance, get_debts, get_credits, clear_all,
    get_stats
)
from config import API_TOKEN, ADMIN_CHAT_ID
from categories import CATEGORIES
import sqlite3

bot = Bot(token=API_TOKEN, parse_mode="HTML")
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

init_db()

# ------------------ Курсы валют ------------------
USD_TO_SUM, RUB_TO_SUM, EUR_TO_SUM, CNY_TO_SUM = 12600, 140, 13500, 1700

def update_rates():
    global USD_TO_SUM, RUB_TO_SUM, EUR_TO_SUM, CNY_TO_SUM
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD")
        data = r.json()
        if "rates" in data and "UZS" in data["rates"]:
            USD_TO_SUM = int(data["rates"]["UZS"])
        if "rates" in data and "RUB" in data["rates"]:
            RUB_TO_SUM = round(USD_TO_SUM / data["rates"]["RUB"])
        if "rates" in data and "EUR" in data["rates"]:
            EUR_TO_SUM = round(USD_TO_SUM / data["rates"]["EUR"])
        if "rates" in data and "CNY" in data["rates"]:
            CNY_TO_SUM = round(USD_TO_SUM / data["rates"]["CNY"])
    except:
        pass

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
    text = (f"💱 Курсы валют (UZS):\n\n"
            f"🇺🇸 USD: {USD_TO_SUM}\n"
            f"🇷🇺 RUB: {RUB_TO_SUM}\n"
            f"🇪🇺 EUR: {EUR_TO_SUM}\n"
            f"🇨🇳 CNY: {CNY_TO_SUM}")
    await call.message.edit_text(text, reply_markup=main_menu())

# ------------------ Очистка ------------------
@dp.callback_query_handler(lambda c: c.data == "clear")
async def clear_data(call: types.CallbackQuery):
    clear_all()
    await call.message.edit_text("🧹 Все данные очищены.", reply_markup=main_menu())

# ------------------ ДОЛГИ ------------------
class DebtFSM(StatesGroup):
    type = State()
    person = State()
    amount = State()
    date = State()
    confirm = State()

@dp.callback_query_handler(lambda c: c.data == "debts")
async def debt_menu(call: types.CallbackQuery):
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("➕ Взял долг", callback_data="take_debt"))
    kb.add(InlineKeyboardButton("➕ Дал долг", callback_data="give_debt"))
    kb.add(InlineKeyboardButton("📊 Инфо по долгам", callback_data="debt_info"))
    kb.add(InlineKeyboardButton("◀️ Назад", callback_data="back"))
    await call.message.edit_text("📒 Долги:", reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data == "debt_info")
async def debt_info(call: types.CallbackQuery):
    rows = get_debts()
    if not rows:
        await call.message.edit_text("✅ Долгов нет", reply_markup=main_menu())
        return
    text = "📊 Инфо по долгам:\n\n"
    for did, person, amount, type_, due_date in rows:
        if type_ == "долг_дал":
            text += f"➡️ {person} должен тебе {amount} (до {due_date})\n"
        else:
            text += f"⬅️ Ты должен {person} {amount} (до {due_date})\n"
    await call.message.edit_text(text, reply_markup=main_menu())

# ------------------ Уведомления ------------------
async def daily_notifications():
    """
    Напоминания о долгах и кредитах раз в день (09:00).
    """
    now = datetime.now()
    if now.hour != 9:  # только в 09:00
        return

    # Долги
    debts = get_debts()
    for did, person, amount, type_, due_date in debts:
        days_left = (datetime.strptime(due_date, "%Y-%m-%d") - now).days
        if days_left in [7, 3, 1, 0]:
            text = (f"📒 {'Ты должен' if type_=='долг_взял' else person + ' должен тебе'} {amount} сум\n"
                    f"Срок: {due_date} (осталось {days_left if days_left>0 else 'сегодня'} дней)")
            kb = InlineKeyboardMarkup()
            kb.add(
                InlineKeyboardButton("✅ Оплатил", callback_data=f"paid_debt_{did}"),
                InlineKeyboardButton("❌ Не оплатил", callback_data=f"skip_debt_{did}")
            )
            await bot.send_message(ADMIN_CHAT_ID, text, reply_markup=kb)

    # Кредиты
    credits = get_credits()
    for cid, bank, total, monthly, paid, day in credits:
        left = total - paid
        days_left = day - now.day
        if days_left in [7, 3, 1, 0]:
            text = (f"🏦 Платёж по кредиту {bank}: {monthly} сум\n"
                    f"Остаток: {left}\n"
                    f"Срок: {day}-е число (через {days_left if days_left>0 else 'сегодня'} дней)")
            kb = InlineKeyboardMarkup()
            kb.add(
                InlineKeyboardButton("✅ Оплатил", callback_data=f"paid_credit_{cid}"),
                InlineKeyboardButton("❌ Не оплатил", callback_data=f"skip_credit_{cid}")
            )
            await bot.send_message(ADMIN_CHAT_ID, text, reply_markup=kb)

# Обработка кнопок долгов
@dp.callback_query_handler(lambda c: c.data.startswith("paid_debt_"))
async def paid_debt(call: types.CallbackQuery):
    debt_id = int(call.data.split("_")[2])
    conn = sqlite3.connect("finance.db")
    cur = conn.cursor()
    cur.execute("SELECT person, amount, type FROM debts WHERE id=?", (debt_id,))
    row = cur.fetchone()
    if row:
        person, amount, type_ = row
        if type_ == "долг_дал":
            cur.execute("UPDATE wallet SET balance = balance + ?", (amount,))
        cur.execute("DELETE FROM debts WHERE id=?", (debt_id,))
        conn.commit()
        await call.message.edit_text(f"✅ Долг закрыт!\n👛 Баланс: {get_balance()}")
    conn.close()

@dp.callback_query_handler(lambda c: c.data.startswith("skip_debt_"))
async def skip_debt(call: types.CallbackQuery):
    await call.answer("⏳ Ок, напомню позже", show_alert=False)

# Обработка кнопок кредитов
@dp.callback_query_handler(lambda c: c.data.startswith("paid_credit_"))
async def paid_credit(call: types.CallbackQuery):
    cid = int(call.data.split("_")[2])
    conn = sqlite3.connect("finance.db")
    cur = conn.cursor()
    cur.execute("SELECT monthly, paid_amount, total_amount, bank FROM credits WHERE id=?", (cid,))
    row = cur.fetchone()
    if row:
        monthly, paid, total, bank = row
        paid += monthly
        cur.execute("UPDATE credits SET paid_amount=? WHERE id=?", (paid, cid))
        conn.commit()
        await call.message.edit_text(f"✅ Платёж по кредиту {bank} учтён!\nОстаток: {total - paid}")
    conn.close()

@dp.callback_query_handler(lambda c: c.data.startswith("skip_credit_"))
async def skip_credit(call: types.CallbackQuery):
    await call.answer("⏳ Ок, напомню позже", show_alert=False)

# ------------------ Планировщик ------------------
async def scheduler():
    while True:
        await daily_notifications()
        await asyncio.sleep(60)  # раз в минуту проверяем, но сработает только в 09:00

# ------------------ Статистика ------------------
@dp.callback_query_handler(lambda c: c.data == "stats")
async def stats(call: types.CallbackQuery):
    s = get_stats()
    text = (f"📊 Общая статистика:\n\n"
            f"💸 Расходы: {s['expenses']}\n"
            f"💰 Доходы: {s['incomes']}\n"
            f"📒 Долги (взял): {s['debts_taken']}\n"
            f"📒 Долги (дал): {s['debts_given']}\n"
            f"🏦 Кредиты: {s['credits_left']}\n"
            f"👛 Баланс: {get_balance()}")
    await call.message.edit_text(text, reply_markup=main_menu())

# ------------------ Запуск ------------------
if __name__ == "__main__":
    loop = asyncio.get_event_loop()
    update_rates()
    loop.create_task(scheduler())
    executor.start_polling(dp, skip_updates=True, loop=loop)
