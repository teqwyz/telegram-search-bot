import os
import re
import html
import asyncio
import logging
import threading
from urllib.parse import urlparse
from ddgs import DDGS

from flask import Flask
from telegram import (
    Update,
    BotCommand,
    BotCommandScopeDefault,
    BotCommandScopeChat,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeAllGroupChats,
)

from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)


# =========================
# SETTINGS
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
PORT = int(os.getenv("PORT", "10000"))

VERSION = "v2.2"


# =========================
# FLASK SERVER
# =========================

app = Flask(__name__)


@app.route("/")
def home():
    return f"Telegram Search Bot {2} is online"


def run_flask():
    app.run(host="0.0.0.0", port=PORT)


# =========================
# SEARCH CATEGORIES
# =========================

CATEGORIES = {
    "🎵 Музыка": [
        "песня", "песни", "трек", "треклист", "музыка",
        "альбом", "слушать", "исполнитель", "группа",
        "дискография", "текст песни", "lyrics", "song",
        "songs", "album", "music", "spotify",
        "яндекс музыка", "apple music", "soundcloud", "mp3",
    ],

    "🎬 Видео": [
        "видео", "ютуб", "youtube", "фильм", "фильмы",
        "кино", "сериал", "серия", "трейлер", "смотреть",
        "видеоклип", "video", "movie", "movies", "series",
        "trailer", "vk видео", "rutube",
    ],

    "🛒 Товары": [
        "купить", "цена", "стоимость", "заказать",
        "товар", "магазин", "сколько стоит", "где купить",
        "сравнить цены", "отзывы", "ozon",
        "wildberries", "wb", "marketplace", "куплю",
    ],

    "📚 Знания": [
        "кто такой", "кто такая", "кто такие",
        "что такое", "биография", "определение",
        "значение слова", "энциклопедия", "почему",
        "как работает", "как устроен", "объясни",
        "история", "факты о", "when", "why",
        "what is", "who is",
    ],

    "🗺 Карты": [
        "где находится", "адрес", "рядом",
        "как добраться", "карта", "маршрут",
        "местоположение", "построить маршрут",
        "на карте", "расстояние до", "coordinates",
        "google maps", "яндекс карты",
    ],

    "📰 Новости": [
        "новости", "события", "сейчас", "сегодня",
        "последние события", "что произошло",
        "последние новости", "свежие новости",
        "новости сегодня", "обновления",
        "latest news", "breaking news",
    ],
}


# =========================
# KEYWORD DETECTION
# =========================

def contains_keyword(text, keyword):
    text = text.lower().strip()
    keyword = keyword.lower().strip()

    if " " in keyword:
        return keyword in text

    pattern = rf"(?<!\w){re.escape(keyword)}(?!\w)"
    return bool(re.search(pattern, text))


def smart_detect(query):
    query = query.lower()
    scores = {}

    for category, keywords in CATEGORIES.items():
        score = 0

        for keyword in keywords:
            if contains_keyword(query, keyword):
                if " " in keyword:
                    score += 2
                else:
                    score += 1

        if score > 0:
            scores[category] = score

    return sorted(
        scores,
        key=lambda category: scores[category],
        reverse=True,
    )


# =========================
# SEARCH LINKS
# =========================

# =========================
# REAL WEB SEARCH
# =========================

def perform_web_search(query):
    with DDGS(timeout=18) as search:
        results = search.text(
            query,
            region="wt-wt",
            safesearch="moderate",
            max_results=5,
        )

        return list(results)


# =========================
# COMMANDS
# =========================

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"""Telegram Search Bot {VERSION}

Информация. Без шума.

Отправьте поисковый запрос.

Система определит его категорию и предложит подходящие поисковые ресурсы.

Музыка. Технология. Новости. Знания.

Никаких кнопок. Никаких отвлекающих факторов.
Просто ищите."""
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"""Telegram Search Bot {VERSION}

КАК ЭТО РАБОТАЕТ

01 — Отправьте запрос.
02 — Система определит категорию.
03 — Получите ссылки на поисковые ресурсы.

КОМАНДЫ

/start — Запуск
/help — Помощь
/about — О проекте
/admin — Администрирование

Простота в основе."""
    )


