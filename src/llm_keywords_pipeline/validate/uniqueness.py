"""Duplicates between the categories of the data root: keywords, meta and texts.

RU and UK are checked apart and never compared with each other. Read-only.
"""

import argparse
from collections.abc import Callable
from itertools import combinations
from pathlib import Path
from typing import Any

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.clean_json import (
    keyword_entries,
    main_keyword,
    read_clean_json,
    read_json,
)
from llm_keywords_pipeline.core.coverage import keyword_key
from llm_keywords_pipeline.core.duplicate_key import duplicate_key, main_keyword_key
from llm_keywords_pipeline.core.keywords import keyword_tokens
from llm_keywords_pipeline.core.project import exit_on_broken_project
from llm_keywords_pipeline.core.text import read_or_exit, read_text, strip_front_matter

SHINGLE_WORDS = 3
PARTS = ("keywords", "meta", "text")


def _read(path: Path, parse: Callable[[Path], dict | set]) -> Any:
    """read_or_exit, {} without the file."""
    return read_or_exit(path, parse) if path.exists() else {}


def load_category(category: Path, lang: str) -> dict[str, Any]:
    """What the category has to compare; a missing file leaves its part empty.

    "cleared" is the path of a _clean.json with no keywords, else None.
    """
    slug = category.name
    clean = category / "data" / f"{slug}_clean.json"

    def keywords(path: Path) -> dict:
        data = read_clean_json(path)
        spellings = {
            duplicate_key(kw["keyword"], lang): kw["keyword"] for kw in keyword_entries(data)
        }
        main_key = main_words = None
        if main := main_keyword(data):
            main_key = duplicate_key(main["keyword"], lang)
            spellings[main_key] = main["keyword"]
            main_words = main_keyword_key(main["keyword"], lang)
        return spellings and {"main": main_key, "main_words": main_words, "all": spellings}

    def meta(path: Path) -> dict:
        data = read_json(path)
        tags = data.get("meta", {})
        fields = {
            "h1": data.get("h1"),
            "title": tags.get("title"),
            "description": tags.get("description"),
        }
        keys = {name: keyword_key(value) for name, value in fields.items() if value is not None}
        return {name: (key, fields[name]) for name, key in keys.items() if key}

    def shingles(path: Path) -> set:
        words = keyword_tokens(strip_front_matter(read_text(path)))
        return set(zip(*(words[i:] for i in range(SHINGLE_WORDS)), strict=False))

    found = _read(clean, keywords)
    return {
        "slug": slug,
        "cleared": clean if clean.exists() and not found else None,
        "keywords": found,
        "meta": _read(category / "meta" / f"{slug}_meta.json", meta),
        "text": _read(category / "content" / f"{slug}_{lang}.md", shingles),
    }


def compare(a: dict[str, Any], b: dict[str, Any]) -> list[tuple[str, str]]:
    """(FAIL or WARNING, what is the same) for two categories of one language."""
    findings = []
    if a["keywords"] and b["keywords"]:
        keywords_a, keywords_b = a["keywords"]["all"], b["keywords"]["all"]
        main_a, main_b = a["keywords"]["main"], b["keywords"]["main"]
        reported = None
        if main_a and a["keywords"]["main_words"] == b["keywords"]["main_words"]:
            findings.append(
                ("FAIL", f"main keyword «{keywords_a[main_a]}» = «{keywords_b[main_b]}»")
            )
            reported = main_a
        for key in keywords_a:
            if key in keywords_b and key != reported:
                findings.append(("WARNING", f"keyword «{keywords_a[key]}» = «{keywords_b[key]}»"))
    for field, (key, value) in a["meta"].items():
        if field in b["meta"] and key == b["meta"][field][0]:
            findings.append(("FAIL", f"{field} «{value}»"))
    if a["text"] and b["text"]:
        shared = len(a["text"] & b["text"])
        overlap = 100 * shared / min(len(a["text"]), len(b["text"]))
        if overlap >= config.QUALITY_THRESHOLDS["text_overlap_max"]:
            findings.append(("WARNING", f"text, {overlap:.0f}% overlap"))
    return findings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.validate.uniqueness",
        description="Find the same keywords, meta and texts in different categories",
    )
    parser.add_argument("--lang", choices=["ru", "uk"], help="Language: ru or uk (default: both)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    exit_on_broken_project()

    dirs = {
        "ru": config.PROJECT_ROOT / "categories",
        "uk": config.PROJECT_ROOT / "uk" / "categories",
    }
    if args.lang:
        dirs = {args.lang: dirs[args.lang]}
    categories = {
        lang: [load_category(path, lang) for path in sorted(root.glob("*/"))]
        for lang, root in dirs.items()
    }
    if cleared := [c["cleared"] for items in categories.values() for c in items if c["cleared"]]:
        for path in cleared:
            print(f"❌ {path}: no keywords")
        return 2
    if not any(c[part] for items in categories.values() for c in items for part in PARTS):
        what = "keywords, meta or texts" if any(categories.values()) else "categories"
        print(f"❌ No {what} in {', '.join(map(str, dirs.values()))}")
        return 2

    levels = []
    for lang, items in categories.items():
        parts = ", ".join(f"{part} {sum(bool(c[part]) for c in items)}" for part in PARTS)
        print(f"{lang}: {len(items)} categories compared ({parts})")
        for a, b in combinations(items, 2):
            for level, what in compare(a, b):
                levels.append(level)
                print(f"{level} [{lang}] {a['slug']} / {b['slug']}: same {what}")

    result = "FAIL" if "FAIL" in levels else "WARNING" if levels else "PASS"
    print(f"RESULT: {result} (FAIL {levels.count('FAIL')}, WARNING {levels.count('WARNING')})")
    return {"PASS": 0, "WARNING": 1, "FAIL": 2}[result]


if __name__ == "__main__":
    raise SystemExit(main())
