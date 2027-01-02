
import os
import re
import html
import asyncio
import logging
import threading
import requests

from difflib import SequenceMatcher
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
    filters,
)


# =========================
# CONFIGURATION
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN")

# Configure this key through Render environment variables.
# The account and API key must be managed by an adult.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-20b",
).strip()

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

ADMIN_USERNAME = os.getenv(
    "ADMIN_USERNAME",
    "teqwyz_2027",
).strip().lstrip("@").casefold()

PORT = int(os.getenv("PORT", "10000"))

VERSION = "v3.2.0"
RELEASE_DATE = "January 2, 2027"

MAX_QUERY_LENGTH = 400
MAX_RESULTS = 7
SEARCH_TIMEOUT = 12
AI_HISTORY_LIMIT = 12

CHANGELOG = [
    "Added optional Groq AI integration.",
    "Added AI conversation mode.",
    "Added direct AI questions.",
    "Improved Russian-language search.",
    "Improved search result ranking.",
    "Improved duplicate result filtering.",
    "Maintained the English-only interface.",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(__name__)


# =========================
# FLASK SERVER
# =========================

app = Flask(__name__)


@app.route("/")
def home():
    return f"Telegram Search Bot {VERSION} is running."


def run_flask():
    app.run(
        host="0.0.0.0",
        port=PORT,
        use_reloader=False,
    )


# =========================
# LANGUAGE
# =========================

def detect_language(text):
    russian = len(re.findall(r"[а-яё]", text, re.I))
    english = len(re.findall(r"[a-z]", text, re.I))

    if russian == 0 and english == 0:
        return "en"

    return "ru" if russian >= english else "en"


def normalize_query(query):
    query = str(query or "").replace("\u00a0", " ")
    query = re.sub(r"\s+", " ", query)
    return query.strip(" ?!.,;:")


def normalize_text(text):
    return str(text or "").lower().replace("ё", "е").strip()


def tokenize(text):
    return re.findall(
        r"[a-zа-я0-9]+",
        normalize_text(text),
        flags=re.I,
    )


# =========================
# SMART QUERY UNDERSTANDING
# =========================

QUERY_PATTERNS = [
    (r"^(кто такой|кто такая|кто такие|кто это|who is|who are)\s+", "person"),
    (r"^(что такое|что значит|что означает|what is|what are)\s+", "definition"),
    (r"^(как работает|как устроен|как устроена|how does|how do)\s+", "how"),
    (r"^(почему|из-за чего|why)\s+", "why"),
    (r"^(когда вышел|когда вышла|в каком году|when was|when did)\s+", "date"),
    (r"^(где находится|где расположен|where is|where are)\s+", "location"),
    (r"^(сколько стоит|какая цена|how much is|price of)\s+", "price"),
    (r"^(последние новости|свежие новости|новости о|latest news about|news about)\s+", "news"),
]


def understand_query(query):
    original = normalize_query(query)
    topic = original
    intent = "general"

    for pattern, detected_intent in QUERY_PATTERNS:
        if re.search(pattern, topic, flags=re.I):
            topic = re.sub(
                pattern,
                "",
                topic,
                count=1,
                flags=re.I,
            )
            intent = detected_intent
            break

    return {
        "original": original,
        "topic": normalize_query(topic) or original,
        "intent": intent,
        "language": detect_language(original),
    }


def build_smart_queries(query):
    understood = understand_query(query)

    original = understood["original"]
    topic = understood["topic"]
    intent = understood["intent"]
    language = understood["language"]

    queries = [original]

    suffixes = {
        "person": "биография" if language == "ru" else "biography",
        "definition": "определение" if language == "ru" else "definition",
        "how": "принцип работы" if language == "ru" else "how it works",
        "news": "новости" if language == "ru" else "news",
    }

    if intent != "general" and topic:
        queries.append(topic)

    suffix = suffixes.get(intent)

    if suffix and topic:
        queries.append(f"{topic} {suffix}")

    result = []
    seen = set()

    for item in queries:
        key = normalize_text(item)

        if item and key not in seen:
            result.append(item)
            seen.add(key)

    return result[:3]


# =========================
# SEARCH CATEGORIES
# =========================

CATEGORIES = {
    "Music": [
        "песня", "песни", "музыка", "альбом",
        "исполнитель", "группа", "lyrics",
        "song", "music", "album", "artist",
    ],
    "Video": [
        "видео", "фильм", "кино", "сериал",
        "трейлер", "youtube", "video", "movie",
        "series", "trailer",
    ],
    "Products": [
        "купить", "цена", "стоимость", "магазин",
        "товар", "отзывы", "buy", "price",
        "shop", "store", "reviews",
    ],
    "Knowledge": [
        "кто такой", "что такое", "биография",
        "определение", "почему", "как работает",
        "who is", "what is", "biography",
        "definition", "why", "how does",
    ],
    "Maps": [
        "где находится", "адрес", "карта",
        "маршрут", "как добраться", "where is",
        "address", "map", "directions",
    ],
    "News": [
        "новости", "события", "сегодня",
        "последние новости", "latest news",
        "breaking news", "current events",
    ],
}


def smart_detect(query):
    text = normalize_text(query)
    scores = {}

    for category, keywords in CATEGORIES.items():
        score = sum(
            2 if " " in keyword else 1
            for keyword in keywords
            if keyword in text
        )

        if score:
            scores[category] = score

    return sorted(
        scores,
        key=lambda item: scores[item],
        reverse=True,
    )


# =========================
# URL NORMALIZATION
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

            hostname = (parsed.hostname or "").lower().rstrip(".")

            if not hostname:
                return ""

            if (
                hostname == "duckduckgo.com"
                or hostname.endswith(".duckduckgo.com")
            ):
                params = parse_qs(parsed.query)

                redirected = (
                    params.get("uddg", [None])[0]
                    or params.get("rut", [None])[0]
                )

                if not redirected:
                    return ""

                url = unquote(redirected)
                continue

            if parsed.username or parsed.password:
                return ""

            try:
                port = parsed.port
                hostname = hostname.encode("idna").decode("ascii")
            except (ValueError, UnicodeError):
                return ""

            netloc = hostname

            if port:
                netloc += f":{port}"

            return urlunsplit((
                parsed.scheme.lower(),
                netloc,
                quote(parsed.path, safe="/%:@!$&'()*+,;=-._~"),
                quote(parsed.query, safe="/?%:@!$&'()*+,;=-._~"),
                "",
            ))

        return ""

    except Exception:
        logger.warning("URL normalization failed.")
        return ""


# =========================
# WEB SEARCH
# =========================

SEARCH_BACKENDS = [
    "yahoo",
    "startpage",
    "duckduckgo",
]


def search_once(query, region, max_results=10):
    collected = []
    seen = set()

    for backend in SEARCH_BACKENDS:
        try:
            logger.info(
                "Search | backend=%s | query=%s",
                backend,
                query,
            )

            with DDGS(timeout=SEARCH_TIMEOUT) as search:
                results = list(
                    search.text(
                        query,
                        region=region,
                        max_results=max_results,
                        backend=backend,
                    ) or []
                )

            for item in results:
                item = dict(item)
                url = normalize_result_url(item.get("href", ""))

                if not url or url in seen:
                    continue

                item["href"] = url
                seen.add(url)
                collected.append(item)

            if len(collected) >= max_results:
                break

        except Exception as error:
            logger.warning(
                "Search backend failed | %s | %s",
                backend,
                error,
            )

    if not collected:
        try:
            with DDGS(timeout=SEARCH_TIMEOUT) as search:
                results = list(
                    search.text(
                        query,
                        region=region,
                        max_results=max_results,
                        backend="auto",
                    ) or []
                )

            for item in results:
                item = dict(item)
                url = normalize_result_url(item.get("href", ""))

                if url and url not in seen:
                    item["href"] = url
                    seen.add(url)
                    collected.append(item)

        except Exception as error:
            logger.warning("Automatic search failed: %s", error)

    return collected


def relevance_score(item, query, topic):
    title = normalize_text(item.get("title", ""))
    body = normalize_text(item.get("body", ""))

    query_words = set(tokenize(topic or query))
    title_words = set(tokenize(title))
    body_words = set(tokenize(body))

    if not query_words:
        return 0

    score = 0

    for word in query_words:
        if word in title_words:
            score += 10
        elif word in body_words:
            score += 3
        else:
            score -= 2

    if normalize_text(topic) and normalize_text(topic) in title:
        score += 15

    return score


def perform_web_search(query, max_results=MAX_RESULTS):
    query = normalize_query(query)

    if not query:
        return []

    understood = understand_query(query)
    language = understood["language"]
    topic = understood["topic"]

    regions = (
        ["ru-ru", "wt-wt"]
        if language == "ru"
        else ["us-en", "uk-en", "wt-wt"]
    )

    collected = []
    seen_urls = set()

    for search_query in build_smart_queries(query):
        for region in regions:
            results = search_once(
                search_query,
                region,
                max_results=10,
            )

            for item in results:
                url = normalize_result_url(item.get("href", ""))

                if not url or url in seen_urls:
                    continue

                item["href"] = url
                item["_score"] = relevance_score(
                    item,
                    query,
                    topic,
                )

                seen_urls.add(url)
                collected.append(item)

    collected.sort(
        key=lambda item: item.get("_score", 0),
        reverse=True,
    )

    final_results = []
    titles = []

    for item in collected:
        title = normalize_text(item.get("title", ""))

        if not title:
            continue

        duplicate = any(
            SequenceMatcher(None, title, old).ratio() >= 0.90
            for old in titles
        )

        if duplicate:
            continue

        if item.get("_score", 0) < 1:
            continue

        titles.append(title)
        final_results.append(item)

        if len(final_results) >= max_results:
            break

    return final_results


def clean_result_text(value, limit):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:limit]


