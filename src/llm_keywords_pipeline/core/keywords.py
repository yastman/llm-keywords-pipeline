"""
core/keywords.py — Unified Keyword Matching with Russian/Ukrainian Morphology

Единый модуль для:
- Лемматизации (pymorphy3)
- Поиска ключевых слов с учётом падежей
- Проверки coverage
- Генерации всех форм слова

Usage:
    from llm_keywords_pipeline.core.keywords import KeywordMatcher, CoverageChecker

    matcher = KeywordMatcher(lang='ru')
    found, form = matcher.find_in_text("щётка для мытья", text)
    # found=True, form="щётку для мытья"

    checker = CoverageChecker(lang='ru')
    result = checker.check(keywords, text)
    # {found: [...], missing: [...], coverage: 85.0}
"""

from __future__ import annotations

import re
import warnings
from functools import lru_cache

from llm_keywords_pipeline.core.config import get_adaptive_coverage_target
from llm_keywords_pipeline.core.text import (
    _APOSTROPHES,
    STOPWORDS_RU,
    STOPWORDS_UK,
    strip_link_destinations,
)

# =============================================================================
# Tokens
# =============================================================================

# A Cyrillic word (an apostrophe between letters keeps м'який whole), a decimal number,
# or a Latin/digit run (5w30)
_TOKEN_RE = re.compile(r"[а-яёїієґ]+(?:'[а-яёїієґ]+)*|[0-9]+[.,][0-9]+|[a-z0-9]+")
_NUMBER_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?")

# Ignored by the matcher; every other short token (кг, шт, л, ач) is significant
_FUNCTION_WORDS = frozenset(w for w in STOPWORDS_RU | STOPWORDS_UK if len(w) <= 2) | {
    *("во", "да", "ко", "ни", "об", "со"),
    *("бо", "зі", "зо", "й", "ні"),
}


def keyword_tokens(text: str) -> list[str]:
    """
    Lowercase tokens of a keyword or a text, in order; a markdown link gives its label only.

    "Крем-мыло 1,5 л, 5W30" → ["крем", "мыло", "1.5", "л", "5w30"]
    """
    visible = strip_link_destinations(text)
    tokens = _TOKEN_RE.findall(visible.lower().translate(_APOSTROPHES))
    return [t.replace(",", ".") for t in tokens]


def _is_literal(token: str) -> bool:
    """Tokens of 1-2 characters (кг, шт, л) are compared as written, not by lemma."""
    return len(token) <= 2


def significant_tokens(text: str) -> list[str]:
    """keyword_tokens without the short function words."""
    return [t for t in keyword_tokens(text) if t not in _FUNCTION_WORDS]


# =============================================================================
# Morphology Backend
# =============================================================================


