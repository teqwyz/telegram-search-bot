import sqlite3
from datetime import datetime


DB_NAME = "bot.db"


# =====================
# ПОДКЛЮЧЕНИЕ
# =====================

def connect():
    return sqlite3.connect(
        DB_NAME,
        timeout=10,
        check_same_thread=False,
    )


# =====================
# СОЗДАНИЕ БАЗЫ
# =====================

def init_db():
    db = connect()
    cursor = db.cursor()

    # пользователи
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        last_name TEXT,
        created TIMESTAMP
    )
    """)

    # история поиска
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        query TEXT,
        created TIMESTAMP
    )
    """)

    # индексы для ускорения выборок
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_history_user ON history(user_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_history_query ON history(query)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_history_created ON history(created)"
    )

    db.commit()
    db.close()


# =====================
# ДОБАВЛЕНИЕ ПОЛЬЗОВАТЕЛЯ
# =====================

def add_user(user):
    db = connect()
    cursor = db.cursor()

    cursor.execute(
        """
        INSERT INTO users (id, username, first_name, last_name, created)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            username = excluded.username,
            first_name = excluded.first_name,
            last_name = excluded.last_name
        """,
        (
            user.id,
            user.username,
            user.first_name,
            user.last_name,
            datetime.now(),
        ),
    )

    db.commit()
    db.close()


# =====================
# ДОБАВЛЕНИЕ ИСТОРИИ
# =====================

def add_history(user_id, query):
    db = connect()
    cursor = db.cursor()

    cursor.execute(
        """
        INSERT INTO history (user_id, query, created)
        VALUES (?, ?, ?)
        """,
        (
            user_id,
            query,
            datetime.now(),
        ),
    )

    db.commit()
    db.close()


# =====================
# ПОЛУЧИТЬ ИСТОРИЮ
# =====================

def get_history(user_id, limit=10):
    db = connect()
    cursor = db.cursor()

    cursor.execute(
        """
        SELECT query
        FROM history
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )

    result = cursor.fetchall()
    db.close()

    return [item[0] for item in result]


# =====================
# ВСЕ ПОЛЬЗОВАТЕЛИ
# =====================

def count_users():
    db = connect()
    cursor = db.cursor()

    cursor.execute("SELECT COUNT(*) FROM users")
    result = cursor.fetchone()[0]

    db.close()
    return result


# =====================
# ВСЕ ПОИСКИ
# =====================

def count_searches():
    db = connect()
    cursor = db.cursor()

    cursor.execute("SELECT COUNT(*) FROM history")
    result = cursor.fetchone()[0]

    db.close()
    return result


# =====================
# ПОИСКИ СЕГОДНЯ
# =====================

def count_today_searches():
    db = connect()
    cursor = db.cursor()

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM history
        WHERE DATE(created, 'localtime') = DATE('now', 'localtime')
        """
    )
    result = cursor.fetchone()[0]

    db.close()
    return result


# =====================
# ПОПУЛЯРНЫЕ ЗАПРОСЫ
# =====================

def popular_queries(limit=10):
    db = connect()
    cursor = db.cursor()

    cursor.execute(
        """
        SELECT query, COUNT(*) AS total
        FROM history
        GROUP BY query
        ORDER BY total DESC
        LIMIT ?
        """,
        (limit,),
    )

    result = cursor.fetchall()
    db.close()

    return [f"{item[0]} — {item[1]} раз" for item in result]


# =====================
# ОЧИСТКА ИСТОРИИ
# =====================

def clear_history():
    db = connect()
    cursor = db.cursor()

    cursor.execute("DELETE FROM history")

    db.commit()
    db.close()