# =========================
# AI CONFIGURATION
# =========================

AI_SYSTEM_PROMPT = """
You are the AI assistant inside Telegram Search.

Answer clearly, accurately, and helpfully.
Support both Russian and English.
Always reply in the language used by the user.
If the user writes in Russian, answer in Russian.
If the user writes in English, answer in English.
Do not claim to have searched the web unless search results were provided.
If you are unsure, say so.
Use readable formatting.
"""


def ask_groq(messages):
    if not GROQ_API_KEY:
        return None

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {
                "role": "system",
                "content": AI_SYSTEM_PROMPT,
            },
            *messages,
        ],
        "temperature": 0.6,
        "max_completion_tokens": 1800,
    }

    response = requests.post(
        GROQ_API_URL,
        headers=headers,
        json=payload,
        timeout=45,
    )

    if response.status_code != 200:
        logger.error(
            "Groq API error | status=%s | response=%s",
            response.status_code,
            response.text[:1000],
        )
        raise RuntimeError(
            f"AI service returned HTTP {response.status_code}"
        )

    data = response.json()

    return data["choices"][0]["message"]["content"].strip()


async def execute_ai(update, context, prompt):
    if not update.message:
        return

    prompt = normalize_query(prompt)

    if not prompt:
        await update.message.reply_text(
            "Please enter a question."
        )
        return

    if len(prompt) > MAX_QUERY_LENGTH:
        await update.message.reply_text(
            "Your question is too long. Maximum length: 400 characters."
        )
        return

    if not GROQ_API_KEY:
        await update.message.reply_text(
            "AI is not configured yet.\n\n"
            "The project owner must add GROQ_API_KEY "
            "to the Render environment variables.\n\n"
            "Web search is still available through /search."
        )
        return

    status = await update.message.reply_text(
        "Thinking..."
    )

    try:
        history = context.user_data.setdefault(
            "ai_history",
            [],
        )

        history.append({
            "role": "user",
            "content": prompt,
        })

        history = history[-AI_HISTORY_LIMIT:]
        context.user_data["ai_history"] = history

        answer = await asyncio.to_thread(
            ask_groq,
            history,
        )

        if not answer:
            raise RuntimeError("Empty AI response")

        history.append({
            "role": "assistant",
            "content": answer,
        })

        context.user_data["ai_history"] = history[-AI_HISTORY_LIMIT:]

        if len(answer) > 4000:
            answer = answer[:3950] + "\n\n[Response shortened]"

        await status.edit_text(
            answer,
            disable_web_page_preview=True,
        )

    except requests.Timeout:
        await status.edit_text(
            "The AI service took too long to respond. Please try again."
        )

    except Exception:
        logger.exception("AI request failed.")

        await status.edit_text(
            "AI is temporarily unavailable.\n\n"
            "Please try again later or use /search."
        )


