
import os
import re
import html
import asyncio
import logging
import threading
import time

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
ADMIN_USERNAME = "teqwyz_2027"
PORT = int(os.getenv("PORT", "10000"))

VERSION = "v3"
RELEASE_DATE = "2 января 2027"

CHANGELOG = [
    "Добавлен интеллектуальный поиск.",
    "Улучшено определение поисковых категорий.",
    "Добавлено уточнение поисковых запросов.",
    "Добавлены повторные попытки поиска.",
    "Улучшена обработка ошибок.",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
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
# УМНОЕ ОПРЕДЕЛЕНИЕ КАТЕГОРИИ
# =========================

def normalize_query(query):
    query = query.strip()
    query = re.sub(r"\s+", " ", query)
    return query


def contains_keyword(text, keyword):
    text = text.lower().strip()
    keyword = keyword.lower().strip()

    if " " in keyword:
        return keyword in text

    pattern = rf"(?<!\w){re.escape(keyword)}(?!\w)"
    return bool(re.search(pattern, text))


def smart_detect(query):
    query = normalize_query(query).lower()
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
# УМНОЕ УТОЧНЕНИЕ ЗАПРОСА
# =========================

CATEGORY_HINTS = {
    "Музыка": "музыка альбомы исполнители",
    "Видео": "видео фильмы трейлеры",
    "Товары": "цены характеристики отзывы",
    "Знания": "подробная информация объяснение",
    "Карты": "адрес расположение карта",
    "Новости": "последние актуальные новости",
}


def build_smart_queries(query, detected):
    queries = [normalize_query(query)]

    if detected:
        category = detected[0]
        hint = CATEGORY_HINTS.get(category)

        if hint:
            enhanced = f"{query} {hint}"

            if enhanced.lower() != query.lower():
                queries.append(enhanced)

    return queries


# =========================
# ПОИСК В ИНТЕРНЕТЕ
# =========================

def search_once(query, region="wt-wt"):
    with DDGS(timeout=20) as search:
        results = search.text(
            query,
            region=region,
            safesearch="moderate",
            max_results=5,
        )

        return list(results or [])


def perform_web_search(query, detected):
    queries = build_smart_queries(query, detected)

    collected = []
    seen_urls = set()
    errors = []

    for search_query in queries:
        try:
            results = search_once(search_query)

            for item in results:
                url = item.get("href", "")

                if not url or url in seen_urls:
                    continue

                seen_urls.add(url)
                collected.append(item)

            if len(collected) >= 5:
                break

        except Exception as error:
            logger.warning(
                "Ошибка поиска по запросу '%s': %s",
                search_query,
                error,
            )
            errors.append(error)

    if not collected:
        try:
            results = search_once(query, region="us-en")

            for item in results:
                url = item.get("href", "")

                if not url or url in seen_urls:
                    continue

                seen_urls.add(url)
                collected.append(item)

        except Exception as error:
            logger.exception(
                "Повторная попытка поиска не удалась"
            )
            errors.append(error)

    if not collected and errors:
        raise RuntimeError(
            "Все попытки поиска завершились ошибкой."
        ) from errors[-1]

    return collected[:5]


# =========================
# КОМАНДА /START
# =========================

async def start_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    await update.message.reply_text(
        f"""ТЕЛЕГРАМ ПОИСК {VERSION}

Информация без границ.

Интеллектуальный поиск в интернете.
Автоматическое определение категорий.
Прямые ссылки и краткие описания.

Отправьте поисковый запрос.

Просто. Быстро. Свободно."""
    )

    for filename, caption in [
        (
            "wallpaper_durov.JPG",
            "Простота — высшая форма совершенства.",
        ),
        (
            "wallpaper_search.JPG",
            "Информация должна быть доступна каждому.",
        ),
    ]:
        try:
            with open(filename, "rb") as photo:
                await update.message.reply_photo(
                    photo=photo,
                    caption=caption,
                )

        except FileNotFoundError:
            logger.warning("Файл не найден: %s", filename)


# =========================
# КОМАНДА /HELP
# =========================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    await update.message.reply_text(
        f"""ТЕЛЕГРАМ ПОИСК {VERSION}

ВОЗМОЖНОСТИ

Интеллектуальный поиск.
Автоматическое определение категории.
Уточнение поискового запроса.
До пяти результатов с описаниями и ссылками.

КОМАНДЫ

/start — Запуск
/help — Помощь
/about — О проекте
/updates — История обновлений

Отправьте запрос, чтобы начать поиск."""
    )


# =========================
# КОМАНДА /ABOUT
# =========================

