#!/usr/bin/env python3
"""Создание/обновление master CSV из существующих источников."""

import csv
import io
import re
import sys
from collections.abc import Iterable
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import (
    keyword_entries,
    parse_volume,
    read_clean_json,
    write_text_atomic,
)
from llm_keywords_pipeline.core.config import PROJECT_ROOT, UK_CATEGORIES_DIR
from llm_keywords_pipeline.core.coverage import keyword_key
from llm_keywords_pipeline.core.project import exit_on_broken_project, only_language
from llm_keywords_pipeline.sync.clean_export import read_excel_rows
from llm_keywords_pipeline.sync.semantics import load_master_csv

ROOT = PROJECT_ROOT
CATEGORIES_DIR = ROOT / "categories"
DEFAULT_OUTPUT = ROOT / "data" / "ru_semantics_master.csv"
UK_OUTPUT = ROOT / "data" / "uk_semantics_master.csv"

CSV_COLUMNS = ["keyword", "volume", "category", "type", "use_in"]


def find_clean_json_files(categories_dir: Path) -> list[Path]:
    """Находит все _clean.json файлы."""
    return list(categories_dir.rglob("*_clean.json"))


def collect_from_clean_json(clean_file: Path) -> list[dict]:
    """Собирает ключи из одного _clean.json файла; категория: имя файла, как в sync."""
    data = read_clean_json(clean_file)
    category = clean_file.name.removesuffix("_clean.json")
    if data.get("id", category) != category:
        print(f"⚠️  {clean_file}: id {data['id']!r} is not the file name, category: {category}")
    rows = []

    # Keywords: dict of groups or flat list
    for kw in keyword_entries(data):
        rows.append(
            {
                "keyword": kw["keyword"],
                "volume": kw.get("volume"),
                "category": category,
                "type": "keyword",
                "use_in": kw.get("use_in", ""),
            }
        )

    # Synonyms
    for syn in data.get("synonyms", []):
        rows.append(
            {
                "keyword": syn["keyword"],
                "volume": syn.get("volume"),
                "category": category,
                "type": "synonym",
                "use_in": syn.get("use_in", ""),
            }
        )

    return rows


def combine_volumes(pairs: Iterable[tuple[str, int | None]]) -> dict[str, int | None]:
    """Combine by keyword_key: the first spelling stays, the last known volume wins."""
    spellings: dict[str, str] = {}
    volumes: dict[str, int] = {}
    for kw, vol in pairs:
        key = keyword_key(kw)
        spellings.setdefault(key, kw)
        if vol is not None:
            volumes[key] = vol
    return {kw: volumes.get(key) for key, kw in spellings.items()}


def load_excel_keywords(excel_path: Path) -> dict[str, int | None]:
    """Загружает ключи из Excel файла. Возвращает {keyword: volume}, None = объём не прочитан."""
    rows = read_excel_rows(excel_path, ())
    header = list(rows[0])

    # Find keyword column
    kw_col = None
    for col in header:
        if "ключ" in col.lower() or "keyword" in col.lower():
            kw_col = col
            break

    # Find volume column; the broad "Показов в месяц" only when no other one fits
    vol_col = None
    for names in (("вхожд", "volume", "частот"), ("показов",)):
        for col in header:
            if vol_col is None and any(name in col.lower() for name in names):
                vol_col = col

    if kw_col is None or vol_col is None:
        raise ValueError(f"Cannot find keyword/volume columns in {excel_path}")

    pairs = []
    for row in rows:
        kw = "" if row[kw_col] is None else str(row[kw_col]).strip()
        if not kw:
            continue
        if "\n" in kw:
            raise ValueError(f"a line break inside the keyword {kw!r}")
        volume = parse_volume(row[vol_col])
        # Other cells without a number only get a warning; a fraction is a number, never dropped
        if volume is None and re.fullmatch(r"\d+[.,]\d+", "".join(str(row[vol_col]).split())):
            raise ValueError(f"the volume of «{kw}» is not a whole number: {row[vol_col]!r}")
        pairs.append((kw, volume))

    return combine_volumes(pairs)


def merge_keywords(existing: list[dict], excel_volumes: dict[str, int | None]) -> list[dict]:
    """Объединяет ключи: обновляет volume, добавляет новые, дедуплицирует."""
    # Index existing by (category, type, keyword): the same phrase may live in
    # several categories or as both keyword and synonym
    by_key: dict[tuple, dict] = {}
    for row in existing:
        key = (row["category"], row["type"], keyword_key(row["keyword"]))
        # A known 0 wins over no data
        volume, best = (
            -1 if r["volume"] is None else r["volume"] for r in (row, by_key.get(key, row))
        )
        if key not in by_key or volume > best:
            by_key[key] = row.copy()

    # Update volumes from Excel: every row of that keyword
    for kw, vol in excel_volumes.items():
        kw_key = keyword_key(kw)
        matches = [r for (_, _, k), r in by_key.items() if k == kw_key]
        if vol is not None:
            for r in matches:
                r["volume"] = vol
        if not matches:
            # New keyword from Excel
            by_key[("uncategorized", "keyword", kw_key)] = {
                "keyword": kw,
                "volume": vol,
                "category": "uncategorized",
                "type": "keyword",
                "use_in": "",
            }

    return list(by_key.values())


