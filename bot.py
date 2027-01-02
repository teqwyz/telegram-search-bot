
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
# НАСТРОЙКИ
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
PORT = int(os.getenv("PORT", "10000"))

VERSION = "v2.2"
ADMIN_USERNAME = "teqwyz_2027"

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# =========================
# ВЕБ-СЕРВЕР
# =========================

app = Flask(__name__)


@app.route("/")
def home():
    return f"Telegram Search Bot {VERSION} работает."


def run_flask():
    app.run(
        host="0.0.0.0",
        port=PORT,
        use_reloader=False,
    )


# =========================
# КАТЕГОРИИ ПОИСКА
# =========================

CATEGORIES = {
    "Музыка": [
        "песня", "песни", "трек", "треклист", "музыка",
        "альбом", "слушать", "исполнитель", "группа",
        "дискография", "текст песни", "lyrics", "song",
        "songs", "album", "music", "spotify",
        "яндекс музыка", "apple music", "soundcloud", "mp3",
    ],

    "Видео": [
        "видео", "ютуб", "youtube", "фильм", "фильмы",
        "кино", "сериал", "серия", "трейлер", "смотреть",
        "видеоклип", "video", "movie", "movies", "series",
        "trailer", "vk видео", "rutube",
    ],

    "Товары": [
        "купить", "цена", "стоимость", "заказать",
        "товар", "магазин", "сколько стоит", "где купить",
        "сравнить цены", "отзывы", "ozon",
        "wildberries", "wb", "marketplace", "куплю",
    ],

    "Знания": [
        "кто такой", "кто такая", "кто такие",
        "что такое", "биография", "определение",
        "значение слова", "энциклопедия", "почему",
        "как работает", "как устроен", "объясни",
        "история", "факты о", "when", "why",
        "what is", "who is",
    ],

    "Карты": [
        "где находится", "адрес", "рядом",
        "как добраться", "карта", "маршрут",
        "местоположение", "построить маршрут",
        "на карте", "расстояние до", "coordinates",
        "google maps", "яндекс карты",
    ],

    "Новости": [
        "новости", "события", "сейчас", "сегодня",
        "последние события", "что произошло",
        "последние новости", "свежие новости",
        "новости сегодня", "обновления",
        "latest news", "breaking news",
    ],
}


# =========================
# ОПРЕДЕЛЕНИЕ КАТЕГОРИИ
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
                score += 2 if " " in keyword else 1

        if score > 0:
            scores[category] = score

    return sorted(
        scores,
        key=lambda category: scores[category],
        reverse=True,
    )


# =========================
# ПОИСК В ИНТЕРНЕТЕ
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
# КОМАНДА /START
# =========================



async def start_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        f"Telegram Search Bot {VERSION}\n\n"
        "Информация. Без лишнего шума.\n\n"
        "Отправьте запрос — система найдёт "
        "подходящие материалы в интернете.\n\n"
        "Пять результатов.\n"
        "Прямые ссылки.\n"
        "Краткие описания."
    )

    with open("wallpaper_durov.JPG", "rb") as photo:
        await update.message.reply_photo(
            photo=photo,
            caption=(
                "Простота — высшая форма совершенства.\n\n"
                "Ничего лишнего. Только свобода, ясность "
                "и пространство для собственных мыслей."
            )
        )

    with open("wallpaper_search.JPG", "rb") as photo:
        await update.message.reply_photo(
            photo=photo,
            caption=(
                "Информация должна быть свободной.\n\n"
                "Ищите без границ. Думайте самостоятельно. "
                "Выбирайте сами."
            )
        )




# =========================
# КОМАНДА /HELP
# =========================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        f"""Telegram Search Bot {VERSION}

ВОЗМОЖНОСТИ

Поиск информации в интернете.
Определение категории запроса.
Пять результатов с описаниями и ссылками.

КОМАНДЫ

/start — Запуск
/help — Помощь
/about — О проекте

Отправьте сообщение, чтобы начать поиск."""
    )


# =========================
# КОМАНДА /ABOUT
# =========================

async def about_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.message.reply_text(
        f"""TELEGRAM SEARCH BOT {VERSION}

