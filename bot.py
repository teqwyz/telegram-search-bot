import os
import re
import threading
from urllib.parse import quote_plus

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

VERSION = "v2.1"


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

def build_search_results(query, detected):
    encoded = quote_plus(query)

    search_engines = {
        "🎵 Музыка": [
            ("Яндекс Музыка", f"https://music.yandex.ru/search?text={encoded}"),
            ("Spotify", f"https://open.spotify.com/search/{encoded}"),
            ("YouTube", f"https://www.youtube.com/results?search_query={encoded}"),
        ],

        "🎬 Видео": [
            ("YouTube", f"https://www.youtube.com/results?search_query={encoded}"),
            ("VK Видео", f"https://vk.com/video?q={encoded}"),
            ("Rutube", f"https://rutube.ru/search/?query={encoded}"),
        ],

        "🛒 Товары": [
            ("Ozon", f"https://www.ozon.ru/search/?text={encoded}"),
            ("Wildberries", f"https://www.wildberries.ru/catalog/0/search.aspx?search={encoded}"),
            ("Яндекс Маркет", f"https://market.yandex.ru/search?text={encoded}"),
        ],

        "📚 Знания": [
            ("Wikipedia", f"https://ru.wikipedia.org/w/index.php?search={encoded}"),
            ("Google", f"https://www.google.com/search?q={encoded}"),
        ],

        "🗺 Карты": [
            ("Яндекс Карты", f"https://yandex.ru/maps/?text={encoded}"),
            ("Google Maps", f"https://www.google.com/maps/search/?api=1&query={encoded}"),
        ],

        "📰 Новости": [
            ("Google Новости", f"https://news.google.com/search?q={encoded}"),
            ("Яндекс Новости", f"https://yandex.ru/news/search?text={encoded}"),
        ],
    }

    results = []
    used_urls = set()

    for category in detected:
        for name, url in search_engines.get(category, []):
            if url not in used_urls:
                results.append((name, url))
                used_urls.add(url)

    general_search = [
        ("Google", f"https://www.google.com/search?q={encoded}"),
        ("Яндекс", f"https://yandex.ru/search/?text={encoded}"),
        ("Bing", f"https://www.bing.com/search?q={encoded}"),
    ]

    for name, url in general_search:
        if url not in used_urls:
            results.append((name, url))
            used_urls.add(url)

    return results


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

    detected = smart_detect(query)
    results = build_search_results(query, detected)

    if detected:
        categories_text = " · ".join(detected)
    else:
        categories_text = "🔎 Общий поиск"

    response = (
        f"🔎 <b>Результаты поиска</b>\n\n"
        f"<b>Запрос:</b> {query}\n"
        f"<b>Категория:</b> {categories_text}\n\n"
    )

    for name, url in results:
        response += f'• <a href="{url}">{name}</a>\n'

    response += "\n<i>Telegram Search Bot</i>"

    await update.message.reply_text(
        response,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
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
