
import os
import re
import threading
from html import escape
from urllib.parse import quote_plus

from flask import Flask
from telegram import Update, BotCommand
from telegram.constants import ParseMode, ChatType
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)


# =====================
# SETTINGS
# =====================
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
PORT = int(os.getenv("PORT", "10000"))
BOT_USERNAME = "tgsearchbot_ai"


# =====================
# RENDER HEALTH CHECK
# =====================
app = Flask(__name__)


@app.route("/")
def home():
    return "Telegram Search Bot 3.2 is online"


def run_flask():
    app.run(
        host="0.0.0.0",
        port=PORT,
        debug=False,
        use_reloader=False,
    )


# =====================
# SMART SEARCH
# =====================
CATEGORIES = {
    "🎵 Музыка": [
        "песня", "песни", "трек", "музыка", "альбом", "слушать",
        "spotify", "mp3", "исполнитель", "дискография",
    ],
    "🎬 Видео": [
        "видео", "ютуб", "youtube", "фильм", "фильмы", "кино",
        "сериал", "серия", "трейлер",
    ],
    "🛒 Товары": [
        "купить", "цена", "стоимость", "заказать", "товар", "магазин",
        "сколько стоит", "ozon", "wildberries",
    ],
    "📚 Знания": [
        "кто такой", "кто такая", "что такое", "биография",
        "определение", "значение слова", "энциклопедия",
    ],
    "🗺 Карты": [
        "где находится", "адрес", "рядом", "как добраться",
        "карта", "маршрут", "местоположение",
    ],
    "📰 Новости": [
        "новости", "события", "сейчас", "сегодня",
        "последние события", "что произошло",
    ],
}


def smart_detect(query: str) -> list[str]:
    normalized = query.casefold().strip()
    detected = []

    for category, keywords in CATEGORIES.items():
        for keyword in keywords:
            if " " in keyword:
                matched = keyword in normalized
            else:
                matched = (
                    re.search(
                        rf"(?<!\w){re.escape(keyword)}(?!\w)",
                        normalized,
                    ) is not None
                    or keyword in normalized
                )

            if matched:
                detected.append(category)
                break

    return detected


def build_search_results(query: str, detected: list[str]) -> str:
    q = quote_plus(query)

    results = [
        ("Google", f"https://www.google.com/search?q={q}"),
        ("Яндекс", f"https://yandex.ru/search/?text={q}"),
        ("Bing", f"https://www.bing.com/search?q={q}"),
    ]

    service_links = {
        "🎵 Музыка": [
            ("Яндекс Музыка", f"https://music.yandex.ru/search?text={q}"),
            ("Spotify", f"https://open.spotify.com/search/{q}"),
        ],
        "🎬 Видео": [
            ("YouTube", f"https://www.youtube.com/results?search_query={q}"),
            ("VK Видео", f"https://vk.com/video?q={q}"),
        ],
        "🛒 Товары": [
            ("Ozon", f"https://www.ozon.ru/search/?text={q}"),
            ("Wildberries", f"https://www.wildberries.ru/catalog/0/search.aspx?search={q}"),
        ],
        "📚 Знания": [
            ("Википедия", f"https://ru.wikipedia.org/w/index.php?search={q}"),
        ],
        "🗺 Карты": [
            ("Яндекс Карты", f"https://yandex.ru/maps/?text={q}"),
            ("Google Maps", f"https://www.google.com/maps/search/?api=1&query={q}"),
        ],
        "📰 Новости": [
            ("Google News", f"https://news.google.com/search?q={q}"),
            ("Яндекс Новости", f"https://yandex.ru/news/search?text={q}"),
        ],
    }

    for category in detected:
        results.extend(service_links.get(category, []))

    unique_results = []
    seen_urls = set()

    for name, url in results:
        if url not in seen_urls:
            unique_results.append((name, url))
            seen_urls.add(url)

    lines = [
        f'<a href="{url}">{escape(name)}</a>'
        for name, url in unique_results
    ]

    return "\n".join(f"• {line}" for line in lines)


