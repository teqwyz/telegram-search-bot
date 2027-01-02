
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
ADMIN_USERNAME = "teqwyz_2027"
PORT = int(os.getenv("PORT", "10000"))

VERSION = "v3"
RELEASE_DATE = "2 января 2027"

CHANGELOG = [
    "Добавлен интеллектуальный поиск.",
    "Добавлено автоматическое определение категорий.",
    "Добавлен альтернативный поиск при малом количестве результатов.",
    "Добавлено удаление повторяющихся ссылок.",
    "Обновлена система поиска.",
]

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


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
# ПОДСКАЗКИ ДЛЯ ПОИСКА
# =========================

SEARCH_HINTS = {
    "Музыка": "музыка исполнитель альбом",
    "Видео": "видео фильм трейлер",
    "Товары": "характеристики сравнение отзывы",
    "Знания": "объяснение информация",
    "Карты": "карта адрес расположение",
    "Новости": "последние новости события",
}


# =========================
# НОРМАЛИЗАЦИЯ ЗАПРОСА
# =========================

def normalize_query(query):
    query = query.strip()
    query = re.sub(r"\s+", " ", query)

    query = (
        query
        .replace("“", '"')
        .replace("”", '"')
        .replace("’", "'")
    )

    return query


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

def perform_web_search(query, max_results=8):
    with DDGS(timeout=18) as search:
        results = search.text(
            query,
            region="wt-wt",
            safesearch="moderate",
            max_results=max_results,
        )

        return list(results)


# =========================
# УДАЛЕНИЕ ПОВТОРНЫХ ССЫЛОК
# =========================

def remove_duplicates(results):
    unique_results = []
    seen_urls = set()

    for item in results:
        url = item.get("href", "")

        if not url:
            continue

        normalized_url = url.rstrip("/").lower()

        if normalized_url in seen_urls:
            continue

        seen_urls.add(normalized_url)
        unique_results.append(item)

    return unique_results


# =========================
# УМНЫЙ ПОИСК
# =========================

def smart_search(query):
    query = normalize_query(query)

    detected = smart_detect(query)

    # Первый поиск — по исходному запросу.
    results = perform_web_search(query)

    results = remove_duplicates(results)

    # Если результатов мало, пробуем уточнённый запрос.
    if len(results) < 3 and detected:
        main_category = detected[0]
        hint = SEARCH_HINTS.get(main_category)

        if hint:
            alternative_query = f"{query} {hint}"

            if alternative_query.lower() != query.lower():
                try:
                    alternative_results = perform_web_search(
                        alternative_query,
                        max_results=5,
                    )

                    results.extend(alternative_results)
                    results = remove_duplicates(results)

                except Exception:
                    logger.exception(
                        "Ошибка альтернативного поиска"
                    )

    return results[:5], detected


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

Поиск информации в интернете.
Интеллектуальное определение категорий.
Автоматическое уточнение запросов.

Отправьте запрос.

Пять результатов.
Прямые ссылки.
Краткие описания."""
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
        f"""ТЕЛЕГРАМ ПОИСК {VERSION}

ВОЗМОЖНОСТИ

Поиск информации в интернете.
Автоматическое определение категории.
Уточнение поисковых запросов.
Удаление повторяющихся ссылок.
Пять результатов с описаниями.

КОМАНДЫ

/start — Запуск
/help — Помощь
/about — О проекте
/updates — История обновлений

Отправьте запрос, чтобы начать поиск.

Просто. Быстро. Свободно."""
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
УМНЫЙ ПОИСК: АКТИВЕН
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
        results, detected = await asyncio.to_thread(
            smart_search,
            query,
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
            raw_title = item.get("title") or "Без названия"
            raw_description = (
                item.get("body") or "Описание отсутствует."
            )

            title = html.escape(raw_title[:150])
            description = html.escape(raw_description[:260])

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
            f"<i>Умный поиск · DuckDuckGo · {VERSION}</i>"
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

    print(
        f"Telegram Search Bot {VERSION} запущен."
    )

    application.run_polling()


if __name__ == "__main__":
    main()
