"""Numbers, Latin words, leftover markers and internal links of one page against brief.md.

Read-only. The language comes from the path of the text, as in check-seo.
"""

import argparse
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.clean_json import read_json
from llm_keywords_pipeline.core.keywords import MorphAnalyzer
from llm_keywords_pipeline.core.project import exit_on_broken_project, get_project
from llm_keywords_pipeline.core.text import (
    STOPWORDS_RU,
    STOPWORDS_UK,
    read_page,
    strip_link_destinations,
)
from llm_keywords_pipeline.core.text import read_or_exit as _read
from llm_keywords_pipeline.core.text import read_text as _read_text
from llm_keywords_pipeline.validate.seo import detect_language

_MARKER_RE = re.compile(r"\[(?:ПІДТВЕРДИТИ|ПОДТВЕРДИТЬ)\b[^\]]*\](?!\()|\{[a-z_]+\}", re.IGNORECASE)
# The address may be empty
_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(\s*<?([^)\s>]*)")
_URL_RE = re.compile(r"https?://[^\s<>()\[\]|\"'«»`*]+")
_BRIEF_ADDRESS_RE = re.compile(r"(?:https?://|(?<![\w/:.])/)[^\s<>()\[\]|\"'«»`*]*")

# Sections of brief.md that state no fact, each up to the next heading of its level or higher
_NO_FACTS_RE = re.compile(
    r"^(#+)[ \t]+(?:Bans|Заборони|Запреты|Open questions|Відкриті питання|Открытые вопросы)[ \t]*$"
    r".*?(?=^(?!\1#)#+[ \t]|\Z)",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)

_LIST_MARKER_RE = re.compile(r"^[ \t>#*-]*\d+[.)](?=[\s*])", re.MULTILINE)
_HEADING_RE = re.compile(r"^#.*$", re.MULTILINE)
_THOUSANDS_RE = re.compile(r"(?<![\w.,])\d{1,3}(?:[^\S\n]\d{3})+(?!\d)")
_LATIN = "A-Za-zÀ-ÖØ-öø-ɏ"
_LATIN_RE = re.compile(rf"[0-9]*[{_LATIN}][0-9{_LATIN}]*")
# A number and, when only spaces, one line break or emphasis part them, the word after it
_NUMBER_RE = re.compile(
    rf"(?<![^\W_])(?P<number>[0-9]++(?:[.,][0-9]++)?+)(?![0-9{_LATIN}])"
    r"(?:[*_`]*[^\S\n]*\n?[^\S\n]*[*_`]*(?P<unit>%|[^\W\d_]+(?:['’ʼ][^\W\d_]+)*))?"
)


def _read_meta(path: Path) -> dict[str, str]:
    data = read_json(path)
    tags = data["meta"]
    fields = {
        "h1": data.get("h1"),
        "title": tags.get("title"),
        "description": tags.get("description"),
    }
    for name, value in fields.items():
        if value is not None and not isinstance(value, str):
            raise TypeError(f"{name} is not a string")
    return {name: value for name, value in fields.items() if value}


def _is_function_word(word: str, morph: MorphAnalyzer) -> bool:
    """A preposition, a conjunction or a particle: «5 против 10» has no unit «против»."""
    if word in STOPWORDS_RU | STOPWORDS_UK:
        return True
    parts = {p.tag.POS for p in morph._morph.parse(word)} if morph._morph else set()
    return "PREP" in parts or ("NOUN" not in parts and not parts.isdisjoint({"CONJ", "PRCL"}))


def _numbers(text: str, morph: MorphAnalyzer) -> Iterator[tuple[str, str, str]]:
    """(as written, value, unit) of each number; the unit is "" without a word after it."""
    text = _LIST_MARKER_RE.sub("\n", text)
    # A heading ends its paragraph: the next line does not continue it
    text = _HEADING_RE.sub(lambda m: m[0] + "\n", text)
    text = _THOUSANDS_RE.sub(lambda m: re.sub(r"\s", "", m[0]), text)
    for m in _NUMBER_RE.finditer(text):
        value = m["number"].replace(",", ".")
        unit = (m["unit"] or "").lower().replace("’", "'").replace("ʼ", "'")
        if not unit or _is_function_word(unit, morph):
            yield m["number"], value, ""
        else:
            yield f"{m['number']} {m['unit']}", value, unit