О ПРОЕКТЕ

Информация должна быть доступной.
Поиск — быстрым.
Интерфейс — простым.

Проект объединяет поиск информации в интернете с удобным интерфейсом Telegram.

Без лишних функций.
Без лишнего шума.

Только поиск."""
    )


# =========================
# ПАНЕЛЬ АДМИНИСТРАТОРА
# =========================

async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    user = update.effective_user

    if (
        not user
        or (user.username or "").lower() != ADMIN_USERNAME
    ):
        await update.message.reply_text(
            "Доступ запрещён."
        )
        return

    await context.bot.set_my_commands(
        [
            BotCommand("start", "Запуск"),
            BotCommand("help", "Помощь"),
            BotCommand("about", "О проекте"),
            BotCommand("admin", "Панель администратора"),
        ],
        scope=BotCommandScopeChat(chat_id=user.id),
    )

    await update.message.reply_text(
        f"""TELEGRAM SEARCH BOT
ПАНЕЛЬ АДМИНИСТРАТОРА

Версия: {VERSION}
Состояние: Работает
Поисковая система: Активна
Категорий: {len(CATEGORIES)}

Все системы работают штатно."""
    )


# =========================
# ОБРАБОТЧИК ПОИСКА
# =========================

async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message or not update.message.text:
        return

    query = update.message.text.strip()

    if not query:
        return

    if len(query) > 400:
        await update.message.reply_text(
            "Запрос слишком длинный. Максимум — 400 символов."
        )
        return

    status = await update.message.reply_text(
        "Выполняется поиск..."
    )

    try:
        results = await asyncio.to_thread(
            perform_web_search,
            query,
        )

        if not results:
            await status.edit_text(
                "По запросу ничего не найдено.\n\n"
                "Попробуйте изменить формулировку."
            )
            return

        detected = smart_detect(query)

        category = (
            " · ".join(detected)
            if detected
            else "Общий поиск"
        )

        response = (
            "𝗧𝗘𝗟𝗘𝗚𝗥𝗔𝗠 𝗦𝗘𝗔𝗥𝗖𝗛\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>Запрос</b>\n{html.escape(query)}\n\n"
            f"<b>Категория</b>\n{html.escape(category)}\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "<b>РЕЗУЛЬТАТЫ</b>\n\n"
        )

        count = 0

        for item in results[:5]:
            title = html.escape(
                item.get("title") or "Без названия"
            )

            description = html.escape(
                item.get("body") or "Описание отсутствует."
            )

            url = item.get("href", "")

            parsed_url = urlparse(url)

            if (
                parsed_url.scheme not in ("http", "https")
                or not parsed_url.netloc
            ):
                continue

            count += 1

            safe_url = html.escape(url, quote=True)
            domain = html.escape(parsed_url.netloc)

            if len(title) > 150:
                title = title[:147] + "..."

            if len(description) > 260:
                description = description[:257] + "..."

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
            f"<i>Поисковая система: DuckDuckGo · {VERSION}</i>"
        )

        await status.edit_text(
            response,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    except Exception:
        logger.exception("Ошибка поиска")

        await status.edit_text(
            "Поиск временно недоступен.\n\n"
            "Попробуйте повторить запрос позже."
        )


# =========================
# МЕНЮ КОМАНД
# =========================

async def set_bot_commands(application: Application):
    await application.bot.delete_my_commands(
        scope=BotCommandScopeDefault()
    )

    await application.bot.delete_my_commands(
        scope=BotCommandScopeAllPrivateChats()
    )

    await application.bot.delete_my_commands(
        scope=BotCommandScopeAllGroupChats()
    )

    await application.bot.set_my_commands(
        [
            BotCommand("start", "Запуск"),
            BotCommand("help", "Помощь"),
            BotCommand("about", "О проекте"),
        ],
        scope=BotCommandScopeDefault(),
    )


# =========================
# ЗАПУСК
# =========================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "Токен бота не найден. "
            "Добавьте BOT_TOKEN в переменные окружения."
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

    print(
        f"Telegram Search Bot {VERSION} запущен."
    )

    application.run_polling()


if __name__ == "__main__":
    main()
