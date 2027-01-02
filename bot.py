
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
    quote,
)

from ddgs import DDGS
from flask import Flask

from telegram import (
    Update,
    BotCommand,
    BotCommandScopeDefault,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeAllGroupChats,
    BotCommandScopeChat,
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
    "Исправлено меню команд Telegram.",
    "Активирована команда /search.",
    "Улучшено понимание поисковых запросов.",
    "Сохранены категории поиска.",
    "Сохранена обработка ссылок Wikipedia.",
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
# ОБРАБОТКА ЗАПРОСОВ
# =========================

def normalize_query(query):
    query = str(query or "").strip()
    query = re.sub(r"\s+", " ", query)
    return query.strip(" ?!.,;:")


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


def understand_query(query):
    original = normalize_query(query)

    if not original:
        return {
            "original": "",
            "search": "",
            "intent": "general",
        }

    cleaned = original

    # Убираем разговорные вступления.
    prefixes = [
        r"найди мне ",
        r"найди ",
        r"поищи мне ",
        r"поищи ",
        r"загугли ",
        r"расскажи мне ",
        r"расскажи ",
        r"объясни мне ",
        r"объясни ",
        r"хочу узнать ",
        r"мне нужно узнать ",
        r"мне нужна информация о ",
        r"подскажи ",
        r"скажи мне ",
        r"скажи ",
    ]

    for pattern in prefixes:
        cleaned = re.sub(
            pattern,
            "",
            cleaned,
            count=1,
            flags=re.IGNORECASE,
        )

    intent = "general"
    suffix = ""

    # Определяем тип вопроса.
    patterns = [
        (
            r"^(?:кто такой|кто такая|кто такие)\s+",
            "person",
            "биография",
        ),
        (
            r"^(?:что такое|что значит|значение слова)\s+",
            "definition",
            "определение",
        ),
        (
            r"^(?:как работает|как устроен|принцип работы)\s+",
            "how",
            "принцип работы",
        ),
        (
            r"^(?:почему|из-за чего)\s+",
            "why",
            "причины объяснение",
        ),
        (
            r"^(?:когда вышел|когда появилась|дата выхода)\s+",
            "date",
            "дата выхода",
        ),
        (
            r"^(?:где находится|где расположен|местоположение)\s+",
            "location",
            "местоположение",
        ),
        (
            r"^(?:сколько стоит|какая цена|цена на)\s+",
            "price",
            "цена стоимость",
        ),
        (
            r"^(?:последние новости|свежие новости|новости о)\s+",
            "news",
            "последние новости",
        ),
    ]

    for pattern, detected_intent, detected_suffix in patterns:
        if re.search(pattern, cleaned, flags=re.IGNORECASE):
            cleaned = re.sub(
                pattern,
                "",
                cleaned,
                count=1,
                flags=re.IGNORECASE,
            )

            intent = detected_intent
            suffix = detected_suffix
            break

    cleaned = normalize_query(cleaned)

    if not cleaned:
        cleaned = original
        intent = "general"
        suffix = ""

    search_query = cleaned

    if suffix:
        search_query = f"{cleaned} {suffix}"

    return {
        "original": original,
        "search": normalize_query(search_query),
        "intent": intent,
    }


def build_smart_queries(query, detected):
    understood = understand_query(query)

    original = understood["original"]
    smart_query = understood["search"]

    queries = []

    if smart_query:
        queries.append(smart_query)

    if original and original.lower() not in {
        item.lower() for item in queries
    }:
        queries.append(original)

    return queries


# =========================
# ОБРАБОТКА ССЫЛОК
# =========================

def normalize_result_url(url):
    if not url:
        return ""

    try:
        url = html.unescape(str(url)).strip()
        url = url.strip("\"'<> ")

        if url.startswith("//"):
            url = "https:" + url

        for _ in range(5):
            parsed = urlsplit(url)

            if parsed.scheme.lower() not in ("http", "https"):
                return ""

            hostname = (
                parsed.hostname or ""
            ).lower().rstrip(".")

            if not hostname:
                return ""

            is_duckduckgo = (
                hostname == "duckduckgo.com"
                or hostname.endswith(".duckduckgo.com")
            )

            if is_duckduckgo:
                params = parse_qs(
                    parsed.query,
                    keep_blank_values=True,
                )

                redirected = (
                    params.get("uddg", [None])[0]
                    or params.get("rut", [None])[0]
                )

                if not redirected:
                    return ""

                redirected = html.unescape(
                    redirected
                ).strip()

                for _ in range(3):
                    if redirected.lower().startswith(
                        ("http%3a", "https%3a", "%2f%2f")
                    ):
                        redirected = unquote(redirected)
                    else:
                        break

                if redirected.startswith("//"):
                    redirected = "https:" + redirected

                url = redirected
                continue

            if parsed.username or parsed.password:
                return ""

            try:
                port = parsed.port
            except ValueError:
                return ""

            try:
                ascii_host = (
                    hostname.encode("idna").decode("ascii")
                )
            except UnicodeError:
                return ""

            if not re.fullmatch(
                r"[a-zA-Z0-9.-]+",
                ascii_host,
            ):
                return ""

            if (
                len(ascii_host) > 253
                or ascii_host.startswith(".")
                or ascii_host.endswith(".")
                or ".." in ascii_host
            ):
                return ""

            netloc = ascii_host

            if port is not None:
                netloc += f":{port}"

            path = quote(
                parsed.path,
                safe="/%:@!$&'()*+,;=-._~",
            )

            query = quote(
                parsed.query,
                safe="/?%:@!$&'()*+,;=-._~",
            )

            normalized = urlunsplit((
                parsed.scheme.lower(),
                netloc,
                path,
                query,
                parsed.fragment,
            ))

            if len(normalized.encode("utf-8")) > 2048:
                return ""

            return normalized

        return ""

    except Exception:
        logger.warning(
            "Ошибка обработки ссылки: %s",
            url,
        )
        return ""


# =========================
# ПОИСК В ИНТЕРНЕТЕ
# =========================

def search_once(
    query,
    region="ru-ru",
    max_results=7,
    backend="auto",
):
    with DDGS(timeout=25) as search:
        results = search.text(
            query,
            region=region,
            safesearch="moderate",
            max_results=max_results,
            backend=backend,
        )

        return list(results or [])


def perform_web_search(query, detected, max_results=7):
    query = normalize_query(query)

    if not query:
        return []

    queries = build_smart_queries(query, detected)

    collected = []
    seen_urls = set()
    errors = []

    backends = (
        "auto",
        "bing",
        "brave",
        "duckduckgo",
        "google",
        "yandex",
    )

    regions = (
        "ru-ru",
        "wt-wt",
        "us-en",
    )

    for search_query in queries:
        for backend in backends:
            for region in regions:
                try:
                    logger.info(
                        "Поиск: backend=%s, region=%s, query=%s",
                        backend,
                        region,
                        search_query,
                    )

                    results = search_once(
                        search_query,
                        region=region,
                        max_results=max_results,
                        backend=backend,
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

                    if len(collected) >= max_results:
                        return collected[:max_results]

                except Exception as error:
                    logger.warning(
                        "Источник %s недоступен в регионе %s: %s",
                        backend,
                        region,
                        error,
                    )

                    errors.append(error)

    if collected:
        return collected[:max_results]

    if errors:
        logger.error(
            "Все поисковые источники завершились ошибкой: %s",
            errors[-1],
        )

        raise RuntimeError(
            "Все поисковые источники завершились ошибкой."
        ) from errors[-1]

    return []


# =========================
# ОЧИСТКА ТЕКСТА
# =========================

def clean_result_text(value, limit):
    value = str(value or "")
    value = html.unescape(value)
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"\s+", " ", value).strip()

    return value[:limit]


# =========================
# ВЫПОЛНЕНИЕ ПОИСКА
# =========================

async def execute_search(update, query):
    if not update.message:
        return

    query = normalize_query(query)

    if not query:
        await update.message.reply_text(
            "Напишите поисковый запрос."
        )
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
        understood = understand_query(query)

        results = await asyncio.to_thread(
            perform_web_search,
            query,
            detected,
            7,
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

        for item in results:
            title = clean_result_text(
                item.get("title") or "Без названия",
                150,
            )

            description = clean_result_text(
                item.get("body") or "Описание отсутствует.",
                220,
            )

            url = normalize_result_url(
                item.get("href", "")
            )

            if not url:
                continue

            parsed_url = urlsplit(url)

            safe_title = html.escape(title)
            safe_description = html.escape(description)
            safe_url = html.escape(url, quote=True)
            domain = html.escape(parsed_url.netloc)

            count += 1

            response += (
                f"<b>{count:02d} / "
                f"<a href='{safe_url}'>{safe_title}</a></b>\n"
                f"<code>{domain}</code>\n"
                f"{safe_description}\n\n"
            )

        if count == 0:
            await status.edit_text(
                "Не удалось получить корректные ссылки."
            )
            return

        response += (
            "━━━━━━━━━━━━━━━━━━\n"
            f"<i>DuckDuckGo · Telegram Search {VERSION}</i>"
        )

        await status.edit_text(
            response,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    except Exception:
        logger.exception("Ошибка поискового запроса")

        await status.edit_text(
            "Поиск временно недоступен.\n\n"
            "Попробуйте повторить запрос позже."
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

Используйте /search для расширенного поиска.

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
# КОМАНДА /SEARCH
# =========================

async def search_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message:
        return

    query = " ".join(context.args)

    if not query:
        await update.message.reply_text(
            "Использование:\n/search запрос\n\n"
            "Например:\n/search история Metallica"
        )
        return

    await execute_search(update, query)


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

Интеллектуальная обработка запросов.
Определение намерения пользователя.
Автоматическое определение категории.
До семи результатов.
Обработка ссылок Wikipedia.

КОМАНДЫ

/start — Запуск
/search — Поиск в интернете
/help — Помощь
/about — О проекте
/updates — История обновлений
/admin — Панель администратора

Отправьте обычное сообщение, чтобы начать поиск."""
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
            BotCommand("search", "Поиск в интернете"),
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
# ОБЫЧНЫЙ ПОИСК
# =========================

async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if not update.message or not update.message.text:
        return

    await execute_search(
        update,
        update.message.text,
    )


# =========================
# МЕНЮ КОМАНД
# =========================

async def set_bot_commands(application: Application):
    commands = [
        BotCommand("start", "Запуск"),
        BotCommand("search", "Поиск в интернете"),
        BotCommand("help", "Помощь"),
        BotCommand("about", "О проекте"),
        BotCommand("updates", "История обновлений"),
    ]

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
        commands,
        scope=BotCommandScopeDefault()
    )

    await application.bot.set_my_commands(
        commands,
        scope=BotCommandScopeAllPrivateChats()
    )

    logger.info(
        "Меню команд обновлено. /settings удалена, /search активна."
    )


# =========================
# ОБРАБОТКА ОШИБОК
# =========================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error(
        "Необработанная ошибка",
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
        CommandHandler("search", search_command)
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
