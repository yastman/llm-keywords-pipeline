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
import sys
from collections.abc import Iterable
from pathlib import Path

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.clean_json import main_keyword, read_json
from llm_keywords_pipeline.core.config import PROJECT_ROOT
from llm_keywords_pipeline.core.project import exit_on_broken_project

# main() prints a sign that a CP1251 console cannot encode
_reconfigure = getattr(sys.stdout, "reconfigure", None)
if _reconfigure is not None:
    _reconfigure(encoding="utf-8")

ROOT = PROJECT_ROOT
UK_CATEGORIES_DIR = ROOT / "uk" / "categories"


def _load_json(path: Path) -> dict:
    try:
        data = read_json(path)
    except ValueError as exc:
        raise SystemExit(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: must hold a JSON object")
    return data


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig").strip() + "\n"
    except UnicodeDecodeError as exc:
        raise SystemExit(f"{path}: {exc}") from exc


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
    """Slugs of the structure CSV, with a folder or not; without the CSV, UK folders by name."""
    semantics_csv = config.SEMANTICS_CSV
    if semantics_csv is None or not semantics_csv.exists():
        return _uk_folders()

    try:
        return list(dict.fromkeys(iter_slugs_from_semantics_csv(semantics_csv)))
    except UnicodeDecodeError as exc:
        raise SystemExit(f"{semantics_csv}: {exc}") from exc


def build_rows(slugs: list[str]) -> list[dict[str, str]]:
    files = {
        slug: {
            "JSON": UK_CATEGORIES_DIR / slug / "data" / f"{slug}_clean.json",
            "meta": UK_CATEGORIES_DIR / slug / "meta" / f"{slug}_meta.json",
            "content": UK_CATEGORIES_DIR / slug / "content" / f"{slug}_uk.md",
        }
        for slug in slugs
    }
    # Before any file is read: a broken one stops the command
    missing = [
        f"Missing {name}: {path}"
        for paths in files.values()
        for name, path in paths.items()
        if not path.exists()
    ]
    if missing:
        raise SystemExit("\n".join([*missing, "Nothing is exported"]))

    rows: list[dict[str, str]] = []
    for slug, paths in files.items():
        data = _load_json(paths["JSON"])
        meta_file = _load_json(paths["meta"])
        # Nested or top-level title and description, as generate.sql reads them
        meta = meta_file["meta"] if isinstance(meta_file.get("meta"), dict) else meta_file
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
                "text_md": _read_text(paths["content"]),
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

    listed, folders = get_slugs_in_order(), _uk_folders()
    skipped = [
        f"Not in the structure CSV, not exported: {UK_CATEGORIES_DIR / folder}"
        for folder in folders
        if folder not in listed
    ]
    skipped += [
        f"In the structure CSV without a folder, not exported: {UK_CATEGORIES_DIR / slug}"
        for slug in listed
        if slug not in folders
    ]
    if skipped:
        skipped.append(
            "If a name and its folder differ, set the slug in [slugs.uk] of project.toml"
        )
    if config.SEMANTICS_CSV is not None and not config.SEMANTICS_CSV.exists():
        skipped.append(f"No structure CSV, folders go by name: {config.SEMANTICS_CSV}")
    for line in skipped:
        print(line)
    slugs = [slug for slug in listed if slug in folders]
    if not slugs:
        raise SystemExit(f"No categories to export in: {UK_CATEGORIES_DIR}")

    rows = build_rows(slugs)
    try:
        write_csv_file(Path(args.output), rows)
    except OSError as exc:
        raise SystemExit(f"{args.output}: cannot write: {exc.strerror}") from exc
    print(f"✅ Wrote {len(rows)} rows: {args.output}")
    return 1 if skipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
