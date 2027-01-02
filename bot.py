
import os
import re
import html
import asyncio
import logging
import threading
import sqlite3

from urllib.parse import urlparse, parse_qs, unquote, urlunparse
from ddgs import DDGS
from flask import Flask

from telegram import (
    Update,
    BotCommand,
    BotCommandScopeDefault,
    BotCommandScopeChat,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeAllGroupChats,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError

from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)


# =========================
# НАСТРОЙКИ
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_USERNAME = "teqwyz_2027"
PORT = int(os.getenv("PORT", "10000"))
DB_PATH = os.getenv("DB_PATH", "bot_settings.db")

VERSION = "v3"
RELEASE_DATE = "2 января 2027"

CHANGELOG = [
    "Исправлена работа кнопок настроек.",
    "Улучшена обработка ссылок Wikipedia.",
    "Добавлена обработка ссылок DuckDuckGo.",
    "Улучшена стабильность поисковой системы.",
    "Сохранены пользовательские настройки.",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(__name__)


# =========================
# БАЗА ДАННЫХ
# =========================

def get_db_connection():
    connection = sqlite3.connect(
        DB_PATH,
        timeout=15,
    )
    connection.execute("PRAGMA busy_timeout = 15000")
    return connection


def init_database():
    directory = os.path.dirname(DB_PATH)

    if directory:
        os.makedirs(directory, exist_ok=True)

    with get_db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                result_count INTEGER NOT NULL DEFAULT 5,
                smart_search INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        connection.commit()


def get_user_settings(user_id):
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO user_settings
            (user_id, result_count, smart_search)
            VALUES (?, 5, 1)
            """,
            (user_id,),
        )

        row = connection.execute(
            """
            SELECT result_count, smart_search
            FROM user_settings
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

    if row is None:
        return {
            "result_count": 5,
            "smart_search": True,
        }

    return {
        "result_count": int(row[0]),
        "smart_search": bool(row[1]),
    }


def save_user_settings(user_id, result_count, smart_search):
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO user_settings
            (user_id, result_count, smart_search)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                result_count = excluded.result_count,
                smart_search = excluded.smart_search
            """,
            (
                user_id,
                result_count,
                int(smart_search),
            ),
        )
        connection.commit()


def reset_user_settings(user_id):
    save_user_settings(
        user_id,
        5,
        True,
    )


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

        if score:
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


def build_smart_queries(query, detected, smart_enabled=True):
    queries = [normalize_query(query)]

    if smart_enabled and detected:
        hint = CATEGORY_HINTS.get(detected[0])

        if hint:
            enhanced = f"{query} {hint}"

            if enhanced.lower() != query.lower():
                queries.append(enhanced)

    return queries


# =========================
# ОБРАБОТКА ССЫЛОК
# =========================

def normalize_result_url(url):
    if not url:
        return ""

    url = str(url).strip()

    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return ""

        # Раскрываем перенаправления DuckDuckGo
        if parsed.hostname and (
            parsed.hostname.endswith("duckduckgo.com")
        ):
            params = parse_qs(parsed.query)

            redirected = (
                params.get("uddg", [None])[0]
                or params.get("rut", [None])[0]
            )

            if redirected:
                url = unquote(redirected)
                parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return ""

        if not parsed.hostname:
            return ""

        # Убираем фрагмент страницы, если он мешает ссылке
        if parsed.hostname.endswith("wikipedia.org"):
            path = unquote(parsed.path)

            if path.startswith("/wiki/"):
                url = urlunparse((
                    parsed.scheme,
                    parsed.netloc,
                    parsed.path,
                    "",
                    parsed.query,
                    "",
                ))

        return url

    except Exception:
        logger.warning("Не удалось обработать ссылку: %s", url)
        return ""


# =========================
# ПОИСК В ИНТЕРНЕТЕ
# =========================

def search_once(query, region="wt-wt", max_results=5):
    with DDGS(timeout=20) as search:
        results = search.text(
            query,
            region=region,
            safesearch="moderate",
            max_results=max_results,
        )

        return list(results or [])


def perform_web_search(query, detected, settings):
    result_limit = settings["result_count"]

    queries = build_smart_queries(
        query,
        detected,
        settings["smart_search"],
    )

    collected = []
    seen_urls = set()
    errors = []

    for search_query in queries:
        try:
            results = search_once(
                search_query,
                max_results=result_limit,
            )

            for item in results:
                item = dict(item)

                url = normalize_result_url(
                    item.get("href", "")
                )

                if not url or url in seen_urls:
                    continue

                item["href"] = url
                seen_urls.add(url)
                collected.append(item)

            if len(collected) >= result_limit:
                break

        except Exception as error:
            logger.warning(
                "Ошибка поиска '%s': %s",
                search_query,
                error,
            )
            errors.append(error)

    if not collected:
        try:
            results = search_once(
                query,
                region="us-en",
                max_results=result_limit,
            )

            for item in results:
                item = dict(item)

                url = normalize_result_url(
                    item.get("href", "")
                )

                if not url or url in seen_urls:
                    continue

                item["href"] = url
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

    return collected[:result_limit]


# =========================
# КЛАВИАТУРА НАСТРОЕК
# =========================

def settings_keyboard(settings):
    result_count = settings["result_count"]
    smart_search = settings["smart_search"]

    count_buttons = []

    for count in (3, 5, 10):
        label = (
            f"✓ {count}"
            if count == result_count
            else str(count)
        )

        count_buttons.append(
            InlineKeyboardButton(
                label,
                callback_data=f"settings:count:{count}",
            )
        )

    smart_label = (
        "Умный поиск: ВКЛЮЧЁН"
        if smart_search
        else "Умный поиск: ВЫКЛЮЧЕН"
    )

    keyboard = [
        count_buttons,
        [
            InlineKeyboardButton(
                smart_label,
                callback_data="settings:smart",
            )
        ],
        [
            InlineKeyboardButton(
                "Сбросить настройки",
                callback_data="settings:reset",
            )
        ],
        [
            InlineKeyboardButton(
                "Закрыть",
                callback_data="settings:close",
            )
        ],
    ]

    return InlineKeyboardMarkup(keyboard)


def settings_text(settings):
    smart_status = (
        "Включён"
        if settings["smart_search"]
        else "Выключен"
    )

    return f"""TELEGRAM SEARCH {VERSION}

НАСТРОЙКИ

Количество результатов: {settings["result_count"]}
Умный поиск: {smart_status}

Выбери нужные параметры ниже.

Изменения сохраняются автоматически."""


# =========================
# КОМАНДА /SETTINGS
# =========================

async def settings_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message or not update.effective_user:
        return

    try:
        settings = await asyncio.to_thread(
            get_user_settings,
            update.effective_user.id,
        )

        await update.message.reply_text(
            settings_text(settings),
            reply_markup=settings_keyboard(settings),
        )

    except Exception:
        logger.exception("Ошибка открытия настроек")

        await update.message.reply_text(
            "Не удалось открыть настройки. Попробуйте позже."
        )


# =========================
# ОБРАБОТЧИК НАСТРОЕК
# =========================

async def settings_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query

    if not query:
        return

    data = query.data or ""

    if not data.startswith("settings:"):
        return

    # Подтверждаем нажатие до обращения к базе
    try:
        await query.answer()
    except TelegramError:
        logger.exception("Не удалось подтвердить callback")

    user_id = query.from_user.id

    try:
        settings = await asyncio.to_thread(
            get_user_settings,
            user_id,
        )

        if data == "settings:close":
            await query.edit_message_text(
                "Настройки закрыты."
            )
            return

        if data.startswith("settings:count:"):
            try:
                count = int(data.split(":")[2])
            except (ValueError, IndexError):
                return

            if count not in (3, 5, 10):
                return

            settings["result_count"] = count

            await asyncio.to_thread(
                save_user_settings,
                user_id,
                count,
                settings["smart_search"],
            )

        elif data == "settings:smart":
            settings["smart_search"] = not settings["smart_search"]

            await asyncio.to_thread(
                save_user_settings,
                user_id,
                settings["result_count"],
                settings["smart_search"],
            )

        elif data == "settings:reset":
            await asyncio.to_thread(
                reset_user_settings,
                user_id,
            )

        else:
            return

        settings = await asyncio.to_thread(
            get_user_settings,
            user_id,
        )

        await query.edit_message_text(
            settings_text(settings),
            reply_markup=settings_keyboard(settings),
        )

    except BadRequest as error:
        if "Message is not modified" in str(error):
            return

        logger.exception(
            "Telegram отклонил изменение настроек"
        )

    except Exception:
        logger.exception(
            "Ошибка обработчика настроек"
        )

        if query.message:
            try:
                await query.message.reply_text(
                    "Не удалось изменить настройки. Попробуйте ещё раз."
                )
            except TelegramError:
                logger.exception(
                    "Не удалось отправить сообщение об ошибке"
                )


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
        f"""TELEGRAM SEARCH {VERSION}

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
            logger.warning(
                "Файл не найден: %s",
                filename,
            )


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
        f"""TELEGRAM SEARCH {VERSION}

ВОЗМОЖНОСТИ

Интеллектуальный поиск.
Автоматическое определение категории.
Уточнение поискового запроса.
До десяти результатов.

КОМАНДЫ

/start — Запуск
/help — Помощь
/about — О проекте
/updates — История обновлений
/settings — Настройки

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
        f"""TELEGRAM SEARCH {VERSION}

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
        f"""TELEGRAM SEARCH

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
            BotCommand("settings", "Настройки"),
            BotCommand("admin", "Панель администратора"),
        ],
        scope=BotCommandScopeChat(
            chat_id=update.effective_chat.id
        ),
    )

    await update.message.reply_text(
        f"""TELEGRAM SEARCH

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

    user_id = update.effective_user.id

    try:
        settings = await asyncio.to_thread(
            get_user_settings,
            user_id,
        )

        status = await update.message.reply_text(
            "Анализирую запрос и выполняю поиск..."
        )

        detected = smart_detect(query)

        results = await asyncio.to_thread(
            perform_web_search,
            query,
            detected,
            settings,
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
            "TELEGRAM SEARCH\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>ЗАПРОС</b>\n"
            f"{html.escape(query)}\n\n"
            f"<b>КАТЕГОРИЯ</b>\n"
            f"{html.escape(category)}\n\n"
            f"<b>РЕЗУЛЬТАТОВ: {len(results)}</b>\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "<b>РЕЗУЛЬТАТЫ ПОИСКА</b>\n\n"
        )

        count = 0

        for item in results[:settings["result_count"]]:
            raw_title = str(
                item.get("title") or "Без названия"
            )

            raw_description = str(
                item.get("body") or "Описание отсутствует."
            )

            url = normalize_result_url(
                item.get("href", "")
            )

            if not url:
                continue

            parsed_url = urlparse(url)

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
                "Не удалось получить корректные ссылки на результаты."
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
        logger.exception(
            "Ошибка обработки поискового запроса"
        )

        try:
            await update.message.reply_text(
                "Поиск временно недоступен.\n\n"
                "Попробуйте повторить запрос позже."
            )
        except TelegramError:
            logger.exception("Не удалось отправить сообщение об ошибке")


# =========================
# МЕНЮ КОМАНД
# =========================

async def set_bot_commands(application: Application):
    commands = [
        BotCommand("start", "Запуск"),
        BotCommand("help", "Помощь"),
        BotCommand("about", "О проекте"),
        BotCommand("updates", "История обновлений"),
        BotCommand("settings", "Настройки"),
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
# ОБРАБОТКА НЕОЖИДАННЫХ ОШИБОК
# =========================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error(
        "Необработанная ошибка при обработке обновления",
        exc_info=context.error,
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

    init_database()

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
        CommandHandler("settings", settings_command)
    )

    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            settings_callback,
            pattern=r"^settings:",
        )
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message,
        )
    )

    application.add_error_handler(error_handler)

    logger.info(
        "Telegram Search Bot %s запущен.",
        VERSION,
    )

    application.run_polling(
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