# =========================
# SEARCH EXECUTION
# =========================

async def execute_search(update, query):
    if not update.message:
        return

    query = normalize_query(query)

    if not query:
        await update.message.reply_text(
            "Please enter a search query."
        )
        return

    if len(query) > MAX_QUERY_LENGTH:
        await update.message.reply_text(
            "Your query is too long. Maximum length: 400 characters."
        )
        return

    status = await update.message.reply_text(
        "Understanding your query and searching the web..."
    )

    try:
        results = await asyncio.to_thread(
            perform_web_search,
            query,
            MAX_RESULTS,
        )

        if not results:
            await status.edit_text(
                "No results found.\n\n"
                "Try another search phrase or try again later."
            )
            return

        understood = understand_query(query)
        detected = smart_detect(query)

        category = (
            " · ".join(detected)
            if detected
            else "General search"
        )

        language = (
            "Russian"
            if understood["language"] == "ru"
            else "English"
        )

        response = (
            "TELEGRAM SEARCH\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>QUERY</b>\n{html.escape(query)}\n\n"
            f"<b>LANGUAGE</b>\n{language}\n\n"
            f"<b>CATEGORY</b>\n{html.escape(category)}\n\n"
            f"<b>RESULTS: {len(results)}</b>\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "<b>SEARCH RESULTS</b>\n\n"
        )

        count = 0

        for item in results:
            title = clean_result_text(
                item.get("title") or "Untitled",
                150,
            )

            description = clean_result_text(
                item.get("body") or "No description available.",
                220,
            )

            url = normalize_result_url(item.get("href", ""))

            if not url:
                continue

            domain = urlsplit(url).netloc

            count += 1

            response += (
                f"<b>{count:02d} / "
                f"<a href='{html.escape(url, quote=True)}'>"
                f"{html.escape(title)}</a></b>\n"
                f"<code>{html.escape(domain)}</code>\n"
                f"{html.escape(description)}\n\n"
            )

        if count == 0:
            await status.edit_text(
                "Could not retrieve valid search links."
            )
            return

        response += (
            "━━━━━━━━━━━━━━━━━━\n"
            f"<i>Web Search · Telegram Search {VERSION}</i>"
        )

        if len(response) > 3900:
            response = response[:3800] + "\n\n<i>Telegram Search</i>"

        await status.edit_text(
            response,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    except Exception:
        logger.exception("Search request failed.")

        await status.edit_text(
            "Search is temporarily unavailable.\n\n"
            "Please try again later."
        )


# =========================
# /START
# =========================

async def start_command(update, context):
    if not update.message:
        return

    await update.message.reply_text(
        f"""TELEGRAM SEARCH {VERSION}

Information without borders.

Bilingual internet search.
Russian and English are supported.

Automatic language detection.
Smart query processing.
Multiple search sources.
Optional AI assistant.

Send a message to start searching.

 /search — Web search
 /ask — Ask AI
 /ai — AI conversation mode
 /help — Help

Simple. Fast. Free."""
    )

    for filename, caption in [
        (
            "wallpaper_durov.JPG",
            "Simplicity is the ultimate sophistication.",
        ),
        (
            "wallpaper_search.JPG",
            "Information should be accessible to everyone.",
        ),
    ]:
        try:
            with open(filename, "rb") as photo:
                await update.message.reply_photo(
                    photo=photo,
                    caption=caption,
                )

        except FileNotFoundError:
            logger.warning("File not found: %s", filename)


# =========================
# /SEARCH
# =========================

async def search_command(update, context):
    if not update.message:
        return

    context.user_data["ai_mode"] = False

    query = " ".join(context.args)

    if not query:
        await update.message.reply_text(
            "Web search mode enabled.\n\n"
            "Usage: /search your query"
        )
        return

    await execute_search(update, query)


# =========================
# /ASK
# =========================

async def ask_command(update, context):
    if not update.message:
        return

    prompt = " ".join(context.args)

    if not prompt:
        await update.message.reply_text(
            "Usage: /ask your question"
        )
        return

    await execute_ai(update, context, prompt)


# =========================
# /AI
# =========================

async def ai_command(update, context):
    if not update.message:
        return

    if not GROQ_API_KEY:
        await update.message.reply_text(
            "AI is not configured yet.\n\n"
            "The project owner must add GROQ_API_KEY "
            "to the Render environment variables.\n\n"
            "Web search remains available."
        )
        return

    current_mode = context.user_data.get("ai_mode", False)

    if current_mode:
        context.user_data["ai_mode"] = False

        await update.message.reply_text(
            "AI conversation mode disabled.\n"
            "Send a message to search the web."
        )
        return

    context.user_data["ai_mode"] = True

    await update.message.reply_text(
        "AI conversation mode enabled.\n\n"
        "You can now send messages directly to the AI.\n"
        "Use /ai again to return to web search.\n"
        "Use /reset to clear the conversation."
    )


# =========================
# /RESET
# =========================

async def reset_command(update, context):
    if not update.message:
        return

    context.user_data["ai_history"] = []

    await update.message.reply_text(
        "AI conversation history cleared."
    )


# =========================
# /HELP
# =========================

async def help_command(update, context):
    if not update.message:
        return

    await update.message.reply_text(
        f"""TELEGRAM SEARCH {VERSION}

FEATURES

Russian and English support.
Automatic language detection.
Smart query processing.
Multiple search sources.
Search result ranking.
Optional AI assistant.
AI conversation history.

COMMANDS

/start — Start the bot
/search — Search the web
/ask — Ask AI
/ai — Toggle AI conversation mode
/reset — Clear AI conversation
/help — Help
/about — About the project
/updates — Update history
/admin — Administrator panel

Send any message to search the web.
Enable /ai to chat with the AI."""
    )


# =========================
# /ABOUT
# =========================

async def about_command(update, context):
    if not update.message:
        return

    await update.message.reply_text(
        f"""TELEGRAM SEARCH {VERSION}

ABOUT

An independent search tool
with a Telegram interface.

OUR PRINCIPLES

Free access to information.
Minimalism.
Speed.
Convenience.

Technology should serve people."""
    )


# =========================
# /UPDATES
# =========================

async def updates_command(update, context):
    if not update.message:
        return

    changes = "\n".join(
        f"— {item}" for item in CHANGELOG
    )

    await update.message.reply_text(
        f"""TELEGRAM SEARCH

UPDATE INFORMATION

VERSION: {VERSION}
DATE: {RELEASE_DATE}

WHAT'S NEW

{changes}

━━━━━━━━━━━━━━━━━━

Simplicity. Speed. Freedom."""
    )


# =========================
# ADMIN CHECK
# =========================

def is_admin(user):
    if not user:
        return False

    username = (
        user.username or ""
    ).strip().lstrip("@").casefold()

    return username == ADMIN_USERNAME


# =========================
# /ADMIN
# =========================

async def admin_command(update, context):
    if not update.message or not update.effective_user:
        return

    if not is_admin(update.effective_user):
        await update.message.reply_text("Access denied.")
        return

    await context.bot.set_my_commands(
        [
            BotCommand("start", "Start the bot"),
            BotCommand("search", "Search the web"),
            BotCommand("ask", "Ask AI"),
            BotCommand("ai", "Toggle AI mode"),
            BotCommand("reset", "Clear AI conversation"),
            BotCommand("help", "Help"),
            BotCommand("about", "About the project"),
            BotCommand("updates", "Update history"),
            BotCommand("admin", "Administrator panel"),
        ],
        scope=BotCommandScopeChat(
            chat_id=update.effective_chat.id
        ),
    )

    ai_status = "CONFIGURED" if GROQ_API_KEY else "NOT CONFIGURED"

    await update.message.reply_text(
        f"""TELEGRAM SEARCH

ADMINISTRATOR PANEL

VERSION: {VERSION}

STATUS: ONLINE
SEARCH ENGINE: ACTIVE
LANGUAGES: RU / EN
AI SERVICE: {ai_status}
SEARCH SOURCES: MULTIPLE
CATEGORIES: {len(CATEGORIES)}

ADMINISTRATOR: VERIFIED

All systems are operational."""
    )


# =========================
# NORMAL MESSAGE HANDLER
# =========================

async def handle_message(update, context):
    if not update.message or not update.message.text:
        return

    message = update.message.text

    if context.user_data.get("ai_mode", False):
        await execute_ai(update, context, message)
    else:
        await execute_search(update, message)


# =========================
# BOT COMMANDS
# =========================

async def set_bot_commands(application):
    commands = [
        BotCommand("start", "Start the bot"),
        BotCommand("search", "Search the web"),
        BotCommand("ask", "Ask AI"),
        BotCommand("ai", "Toggle AI conversation mode"),
        BotCommand("reset", "Clear AI conversation"),
        BotCommand("help", "Help"),
        BotCommand("about", "About the project"),
        BotCommand("updates", "Update history"),
        BotCommand("admin", "Administrator panel"),
    ]

    for scope in [
        BotCommandScopeDefault(),
        BotCommandScopeAllPrivateChats(),
        BotCommandScopeAllGroupChats(),
    ]:
        await application.bot.delete_my_commands(
            scope=scope
        )

        await application.bot.set_my_commands(
            commands,
            scope=scope,
        )

    logger.info("Bot command menu updated.")


# =========================
# ERROR HANDLER
# =========================

async def error_handler(update, context):
    logger.error(
        "Unhandled error",
        exc_info=context.error,
    )


# =========================
# MAIN
# =========================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "Bot token not found. "
            "Add BOT_TOKEN to environment variables."
        )

    if GROQ_API_KEY:
        logger.info("Groq AI integration is configured.")
    else:
        logger.info(
            "Groq AI is not configured. Web search remains active."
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
        CommandHandler("ask", ask_command)
    )

    application.add_handler(
        CommandHandler("ai", ai_command)
    )

    application.add_handler(
        CommandHandler("reset", reset_command)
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
        "Telegram Search Bot %s started.",
        VERSION,
    )

    application.run_polling(
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
