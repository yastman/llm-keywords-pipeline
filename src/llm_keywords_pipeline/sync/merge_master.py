#!/usr/bin/env python3
"""Создание/обновление master CSV из существующих источников."""

import csv
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from llm_keywords_pipeline.core.clean_json import keyword_entries
from llm_keywords_pipeline.core.config import PROJECT_ROOT
from llm_keywords_pipeline.core.coverage import keyword_key

ROOT = PROJECT_ROOT
CATEGORIES_DIR = ROOT / "categories"
DEFAULT_OUTPUT = ROOT / "data" / "ru_semantics_master.csv"

CSV_COLUMNS = ["keyword", "volume", "category", "type", "use_in"]


def find_clean_json_files(categories_dir: Path) -> list[Path]:
    """Находит все _clean.json файлы."""
    return list(categories_dir.rglob("*_clean.json"))


def extract_category_slug(clean_file: Path) -> str:
    """Извлекает slug категории из пути или содержимого файла."""
    # Try from file content first
    try:
        data = json.loads(clean_file.read_text(encoding="utf-8"))
        if "id" in data:
            return data["id"]
    except (json.JSONDecodeError, OSError):
        pass

    # Fallback to filename
    return clean_file.stem.replace("_clean", "")


def collect_from_clean_json(clean_file: Path) -> list[dict]:
    """Собирает ключи из одного _clean.json файла."""
    data = json.loads(clean_file.read_text(encoding="utf-8"))
    category = extract_category_slug(clean_file)
    rows = []

    # Keywords: dict of groups or flat list
    for kw in keyword_entries(data):
        rows.append(
            {
                "keyword": kw["keyword"],
                "volume": kw.get("volume", 0),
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
                "volume": syn.get("volume", 0),
                "category": category,
                "type": "synonym",
                "use_in": syn.get("use_in", ""),
            }
        )

    return rows


def parse_volume(cell: Any) -> int | None:
    """Volume of an Excel cell ("1 900" is 1900); None when it holds no number."""
    try:
        return int("".join(cell.split()) if isinstance(cell, str) else cell)
    except (ValueError, TypeError):
        return None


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
    import pandas as pd

    df = pd.read_excel(excel_path)

    # Find keyword column
    kw_col = None
    for col in df.columns:
        if "ключ" in col.lower() or "keyword" in col.lower():
            kw_col = col
            break

    # Find volume column; the broad "Показов в месяц" only when no other one fits
    vol_col = None
    for names in (("вхожд", "volume", "частот"), ("показов",)):
        for col in df.columns:
            if vol_col is None and any(name in col.lower() for name in names):
                vol_col = col

    if not kw_col or not vol_col:
        raise ValueError(f"Cannot find keyword/volume columns in {excel_path}")

    pairs = []
    for _, row in df.iterrows():
        kw = str(row[kw_col]).strip()
        if kw and kw != "nan":
            pairs.append((kw, parse_volume(row[vol_col])))

    return combine_volumes(pairs)


def merge_keywords(existing: list[dict], excel_volumes: dict[str, int | None]) -> list[dict]:
    """Объединяет ключи: обновляет volume, добавляет новые, дедуплицирует."""
    # Index existing by (category, type, keyword): the same phrase may live in
    # several categories or as both keyword and synonym
    by_key: dict[tuple, dict] = {}
    for row in existing:
        key = (row["category"], row["type"], keyword_key(row["keyword"]))
        if key not in by_key or (row["volume"] or 0) > (by_key[key]["volume"] or 0):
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


def count_dropped_rows(old_csv: Path, merged: list[dict]) -> int:
    """How many rows of the current master CSV the merged rows do not carry over."""
    if not old_csv.exists():
        return 0
    with open(old_csv, encoding="utf-8-sig", newline="") as f:
        old = [(r["category"], r["type"], keyword_key(r["keyword"])) for r in csv.DictReader(f)]
    new = {(r["category"], r["type"], keyword_key(r["keyword"])) for r in merged}
    return len(old) - len(new.intersection(old))


def save_master_csv(rows: list[dict], output_path: Path):
    """Сохраняет CSV, сортируя по category, затем по volume DESC (null = 0)."""
    # Sort
    sorted_rows = sorted(rows, key=lambda r: (r["category"], -(r["volume"] or 0)))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(sorted_rows)


def main():
    import argparse

    parser = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.sync.merge_master",
        description="Create/update master CSV",
    )
    parser.add_argument("--excel", nargs="*", type=Path, help="Excel files with frequency")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output CSV path")
    parser.add_argument("--categories", type=Path, default=CATEGORIES_DIR, help="Categories dir")
    args = parser.parse_args()

    print("Collecting keywords from _clean.json files...")
    clean_files = find_clean_json_files(args.categories)
    print(f"   Found {len(clean_files)} _clean.json files")

    failed = []
    all_rows = []
    for f in clean_files:
        try:
            rows = collect_from_clean_json(f)
            all_rows.extend(rows)
        except Exception as e:
            failed.append(f"{f}: {e}")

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
            except Exception as e:
                failed.append(f"{excel_file}: {e}")

    if not all_rows:
        failed.append(f"{args.categories}: no keywords in _clean.json files")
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
    print(f"   Rows of the old CSV that disappear: {count_dropped_rows(args.output, merged)}")
    save_master_csv(merged, args.output)
    print(f"\nSaved to {args.output}")


if __name__ == "__main__":
    main()
