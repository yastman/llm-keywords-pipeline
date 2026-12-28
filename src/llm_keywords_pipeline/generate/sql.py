#!/usr/bin/env python3
"""
Generate OpenCart SQL updates for category SEO content.

This module is intentionally test-first friendly:
- Pure helpers for Markdown → HTML conversion
- Safe SQL escaping
- File-based orchestration in `main()`

Writes RU content (`{slug}_ru.md`). Table and language id come from [opencart] of
<data root>/project.toml: `table_prefix` and `language_ids.ru`; unset stops the command.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import markdown

from llm_keywords_pipeline.core.config import PROJECT_ROOT
from llm_keywords_pipeline.core.project import load_project, required

PROJECT_DIR = PROJECT_ROOT
OUTPUT_FILE = PROJECT_DIR / "content_updates.sql"

# Can be overridden in tests/usage.
CATEGORY_MAP: dict[str, int] = {}


def opencart_target(root: Path, lang: str) -> tuple[str, int]:
    """Category description table and language id of [opencart] in <root>/project.toml."""
    project = load_project(root)
    prefix = required(project.opencart_table_prefix, root, "[opencart] table_prefix")
    language_id = required(
        project.opencart_language_ids.get(lang), root, f"[opencart] language_ids.{lang}"
    )
    return f"{prefix}category_description", language_id


def escape_sql(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"')


def md_to_html(md_text: str) -> tuple[str, str]:
    lines = md_text.splitlines()
    h1 = ""
    body_lines = lines
    if lines and lines[0].startswith("# "):
        h1 = lines[0][2:].strip()
        body_lines = lines[1:]
        while body_lines and not body_lines[0].strip():
            body_lines = body_lines[1:]

    # Python-Markdown tends to merge mixed UL/OL blocks unless separated.
    # For our project we want UL and OL to be independent blocks even if the
    # author writes them without blank lines.
    normalized_lines: list[str] = []
    prev_list_kind: str | None = None  # "ul" | "ol" | None
    for line in body_lines:
        stripped = line.lstrip()
        list_kind: str | None = None
        if stripped.startswith(("- ", "* ")):
            list_kind = "ul"
        else:
            dot = stripped.find(". ")
            if dot > 0 and stripped[:dot].isdigit():
                list_kind = "ol"

        if list_kind and prev_list_kind and list_kind != prev_list_kind:
            normalized_lines.append("")

        if list_kind:
            prev_list_kind = list_kind
        elif stripped:
            prev_list_kind = None

        normalized_lines.append(line)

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


def _read_category_md(slug: str) -> str | None:
    path = PROJECT_DIR / "categories" / slug / "content" / f"{slug}_ru.md"
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def _read_category_meta(slug: str) -> CategoryMeta:
    meta_path = PROJECT_DIR / "categories" / slug / "meta" / f"{slug}_meta.json"
    if not meta_path.exists():
        return CategoryMeta()

    data = json.loads(meta_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return CategoryMeta()
    # Nested {"meta": {"title", "description"}} (the shape validate.meta reads) or top-level
    # {"title", "description"}.
    meta = data["meta"] if isinstance(data.get("meta"), dict) else data
    return CategoryMeta(
        title=str(meta.get("title", "") or ""),
        description=str(meta.get("description", "") or ""),
    )


def generate_update_sql(slug: str, category_id: int) -> str:
    table, language_id = opencart_target(PROJECT_DIR, "ru")
    md_text = _read_category_md(slug)
    if not md_text:
        return f"-- {slug} (category_id: {category_id})\n-- Нет контента\n"

    h1, html = md_to_html(md_text)
    meta = _read_category_meta(slug)

    html_sql = escape_sql(html)
    h1_sql = escape_sql(h1)

    # Empty meta is left out of SET so it never blanks the store's current value.
    meta_lines = []
    if meta.title:
        meta_lines.append(f"    `meta_title` = '{escape_sql(meta.title)}',")
    if meta.description:
        meta_lines.append(f"    `meta_description` = '{escape_sql(meta.description)}',")

    return "\n".join(
        [
            f"-- {slug} (category_id: {category_id})",
            f"UPDATE `{table}`",
            "SET",
            f"    `description` = '{html_sql}',",
            *meta_lines,
            f"    `meta_h1` = '{h1_sql}'",
            f"WHERE `category_id` = {category_id} AND `language_id` = {language_id};",
            "",
        ]
    )


def _header_sql() -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    return "\n".join(
        [
            "-- SEO Content Updates",
            f"-- Сгенерировано: {now}",
            f"-- Категорий: {len(CATEGORY_MAP)}",
            "",
            "SET NAMES utf8mb4;",
            "",
        ]
    )


def main(argv: list[str] | None = None) -> None:
    argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.generate.sql",
        description=f"Write OpenCart SQL updates for RU category content to {OUTPUT_FILE.name}.",
        allow_abbrev=False,
    ).parse_args(argv)

    # Check [opencart] before writing anything, even with no category to update
    opencart_target(PROJECT_DIR, "ru")
    chunks: list[str] = [_header_sql()]
    for slug, category_id in CATEGORY_MAP.items():
        chunks.append(generate_update_sql(slug, category_id))

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text("\n".join(chunks).strip() + "\n", encoding="utf-8")
    print(f"SQL сохранён: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
