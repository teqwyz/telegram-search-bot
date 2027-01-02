
import os
import re
import html
import asyncio
import logging
import threading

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

ADMIN_USERNAME = os.getenv(
    "ADMIN_USERNAME",
    "teqwyz_2027",
).strip().lstrip("@").casefold()

PORT = int(os.getenv("PORT", "10000"))

VERSION = "v3.1.0"
RELEASE_DATE = "January 2, 2027"

CHANGELOG = [
    "Improved Russian-language search relevance.",
    "Improved Russian word-form matching.",
    "Rebuilt search result collection.",
    "Improved multi-engine search fallback.",
    "Reduced irrelevant query expansions.",
    "Improved search result ranking.",
    "Improved duplicate result filtering.",
    "Preserved original Russian and English queries.",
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
# SEARCH CONFIGURATION
# =========================

RUSSIAN_BACKENDS = [
    "yandex",
    "bing",
    "brave",
    "google",
    "duckduckgo",
    "mojeek",
    "yahoo",
]

ENGLISH_BACKENDS = [
    "bing",
    "brave",
    "google",
    "duckduckgo",
    "mojeek",
    "yahoo",
]

SEARCH_TIMEOUT = 10
MAX_QUERY_LENGTH = 400
MAX_RESULTS = 7


# =========================
# CATEGORIES
# =========================

CATEGORIES = {
    "Music": [
        "песня", "песни", "трек", "треклист", "музыка",
        "альбом", "слушать", "исполнитель", "группа",
        "дискография", "текст песни", "lyrics", "song",
        "songs", "album", "music", "spotify",
        "apple music", "soundcloud", "mp3", "concert",
        "track", "band", "singer", "artist",
        "discography", "playlist", "guitar riff",
    ],

    "Video": [
        "видео", "ютуб", "youtube", "фильм", "фильмы",
        "кино", "сериал", "серия", "трейлер", "смотреть",
        "видеоклип", "video", "movie", "movies", "series",
        "trailer", "vk видео", "rutube", "watch",
        "cinema", "episode", "documentary", "short film",
    ],

    "Products": [
        "купить", "цена", "стоимость", "заказать",
        "товар", "магазин", "сколько стоит", "где купить",
        "сравнить цены", "отзывы", "ozon",
        "wildberries", "wb", "marketplace",
        "buy", "price", "cost", "shop", "store",
        "order", "reviews", "where to buy",
        "how much does", "product comparison",
    ],

    "Knowledge": [
        "кто такой", "кто такая", "кто такие",
        "что такое", "биография", "определение",
        "значение слова", "энциклопедия", "почему",
        "как работает", "как устроен", "объясни",
        "история", "факты о", "расскажи",
        "who is", "what is", "why", "how does",
        "how do", "biography", "definition",
        "meaning", "history of", "facts about",
        "explain", "tell me about", "how it works",
    ],

    "Maps": [
        "где находится", "адрес", "рядом",
        "как добраться", "карта", "маршрут",
        "местоположение", "построить маршрут",
        "на карте", "расстояние до", "coordinates",
        "google maps", "яндекс карты",
        "where is", "location of", "address",
        "directions", "how to get to", "map",
        "near me", "distance to", "coordinates",
    ],

    "News": [
        "новости", "события", "сейчас", "сегодня",
        "последние события", "что произошло",
        "последние новости", "свежие новости",
        "новости сегодня", "обновления",
        "latest news", "breaking news",
        "news today", "recent news",
        "current events", "what happened",
        "latest updates",
    ],
}


# =========================
# STOP WORDS
# =========================

STOP_WORDS = {
    "и", "в", "во", "на", "с", "со", "по", "к", "ко",
    "из", "у", "о", "об", "от", "до", "за", "для",
    "при", "над", "под", "это", "этот", "эта", "эти",
    "как", "что", "кто", "где", "когда", "почему",
    "можно", "мне", "меня", "ты", "вы", "пожалуйста",
    "расскажи", "объясни", "найди", "подскажи",
    "скажи", "посмотреть", "узнать", "самый", "самая",
    "самое", "есть", "был", "была", "были", "быть",
    "ли", "же", "или", "а", "но", "мог", "могут",
    "такой", "такая", "такие", "это", "этот",
    "создал", "основал", "разработал",

    "the", "a", "an", "and", "or", "of", "to",
    "in", "on", "is", "are", "was", "were",
    "who", "what", "where", "when", "why", "how",
    "can", "could", "would", "should", "please",
    "tell", "me", "about", "find", "search",
    "for", "does", "do", "did", "it", "its",
    "this", "that", "these", "those", "with",
    "from", "at", "by", "be", "been", "being",
    "has", "have", "had", "my", "your",
}


# =========================
# NORMALIZATION
# =========================

def normalize_query(query):
    query = str(query or "").strip()
    query = query.replace("\u00a0", " ")
    query = re.sub(r"\s+", " ", query)
    return query.strip(" ?!.,;:")


def normalize_text(text):
    return str(text or "").lower().replace("ё", "е").strip()


def tokenize(text):
    text = normalize_text(text)

    words = re.findall(
        r"[a-zа-я0-9]+",
        text,
        flags=re.IGNORECASE,
    )

    return [
        word for word in words
        if word not in STOP_WORDS and len(word) > 1
    ]


def contains_keyword(text, keyword):
    text = normalize_text(text)
    keyword = normalize_text(keyword)

    if " " in keyword:
        return keyword in text

    pattern = rf"(?<!\w){re.escape(keyword)}(?!\w)"
    return bool(re.search(pattern, text))


# =========================
# LANGUAGE DETECTION
# =========================

def detect_language(query):
    text = str(query or "")

    russian = len(
        re.findall(r"[а-яё]", text, re.IGNORECASE)
    )

    english = len(
        re.findall(r"[a-z]", text, re.IGNORECASE)
    )

    if russian == 0 and english == 0:
        return "unknown"

    if russian >= english and russian > 0:
        return "ru"

    return "en"


def get_search_regions(language):
    if language == "ru":
        return ["ru-ru", "wt-wt"]

    if language == "en":
        return ["us-en", "uk-en", "wt-wt"]

    return ["wt-wt", "ru-ru", "us-en"]


def get_search_backends(language):
    if language == "ru":
        return RUSSIAN_BACKENDS

    if language == "en":
        return ENGLISH_BACKENDS

    return [
        "yandex",
        "bing",
        "brave",
        "google",
        "duckduckgo",
    ]


# =========================
# CATEGORY DETECTION
# =========================

def smart_detect(query):
    query = normalize_text(query)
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
# QUERY UNDERSTANDING
# =========================

QUERY_PATTERNS = [
    (
        r"^(?:кто такой|кто такая|кто такие|кто это)\s+",
        "person",
        "",
    ),
    (
        r"^(?:who is|who are|who was|who were)\s+",
        "person",
        "",
    ),
    (
        r"^(?:кто создал|кто основал|кто разработал)\s+",
        "creator",
        "",
    ),
    (
        r"^(?:who created|who founded|who developed)\s+",
        "creator",
        "",
    ),
    (
        r"^(?:что такое|что значит|что означает|значение слова)\s+",
        "definition",
        "",
    ),
    (
        r"^(?:what is|what are|what does|what means)\s+",
        "definition",
        "",
    ),
    (
        r"^(?:как работает|как устроен|как устроена|как устроено)\s+",
        "how",
        "",
    ),
    (
        r"^(?:how does|how do|how is|how are|how it works)\s+",
        "how",
        "",
    ),
    (
        r"^(?:почему|из-за чего|по какой причине)\s+",
        "why",
        "",
    ),
    (
        r"^(?:why|what is the reason|why does|why do)\s+",
        "why",
        "",
    ),
    (
        r"^(?:в каком году вышел|в каком году вышла|когда вышел|когда вышла|когда вышло|когда появилась|дата выхода)\s+",
        "date",
        "",
    ),
    (
        r"^(?:when was|when did|when were|release date of)\s+",
        "date",
        "",
    ),
    (
        r"^(?:где находится|где расположен|где расположена|местоположение)\s+",
        "location",
        "",
    ),
    (
        r"^(?:where is|where are|where can i find|location of)\s+",
        "location",
        "",
    ),
    (
        r"^(?:сколько стоит|какая цена|цена на)\s+",
        "price",
        "",
    ),
    (
        r"^(?:how much is|how much does|what is the price of|price of)\s+",
        "price",
        "",
    ),
    (
        r"^(?:последние новости|свежие новости|новости о)\s+",
        "news",
        "",
    ),
    (
        r"^(?:latest news about|latest news on|news about|recent news about)\s+",
        "news",
        "",
    ),
]


def understand_query(query):
    original = normalize_query(query)
    language = detect_language(original)

    if not original:
        return {
            "original": "",
            "search": "",
            "topic": "",
            "intent": "general",
            "language": "unknown",
        }

    cleaned = original

    prefixes = [
        r"пожалуйста\s+",
        r"можешь\s+",
        r"можно\s+",
        r"найди мне\s+",
        r"найди\s+",
        r"поищи мне\s+",
        r"поищи\s+",
        r"загугли\s+",
        r"расскажи мне\s+",
        r"расскажи\s+",
        r"объясни мне\s+",
        r"объясни\s+",
        r"хочу узнать\s+",
        r"мне нужно узнать\s+",
        r"подскажи мне\s+",
        r"подскажи\s+",
        r"скажи мне\s+",
        r"скажи\s+",

        r"please\s+",
        r"can you\s+",
        r"could you\s+",
        r"would you\s+",
        r"tell me\s+",
        r"find me\s+",
        r"find\s+",
        r"search for\s+",
        r"look up\s+",
        r"look for\s+",
        r"explain\s+",
        r"show me\s+",
        r"i want to know\s+",
        r"i would like to know\s+",
    ]

    for pattern in prefixes:
        cleaned = re.sub(
            r"^" + pattern,
            "",
            cleaned,
            count=1,
            flags=re.IGNORECASE,
        )

    intent = "general"

    for pattern, detected_intent, suffix in QUERY_PATTERNS:
        if re.search(pattern, cleaned, flags=re.IGNORECASE):
            cleaned = re.sub(
                pattern,
                "",
                cleaned,
                count=1,
                flags=re.IGNORECASE,
            )

            intent = detected_intent
            break

    cleaned = normalize_query(cleaned)

    if not cleaned:
        cleaned = original
        intent = "general"

    return {
        "original": original,
        "search": original,
        "topic": cleaned,
        "intent": intent,
        "language": language,
    }


# =========================
# QUERY IMPROVEMENT
# =========================

def improve_query(query):
    query = normalize_query(query)

    # Do not rewrite natural-language questions.
    # The original wording is often more accurate.
    return query


def build_smart_queries(query, detected=None):
    understood = understand_query(query)

    original = understood["original"]
    topic = understood["topic"]
    intent = understood["intent"]

    candidates = [original]

    # Add a topic-only variant only when a clear
    # question prefix was detected.
    if intent != "general" and topic:
        candidates.append(topic)

    # Add a limited intent-specific variant.
    suffixes = {
        "person": "биография" if understood["language"] == "ru" else "biography",
        "creator": "создатель" if understood["language"] == "ru" else "creator",
        "definition": "определение" if understood["language"] == "ru" else "definition",
        "how": "принцип работы" if understood["language"] == "ru" else "how it works",
        "news": "новости" if understood["language"] == "ru" else "news",
    }

    suffix = suffixes.get(intent)

    if suffix and topic:
        candidates.append(f"{topic} {suffix}")

    queries = []
    seen = set()

    for candidate in candidates:
        candidate = normalize_query(candidate)
        key = normalize_text(candidate)

        if candidate and key not in seen:
            queries.append(candidate)
            seen.add(key)

    return queries[:3]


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

                redirected = html.unescape(redirected).strip()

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
                ascii_host = hostname.encode("idna").decode("ascii")
            except UnicodeError:
                return ""

            if not re.fullmatch(r"[a-zA-Z0-9.-]+", ascii_host):
                return ""

            if (
                len(ascii_host) > 253
                or ascii_host.startswith(".")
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

            return urlunsplit((
                parsed.scheme.lower(),
                netloc,
                path,
                query,
                "",
            ))

        return ""

    except Exception:
        logger.warning("URL normalization failed.")
        return ""


# =========================
# RUSSIAN WORD MATCHING
# =========================

RUSSIAN_SUFFIXES = sorted(
    [
        "иями", "ями", "ами", "иями",
        "ого", "ему", "ому", "ими", "ыми",
        "аться", "яться", "иться",
        "авший", "явший", "ивший",
        "атель", "итель",
        "ение", "ание",
        "иями", "ениях", "аниях",
        "иями", "иями",
        "овать", "евать",
        "ского", "цкого",
        "иями", "ями",
        "ами", "иях",
        "ать", "ять", "ить", "еть",
        "ался", "алась", "ались",
        "ался", "алось",
        "али", "ала", "ало",
        "ого", "его",
        "ому", "ему",
        "ыми", "ими",
        "иях", "иях",
        "ов", "ев",
        "ей", "ам", "ям",
        "ах", "ях",
        "ы", "и", "а", "я",
        "у", "ю", "е", "о",
    ],
    key=len,
    reverse=True,
)


def russian_stem(word):
    word = normalize_text(word)

    if not re.search(r"[а-я]", word):
        return word

    for suffix in RUSSIAN_SUFFIXES:
        if word.endswith(suffix):
            root = word[:-len(suffix)]

            if len(root) >= 4:
                return root

    return word


def words_match(query_word, result_word):
    query_word = normalize_text(query_word)
    result_word = normalize_text(result_word)

    if query_word == result_word:
        return True

    if (
        re.search(r"[а-я]", query_word)
        and re.search(r"[а-я]", result_word)
    ):
        query_root = russian_stem(query_word)
        result_root = russian_stem(result_word)

        if query_root == result_root:
            return True

        if (
            len(query_root) >= 5
            and len(result_root) >= 5
            and (
                query_root.startswith(result_root)
                or result_root.startswith(query_root)
            )
        ):
            return True

    if min(len(query_word), len(result_word)) >= 5:
        return (
            SequenceMatcher(
                None,
                query_word,
                result_word,
            ).ratio() >= 0.88
        )

    return False


# =========================
# SEARCH ENGINE
# =========================

def search_once(
    query,
    region="ru-ru",
    max_results=10,
    language=None,
):
    language = language or detect_language(query)

    preferred_backends = get_search_backends(language)

    collected = []
    seen_urls = set()
    successful_engines = 0

    for backend in preferred_backends:
        try:
            logger.info(
                "Search attempt | backend=%s | region=%s | query=%s",
                backend,
                region,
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

            if not results:
                continue

            valid_count = 0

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
                valid_count += 1

            if valid_count:
                successful_engines += 1

            logger.info(
                "Search source completed | backend=%s | valid=%s",
                backend,
                valid_count,
            )

            # Collect from several engines before stopping.
            if (
                successful_engines >= 3
                and len(collected) >= max_results
            ):
                break

        except Exception as error:
            logger.warning(
                "Search engine failed | backend=%s | region=%s | error=%s",
                backend,
                region,
                error,
            )

    # Use automatic fallback only if individual sources failed.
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

                url = normalize_result_url(
                    item.get("href", "")
                )

                if not url or url in seen_urls:
                    continue

                item["href"] = url
                seen_urls.add(url)
                collected.append(item)

        except Exception as error:
            logger.warning(
                "Automatic search fallback failed: %s",
                error,
            )

    return collected


# =========================
# RELEVANCE
# =========================

def relevance_score(item, query, topic=""):
    title = normalize_text(item.get("title") or "")
    body = normalize_text(item.get("body") or "")

    title_words = tokenize(title)
    body_words = tokenize(body)

    # The topic is more important than question words.
    topic_words = list(dict.fromkeys(tokenize(topic)))
    query_words = list(dict.fromkeys(tokenize(query)))

    primary_words = topic_words or query_words

    if not primary_words:
        return 0

    score = 0
    matched_words = 0
    title_matches = 0

    for word in primary_words:
        title_match = any(
            words_match(word, token)
            for token in title_words
        )

        body_match = any(
            words_match(word, token)
            for token in body_words
        )

        if title_match:
            score += 9
            matched_words += 1
            title_matches += 1

        elif body_match:
            score += 3
            matched_words += 1

        else:
            score -= 2

    coverage = matched_words / max(len(primary_words), 1)

    score += int(coverage * 15)
    score += title_matches * 2

    normalized_topic = normalize_text(topic)
    normalized_title = normalize_text(title)
    normalized_full_text = title + " " + body

    if normalized_topic and normalized_topic in normalized_title:
        score += 18

    elif normalized_topic and normalized_topic in normalized_full_text:
        score += 8

    # Small bonus for exact original query.
    normalized_query = normalize_text(query)

    if normalized_query in normalized_title:
        score += 4

    return score


def is_duplicate_title(title, existing_titles):
    title = normalize_text(title)

    if not title:
        return False

    for existing in existing_titles:
        existing = normalize_text(existing)

        if title == existing:
            return True

        similarity = SequenceMatcher(
            None,
            title,
            existing,
        ).ratio()

        if similarity >= 0.90:
            return True

    return False


# =========================
# MULTILINGUAL SEARCH
# =========================

def perform_web_search(query, detected=None, max_results=MAX_RESULTS):
    query = normalize_query(query)

    if not query:
        return []

    understood = understand_query(query)

    topic = understood["topic"]
    language = understood["language"]

    queries = build_smart_queries(query, detected)
    regions = get_search_regions(language)

    collected = []
    seen_urls = set()

    # Search all prepared variants and regions.
    # Do not stop after collecting a small number of results.

    for search_query in queries:
        for region in regions:
            logger.info(
                "Search | language=%s | region=%s | query=%s",
                language,
                region,
                search_query,
            )

            results = search_once(
                search_query,
                region=region,
                max_results=10,
                language=language,
            )

            for item in results:
                item = dict(item)

                url = normalize_result_url(
                    item.get("href", "")
                )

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

    if not collected:
        return []

    collected.sort(
        key=lambda item: item.get("_score", 0),
        reverse=True,
    )

    final_results = []
    titles = []

    for item in collected:
        # Avoid returning results with almost no topic match.
        if item.get("_score", 0) < 3:
            continue

        title = item.get("title") or ""

        if is_duplicate_title(title, titles):
            continue

        titles.append(title)
        final_results.append(item)

        if len(final_results) >= max_results:
            break

    return final_results


# =========================
# TEXT CLEANING
# =========================

def clean_result_text(value, limit):
    value = str(value or "")
    value = html.unescape(value)
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"\s+", " ", value).strip()

    return value[:limit]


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
        detected = smart_detect(query)
        understood = understand_query(query)

        results = await asyncio.to_thread(
            perform_web_search,
            query,
            detected,
            MAX_RESULTS,
        )

        if not results:
            await status.edit_text(
                "No results found.\n\n"
                "Try another search phrase or try again later."
            )
            return

        category = (
            " · ".join(detected)
            if detected
            else "General search"
        )

        language_names = {
            "ru": "Russian",
            "en": "English",
            "unknown": "Undetermined",
        }

        language_name = language_names.get(
            understood["language"],
            "Russian / English",
        )

        intent_names = {
            "general": "General search",
            "person": "Person",
            "creator": "Creator",
            "definition": "Definition",
            "how": "How it works",
            "why": "Explanation",
            "date": "Date",
            "location": "Location",
            "price": "Price",
            "news": "News",
        }

        intent_name = intent_names.get(
            understood["intent"],
            "General search",
        )

        response = (
            "TELEGRAM SEARCH\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>QUERY</b>\n"
            f"{html.escape(query)}\n\n"
            f"<b>LANGUAGE</b>\n"
            f"{html.escape(language_name)}\n\n"
            f"<b>CATEGORY</b>\n"
            f"{html.escape(category)}\n\n"
            f"<b>QUERY TYPE</b>\n"
            f"{html.escape(intent_name)}\n\n"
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
                "Could not retrieve valid search links."
            )
            return

        response += (
            "━━━━━━━━━━━━━━━━━━\n"
            f"<i>Web Search · Telegram Search {VERSION}</i>"
        )

        if len(response) > 3900:
            response = response[:3850]
            response += "\n\n<i>Telegram Search</i>"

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
Relevant search results.

Send a message to start searching.

Use /search for an advanced search.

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

    query = " ".join(context.args)

    if not query:
        await update.message.reply_text(
            "Usage:\n"
            "/search query\n\n"
            "Examples:\n"
            "/search Metallica history\n"
            "/search история Metallica"
        )
        return

    await execute_search(update, query)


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
Intent recognition.
Multiple search sources.
Search result ranking.
Duplicate result removal.
Up to seven search results.

COMMANDS

/start — Start the bot
/search — Search the web
/help — Help
/about — About the project
/updates — Update history
/admin — Administrator panel

Send any message to start searching.

You can write in Russian or English."""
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
        await update.message.reply_text(
            "Access denied."
        )
        return

    await context.bot.set_my_commands(
        [
            BotCommand("start", "Start the bot"),
            BotCommand("search", "Search the web"),
            BotCommand("help", "Help"),
            BotCommand("about", "About the project"),
            BotCommand("updates", "Update history"),
            BotCommand("admin", "Administrator panel"),
        ],
        scope=BotCommandScopeChat(
            chat_id=update.effective_chat.id
        ),
    )

    await update.message.reply_text(
        f"""TELEGRAM SEARCH

ADMINISTRATOR PANEL

VERSION: {VERSION}

STATUS: ONLINE
SEARCH ENGINE: ACTIVE
LANGUAGES: RU / EN
SEARCH SOURCES: MULTIPLE
CATEGORIES: {len(CATEGORIES)}

ADMINISTRATOR: VERIFIED

All systems are operational."""
    )


# =========================
# NORMAL SEARCH
# =========================

async def handle_message(update, context):
    if not update.message or not update.message.text:
        return

    await execute_search(
        update,
        update.message.text,
    )


# =========================
# BOT COMMANDS
# =========================

async def set_bot_commands(application):
    commands = [
        BotCommand("start", "Start the bot"),
        BotCommand("search", "Search the web"),
        BotCommand("help", "Help"),
        BotCommand("about", "About the project"),
        BotCommand("updates", "Update history"),
        BotCommand("admin", "Administrator panel"),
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
        "Telegram Search Bot %s started.",
        VERSION,
    )

    application.run_polling(
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
