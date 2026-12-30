"""The one place that compares keywords.

Two keywords are duplicates when their duplicate_key is equal. Two pages have the same main
keyword when their main_keyword_key is equal.
"""

import re

from llm_keywords_pipeline.core.coverage import keyword_key, normalize_text
from llm_keywords_pipeline.core.keywords import MorphAnalyzer

# Prepositions that do not tell two keywords apart. Any other one («без») stays in the key.
PREPOSITIONS = {
    "ru": ("для", "в", "на", "под", "с", "от"),
    "uk": ("для", "в", "у", "на", "під", "з", "із", "зі", "від"),
}


def _preposition_re(words: tuple[str, ...]) -> re.Pattern[str]:
    """A preposition stands before a word: «из-под», «12в» and the last «с» of a phrase are not.

    Group 1 is the letter of a vitamin («витамин с цена»), which stays.
    """
    names = "|".join(words)
    return re.compile(
        r"((?:витамин|вітамін)\w*\s+[вс](?!\w))"
        rf"|(?<![\w'])(?<![^\W\d]-)(?:{names})(?=\s+[^\w,]*\w)"
    )


_PREPOSITION_RE = {lang: _preposition_re(words) for lang, words in PREPOSITIONS.items()}

# Apostrophes normalize_text does not know, and a double quote typed as one («об"єм»)
_APOSTROPHE_RE = re.compile(r"[´‛]|(?<=[^\W\d_])[\"”“](?=[яюєї])", re.IGNORECASE)

# «3 в 1», «3-в-1», «3в1»: one number, 3/1
_RATIO_RE = re.compile(r"(?<=\d)[\s-]*[ву][\s-]*(?=\d)")

_WITHOUT_RE = re.compile(r"(?<!\w)без(?!\w)")

# A word of any alphabet (a digit may follow its letters: b12), numbers with the signs between
# them (1,5; 2×500; 1–2; 18+), a percent
_TOKEN_RE = re.compile(r"[^\W\d_][^\W_]*(?:'[^\W_]+)*|\d+(?:\s*[^\w\s%]+\s*\d+)*(?:\+(?!\w))?|%")


def _word_key(token: str, morph: MorphAnalyzer) -> str:
    """The lemma of a dictionary word, also as the end of a compound; other tokens as written."""
    # The ru dictionary holds «оптом» as an adverb apart from «опт»; buyers type both for one thing
    if token == "оптом":
        return "опт"
    # A keyword addresses nobody, but «вино» is also the uk vocative of «вина»
    parses = [p for p in morph._non_surname_parses(token) if p.is_known and "voct" not in p.tag]
    if not parses:
        # «гермомешки» is «гермо» + «мешки». Any other unknown word may be a brand, and so may one
        # with an end of three letters («Лу-мия»).
        for p in morph._non_surname_parses(token)[:1]:
            tail = p.methods_stack[0][1]
            is_known = any(t.is_known for t in morph._non_surname_parses(tail))
            if 3 < len(tail) < len(token) and token.endswith(tail) and is_known:
                return token.removesuffix(tail) + _word_key(tail, morph)
        return token
    lemma = morph._keyword_lemma(token)
    parse = next((p for p in parses if p.normal_form == lemma), parses[0])
    # «Валентина» and «банка» are words of their own, not forms of «Валентин» and «банк».
    # Not so a masculine noun: «цукерок» is nearly always the plural of «цукерка».
    for p in parses:
        if p.tag.POS == "NOUN" and "nomn" in p.tag and normalize_text(p.normal_form) == token:
            own = p.tag.grammemes & {"femn", "neut"} and parse.tag.POS != "ADJF"
            if own or "Name" in p.tag:
                return token
    # The ru dictionary files these under another word: купленный under купить, лучший under хороший
    if parse.tag.grammemes & {"COMP", "GRND"}:
        return token
    if parse.tag.grammemes & {"PRTF", "PRTS", "Supr"}:
        parse = parse.inflect({"masc", "sing", "nomn"})
        return normalize_text(parse.word)
    return normalize_text(parse.normal_form)


def spelling_key(keyword: str) -> str:
    """keyword_key that knows every apostrophe: equal for two spellings of the same words."""
    return keyword_key(_APOSTROPHE_RE.sub("'", keyword))


def duplicate_key(keyword: str, lang: str) -> tuple[str, ...]:
    """Key without case, spaces, punctuation, word order, word forms and PREPOSITIONS of lang.

    In a keyword with «без» the order stays, and so do the prepositions after it: they show
    what is excluded («без цукру, молока» is not «без цукру з молоком»).
    Use it only to compare or group keywords; write the original form out.
    """
    spelling = spelling_key(keyword)
    text = _RATIO_RE.sub("/", spelling)
    without = _WITHOUT_RE.search(text)
    end = without.start() if without else len(text)
    text = _PREPOSITION_RE[lang].sub(r"\1 ", text[:end]) + text[end:]
    tokens = [t.replace(",", ".").replace(" ", "") for t in _TOKEN_RE.findall(text)]
    morph = MorphAnalyzer(lang)
    words = [t if t[0].isdigit() else _word_key(t, morph) for t in tokens]
    if without:
        return tuple(words)
    numbers = [i for i, word in enumerate(words) if word[0].isdigit()]
    if len(numbers) > 1:
        # «5 кг 2 шт» is not «2 кг 5 шт», «10 x 20» is not «20 x 10»
        bare = []
        for i in reversed(numbers):
            if i + 1 < len(words) and words[i + 1] not in ("x", "х"):
                words[i : i + 2] = [f"{words[i]} {words[i + 1]}"]
            else:
                bare.append(words.pop(i))
        words.append(" ".join(reversed(bare)))
    return tuple(sorted(words)) or (spelling,)


def main_keyword_key(keyword: str, lang: str) -> tuple[str, ...]:
    """Key of the main keyword of a page: its words without case, order and word forms.

    «для» stays, unlike in duplicate_key: «коробки для цукерок» and «цукерки в коробках» can be
    two goods. One- and two-letter prepositions («в», «на») do not count, nor does the order,
    also with «без».
    """
    return tuple(sorted(MorphAnalyzer(lang).normalize_phrase(normalize_text(keyword))))