async def about_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    await update.message.reply_text(
        f"""ТЕЛЕГРАМ ПОИСК {VERSION}

О ПРОЕКТЕ

Независимый поисковый инструмент
с интерфейсом Telegram.

НАШИ ПРИНЦИПЫ

Свободный доступ к информации.
Минимализм.
Скорость.
Удобство.

Технологии должны служить людям.

Ничего лишнего.
Только необходимое."""
    )


# =========================
# КОМАНДА /UPDATES
# =========================

async def updates_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    changes = "\n".join(
        f"— {item}" for item in CHANGELOG
    )

    await update.message.reply_text(
        f"""ТЕЛЕГРАМ ПОИСК

ИНФОРМАЦИЯ ОБ ОБНОВЛЕНИИ

ВЕРСИЯ: {VERSION}
ДАТА: {RELEASE_DATE}

ЧТО НОВОГО

{changes}

━━━━━━━━━━━━━━━━━━

Простота. Скорость. Свобода."""
    )


# =========================
# ПАНЕЛЬ АДМИНИСТРАТОРА
# =========================

async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message or not update.effective_user:
        return

    username = update.effective_user.username or ""

    if username.lower() != ADMIN_USERNAME.lower():
        await update.message.reply_text(
            "Доступ запрещён."
        )
        return

    await context.bot.set_my_commands(
        [
            BotCommand("start", "Запуск"),
            BotCommand("help", "Помощь"),
            BotCommand("about", "О проекте"),
            BotCommand("updates", "История обновлений"),
            BotCommand("admin", "Панель администратора"),
        ],
        scope=BotCommandScopeChat(
            chat_id=update.effective_chat.id
        ),
    )

    await update.message.reply_text(
        f"""ТЕЛЕГРАМ ПОИСК

ПАНЕЛЬ УПРАВЛЕНИЯ

ВЕРСИЯ: {VERSION}

СОСТОЯНИЕ: РАБОТАЕТ
ПОИСКОВАЯ СИСТЕМА: АКТИВНА
КАТЕГОРИЙ: {len(CATEGORIES)}

АДМИНИСТРАТОР: ПОДТВЕРЖДЁН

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

    query = normalize_query(update.message.text)

    if not query:
        return

    if len(query) > 400:
        await update.message.reply_text(
            "Запрос слишком длинный. Максимум — 400 символов."
        )
        return

    status = await update.message.reply_text(
        "Анализирую запрос и выполняю поиск..."
    )

    try:
        detected = smart_detect(query)

        results = await asyncio.to_thread(
            perform_web_search,
            query,
            detected,
        )

        if not results:
            await status.edit_text(
                "По запросу ничего не найдено.\n\n"
                "Попробуйте изменить формулировку."
            )
            return

        category = (
            " · ".join(detected)
            if detected
            else "Общий поиск"
        )

        response = (
            "ТЕЛЕГРАМ ПОИСК\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>ЗАПРОС</b>\n"
            f"{html.escape(query)}\n\n"
            f"<b>КАТЕГОРИЯ</b>\n"
            f"{html.escape(category)}\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "<b>РЕЗУЛЬТАТЫ ПОИСКА</b>\n\n"
        )

        count = 0

        for item in results[:5]:
            raw_title = str(
                item.get("title") or "Без названия"
            )

            raw_description = str(
                item.get("body") or "Описание отсутствует."
            )

            url = str(item.get("href") or "")
            parsed_url = urlparse(url)

            if (
                parsed_url.scheme not in ("http", "https")
                or not parsed_url.netloc
            ):
                continue

            title = html.escape(raw_title[:150])
            description = html.escape(raw_description[:220])

            safe_url = html.escape(url, quote=True)
            domain = html.escape(parsed_url.netloc)

            count += 1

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

        await status.edit_text(
            response,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    except Exception:
        logger.exception("Ошибка обработки поискового запроса")

        await status.edit_text(
            "Поиск временно недоступен.\n\n"
            "Попробуйте повторить запрос позже."
        )


# =========================
# МЕНЮ КОМАНД
# =========================

async def set_bot_commands(application: Application):
    commands = [
        BotCommand("start", "Запуск"),
        BotCommand("help", "Помощь"),
        BotCommand("about", "О проекте"),
        BotCommand("updates", "История обновлений"),
    ]

    await application.bot.set_my_commands(
        commands,
        scope=BotCommandScopeDefault(),
    )

    await application.bot.set_my_commands(
        commands,
        scope=BotCommandScopeAllPrivateChats(),
    )

    await application.bot.delete_my_commands(
        scope=BotCommandScopeAllGroupChats(),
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
        CommandHandler("updates", updates_command)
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

    logger.info(
        "Telegram Search Bot %s запущен.",
        VERSION,
    )

    application.run_polling()


if __name__ == "__main__":
    main()
