import argparse
import re
import sys
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import keyword_entries, read_json
from llm_keywords_pipeline.core.config import CATEGORIES_DIR
from llm_keywords_pipeline.core.project import exit_on_broken_project, get_project
from llm_keywords_pipeline.core.text import (
    _BARE_TABLE_RE,
    _TABLE_ROW_RE,
    clean_markdown,
    strip_front_matter,
)

# Blank line, or a line that opens a list item
_BLOCK_BREAK_RE = re.compile(r"\n\s*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])")


def _categories_dir(lang: str) -> Path:
    return CATEGORIES_DIR.parent / "uk" / "categories" if lang == "uk" else CATEGORIES_DIR


def _sentences(markdown: str) -> list[str]:
    """Visible sentences, table cells included.

    clean_markdown joins all lines and drops table rows: split them into blocks first.
    """
    text = strip_front_matter(markdown)
    for table_re in (_BARE_TABLE_RE, _TABLE_ROW_RE):
        text = table_re.sub(lambda m: "\n\n" + re.sub(r"[|\n]", "\n\n", m.group()) + "\n\n", text)
    text = re.sub(r"^(#+\s.*)$", r"\n\1\n", text, flags=re.MULTILINE)
    return [
        sentence
        for block in _BLOCK_BREAK_RE.split(text)
        for sentence in re.split(r"(?<=[.!?…])\s+", clean_markdown(block))
    ]


def check_category(slug: str, lang: str = "ru") -> dict:
    category_dir = _categories_dir(lang) / slug
    json_path = category_dir / "data" / f"{slug}_clean.json"
    text_path = category_dir / "content" / f"{slug}_{lang}.md"

    # Check 1: patterns that should not be in an L2 category,
    # [structure.l2_forbidden] <slug> = [regex] of <data root>/project.toml; none by default
    forbidden = get_project().l2_forbidden.get(slug, ())
    issues = []
    if forbidden and text_path.exists():
        for sentence in _sentences(text_path.read_text(encoding="utf-8")):
            for pattern in forbidden:
                if match := re.search(pattern, sentence.lower()):
                    issues.append(f"L2 Forbidden in text: '{match.group()}' matches '{pattern}'")

    if not json_path.exists():
        return {
            "slug": slug,
            "status": "ISSUES" if issues else "MISSING_JSON",
            "issues": issues,
            "l2_violation": bool(issues),
        }

    try:
        data = read_json(json_path)
    except Exception as e:
        return {
            "slug": slug,
            "status": f"ERROR: {str(e)}",
            "issues": issues,
            "l2_violation": bool(issues),
        }

    cat_type = data.get("type", "L3")  # Default to L3 if not specified
    keywords = [k["keyword"] for k in keyword_entries(data)]

    for kw in keywords:
        for pattern in forbidden:
            if re.search(pattern, kw.lower()):
                issues.append(f"L2 Forbidden: '{kw}' matches '{pattern}'")

    l2_violation = bool(issues)

    # Check 2: Empty categories
    if not keywords and cat_type != "Hub":  # Some hubs might be empty?
        issues.append("Empty category (0 keywords)")

    return {
        "slug": slug,
        "status": "OK" if not issues else "ISSUES",
        "type": cat_type,
        "kw_count": len(keywords),
        "issues": issues,
        "l2_violation": l2_violation,
    }


def main(argv: list[str] | None = None) -> None:
    argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.validate.structural",
        description="Look for the [structure] l2_forbidden patterns of project.toml in the texts "
        "and keywords of every category, RU and UK. Exit code 2: a pattern is found.",
    ).parse_args(argv)
    exit_on_broken_project()
    trees = [(lang, _categories_dir(lang)) for lang in ("ru", "uk")]
    if not any(tree.is_dir() for _, tree in trees):
        sys.exit(f"❌ Directory not found: {CATEGORIES_DIR}")

    print(f"{'CATEGORY':<35} | {'TYPE':<5} | {'COUNT':<5} | {'STATUS'}")
    print("-" * 70)

    results = []
    for lang, tree in trees:
        for d in sorted(tree.iterdir()) if tree.is_dir() else ():
            if d.is_dir():
                res = check_category(d.name, lang)
                results.append(res)

                status_color = "[OK]" if res["status"] == "OK" else "[X]"
                if res["status"] == "MISSING_JSON":
                    status_color = "[?]"

                name = d.name if lang == "ru" else f"{lang}/{d.name}"
                print(
                    f"{name:<35} | {res.get('type', '?'):<5} | {res.get('kw_count', 0):<5} | {status_color} {res['status']}"
                )

                for issue in res["issues"]:
                    print(f"   (!)  {issue}")

    print("-" * 70)
    print(f"Total Categories: {len(results)}")
    if any(res["l2_violation"] for res in results):
        sys.exit(2)


if __name__ == "__main__":
    main()
