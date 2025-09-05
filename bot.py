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
    get_debts_due, get_credits_due, get_stats
)
from config import API_TOKEN, ADMIN_CHAT_ID
from categories import CATEGORIES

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

# ------------------ Автоуведомления ------------------
async def notify():
    while True:
        now = datetime.now()

        # Долги и кредиты
        for days in [7, 3, 1, 0]:
            debts = get_debts_due(days)
            for person, amount, type_, due_date in debts:
                if type_ == "долг_дал":
                    await bot.send_message(
                        ADMIN_CHAT_ID,
                        f"📒 {person} должен тебе {amount} через {days if days else 'сегодня'} дней (до {due_date})"
                    )
                else:
                    await bot.send_message(
                        ADMIN_CHAT_ID,
                        f"📒 Ты должен {person} {amount} через {days if days else 'сегодня'} дней (до {due_date})"
                    )
            credits = get_credits_due(days)
            for bank, monthly, due_day, left in credits:
                await bot.send_message(
                    ADMIN_CHAT_ID,
                    f"🏦 Платёж по кредиту {bank} {monthly} сум через {days if days else 'сегодня'} дней (остаток {left})"
                )

        # Автоотчёт каждое воскресенье 20:00
        if now.weekday() == 6 and now.hour == 20 and now.minute == 0:
            stats = get_stats()
            text = (f"📊 Еженедельный отчёт\n\n"
                    f"💸 Расходы: {stats['expenses']}\n"
                    f"💰 Доходы: {stats['incomes']}\n"
                    f"📒 Долги (взял): {stats['debts_taken']}\n"
                    f"📒 Долги (дал): {stats['debts_given']}\n"
                    f"🏦 Кредиты: {stats['credits_left']}\n"
                    f"👛 Баланс: {get_balance()}")
            await bot.send_message(ADMIN_CHAT_ID, text)
            await asyncio.sleep(60)

        # Автоотчёт 1 числа 10:00
        if now.day == 1 and now.hour == 10 and now.minute == 0:
            stats = get_stats()
            text = (f"📊 Месячный отчёт\n\n"
                    f"💸 Расходы: {stats['expenses']}\n"
                    f"💰 Доходы: {stats['incomes']}\n"
                    f"📒 Долги (взял): {stats['debts_taken']}\n"
                    f"📒 Долги (дал): {stats['debts_given']}\n"
                    f"🏦 Кредиты: {stats['credits_left']}\n"
                    f"👛 Баланс: {get_balance()}")
            await bot.send_message(ADMIN_CHAT_ID, text)
            await asyncio.sleep(60)

        # Напоминание о зарплате 10 числа
        if now.day == 10 and now.hour == 9 and now.minute == 0:
            await bot.send_message(ADMIN_CHAT_ID, "💵 Сегодня день зарплаты! Проверь поступления 👌")
            await asyncio.sleep(60)

        await asyncio.sleep(30)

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
    for person, amount, type_, due_date in rows:
        if type_ == "долг_дал":
            text += f"➡️ {person} должен тебе {amount} (до {due_date})\n"
        else:
            text += f"⬅️ Ты должен {person} {amount} (до {due_date})\n"
    await call.message.edit_text(text, reply_markup=main_menu())

@dp.callback_query_handler(lambda c: c.data in ["take_debt", "give_debt"])
async def debt_start(call: types.CallbackQuery, state: FSMContext):
    debt_type = "долг_взял" if call.data == "take_debt" else "долг_дал"
    await state.update_data(type=debt_type)
    await DebtFSM.person.set()
    await call.message.answer("👤 У кого взял? (пример: Алибек)" if debt_type=="долг_взял"
                              else "👤 Кому дал? (пример: Азиз)")

@dp.message_handler(state=DebtFSM.person)
async def debt_person(msg: types.Message, state: FSMContext):
    await state.update_data(person=msg.text)
    await DebtFSM.amount.set()
    await msg.answer("💵 Сколько? (пример: 500000)")

@dp.message_handler(state=DebtFSM.amount)
async def debt_amount(msg: types.Message, state: FSMContext):
    matches = re.findall(r"\d+", msg.text)
    if not matches:
        await msg.answer("⚠️ Укажи сумму числом")
        return
    await state.update_data(amount=int(matches[0]))
    await DebtFSM.date.set()
    await msg.answer("📅 Когда вернёшь? (пример: 2025-09-20)")

