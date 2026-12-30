#!/usr/bin/env python3
"""
extract/export_uk_texts.py — Export Ukrainian category content to a single CSV.

Reads:
  - uk/categories/{slug}/data/{slug}_clean.json
  - uk/categories/{slug}/meta/{slug}_meta.json
  - uk/categories/{slug}/content/{slug}_uk.md

Writes:
  - uk/data/output/uk_category_texts.csv (by default)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Iterable
from pathlib import Path

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.clean_json import main_keyword
from llm_keywords_pipeline.core.config import PROJECT_ROOT
from llm_keywords_pipeline.core.project import exit_on_broken_project

# main() prints a sign that a CP1251 console cannot encode
_reconfigure = getattr(sys.stdout, "reconfigure", None)
if _reconfigure is not None:
    _reconfigure(encoding="utf-8")

ROOT = PROJECT_ROOT
UK_CATEGORIES_DIR = ROOT / "uk" / "categories"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").strip() + "\n"


def _slugify_l3(l3_name: str) -> str:
    from llm_keywords_pipeline.core.seo import get_mappings_for_lang, slug_for

    # The structure CSV may name categories in either language
    ru_slugs, _ = get_mappings_for_lang("ru")
    return ru_slugs.get(l3_name) or slug_for(l3_name, "uk")


def iter_slugs_from_semantics_csv(csv_path: Path) -> Iterable[str]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            phrase = (row[0] or "").strip()
            if phrase.startswith("L3:"):
                l3 = phrase.replace("L3:", "").strip()
                if l3:
                    yield _slugify_l3(l3)


def _uk_folders() -> list[str]:
    return sorted(p.name for p in UK_CATEGORIES_DIR.glob("*") if p.is_dir())


def get_slugs_in_order() -> list[str]:
    """UK folders in structure CSV order; without a structure CSV, all of them by name."""
    folders = _uk_folders()
    semantics_csv = config.SEMANTICS_CSV
    if semantics_csv is None or not semantics_csv.exists():
        return folders

    listed = dict.fromkeys(iter_slugs_from_semantics_csv(semantics_csv))
    return [slug for slug in listed if slug in folders]


def build_rows(slugs: list[str]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for slug in slugs:
        json_path = UK_CATEGORIES_DIR / slug / "data" / f"{slug}_clean.json"
        meta_path = UK_CATEGORIES_DIR / slug / "meta" / f"{slug}_meta.json"
        md_path = UK_CATEGORIES_DIR / slug / "content" / f"{slug}_uk.md"

        if not json_path.exists():
            raise SystemExit(f"Missing JSON: {json_path}")
        if not meta_path.exists():
            raise SystemExit(f"Missing meta: {meta_path}")
        if not md_path.exists():
            raise SystemExit(f"Missing content: {md_path}")

        data = _load_json(json_path)
        meta_file = _load_json(meta_path)
        meta = meta_file.get("meta") or {}
        main = main_keyword(data)

        rows.append(
            {
                "slug": slug,
                "language": (data.get("language") or "uk"),
                "category_name_uk": (data.get("category_name_uk") or data.get("name") or ""),
                "h1": (meta_file.get("h1") or ""),
                "main_keyword": (main["keyword"] if main else ""),
                "meta_title": (meta.get("title") or ""),
                "meta_description": (meta.get("description") or ""),
                "text_md": _read_text(md_path),
            }
        )
    return rows


def write_csv_file(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "slug",
        "language",
        "category_name_uk",
        "h1",
        "main_keyword",
        "meta_title",
        "meta_description",
        "text_md",
    ]

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.extract.export_uk_texts",
        description="Export UK category texts to one CSV.",
    )
    ap.add_argument(
        "--output",
        default=str(ROOT / "uk" / "data" / "output" / "uk_category_texts.csv"),
        help="Output CSV path (UTF-8).",
    )
    args = ap.parse_args(argv)
    exit_on_broken_project()

    slugs = get_slugs_in_order()
    for folder in _uk_folders():
        if folder not in slugs:
            print(f"Not in the structure CSV, not exported: {UK_CATEGORIES_DIR / folder}")
    if not slugs:
        raise SystemExit(f"No categories to export in: {UK_CATEGORIES_DIR}")

    rows = build_rows(slugs)
    write_csv_file(Path(args.output), rows)
    print(f"✅ Wrote {len(rows)} rows: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