class Sources:
    """What brief.md, the category folders and project.toml confirm for one language."""

    def __init__(self, brief: str, lang: str):
        project = get_project()
        brief = _NO_FACTS_RE.sub("", brief)
        self.morph = MorphAnalyzer(lang)
        self.units: dict[str, set[str]] = {}
        for _, value, unit in _numbers(brief, self.morph):
            self.units.setdefault(value, set()).add(unit)
        words = _LATIN_RE.findall(f"{brief} {project.brand} FAQ")
        self.words = {word.casefold() for word in words}
        site = project.site
        self.host = self._host(site if "//" in site else f"//{site}")
        self.addresses = {
            self._internal(address.rstrip(".,;:!?")) for address in _BRIEF_ADDRESS_RE.findall(brief)
        }
        root = config.PROJECT_ROOT / "uk" if lang == "uk" else config.PROJECT_ROOT
        self.slugs = {path.name for path in (root / "categories").glob("*/")}

    @staticmethod
    def _host(address: str) -> str:
        return urlsplit(address).netloc.lower().removeprefix("www.")

    def _internal(self, address: str) -> tuple[str, str] | None:
        """Path and query of an address on the site; None for an external one."""
        parts = urlsplit(address)
        host = self._host(address)
        # Without a host: mailto: and #anchor lead to no page, «candy» is an address on the site
        if host not in ("", self.host) or not (host or (parts.path and not parts.scheme)):
            return None
        return f"/{parts.path.lstrip('./')}".rstrip("/"), parts.query

    def _has_number(self, value: str, unit: str) -> bool:
        """The brief has the number, with the same word after it when the page has one."""
        units = self.units.get(value, set())
        return any(self.morph.same_word(unit, other) for other in units) if unit else bool(units)

    def _has_link(self, address: str) -> bool:
        internal = self._internal(address)
        return (
            internal is None
            or internal in self.addresses
            or internal[0].rsplit("/", 1)[-1] in self.slugs
        )

    def check(self, text: str) -> list[tuple[str, str]]:
        """(FAIL or WARNING, what is wrong) for a text or one meta field, each once."""
        findings = [("FAIL", f"leftover marker {m[0]}") for m in _MARKER_RE.finditer(text)]
        text = _MARKER_RE.sub(" ", text)
        links = []
        for label, address in _LINK_RE.findall(text):
            if address:
                links.append(address)
            else:
                findings.append(("WARNING", f"link «{label}» has no address"))
        text = strip_link_destinations(text)
        links += [url.rstrip(".,;:!?") for url in _URL_RE.findall(text)]
        text = _URL_RE.sub(" ", text)

        unsourced = [
            f"number «{shown}»"
            for shown, value, unit in _numbers(text, self.morph)
            if not self._has_number(value, unit)
        ]
        unsourced += [
            f"word «{word}»"
            for word in _LATIN_RE.findall(text)
            if word.casefold() not in self.words
        ]
        unsourced += [f"link {address}" for address in links if not self._has_link(address)]
        findings += [("WARNING", f"{what} has no source") for what in unsourced]
        return list(dict.fromkeys(findings))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.validate.sources",
        description="Check numbers, Latin words, markers and internal links against brief.md",
    )
    parser.add_argument("file", help="Category text (.md)")
    parser.add_argument("--meta", type=Path, help="Meta file (.json) of the same page")
    return parser


def main(argv: list[str] | None = None, footer: bool = True) -> int:
    args = build_parser().parse_args(argv)
    exit_on_broken_project()

    brief = _read(config.PROJECT_ROOT / "brief.md", _read_text)
    places = {"text": _read(args.file, read_page)}
    if args.meta:
        places.update(_read(args.meta, _read_meta))

    sources = Sources(brief, detect_language(args.file))
    levels = []
    for place, text in places.items():
        for level, what in sources.check(text):
            levels.append(level)
            print(f"{level} {place}: {what}")

    result = "FAIL" if "FAIL" in levels else "WARNING" if levels else "PASS"
    if footer:
        print(f"RESULT: {result} (FAIL {levels.count('FAIL')}, WARNING {levels.count('WARNING')})")
    return {"PASS": 0, "WARNING": 1, "FAIL": 2}[result]


if __name__ == "__main__":
    raise SystemExit(main())
