import os
import re
import html
import asyncio
import logging
import threading

from urllib.parse import (
    urlsplit,
    urlunsplit,
    parse_qs,
    unquote,
    quote_plus,
)

from ddgs import DDGS
from flask import Flask

from telegram import (
    Update,
    BotCommand,
    BotCommandScopeDefault,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeAllGroupChats,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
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
# CONFIG
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", "10000"))

VERSION = "v4.0"
RELEASE_DATE = "02.01.2027"

ADMIN_USERNAME = "teqwyz_2027"

MAX_RESULTS = 7

SEARCH_BACKENDS = (
    "bing",
    "brave",
    "google",
    "yandex",
    "mojeek",
    "yahoo",
)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# =========================
# FLASK KEEP ALIVE
# =========================

app = Flask(__name__)


@app.route("/")
def home():
    return "Telegram Search Bot is running!"


@app.route("/health")
def health():
    return {
        "status": "ok",
        "version": VERSION,
    }


def run_flask():
    app.run(
        host="0.0.0.0",
        port=PORT,
        use_reloader=False,
    )


# =========================
# CATEGORIES
# =========================

CATEGORIES = {
    "🎵 Музыка": [
        "музыка",
        "песня",
        "альбом",
        "исполнитель",
        "metallica",
        "spotify",
        "яндекс музыка",
    ],

    "🎬 Видео": [
        "видео",
        "фильм",
        "сериал",
        "youtube",
        "rutube",
        "трейлер",
    ],

    "🛍 Товары": [
        "купить",
        "цена",
        "стоимость",
        "магазин",
        "товар",
        "ozon",
        "wildberries",
    ],

    "📚 Знания": [
        "кто такой",
        "что такое",
        "почему",
        "как работает",
        "история",
        "биография",
    ],

    "🗺 Карты": [
        "карта",
        "адрес",
        "маршрут",
        "где находится",
        "улица",
    ],

    "📰 Новости": [
        "новости",
        "сегодня",
        "последние события",
        "новость",
    ],
}


# =========================
# SMART DETECTION
# =========================

def smart_detect(query):
    lowered = query.lower()

    for category, keywords in CATEGORIES.items():
        for keyword in keywords:
            if keyword in lowered:
                return category

    return "🌐 Общий поиск"


def normalize_query(query):
    return re.sub(r"\s+", " ", query).strip()


# =========================
# SEARCH URL NORMALIZATION
# =========================

def normalize_result_url(url):
    if not url:
        return None

    try:
        parts = urlsplit(url)

        if "duckduckgo.com" in parts.netloc:
            params = parse_qs(parts.query)

            if "uddg" in params:
                url = unquote(params["uddg"][0])

            elif "rut" in params:
                url = unquote(params["rut"][0])

        parts = urlsplit(url)

        if parts.scheme not in ("http", "https"):
            return None

        if not parts.netloc:
            return None

        return urlunsplit((
            parts.scheme,
            parts.netloc,
            parts.path,
            parts.query,
            "",
        ))

    except Exception:
        return None


# =========================
# SEARCH ENGINE
# =========================

def search_once(query, backend, max_results=7):
    with DDGS(timeout=12) as search:
        results = search.text(
            query,
            region="ru-ru",
            safesearch="moderate",
            max_results=max_results,
            backend=backend,
        )

        return list(results or [])


def clean_search_results(results, max_results=7):
    cleaned = []
    seen = set()

    for result in results:
        title = result.get("title", "Без названия")
        body = result.get("body", "")
        raw_url = result.get("href") or result.get("url")

        url = normalize_result_url(raw_url)

        if not url or url in seen:
            continue

        seen.add(url)

        cleaned.append({
            "title": title,
            "body": body,
            "url": url,
        })

        if len(cleaned) >= max_results:
            break

    return cleaned


def perform_web_search(query, detected, max_results=7):
    query = normalize_query(query)

    if not query:
        return []

    for backend in SEARCH_BACKENDS:
        try:
            logger.info("Поиск через источник: %s", backend)

            results = search_once(
                query,
                backend,
                max_results,
            )

            cleaned = clean_search_results(
                results,
                max_results,
            )

            if cleaned:
                logger.info(
                    "Источник %s вернул %s результатов",
                    backend,
                    len(cleaned),
                )

                return cleaned

        except Exception:
            logger.exception(
                "Ошибка поискового источника: %s",
                backend,
            )

    logger.error("Все поисковые источники недоступны.")
    return []


# =========================
# SEARCH RESULT MESSAGE
# =========================

def format_results(query, results, detected):
    if not results:
        return (
            "⚠️ <b>Поиск временно недоступен.</b>\n\n"
            "Поисковые источники не ответили. "
            "Попробуйте повторить запрос позже."
        )

    lines = [
        "🔎 <b>Результаты поиска</b>",
        "",
        f"Запрос: <code>{html.escape(query)}</code>",
        f"Категория: {html.escape(detected)}",
        "",
    ]

    for index, result in enumerate(results, start=1):
        title = html.escape(str(result["title"]))
        body = html.escape(str(result["body"])[:350])
        url = html.escape(result["url"], quote=True)

        lines.append(
            f"<b>{index}. "
            f'<a href="{url}">{title}</a></b>'
        )

        if body:
            lines.append(body)

        lines.append("")

    return "\n".join(lines)


# =========================
# SEARCH
# =========================

async def execute_search(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    query: str,
):
    query = normalize_query(query)

    if not query:
        await update.message.reply_text(
            "Напишите поисковый запрос."
        )
        return

    detected = smart_detect(query)

    message = await update.message.reply_text(
        "🔎 Выполняю поиск..."
    )

    try:
        results = await asyncio.to_thread(
            perform_web_search,
            query,
            detected,
            MAX_RESULTS,
        )

        response = format_results(
            query,
            results,
            detected,
        )

        await message.edit_text(
            response,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    except Exception:
        logger.exception("Ошибка выполнения поиска")

        await message.edit_text(
            "⚠️ Произошла ошибка при поиске."
        )


# =========================
# COMMANDS
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    text = (
        "👋 <b>Telegram Search Bot</b>\n\n"
        "Умный поиск прямо в Telegram.\n\n"
        "Отправьте любой запрос, и бот найдёт "
        "подходящие результаты.\n\n"
        "Команды: /help"
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
    )

    for filename in (
        "wallpaper_durov.JPG",
        "wallpaper_search.JPG",
    ):
        if os.path.exists(filename):
            try:
                with open(filename, "rb") as photo:
                    await update.message.reply_photo(photo=photo)
            except Exception:
                logger.exception("Не удалось отправить %s", filename)


async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    text = (
        "📖 <b>Помощь</b>\n\n"
        "/start — запуск бота\n"
        "/search — поиск\n"
        "/about — информация о боте\n"
        "/updates — история обновлений\n"
        "/admin — панель администратора\n\n"
        "Просто отправьте сообщение, чтобы начать поиск."
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
    )


async def search_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = " ".join(context.args)

    if not query:
        await update.message.reply_text(
            "Использование: /search ваш запрос"
        )
        return

    await execute_search(update, context, query)


async def about_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    text = (
        "🤖 <b>Telegram Search Bot</b>\n\n"
        f"Версия: {VERSION}\n"
        f"Дата выпуска: {RELEASE_DATE}\n\n"
        "Умный поиск по нескольким источникам."
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
    )


async def updates_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    text = (
        "📋 <b>История обновлений</b>\n\n"
        f"<b>{VERSION}</b>\n"
        "• Улучшена обработка поисковых запросов.\n"
        "• Добавлена последовательная проверка источников.\n"
        "• Улучшена обработка ссылок.\n"
        "• Добавлено логирование ошибок поиска."
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
    )


async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user = update.effective_user

    if not user or (user.username or "").lower() != ADMIN_USERNAME.lower():
        await update.message.reply_text(
            "⛔ Доступ запрещён."
        )
        return

    keyboard = [
        [
            InlineKeyboardButton(
                "🔄 Проверить версию",
                callback_data="admin_version",
            )
        ],
        [
            InlineKeyboardButton(
                "📊 Статус",
                callback_data="admin_status",
            )
        ],
    ]

    await update.message.reply_text(
        "⚙️ <b>Панель администратора</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


# =========================
# CALLBACKS
# =========================

async def admin_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    user = update.effective_user

    if not user or (user.username or "").lower() != ADMIN_USERNAME.lower():
        await query.answer("Доступ запрещён", show_alert=True)
        return

    await query.answer()

    if query.data == "admin_version":
        await query.edit_message_text(
            f"Версия бота: {VERSION}"
        )

    elif query.data == "admin_status":
        await query.edit_message_text(
            "🟢 Бот работает."
        )


# =========================
# TEXT HANDLER
# =========================

async def text_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message or not update.message.text:
        return

    query = update.message.text.strip()

    if query.startswith("/"):
        return

    await execute_search(
        update,
        context,
        query,
    )


# =========================
# BOT COMMAND MENU
# =========================

async def set_bot_commands(application):
    commands = [
        BotCommand("start", "Запустить бота"),
        BotCommand("search", "Поиск"),
        BotCommand("help", "Помощь"),
        BotCommand("about", "О боте"),
        BotCommand("updates", "Обновления"),
        BotCommand("admin", "Панель администратора"),
    ]

    await application.bot.set_my_commands(
        commands,
        scope=BotCommandScopeDefault(),
    )

    await application.bot.set_my_commands(
        commands,
        scope=BotCommandScopeAllPrivateChats(),
    )

    await application.bot.set_my_commands(
        commands,
        scope=BotCommandScopeAllGroupChats(),
    )


# =========================
# MAIN
# =========================

async def post_init(application):
    await set_bot_commands(application)
    logger.info("Команды бота установлены.")


def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "Не задана переменная окружения BOT_TOKEN"
        )

    threading.Thread(
        target=run_flask,
        daemon=True,
    ).start()

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("search", search_command)
    )

    application.add_handler(
        CommandHandler("about", about_command)
    )

    application.add_handler(
        CommandHandler("updates", updates_command)
    )

    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            text_handler,
        )
    )

    application.add_handler(
        __import__(
            "telegram.ext",
            fromlist=["CallbackQueryHandler"],
        ).CallbackQueryHandler(admin_callback)
    )

    logger.info(
        "Telegram Search Bot %s запускается...",
        VERSION,
    )

    application.run_polling(
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
