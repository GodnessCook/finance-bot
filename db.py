import sqlite3
from datetime import datetime, timedelta

DB_NAME = "finance.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    # Расходы
    cur.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user TEXT,
            amount INTEGER,
            category TEXT,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Доходы
    cur.execute("""
        CREATE TABLE IF NOT EXISTS incomes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user TEXT,
            amount INTEGER,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Долги
    cur.execute("""
        CREATE TABLE IF NOT EXISTS debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user TEXT,
            person TEXT,
            amount INTEGER,
            type TEXT,
            due_date DATE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Кредиты
    cur.execute("""
        CREATE TABLE IF NOT EXISTS credits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user TEXT,
            bank TEXT,
            total_amount INTEGER,
            monthly_payment INTEGER,
            paid_amount INTEGER DEFAULT 0,
            due_day INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Баланс
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wallet (
            id INTEGER PRIMARY KEY,
            balance INTEGER
        )
    """)
    cur.execute("INSERT OR IGNORE INTO wallet (id, balance) VALUES (1, 0)")

    conn.commit()
    conn.close()

# ---------------- Расходы ----------------
def add_expense(user, amount, category, source):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT INTO expenses (user, amount, category, source) VALUES (?, ?, ?, ?)",
                (user, amount, category, source))
    cur.execute("UPDATE wallet SET balance = balance - ?", (amount,))
    conn.commit()
    conn.close()

def get_expenses(period="day"):
    """
    Возвращает траты за день / неделю / месяц + прошлый период для сравнения
    """
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    now = datetime.now()
    if period == "day":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        prev_start = start - timedelta(days=1)
        prev_end = start
    elif period == "week":
        start = now - timedelta(days=now.weekday())
        prev_start = start - timedelta(days=7)
        prev_end = start
    elif period == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        prev_month = (start - timedelta(days=1)).replace(day=1)
        prev_start = prev_month
        prev_end = start
    else:
        return {"total": 0, "prev": 0}

    # текущий период
    cur.execute("SELECT SUM(amount) FROM expenses WHERE created_at >= ?", (start,))
    total = cur.fetchone()[0] or 0

    # прошлый период
    cur.execute("SELECT SUM(amount) FROM expenses WHERE created_at >= ? AND created_at < ?", (prev_start, prev_end))
    prev = cur.fetchone()[0] or 0

    conn.close()
    return {"total": total, "prev": prev}

def search_expenses(query):
    """
    Ищет расходы по тексту (категория или источник)
    """
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("""
        SELECT amount, category, source, created_at 
        FROM expenses 
        WHERE category LIKE ? OR source LIKE ?
        ORDER BY created_at DESC
    """, (f"%{query}%", f"%{query}%"))
    rows = cur.fetchall()
    conn.close()
    return rows

# ---------------- Доходы ----------------
def add_income(user, amount, source):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT INTO incomes (user, amount, source) VALUES (?, ?, ?)", (user, amount, source))
    cur.execute("UPDATE wallet SET balance = balance + ?", (amount,))
    conn.commit()
    conn.close()

# ---------------- Баланс ----------------
def get_balance():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT balance FROM wallet WHERE id=1")
    bal = cur.fetchone()[0]
    conn.close()
    return bal

def clear_all():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM expenses")
    cur.execute("DELETE FROM incomes")
    cur.execute("DELETE FROM debts")
    cur.execute("DELETE FROM credits")
    cur.execute("UPDATE wallet SET balance=0")
    conn.commit()
    conn.close()

# ---------------- Долги ----------------
def add_debt(user, person, amount, type_, due_date):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT INTO debts (user, person, amount, type, due_date) VALUES (?, ?, ?, ?, ?)",
                (user, person, amount, type_, due_date))
    conn.commit()
    conn.close()

def get_debts():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT id, person, amount, type, due_date FROM debts ORDER BY due_date")
    rows = cur.fetchall()
    conn.close()
    return rows

# ---------------- Кредиты ----------------
def add_credit(user, bank, total_amount, monthly_payment, due_day):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT INTO credits (user, bank, total_amount, monthly_payment, due_day) VALUES (?, ?, ?, ?, ?)",
                (user, bank, total_amount, monthly_payment, due_day))
    conn.commit()
    conn.close()

def get_credits():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT id, bank, total_amount, monthly_payment, paid_amount, due_day FROM credits ORDER BY created_at")
    rows = cur.fetchall()
    conn.close()
    return rows

# ---------------- Статистика ----------------
def get_stats():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    stats = {}
    cur.execute("SELECT SUM(amount) FROM expenses")
    stats["expenses"] = cur.fetchone()[0] or 0
    cur.execute("SELECT SUM(amount) FROM incomes")
    stats["incomes"] = cur.fetchone()[0] or 0
    cur.execute("SELECT SUM(amount) FROM debts WHERE type='долг_взял'")
    stats["debts_taken"] = cur.fetchone()[0] or 0
    cur.execute("SELECT SUM(amount) FROM debts WHERE type='долг_дал'")
    stats["debts_given"] = cur.fetchone()[0] or 0
    cur.execute("SELECT SUM(total_amount - paid_amount) FROM credits")
    stats["credits_left"] = cur.fetchone()[0] or 0
    conn.close()
    return stats