class MorphAnalyzer:
    """
    Singleton морфологический анализатор.

    Uses pymorphy3. Without pymorphy3 or its dictionary for `lang` it warns once and
    falls back to the Russian Snowball stemmer (RU-only).
    """

    _instances: dict[str, MorphAnalyzer] = {}

    def __new__(cls, lang: str = "ru"):
        if lang not in cls._instances:
            instance = super().__new__(cls)
            instance._init_analyzer(lang)
            cls._instances[lang] = instance
        return cls._instances[lang]

    def _init_analyzer(self, lang: str) -> None:
        self.lang = lang
        self._morph = None
        self._stemmer = None
        self._use_pymorphy = False

        try:
            import pymorphy3
        except ImportError:
            missing = "pymorphy3"
        else:
            try:
                self._morph = pymorphy3.MorphAnalyzer(lang=lang)
                self._use_pymorphy = True
                return
            except ValueError:
                missing = f"pymorphy3-dicts-{lang}"

        try:
            from snowballstemmer import stemmer

            self._stemmer = stemmer("russian")
            fallback = "the Russian Snowball stemmer"
        except ImportError:
            fallback = "suffix stripping"
        message = (
            f"MorphAnalyzer({lang!r}): {missing} is not installed, falling back to {fallback}; "
            "run `uv sync` to get real lemmas."
        )
        if lang != "ru":
            message += f" The fallback is RU-only, so {lang!r} lemmas will be wrong."
        warnings.warn(message, RuntimeWarning, stacklevel=3)

    # Forms whose first pymorphy3 parse is the wrong word. The uk dictionary has no parse
    # scores, so a rule like "prefer the verb parse" also flips душу/чаю/подію (437 uk words),
    # and "prefer the noun parse" flips беру/варив/загине (361 uk words).
    _LEMMA_OVERRIDE: dict[str, dict[str, str]] = {
        "ru": {"см": "см"},  # centimetres, not «см.» (смотри)
        "uk": {
            "діти": "дитина",  # not the verb діти (to put)
            "солей": "сіль",  # not солея, a part of a church
            "куплю": "купити",  # not the noun купля: buy keys «куплю X» match «купити X»
            # The verb comes first, but a text nearly always means the noun
            "води": "вода",
            "корми": "корм",
            "пудри": "пудра",
            "смоли": "смола",
            "трави": "трава",
            "плоди": "плід",
            "сліди": "слід",
            "іскри": "іскра",
            "гори": "гора",
            "газони": "газон",
            "газону": "газон",
            "холоди": "холод",
            "дроби": "дріб",
            "топи": "топ",
            "війни": "війна",
            "війну": "війна",
            "нарости": "наріст",
            "бомби": "бомба",
            "бурю": "буря",
            "цвілю": "цвіля",
            "кореню": "корінь",
            "щавлю": "щавель",
            "морю": "море",
            "киснем": "кисень",
            "приросту": "приріст",
            "зросту": "зріст",
            "крила": "крило",
            "крило": "крило",
            "правила": "правило",
            "правило": "правило",
            "чорнила": "чорнило",
            "чорнило": "чорнило",
            "білила": "білило",
            "білило": "білило",
            "гасла": "гасло",
            "гасло": "гасло",
            "жирів": "жир",
            "животів": "живіт",
            "променів": "промінь",
            "звірів": "звір",
            "брів": "брова",
            "пух": "пух",
            "вивіз": "вивіз",
            "оберіг": "оберіг",
            "зародиш": "зародиш",
        },
    }

    @lru_cache(maxsize=10000)  # noqa: B019 - singleton, no memory leak
    def get_lemma(self, word: str) -> str:
        """
        Получить лемму (начальную форму) слова, фильтруя surname parses.

        щётки → щётка
        машинки → машинка
        грязеуловителем → грязеуловитель
        губка → губка (not губко - surname)
        """
        word_lower = word.lower()

        override = self._LEMMA_OVERRIDE.get(self.lang, {}).get(word_lower)
        if override:
            return override

        if self._use_pymorphy and self._morph:
            parses = self._morph.parse(word_lower)
            if parses:
                # Filter out surname (Surn) parses - they give false lemmas
                # e.g., "губка" parsed as surname "Губко" instead of noun "губка"
                non_surname = [p for p in parses if "Surn" not in p.tag]

                if non_surname:
                    return self._common_parse(word_lower, non_surname).normal_form

                # Fallback if all parses are surnames
                return parses[0].normal_form

        if self._stemmer:
            return self._stemmer.stemWord(word_lower)

        # Last resort: strip 2 chars
        if len(word_lower) > 4:
            return word_lower[:-2]
        return word_lower

    def _common_parse(self, word: str, parses: list):
        """The first parse, unless it is a rare noun and the word is also a common one."""
        first = parses[0]
        if "Name" in first.tag:
            # солі is сіль, not the name Сол
            for p in parses:
                is_common_noun = p.tag.POS == "NOUN" and not p.tag.grammemes & self._PROPER_NOUN
                if is_common_noun and p.score >= first.score:
                    first = p
                    break
        if first.tag.POS != "NOUN":
            return first
        for p in parses:
            if p.tag.POS != "ADJF":
                continue
            if self.lang == "uk" and word.endswith(("ові", "еві")):
                # паперові is паперовий, not the dative of папір; a possessive (братів) is rarer
                # than the dative братові
                if p.normal_form.endswith("ий"):
                    return p
            # спальные is спальный, not the room спальная: the noun has only forms of the adjective.
            # Not so a ru neuter: мороженое and пирожное are goods.
            elif (self.lang == "uk" or "femn" in first.tag) and (
                {f.word for f in first.lexeme} <= {f.word for f in p.lexeme}
            ):
                return p
        return first

    @lru_cache(maxsize=1000)  # noqa: B019 - singleton, no memory leak
    def get_all_forms(self, word: str) -> frozenset[str]:
        """
        Получить все формы слова (падежи, числа).

        щётка → frozenset({'щётка', 'щётки', 'щётке', 'щётку', 'щёткой', ...})
        """
        if not self._use_pymorphy or not self._morph:
            return frozenset({word.lower()})

        word_lower = word.lower()
        parsed = self._morph.parse(word_lower)
        if not parsed:
            return frozenset({word_lower})

        forms = set()
        for p in parsed[:1]:  # Take first parse (most likely)
            for form in p.lexeme:
                forms.add(form.word)

        return frozenset(forms)

    def _non_surname_parses(self, word: str) -> list:
        """All pymorphy3 parses of the word except surnames; empty without pymorphy3."""
        if not self._use_pymorphy or not self._morph:
            return []
        return [p for p in self._morph.parse(word) if "Surn" not in p.tag]

    # A keyword is a product name: when its first parse is one of these and a common noun has
    # the same score, the noun is meant (ковров is ковёр, not ковровый or the town Ковров)
    _NOUN_PREFERRED_OVER = frozenset({"ADJS", "VERB"})
    _PROPER_NOUN = frozenset({"Name", "Geox"})

    @lru_cache(maxsize=1000)  # noqa: B019 - singleton, no memory leak
    def _keyword_lemma(self, word: str) -> str:
        """The one lemma of a keyword token: get_lemma, or the common noun of an equal score."""
        parses = self._non_surname_parses(word)
        if parses:
            first = parses[0]
            if first.tag.grammemes & self._NOUN_PREFERRED_OVER:
                for p in parses:
                    is_common_noun = p.tag.POS == "NOUN" and not p.tag.grammemes & self._PROPER_NOUN
                    if is_common_noun and p.score >= first.score:
                        return p.normal_form
        return self.get_lemma(word)

    @lru_cache(maxsize=10000)  # noqa: B019 - singleton, no memory leak
    def _text_lemmas(self, word: str) -> frozenset[str]:
        """Every lemma a text token can have."""
        return frozenset(
            {self.get_lemma(word), *(p.normal_form for p in self._non_surname_parses(word))}
        )

    def same_word(self, keyword_token: str, text_token: str) -> bool:
        """
        The only rule for "a text token is the keyword token"; the two sides are not equal.

        The keyword has one lemma, a text token has all of its lemmas: «мыло» is not in
        «мыть руки», «торт» is in «тортов» (тортовый or торт).
        """
        if keyword_token == text_token:
            return True
        if _is_literal(keyword_token) or _is_literal(text_token):
            return False
        return self._keyword_lemma(keyword_token) in self._text_lemmas(
            text_token
        ) or text_token in self.get_all_forms(keyword_token)

    def normalize_phrase(self, phrase: str) -> list[str]:
        """
        Лемматизировать фразу (каждое значимое слово).

        "щётки для мытья машины" → ["щётка", "для", "мытьё", "машина"]
        """
        return [t if _is_literal(t) else self.get_lemma(t) for t in significant_tokens(phrase)]

    # Fallback plural dictionaries for words pymorphy can't inflect
    _PLURAL_FALLBACK_RU: dict[str, str] = {
        "набор": "наборы",
        "губка": "губки",
        "ведро": "вёдра",
        "средство": "средства",
    }

    _PLURAL_FALLBACK_UK: dict[str, str] = {
        "набір": "набори",
        "губка": "губки",
        "відро": "відра",
        "засіб": "засоби",
        "віск": "воски",
        "круг": "круги",
        "машинка": "машинки",
        "щітка": "щітки",
        "рукавичка": "рукавички",
        "ганчірка": "ганчірки",
        "ємність": "ємності",
        "пензель": "пензлі",
    }

    @lru_cache(maxsize=1000)  # noqa: B019 - singleton, no memory leak
    def to_plural(self, word: str) -> str:
        """
        Convert word to plural nominative case.

        очиститель → очистители
        губка → губки
        набір → набори

        Returns original word if conversion fails.
        """
        word_lower = word.lower()

        # Check fallback dictionary first
        fallback = self._PLURAL_FALLBACK_UK if self.lang == "uk" else self._PLURAL_FALLBACK_RU
        if word_lower in fallback:
            result = fallback[word_lower]
            if word[0].isupper():
                return result.capitalize()
            return result

        # Try pymorphy inflection
        if self._use_pymorphy and self._morph:
            parsed = self._morph.parse(word_lower)
            if parsed:
                non_surname = [p for p in parsed if "Surn" not in p.tag]
                p = non_surname[0] if non_surname else parsed[0]

                try:
                    plural = p.inflect({"plur", "nomn"})
                    if plural:
                        result = plural.word
                        if word[0].isupper():
                            return result.capitalize()
                        return result
                except Exception:
                    pass

        return word

    def phrase_to_plural(self, phrase: str) -> str:
        """
        Convert phrase to plural (adjective + noun patterns).

        "очиститель дисков" → "Очистители дисков"
        "губка для авто" → "Губки для авто"
        "шерстяний круг для полірування" → "Шерстяні круги для полірування"
        """
        words = phrase.split()
        if not words:
            return phrase

        # Convert first word to plural
        first_word = words[0]
        plural_first = self.to_plural(first_word)

        # Capitalize first word
        if plural_first:
            plural_first = plural_first.capitalize()

        if len(words) == 1:
            return plural_first

        # Check if second word is a noun that should also be pluralized
        # Pattern: ADJ + NOUN (e.g., "шерстяний круг", "поліровальний круг")
        second_word = words[1]
        result_words = [plural_first]

        if self._use_pymorphy and self._morph:
            parsed_first = self._morph.parse(first_word.lower())
            parsed_second = self._morph.parse(second_word.lower())

            first_is_adj = parsed_first and any("ADJF" in str(p.tag) for p in parsed_first[:2])
            second_is_noun = parsed_second and any("NOUN" in str(p.tag) for p in parsed_second[:2])

            if first_is_adj and second_is_noun:
                # Both adjective and noun should be plural
                result_words.append(self.to_plural(second_word))
                result_words.extend(words[2:])
                return " ".join(result_words)

        # Default: only first word plural
        return " ".join([plural_first] + words[1:])

    @property
    def backend(self) -> str:
        """Return which backend is being used."""
        if self._use_pymorphy:
            return "pymorphy"
        elif self._stemmer:
            return "snowball"
        return "fallback"