@dp.message_handler(state=DebtFSM.date)
async def debt_date(msg: types.Message, state: FSMContext):
    await state.update_data(date=msg.text)
    data = await state.get_data()
    text = (f"Проверь данные:\n\n"
            f"👤 Человек: {data['person']}\n"
            f"💵 Сумма: {data['amount']}\n"
            f"📅 Дата: {data['date']}\n"
            f"Тип: {'Взял долг' if data['type']=='долг_взял' else 'Дал долг'}")
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("✅ Сохранить", callback_data="confirm_debt"))
    kb.add(InlineKeyboardButton("❌ Отменить", callback_data="cancel"))
    await msg.answer(text, reply_markup=kb)
    await DebtFSM.confirm.set()

@dp.callback_query_handler(lambda c: c.data == "confirm_debt", state=DebtFSM.confirm)
async def confirm_debt(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    add_debt(call.from_user.first_name, data["person"], data["amount"], data["type"], data["date"])
    bal = get_balance()
    if data["type"] == "долг_взял":
        bal -= data["amount"]
    else:
        bal += data["amount"]
    await call.message.edit_text(f"✅ Долг сохранён!\n👛 Баланс: {bal}", reply_markup=main_menu())
    await state.finish()

# ------------------ РАСХОДЫ ------------------
class ExpenseFSM(StatesGroup):
    amount = State()
    source = State()
    category = State()
    confirm = State()

@dp.callback_query_handler(lambda c: c.data == "expenses")
async def expense_start(call: types.CallbackQuery, state: FSMContext):
    await ExpenseFSM.amount.set()
    await call.message.answer("💸 Сколько потратил? (пример: 20000)")

@dp.message_handler(state=ExpenseFSM.amount)
async def expense_amount(msg: types.Message, state: FSMContext):
    matches = re.findall(r"\d+", msg.text)
    if not matches:
        await msg.answer("⚠️ Укажи сумму числом")
        return
    await state.update_data(amount=int(matches[0]))
    await ExpenseFSM.source.set()
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("Личные", callback_data="exp_personal"))
    kb.add(InlineKeyboardButton("Компания", callback_data="exp_company"))
    await msg.answer("📌 Источник расходов:", reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data in ["exp_personal", "exp_company"], state=ExpenseFSM.source)
async def expense_source(call: types.CallbackQuery, state: FSMContext):
    source = "личные" if call.data == "exp_personal" else "компания"
    await state.update_data(source=source)
    kb = InlineKeyboardMarkup(row_width=2)
    for cat in CATEGORIES.keys():
        kb.add(InlineKeyboardButton(cat.capitalize(), callback_data=f"cat_{cat}"))
    await ExpenseFSM.category.set()
    await call.message.edit_text("📂 Выбери категорию:", reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data.startswith("cat_"), state=ExpenseFSM.category)
async def expense_category(call: types.CallbackQuery, state: FSMContext):
    category = call.data.replace("cat_", "")
    await state.update_data(category=category)
    data = await state.get_data()
    text = (f"Проверь данные:\n\n"
            f"💵 Сумма: {data['amount']}\n"
            f"📌 Источник: {data['source']}\n"
            f"📂 Категория: {category}")
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("✅ Сохранить", callback_data="confirm_expense"))
    kb.add(InlineKeyboardButton("❌ Отменить", callback_data="cancel"))
    await call.message.edit_text(text, reply_markup=kb)
    await ExpenseFSM.confirm.set()

@dp.callback_query_handler(lambda c: c.data == "confirm_expense", state=ExpenseFSM.confirm)
async def confirm_expense(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    add_expense(call.from_user.first_name, data["amount"], data["category"], data["source"])
    await call.message.edit_text(f"✅ Расход сохранён!\n👛 Баланс: {get_balance()}", reply_markup=main_menu())
    await state.finish()

# ------------------ ДОХОДЫ ------------------
class IncomeFSM(StatesGroup):
    amount = State()
    source = State()
    confirm = State()

@dp.callback_query_handler(lambda c: c.data == "incomes")
async def income_start(call: types.CallbackQuery, state: FSMContext):
    await IncomeFSM.amount.set()
    await call.message.answer("💰 Сколько получил? (пример: 100000)")

@dp.message_handler(state=IncomeFSM.amount)
async def income_amount(msg: types.Message, state: FSMContext):
    matches = re.findall(r"\d+", msg.text)
    if not matches:
        await msg.answer("⚠️ Укажи сумму числом")
        return
    await state.update_data(amount=int(matches[0]))
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("Личные", callback_data="inc_personal"))
    kb.add(InlineKeyboardButton("Компания", callback_data="inc_company"))
    await IncomeFSM.source.set()
    await msg.answer("📌 Источник дохода:", reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data in ["inc_personal", "inc_company"], state=IncomeFSM.source)