async def about_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"""Telegram Search Bot {VERSION}

ОБО МНЕ

Поиск должен быть быстрым.
Интерфейс — простым.
Лишние функции — необязательными.

Telegram Search Bot объединяет тематические поисковые ресурсы в одном инструменте.

Разработано для простоты.

Без лишнего шума. Просто ищите."""
    )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return

    user = update.effective_user

    if not user or (user.username or "").lower() != "teqwyz_2027":
        await update.message.reply_text("Access denied.")
        return

    # Добавляем /admin только в персональное меню администратора
    await context.bot.set_my_commands(
        [
            BotCommand("start", "Запустить бота"),
            BotCommand("help", "Помощь"),
            BotCommand("about", "О проекте"),
            BotCommand("admin", "Панель администратора"),
        ],
        scope=BotCommandScopeChat(chat_id=user.id),
    )

    await update.message.reply_text(
        f"""TELEGRAM SEARCH BOT
ADMINISTRATION

Version: {VERSION}
Status: Online
Search engine: Active
Categories: {len(CATEGORIES)}

System operational."""
    )
    


# =========================
# SEARCH HANDLER
# =========================

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return

    query = update.message.text.strip()

    if not query:
        return

    if len(query) > 400:
        await update.message.reply_text("Запрос слишком длинный.")
        return

    status = await update.message.reply_text(
        "Выполняется поиск..."
    )

    try:
        results = await asyncio.to_thread(
            perform_web_search,
            query
        )

        if not results:
            await status.edit_text(
                "Ничего не найдено.\n\nПопробуйте изменить запрос."
            )
            return

        detected = smart_detect(query)
        category = " · ".join(detected) if detected else "Общий поиск"

        response = (
            "𝗧𝗘𝗟𝗘𝗚𝗥𝗔𝗠 𝗦𝗘𝗔𝗥𝗖𝗛\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>Запрос</b>\n{html.escape(query)}\n\n"
            f"<b>Категория</b>\n{html.escape(category)}\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "<b>РЕЗУЛЬТАТЫ ПОИСКА</b>\n\n"
        )

        count = 0

        for item in results[:5]:
            title = html.escape(item.get("title") or "Без названия")
            description = html.escape(
                item.get("body") or "Описание отсутствует."
            )
            url = item.get("href", "")

            if not url.startswith(("https://", "http://")):
                continue

            count += 1

            safe_url = html.escape(url, quote=True)
            domain = html.escape(urlparse(url).netloc)

            if len(description) > 300:
                description = description[:297] + "..."

            response += (
                f"<b>{count:02d} / "
                f"<a href='{safe_url}'>{title}</a></b>\n"
                f"<code>{domain}</code>\n"
                f"{description}\n\n"
            )

        if count == 0:
            await status.edit_text(
                "Не удалось получить ссылки на результаты."
            )
            return

        response += (
            "━━━━━━━━━━━━━━━━━━\n"
            f"<i>Поиск: DuckDuckGo · {VERSION}</i>"
        )

        if len(response) > 4000:
            response = response[:3900] + "\n\n<i>Результаты сокращены.</i>"

        await status.edit_text(
            response,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    except Exception:
        logging.exception("Search error")

        await status.edit_text(
            "Поиск временно недоступен.\nПопробуйте позже."
        )




# =========================
# BOT COMMANDS MENU
# =========================

async def set_bot_commands(application: Application):
    # Удаляем старые команды из разных областей
    await application.bot.delete_my_commands(
        scope=BotCommandScopeDefault()
    )

    await application.bot.delete_my_commands(
        scope=BotCommandScopeAllPrivateChats()
    )

    await application.bot.delete_my_commands(
        scope=BotCommandScopeAllGroupChats()
    )

    # Оставляем обычным пользователям только три команды
    await application.bot.set_my_commands(
        [
            BotCommand("start", "Запустить бота"),
            BotCommand("help", "Помощь"),
            BotCommand("about", "О проекте"),
        ],
        scope=BotCommandScopeDefault(),
    )


# =========================
# MAIN
# =========================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN не найден. Добавь токен в переменные окружения."
        )

    threading.Thread(
        target=run_flask,
        daemon=True,
    ).start()

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(set_bot_commands)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start_command)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("about", about_command)
    )

    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message,
        )
    )

    print(f"Telegram Search Bot {VERSION} STARTED")

    application.run_polling()


if __name__ == "__main__":
    main()