# =====================
# COMMANDS
# =====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message:
        await update.message.reply_text(
            "Telegram Search Bot 3.2\n\n"
            "Привет.\n\n"
            "Поиск информации не должен быть сложным.\n\n"
            "Отправляй мне любой запрос — я определю его категорию "
            "и подберу подходящие поисковые ресурсы.\n\n"
            "Музыка, технологии, новости, товары или знания — "
            "всё начинается с одного сообщения.\n\n"
            "Без меню. Без кнопок. Без лишнего.\n\n"
            "Только поиск."
        )


async def about_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message:
        await update.message.reply_text(
            "Telegram Search Bot 3.2\n\n"
            "Инструмент для быстрого поиска информации.\n\n"
            "Бот анализирует запрос, определяет его категорию "
            "и подбирает подходящие поисковые ресурсы.\n\n"
            "Музыка, видео, технологии, товары, знания и новости.\n\n"
            "Никаких лишних функций. Только поиск."
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message:
        await update.message.reply_text(
            "Telegram Search Bot 3.2\n\n"
            "Поиск начинается с запроса.\n\n"
            "Просто отправь сообщение.\n"
            "Я определю его тему и подберу подходящие поисковые ресурсы.\n\n"
            "В группах упомяни @tgsearchbot_ai и добавь запрос.\n\n"
            "Никаких лишних действий.\n"
            "Только информация.\n\n"
            "/start — запуск\n"
            "/help — помощь\n"
            "/about — о проекте\n"
            "/admin — панель администратора"
        )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if not ADMIN_ID:
        if update.message:
            await update.message.reply_text(
                "Telegram Search Bot 3.2\n\n"
                "Конфигурация не завершена.\n\n"
                "Администратор не назначен.\n"
                "Для активации доступа укажите ADMIN_ID "
                "в переменных окружения Render.\n\n"
                "Система ожидает настройки."
            )
        return

    if not user or str(user.id) != ADMIN_ID:
        if update.message:
            await update.message.reply_text(
                "Telegram Search Bot 3.2\n\n"
                "Доступ ограничен.\n\n"
                "Эта функция доступна только администратору.\n\n"
                "Для получения доступа свяжитесь с администратором проекта.\n\n"
                "Без исключений."
            )
        return

    if update.message:
        await update.message.reply_text(
            "Telegram Search Bot 3.2\n\n"
            "ADMIN PANEL\n\n"
            "Статус: ONLINE\n"
            "Система: активна\n"
            "Режим: Smart Search\n"
            "Доступ: подтверждён\n\n"
            "Все процессы работают штатно.\n\n"
            "Контроль. Точность. Информация."
        )


# =====================
# BOT COMMAND MENU
# =====================
async def set_bot_commands(application: Application):
    await application.bot.delete_my_commands()

    await application.bot.set_my_commands([
        BotCommand("start", "Запустить бота"),
        BotCommand("help", "Помощь"),
        BotCommand("about", "О боте"),
        BotCommand("admin", "Панель администратора"),
    ])


# =====================
# QUERY HANDLER
# =====================
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message

    if not message or not message.text:
        return

    query = message.text.strip()

    # In groups, respond only when explicitly mentioned.
    if message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        mention_pattern = rf"(?i)@{re.escape(BOT_USERNAME)}\b"

        if not re.search(mention_pattern, query):
            return

        query = re.sub(mention_pattern, " ", query)
        query = re.sub(r"\s+", " ", query).strip()

    if not query:
        await message.reply_text(
            "Напиши запрос после @tgsearchbot_ai."
        )
        return

    detected = smart_detect(query)

    if detected:
        description = "🧠 Определённая тема: " + ", ".join(detected)
    else:
        description = "🧠 Использую универсальный поиск."

    links = build_search_results(query, detected)

    await message.reply_text(
        f"{description}\n\n🔍 Запрос: {escape(query)}\n\n{links}",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print("BOT ERROR:", repr(context.error))


# =====================
# START BOT
# =====================
def run():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN отсутствует в переменных окружения Render"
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

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("about", about_command))
    application.add_handler(CommandHandler("admin", admin_command))

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message,
        )
    )

    application.add_error_handler(error_handler)

    print("Telegram Search Bot 3.2 STARTED")

    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    run()
