"""
text_utils.py — Unified Text Processing (SSOT)

Canonical implementations for:
- get_stopwords() — RU + UK stopwords
- clean_markdown() — remove markdown formatting
- extract_h1/h2s/intro — heading extraction
- count_words/chars — text metrics
- tokenize — word splitting with stopwords removal
"""

from __future__ import annotations

import re

# =============================================================================
# STOPWORDS (RU + UK)
# =============================================================================

STOPWORDS_RU: frozenset[str] = frozenset(
    {
        "и",
        "в",
        "на",
        "с",
        "по",
        "для",
        "из",
        "к",
        "у",
        "о",
        "от",
        "за",
        "при",
        "не",
        "но",
        "а",
        "же",
        "то",
        "это",
        "как",
        "что",
        "так",
        "все",
        "он",
        "она",
        "они",
        "мы",
        "вы",
        "его",
        "её",
        "их",
        "ее",
        "или",
        "если",
        "только",
        "уже",
        "ещё",
        "еще",
        "бы",
        "ли",
        "до",
        "без",
        "под",
        "над",
        "между",
        "через",
        "после",
        "перед",
        "около",
        "более",
        "менее",
        "также",
        "тоже",
        "очень",
        "может",
        "можно",
        "нужно",
        "есть",
        "был",
        "была",
        "были",
        "будет",
        "который",
        "которая",
        "которое",
        "которые",
        "этот",
        "эта",
        "эти",
        "тот",
        "та",
        "те",
        "свой",
        "своя",
        "свои",
        "наш",
        "ваш",
        "сам",
        "самый",
        "весь",
        "вся",
        "всё",
        "каждый",
        "любой",
        "другой",
        "такой",
        "какой",
        "чтобы",
        "потому",
        "поэтому",
        "когда",
        "где",
        "куда",
        "откуда",
        "почему",
        "зачем",
        "сколько",
        "кто",
        "чего",
        "чему",
        "кого",
        "кому",
        "чем",
        "кем",
        "ним",
        "ней",
        "них",
        "ему",
        "ей",
        "им",
        "вам",
        "нам",
        "себя",
        "себе",
        "собой",
        "мне",
        "меня",
        "мной",
        "тебя",
        "тебе",
        "тобой",
    }
)

STOPWORDS_UK: frozenset[str] = frozenset(
    {
        "і",
        "в",
        "на",
        "з",
        "по",
        "для",
        "із",
        "до",
        "у",
        "о",
        "від",
        "за",
        "при",
        "не",
        "але",
        "а",
        "ж",
        "то",
        "це",
        "як",
        "що",
        "так",
        "все",
        "він",
        "вона",
        "вони",
        "ми",
        "ви",
        "його",
        "її",
        "їх",
        "або",
        "якщо",
        "тільки",
        "вже",
        "ще",
        "би",
        "чи",
        "без",
        "під",
        "над",
        "між",
        "через",
        "після",
        "перед",
        "біля",
        "більше",
        "менше",
        "також",
        "теж",
        "дуже",
        "може",
        "можна",
        "потрібно",
        "є",
        "був",
        "була",
        "були",
        "буде",
        "який",
        "яка",
        "яке",
        "які",
        "цей",
        "ця",
        "ці",
        "той",
        "та",
        "ті",
        "свій",
        "своя",
        "свої",
        "наш",
        "ваш",
        "сам",
        "самий",
        "весь",
        "вся",
        "кожен",
        "будь",
        "інший",
        "такий",
        "щоб",
        "тому",
        "коли",
        "де",
        "куди",
        "звідки",
        "чому",
        "навіщо",
        "скільки",
        "хто",
        "чого",
        "кого",
        "кому",
        "чим",
        "ким",
        "ним",
        "ній",
        "них",
        "йому",
        "їй",
        "їм",
        "вам",
        "нам",
        "себе",
        "собі",
        "собою",
        "мені",
        "мене",
        "мною",
        "тебе",
        "тобі",
        "тобою",
        "й",
        "зі",
        "про",
        "щодо",
        "лише",
        "ні",
        "же",
        "всі",
    }
)


def get_stopwords(lang: str = "ru") -> frozenset[str]:
    """
    Get stopwords set for language.

    Args:
        lang: 'ru' (default) or 'uk'

    Returns:
        frozenset of stopwords
    """
    if lang == "uk":
        return STOPWORDS_UK
    return STOPWORDS_RU


# =============================================================================
# MARKDOWN CLEANING
# =============================================================================


# The first line must be a `key:`: a text may also open with a `---` rule
_FRONT_MATTER_RE = re.compile(
    r"\A\s*^---[ \t]*\r?\n(?=\w[\w -]*:).*?^---[ \t]*(?:\r?\n|\Z)", re.DOTALL | re.MULTILINE
)

# A line that opens with a bar
_TABLE_ROW_RE = re.compile(r"^[ \t]*\|.*$", re.MULTILINE)
# A table without outer bars: header, delimiter row, then the lines that hold a bar
_BARE_TABLE_RE = re.compile(
    r"^.*\|.*\n[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)+\|?[ \t\r]*(?:\n.*\|.*)*$",
    re.MULTILINE,
)


def strip_front_matter(text: str) -> str:
    """Text without the BOM and the YAML header; blank lines may precede the header."""
    return _FRONT_MATTER_RE.sub("", text.removeprefix("\ufeff"))


def _strip_tables(text: str) -> str:
    """Drop whole table rows; a bar inside an ordinary line stays."""
    return _TABLE_ROW_RE.sub(" ", _BARE_TABLE_RE.sub(" ", text))