def compare_with_old_csv(old_csv: Path, merged: list[dict]) -> tuple[list[str], list[str]]:
    """Rows of the current master CSV that merged drops and changes, one output line each.

    Values are compared as CSV text, so a blank volume differs from 0. Of repeated old rows
    the one closest to the new row is carried over, the others are dropped. A keyword that is
    now a synonym of its category is a change, not a loss.
    """
    # An empty file has no rows to lose: merge writes it anew
    if not old_csv.exists() or not old_csv.stat().st_size:
        return [], []
    old: dict[tuple, list[dict]] = {}
    for r in load_master_csv(old_csv):
        cells = {col: "" if r.get(col) is None else str(r[col]) for col in CSV_COLUMNS}
        key = (cells["category"], cells["type"], keyword_key(cells["keyword"]))
        old.setdefault(key, []).append(cells)
    new = {}
    for r in merged:
        cells = {col: "" if r[col] is None else str(r[col]) for col in CSV_COLUMNS}
        new[cells["category"], cells["type"], keyword_key(r["keyword"])] = cells

    dropped, changed = [], []
    for key, rows in old.items():
        category, kind, kw_key = key
        if key not in new and kind == "keyword":
            key = (category, "synonym", kw_key)
        if key in new:
            now = new[key]
            was = max(rows, key=lambda r: [r[f] == now[f] for f in ("keyword", "volume", "use_in")])
            rows.remove(was)
            diff = []
            if was["type"] != now["type"]:
                diff.append(f"type {was['type']} → {now['type']}")
            if was["keyword"] != now["keyword"]:
                diff.append(f"keyword {was['keyword']!r} → {now['keyword']!r}")
            if was["volume"] != now["volume"]:
                diff.append(f"volume {was['volume'] or None} → {now['volume'] or None}")
            if was["use_in"] != now["use_in"]:
                diff.append(f"use_in {was['use_in']!r} → {now['use_in']!r}")
            if diff:
                name = f"{was['type']} {was['keyword']!r} [{was['category']}]"
                changed.append(f"~ {name}: {', '.join(diff)}")
        dropped += [
            f"- {r['type']} {r['keyword']!r} [{r['category']}] ({r['volume'] or None})"
            for r in rows
        ]
    return dropped, changed


def save_master_csv(rows: list[dict], output_path: Path):
    """Сохраняет CSV, сортируя по category, затем по volume DESC (null = 0)."""
    # Sort
    sorted_rows = sorted(rows, key=lambda r: (r["category"], -(r["volume"] or 0)))

    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    writer.writerows(sorted_rows)
    write_text_atomic(output_path, text.getvalue())


def main(argv: list[str] | None = None):
    import argparse

    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords merge",
        description="Create/update master CSV",
    )
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    parser.add_argument("--excel", nargs="*", type=Path, help="Excel files with frequency")
    parser.add_argument("--output", type=Path, help="Output CSV path (default: of --lang)")
    parser.add_argument("--categories", type=Path, help="Categories dir (default: of --lang)")
    args = parser.parse_args(argv)
    exit_on_broken_project()
    uk = args.lang == "uk"
    output = args.output or (UK_OUTPUT if uk else DEFAULT_OUTPUT)
    categories_dir = args.categories or (UK_CATEGORIES_DIR if uk else CATEGORIES_DIR)

    print("Collecting keywords from _clean.json files...")
    clean_files = find_clean_json_files(categories_dir)
    print(f"   Found {len(clean_files)} _clean.json files")

    failed = []
    all_rows = []
    for f in clean_files:
        try:
            rows = collect_from_clean_json(f)
            all_rows.extend(rows)
        except (OSError, ValueError) as e:
            failed.append(str(e))

    print(f"   Collected {len(all_rows)} keywords")

    # Load Excel if provided
    excel_pairs: list[tuple[str, int | None]] = []
    if args.excel:
        for excel_file in args.excel:
            print(f"\nLoading {excel_file.name}...")
            try:
                vols = load_excel_keywords(excel_file)
                if not vols:
                    raise ValueError("no keywords in the file")
                excel_pairs.extend(vols.items())
                print(f"   Loaded {len(vols)} keywords")
                unread = [kw for kw, vol in vols.items() if vol is None]
                if unread:
                    print(f"   Warning: no volume read for {len(unread)}: {', '.join(unread)}")
            except SystemExit as e:
                failed.append(str(e))
            except Exception as e:
                failed.append(f"{excel_file}: {e}")

    if not all_rows:
        failed.append(f"{categories_dir}: no keywords in _clean.json files")
    if failed:
        sys.exit("\n".join(["Error: master CSV not written", *failed]))

    # Merge
    print("\nMerging...")
    merged = merge_keywords(all_rows, combine_volumes(excel_pairs))
    print(f"   Result: {len(merged)} unique keywords")

    # Count uncategorized
    uncategorized = sum(1 for r in merged if r["category"] == "uncategorized")
    if uncategorized:
        print(f"   Warning: {uncategorized} uncategorized keywords")

    # Save
    dropped, changed = compare_with_old_csv(output, merged)
    print(f"   Rows of the old CSV that disappear: {len(dropped)}")
    save_master_csv(merged, output)
    print(f"\nSaved to {output}")
    for line in dropped + changed:
        print(f"    {line}")


if __name__ == "__main__":
    main()