async def income_source(call: types.CallbackQuery, state: FSMContext):
    source = "личные" if call.data == "inc_personal" else "компания"
    await state.update_data(source=source)
    data = await state.get_data()
    text = (f"Проверь данные:\n\n"
            f"💵 Сумма: {data['amount']}\n"
            f"📌 Источник: {source}")
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("✅ Сохранить", callback_data="confirm_income"))
    kb.add(InlineKeyboardButton("❌ Отменить", callback_data="cancel"))
    await call.message.edit_text(text, reply_markup=kb)
    await IncomeFSM.confirm.set()

@dp.callback_query_handler(lambda c: c.data == "confirm_income", state=IncomeFSM.confirm)
async def confirm_income(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    add_income(call.from_user.first_name, data["amount"], data["source"])
    await call.message.edit_text(f"✅ Доход сохранён!\n👛 Баланс: {get_balance()}", reply_markup=main_menu())
    await state.finish()

# ------------------ КРЕДИТЫ ------------------
class CreditFSM(StatesGroup):
    bank = State()
    total = State()
    monthly = State()
    day = State()
    confirm = State()

@dp.callback_query_handler(lambda c: c.data == "credits")
async def credit_menu(call: types.CallbackQuery):
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("➕ Добавить кредит", callback_data="credit_add"))
    kb.add(InlineKeyboardButton("📋 Список кредитов", callback_data="credit_list"))
    kb.add(InlineKeyboardButton("◀️ Назад", callback_data="back"))
    await call.message.edit_text("🏦 Кредиты:", reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data == "credit_list")
async def show_credits(call: types.CallbackQuery):
    rows = get_credits()
    if not rows:
        await call.message.edit_text("🏦 Кредитов нет", reply_markup=main_menu())
        return
    text = "🏦 Кредиты:\n\n"
    for cid, bank, total, monthly, paid, day in rows:
        left = total - paid
        text += f"{bank}: всего {total}, платёж {monthly}, остаток {left}, день {day}\n\n"
    await call.message.edit_text(text, reply_markup=main_menu())

@dp.callback_query_handler(lambda c: c.data == "credit_add")
async def credit_add_start(call: types.CallbackQuery, state: FSMContext):
    await CreditFSM.bank.set()
    await call.message.answer("🏦 Введите банк:")

@dp.message_handler(state=CreditFSM.bank)
async def credit_bank(msg: types.Message, state: FSMContext):
    await state.update_data(bank=msg.text)
    await CreditFSM.total.set()
    await msg.answer("💰 Общая сумма кредита?")

@dp.message_handler(state=CreditFSM.total)
async def credit_total(msg: types.Message, state: FSMContext):
    matches = re.findall(r"\d+", msg.text)
    if not matches:
        await msg.answer("⚠️ Укажи сумму числом")
        return
    await state.update_data(total=int(matches[0]))
    await CreditFSM.monthly.set()
    await msg.answer("💵 Ежемесячный платёж?")

@dp.message_handler(state=CreditFSM.monthly)
async def credit_monthly(msg: types.Message, state: FSMContext):
    matches = re.findall(r"\d+", msg.text)
    if not matches:
        await msg.answer("⚠️ Укажи сумму числом")
        return
    await state.update_data(monthly=int(matches[0]))
    await CreditFSM.day.set()
    await msg.answer("📅 День платежа (1-31)?")

@dp.message_handler(state=CreditFSM.day)
async def credit_day(msg: types.Message, state: FSMContext):
    matches = re.findall(r"\d+", msg.text)
    if not matches:
        await msg.answer("⚠️ Укажи день числом")
        return
    await state.update_data(day=int(matches[0]))
    data = await state.get_data()
    text = (f"Проверь данные:\n\n"
            f"🏦 Банк: {data['bank']}\n"
            f"💰 Сумма: {data['total']}\n"
            f"💵 Платёж: {data['monthly']}\n"
            f"📅 День: {data['day']}")
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("✅ Сохранить", callback_data="confirm_credit"))
    kb.add(InlineKeyboardButton("❌ Отменить", callback_data="cancel"))
    await msg.answer(text, reply_markup=kb)
    await CreditFSM.confirm.set()

@dp.callback_query_handler(lambda c: c.data == "confirm_credit", state=CreditFSM.confirm)
async def confirm_credit(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    add_credit(call.from_user.first_name, data["bank"], data["total"], data["monthly"], data["day"])
    bal = get_balance() - data["total"]
    await call.message.edit_text(f"✅ Кредит сохранён!\n👛 Баланс: {bal}", reply_markup=main_menu())
    await state.finish()

# ------------------ СТАТИСТИКА ------------------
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
    loop.create_task(notify())
    executor.start_polling(dp, skip_updates=True, loop=loop)