def strip_link_destinations(text: str) -> str:
    """Replace each markdown link with its visible label."""
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)


def clean_markdown(text: str) -> str:
    """
    Remove markdown formatting for analysis (SSOT).

    This is the canonical function for cleaning markdown.
    All scripts should import from here.

    Removes:
    - YAML front matter
    - Headers markup (keeps text)
    - Links (keeps text)
    - Bold/italic
    - List markers
    - Code blocks
    - Tables (whole rows, cell text included)

    Args:
        text: Raw markdown text

    Returns:
        Clean text without markdown formatting
    """
    # Remove YAML front matter
    text = strip_front_matter(text)

    # Remove code blocks (triple backticks)
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)

    # Remove tables
    text = _strip_tables(text)

    # Remove inline code backticks but keep the code text
    text = re.sub(r"`([^`]+)`", r"\1", text)

    # Remove headers markup (keep text)
    text = re.sub(r"^#+\s+", "", text, flags=re.MULTILINE)

    # Remove links (keep text)
    text = strip_link_destinations(text)

    # Remove bold/italic
    text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)

    # Remove list markers (unordered and ordered)
    text = re.sub(r"^[-*+]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.MULTILINE)

    # Normalize whitespace
    text = re.sub(r"\s+", " ", text).strip()

    return text


def normalize_text(md: str) -> str:
    """
    Unified text normalization for word counting.

    IMPORTANT: Used by both validator and fixer for consistent metrics.

    Different from clean_markdown():
    - Also removes punctuation (for word counting)
    - Preserves apostrophes in contractions

    Removes:
    - Code blocks
    - Inline code
    - Links (keeps text)
    - Headers markup
    - Tables
    - Bold/italic
    - Punctuation (,!?;:"(){}[]<>)
    - Periods at word boundaries

    Args:
        md: Markdown text

    Returns:
        Normalized text
    """
    text = md

    # 1. Code blocks (triple ```)
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)

    # 2. Inline code (`code`)
    text = re.sub(r"`[^`]+`", " ", text)

    # 3. Links [text](url) → text
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)

    # 4. Headers (# Header → Header)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)

    # 5. Tables (whole rows)
    text = _strip_tables(text)

    # 6. Bold/italic (**bold** → bold)
    text = re.sub(r"[*_]{1,2}([^*_]+)[*_]{1,2}", r"\1", text)

    # 7. Remove punctuation (preserve apostrophes in contractions and hyphens)
    text = re.sub(r"[,!?;:\"(){}[\]<>]", "", text)
    text = re.sub(r"\.(?=\s|$)", "", text)  # Remove periods at word boundaries

    # 8. Multiple spaces → single space
    text = re.sub(r"\s+", " ", text).strip()

    return text


# =============================================================================
# HEADING EXTRACTION
# =============================================================================


def extract_h1(text: str) -> str | None:
    """
    Extract H1 heading from markdown.

    Args:
        text: Markdown text

    Returns:
        H1 text without markup, or None if not found
    """
    match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


def extract_h2s(text: str) -> list[str]:
    """
    Extract all H2 headings from markdown.

    Args:
        text: Markdown text

    Returns:
        List of H2 texts without markup
    """
    return re.findall(r"^##\s+(.+)$", text, re.MULTILINE)


def extract_intro(text: str) -> str:
    """
    Extract the opening: the text between H1 and the next heading of any level.

    Without H1 the opening starts at the beginning of the text. Table rows are not part of it.

    Args:
        text: Markdown text without the YAML header (strip_front_matter)

    Returns:
        Opening as a single string, line wraps joined
    """
    h1 = re.search(r"^#[ \t]+\S.*$", text, re.MULTILINE)
    after_h1 = text[h1.end() :] if h1 else text
    opening = re.split(r"^ {0,3}#{1,6}(?:\s|$)", after_h1, maxsplit=1, flags=re.MULTILINE)[0]
    return " ".join(_strip_tables(opening).split())


# =============================================================================
# TEXT METRICS
# =============================================================================


def count_words(text: str) -> int:
    """
    Count words in text.

    Args:
        text: Text (ideally after clean_markdown)

    Returns:
        Word count
    """
    words = text.split()
    return len(words)


def count_chars_no_spaces(text: str) -> int:
    """
    Count characters excluding whitespace.

    Args:
        text: Text to count

    Returns:
        Character count without spaces/newlines/tabs
    """
    no_spaces = text.replace(" ", "").replace("\n", "").replace("\t", "").replace("\r", "")
    return len(no_spaces)


# Cyrillic/Latin letters and digits; an apostrophe between letters keeps the word whole (UK п'ять)
_WORD_RE = re.compile(r"[а-яёїієґa-z0-9]+(?:'[а-яёїієґa-z0-9]+)*", re.IGNORECASE)
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'"})


def split_words(text: str) -> list[str]:
    """Split text into words, case kept; ’, ‘ and ʼ normalised to '."""
    return _WORD_RE.findall(text.translate(_APOSTROPHES))


def tokenize(text: str, lang: str = "ru", remove_stopwords: bool = True) -> list[str]:
    """
    Split text into words, optionally removing stopwords.

    Args:
        text: Text to tokenize
        lang: 'ru' or 'uk' for stopwords
        remove_stopwords: If True, filter out stopwords

    Returns:
        List of words (lowercase)
    """
    words = split_words(text.lower())

    if remove_stopwords:
        stopwords = get_stopwords(lang)
        words = [w for w in words if w not in stopwords and len(w) > 2]

    return words
