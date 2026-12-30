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
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import markdown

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
    try:
        slug_to_id = json.loads(path.read_text(encoding="utf-8"))["slug_to_id"]
        return {slug: int(category_id) for slug, category_id in slug_to_id.items() if category_id}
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


def _category_dir(slug: str, lang: str) -> Path:
    base = PROJECT_DIR / "uk" if lang == "uk" else PROJECT_DIR
    return base / "categories" / slug


def _read_category_md(slug: str, lang: str) -> str | None:
    path = _category_dir(slug, lang) / "content" / f"{slug}_{lang}.md"
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def _read_category_meta(slug: str, lang: str) -> CategoryMeta:
    meta_path = _category_dir(slug, lang) / "meta" / f"{slug}_meta.json"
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


def generate_update_sql(slug: str, category_id: int, lang: str = "ru") -> str:
    table, language_id = opencart_target(PROJECT_DIR, lang)
    h1, html = md_to_html(_read_category_md(slug, lang) or "")
    if not h1 and not html:
        return f"-- {slug} (category_id: {category_id})\n-- Нет контента\n"

    meta = _read_category_meta(slug, lang)
    fields = {
        "description": html,
        "meta_title": meta.title,
        "meta_description": meta.description,
        "meta_h1": h1,
    }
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
    chunks = [
        generate_update_sql(slug, category_id, lang) for slug, category_id in slug_to_id.items()
    ]
    unmapped = unmapped_slugs(slug_to_id, lang)
    unmapped_report = "\n".join(
        [
            f"Not exported: {lang.upper()} content without an id in data/opencart_mapping.json:",
            *(f"  {slug}" for slug in unmapped),
        ]
    )
    update_count = sum("\nUPDATE `" in chunk for chunk in chunks)
    if not update_count:
        raise SystemExit(
            f"No category mapped in data/opencart_mapping.json has {lang.upper()} content "
            f"({_category_dir('<slug>', lang).relative_to(PROJECT_DIR)}/content/<slug>_{lang}.md); "
            f"{output_file} is not written" + (f"\n{unmapped_report}" if unmapped else "")
        )

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(
        "\n".join([_header_sql(update_count), *chunks]).strip() + "\n", encoding="utf-8"
    )
    print(f"SQL сохранён: {output_file}")
    if unmapped:
        raise SystemExit(unmapped_report)


if __name__ == "__main__":
    main()
