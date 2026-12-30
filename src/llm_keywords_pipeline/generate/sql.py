#!/usr/bin/env python3
"""
Generate OpenCart SQL updates for category SEO content.

This module is intentionally test-first friendly:
- Pure helpers for Markdown → HTML conversion
- Safe SQL escaping
- File-based orchestration in `main()`

Writes the content of one language, `--lang ru` or `uk` (default: the only one in
[project] languages, else ru), to a file of its own.
Table and language id come from [opencart] of <data root>/project.toml: `table_prefix` and
`language_ids.<lang>`; unset stops the command.
Category ids come from `slug_to_id` of <data root>/data/opencart_mapping.json.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from html import escape, unescape
from pathlib import Path

import markdown

from llm_keywords_pipeline.core.clean_json import read_json
from llm_keywords_pipeline.core.config import PROJECT_ROOT
from llm_keywords_pipeline.core.project import (
    exit_on_broken_project,
    load_project,
    only_language,
    required,
)
from llm_keywords_pipeline.core.seo import parse_front_matter

PROJECT_DIR = PROJECT_ROOT
OUTPUT_FILES = {
    "ru": PROJECT_DIR / "content_updates.sql",
    "uk": PROJECT_DIR / "content_updates_uk.sql",
}
FIELDS = ("description", "meta_title", "meta_description", "meta_h1")
LIST_ITEM = re.compile(r"([-*+]|\d+\.) +(?=\S)")
TABLE_DIVIDER = re.compile(r"(?=.*\|)(?=.*-)[ :|-]+")
HEADING = re.compile(r"#{1,6} ")


def opencart_target(root: Path, lang: str) -> tuple[str, int]:
    """Category description table and language id of [opencart] in <root>/project.toml."""
    project = load_project(root)
    prefix = required(project.opencart_table_prefix, root, "[opencart] table_prefix")
    language_id = required(
        project.opencart_language_ids.get(lang), root, f"[opencart] language_ids.{lang}"
    )
    return f"{prefix}category_description", language_id


def load_slug_to_id(root: Path) -> dict[str, int]:
    """Category ids of <root>/data/opencart_mapping.json; a slug with an empty id is not mapped."""
    path = root / "data" / "opencart_mapping.json"

    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        """A JSON object; json.loads alone keeps the last of two equal keys."""
        counts = Counter(key for key, _ in pairs)
        if repeated := sorted(key for key, count in counts.items() if count > 1):
            raise ValueError(f"repeated: {', '.join(repeated)}")
        return dict(pairs)

    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        slug_by_id: dict[int, str] = {}
        for slug, value in data["slug_to_id"].items():
            if not value:
                continue
            if isinstance(value, float):
                raise ValueError(f"id of {slug} is not a whole number: {value}")
            category_id = int(value)
            if category_id in slug_by_id:
                raise ValueError(f"{slug_by_id[category_id]} and {slug} have one id {category_id}")
            slug_by_id[category_id] = slug
        return {slug: category_id for category_id, slug in slug_by_id.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SystemExit(
            f'{path}: cannot read {{"slug_to_id": {{"<slug>": <category_id>}}}}: {exc!r}'
        ) from exc


def escape_sql(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"')


def md_to_html(md_text: str) -> tuple[str, str]:
    # Front matter and blank lines may precede the H1
    _, _, body = parse_front_matter(md_text.lstrip())
    lines = body.splitlines()
    h1 = ""
    body_lines = lines
    if lines and lines[0].startswith("# "):
        # Python-Markdown drops every "#" at the end, also of "C#". One closing "#" of our own
        # instead of that of the text keeps the "#" of a name.
        heading = re.sub(r"\s+#+\s*$", "", lines[0])
        h1 = unescape(re.sub(r"<[^>]+>", "", markdown.markdown(f"{heading} #"))).strip()
        body_lines = lines[1:]
        while body_lines and not body_lines[0].strip():
            body_lines = body_lines[1:]

    # Python-Markdown wants a blank line before a list, a table and a list of the other kind, and
    # 4 spaces per list level. GitHub and editors do not, so the text may come without them.
    normalized_lines: list[str] = []
    levels: list[tuple[int, str]] = []  # open list levels: column of the item text, "ul" | "ol"
    in_paragraph = False  # the line above is text or a table, not a list item
    block_depth = 0  # list level of the first line after the last blank one
    body_lines = "\n".join(body_lines).expandtabs(4).split("\n")
    for line, next_line in zip(body_lines, [*body_lines[1:], ""], strict=True):
        text = line.lstrip()
        if not text:
            in_paragraph = False
            normalized_lines.append("")
            continue
        indent = len(line) - len(text)
        after_blank = not normalized_lines or not normalized_lines[-1]
        depth = sum(column <= indent for column, _ in levels)

        item = LIST_ITEM.match(text)
        if item and (
            TABLE_DIVIDER.fullmatch(text)
            or (not levels and indent > 3)
            # As in CommonMark: "2024. " at a line start inside a paragraph is not a list
            or (in_paragraph and depth == len(levels) and item[1] not in ("-", "*", "+", "1."))
        ):
            item = None
        if item:
            kind = "ol" if item[1][0].isdigit() else "ul"
            other_kind = depth < len(levels) and levels[depth][1] != kind
            # A block that starts nested would take the next item of an outer level with it
            if not after_blank and (in_paragraph or other_kind or depth < block_depth):
                normalized_lines.append("")
                after_blank = True
            if after_blank:
                block_depth = depth
            levels = [*levels[:depth], (indent + min(len(item[0]), 4), kind)]
            in_paragraph = False
            normalized_lines.append("    " * depth + text)
            continue

        starts_block = HEADING.match(text) or ("|" in text and TABLE_DIVIDER.fullmatch(next_line))
        if starts_block and not after_blank:
            normalized_lines.append("")
            after_blank = True
        if after_blank:
            levels = levels[:depth]
            block_depth = depth
        in_paragraph = in_paragraph or after_blank or not levels
        if depth:
            indent += 4 * depth - levels[depth - 1][0]
        normalized_lines.append(" " * indent + text)

    body_md = "\n".join(normalized_lines).strip() + ("\n" if normalized_lines else "")
    html = markdown.markdown(
        body_md,
        extensions=["tables", "sane_lists"],
        output_format="html",
    )
    return h1, html


@dataclass(frozen=True)
class CategoryMeta:
    title: str = ""
    description: str = ""


def _category_dir(slug: str, lang: str) -> Path:
    base = PROJECT_DIR / "uk" if lang == "uk" else PROJECT_DIR
    return base / "categories" / slug


def _read_category_md(slug: str, lang: str) -> str | None:
    path = _category_dir(slug, lang) / "content" / f"{slug}_{lang}.md"
    if not path.exists():
        return None
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SystemExit(f"{path}: {exc}") from exc


def _read_category_meta(slug: str, lang: str) -> CategoryMeta:
    meta_path = _category_dir(slug, lang) / "meta" / f"{slug}_meta.json"
    if not meta_path.exists():
        return CategoryMeta()

    try:
        data = read_json(meta_path)
    except ValueError as exc:
        raise SystemExit(f"{meta_path}: {exc}") from exc
    if not isinstance(data, dict):
        return CategoryMeta()
    # Nested {"meta": {"title", "description"}} (the shape validate.meta reads) or top-level
    # {"title", "description"}.
    meta = data["meta"] if isinstance(data.get("meta"), dict) else data
    return CategoryMeta(
        title=str(meta.get("title", "") or ""),
        description=str(meta.get("description", "") or ""),
    )


def generate_update_sql(slug: str, category_id: int, lang: str = "ru") -> str:
    table, language_id = opencart_target(PROJECT_DIR, lang)
    h1, html = md_to_html(_read_category_md(slug, lang) or "")
    if not h1 and not html:
        return f"-- {slug} (category_id: {category_id})\n-- Нет контента\n"

    meta = _read_category_meta(slug, lang)
    # OpenCart 3 keeps meta as its admin form sends it, through htmlspecialchars, and prints it
    # unescaped: a plain quote would end content="..." of the page.
    title, description = (
        escape(value, quote=False).replace('"', "&quot;")
        for value in (meta.title, meta.description)
    )
    fields = dict(zip(FIELDS, (html, title, description, h1), strict=True))
    # An empty field is left out of SET so it never blanks the store's current value.
    assignments = [
        f"    `{name}` = '{escape_sql(value)}'" for name, value in fields.items() if value
    ]

    return "\n".join(
        [
            f"-- {slug} (category_id: {category_id})",
            f"UPDATE `{table}`",
            "SET",
            ",\n".join(assignments),
            f"WHERE `category_id` = {category_id} AND `language_id` = {language_id};",
            "",
        ]
    )


def unmapped_slugs(slug_to_id: dict[str, int], lang: str) -> list[str]:
    """Categories with content to export in `lang` and no id in `slug_to_id`."""
    categories_dir = _category_dir("", lang)
    return [
        slug
        for slug in sorted(path.name for path in categories_dir.glob("*"))
        if slug not in slug_to_id and any(md_to_html(_read_category_md(slug, lang) or ""))
    ]


def _header_sql(category_count: int) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    return "\n".join(
        [
            "-- SEO Content Updates",
            f"-- Сгенерировано: {now}",
            f"-- Категорий: {category_count}",
            "",
            "SET NAMES utf8mb4;",
            "",
        ]
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.generate.sql",
        description="Write OpenCart SQL updates for category content to "
        + " or ".join(f"{path.name} ({lang})" for lang, path in OUTPUT_FILES.items())
        + ".",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    lang = parser.parse_args(argv).lang
    exit_on_broken_project()
    output_file = OUTPUT_FILES[lang]

    # Check [opencart] before writing anything, even with no category to update
    opencart_target(PROJECT_DIR, lang)
    slug_to_id = load_slug_to_id(PROJECT_DIR)
    chunks = {
        slug: generate_update_sql(slug, category_id, lang)
        for slug, category_id in slug_to_id.items()
    }
    skipped = []
    if unmapped := unmapped_slugs(slug_to_id, lang):
        skipped += [
            f"Not exported: {lang.upper()} content without an id in data/opencart_mapping.json:",
            *(f"  {slug}" for slug in unmapped),
        ]
    empty_fields = {
        slug: [name for name in FIELDS if f"\n    `{name}` = '" not in chunk]
        for slug, chunk in chunks.items()
    }
    if any(empty_fields.values()):
        skipped += [
            f"Left out of the SQL: no value in the {lang.upper()} text or meta file:",
            *(
                f"  {slug}: {'no text' if len(names) == len(FIELDS) else ', '.join(names)}"
                for slug, names in empty_fields.items()
                if names
            ),
        ]
    update_count = sum("\nUPDATE `" in chunk for chunk in chunks.values())
    if not update_count:
        raise SystemExit(
            f"No category mapped in data/opencart_mapping.json has {lang.upper()} content "
            f"({_category_dir('<slug>', lang).relative_to(PROJECT_DIR)}/content/<slug>_{lang}.md); "
            + "\n".join([f"{output_file} is not written", *skipped])
        )

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(
        "\n".join([_header_sql(update_count), *chunks.values()]).strip() + "\n", encoding="utf-8"
    )
    print(f"SQL сохранён: {output_file}")
    if skipped:
        raise SystemExit("\n".join(skipped))


if __name__ == "__main__":
    main()