# =============================================================================
# Keyword Matcher
# =============================================================================


class KeywordMatcher:
    """
    Поиск ключевых слов в тексте с учётом морфологии.
    """

    def __init__(self, lang: str = "ru"):
        self.lang = lang
        self.morph = MorphAnalyzer(lang)

    # Other tokens allowed between two neighbouring keyword tokens
    MAX_GAP = 2

    def match_exact(self, keyword: str, text: str) -> bool:
        """Точное вхождение: все токены keyword подряд, без лемм (case-insensitive)."""
        kw = keyword_tokens(keyword)
        tokens = keyword_tokens(text)
        n = len(kw)
        return n > 0 and any(tokens[i : i + n] == kw for i in range(len(tokens) - n + 1))

    def match_lemma(self, keyword: str, text: str) -> tuple[bool, str | None]:
        """
        Поиск по леммам — основной метод.

        Every significant keyword token has its own place in the text, in any order, with at
        most MAX_GAP other tokens between neighbours; a number and its unit («1 кг») stay together.

        Returns:
            (found: bool, matched_form: str | None)

        Example:
            match_lemma("щётка для мытья", "используйте щётку для мытья")
            → (True, "щётку для мытья")
        """
        kw = significant_tokens(keyword)
        if not kw:
            return (False, None)
        if self.match_exact(keyword, text):
            return (True, keyword)

        all_tokens = keyword_tokens(text)
        positions = [i for i, t in enumerate(all_tokens) if t not in _FUNCTION_WORDS]
        tokens = [all_tokens[i] for i in positions]

        parts = self._split_parts(kw)
        for start in range(len(tokens)):
            end = self._match_parts(parts, tokens, range(start, start + 1))
            if end is not None:
                return (True, " ".join(all_tokens[positions[start] : positions[end - 1] + 1]))

        return (False, None)

    @staticmethod
    def _split_parts(kw: list[str]) -> list[list[str]]:
        """Parts free to change places: a number with a 1-2 letter unit after it, or a single token."""
        parts: list[list[str]] = []
        for token in kw:
            after_number = parts and _NUMBER_RE.fullmatch(parts[-1][-1])
            if after_number and _is_literal(token) and token.isalpha():
                parts[-1].append(token)
            else:
                parts.append([token])
        return parts

    def _in_row_at(self, part: list[str], tokens: list[str], pos: int) -> bool:
        """True if the tokens of part stand in a row in tokens from pos."""
        window = tokens[pos : pos + len(part)]
        return len(window) == len(part) and all(map(self.morph.same_word, part, window))

    def _match_parts(self, parts: list[list[str]], tokens: list[str], starts: range) -> int | None:
        """Position after the last part when the parts stand in tokens, the first in starts."""
        for start in starts:
            for n, part in enumerate(parts):
                if not self._in_row_at(part, tokens, start):
                    continue
                end = start + len(part)
                rest = parts[:n] + parts[n + 1 :]
                if rest:
                    end = self._match_parts(rest, tokens, range(end, end + self.MAX_GAP + 1))
                if end is not None:
                    return end
        return None

    def count_in_row(self, keyword: str, text: str) -> int:
        """Occurrences of the significant keyword tokens in a row (inflected forms count)."""
        kw = significant_tokens(keyword)
        tokens = significant_tokens(text)
        if not kw:
            return 0
        return sum(self._in_row_at(kw, tokens, i) for i in range(len(tokens)))

    def find_in_text(self, keyword: str, text: str) -> tuple[bool, str | None]:
        """
        Unified method: find keyword in text.

        Returns (found, matched_form).
        """
        return self.match_lemma(keyword, text)


# =============================================================================
# Coverage Checker
# =============================================================================


class CoverageChecker:
    """
    Проверка покрытия ключевых слов в тексте.
    """

    def __init__(self, lang: str = "ru"):
        self.lang = lang
        self.matcher = KeywordMatcher(lang)

    def check(self, keywords: list[str], text: str, use_lemma: bool = True) -> dict:
        """
        Check keyword coverage in text.

        Returns:
            {
                "total": int,
                "found": int,
                "coverage_percent": float,
                "target": int,
                "passed": bool,
                "found_keywords": [{"keyword": str, "form": str}, ...],
                "missing_keywords": [str, ...]
            }
        """
        target = get_adaptive_coverage_target(len(keywords))
        if not keywords:
            return {
                "total": 0,
                "found": 0,
                "coverage_percent": 100.0,
                "target": target,
                "passed": True,
                "found_keywords": [],
                "missing_keywords": [],
            }

        found_keywords = []
        missing_keywords = []

        for kw in keywords:
            if use_lemma:
                matched, form = self.matcher.find_in_text(kw, text)
            else:
                matched = self.matcher.match_exact(kw, text)
                form = kw if matched else None

            if matched:
                found_keywords.append({"keyword": kw, "form": form})
            else:
                missing_keywords.append(kw)

        total = len(keywords)
        found = len(found_keywords)
        coverage = (found / total) * 100

        return {
            "total": total,
            "found": found,
            "coverage_percent": round(coverage, 1),
            "target": target,
            "passed": coverage >= target,
            "found_keywords": found_keywords,
            "missing_keywords": missing_keywords,
        }


# =============================================================================
# Backward-Compatible Functions
# =============================================================================


def keyword_matches_text(keyword: str, text: str, lang: str = "ru") -> bool:
    """
    Backward-compatible function.
    """
    matcher = KeywordMatcher(lang)
    found, _ = matcher.find_in_text(keyword, text)
    return found
