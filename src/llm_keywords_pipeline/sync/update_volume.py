#!/usr/bin/env python3
"""Обновление частотности keywords из CSV файла."""

import argparse
import copy
import csv
import io
import sys
from collections.abc import Sequence
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import (
    keyword_groups,
    parse_volume,
    read_json,
    refresh_stats_totals,
    write_json_atomic,
)
from llm_keywords_pipeline.core.config import PROJECT_ROOT, UK_CATEGORIES_DIR
from llm_keywords_pipeline.core.coverage import keyword_key
from llm_keywords_pipeline.core.project import exit_on_broken_project, get_project, only_language

ROOT = PROJECT_ROOT
CSV_FILE = ROOT / "key_all.csv"
UK_CSV_FILE = ROOT / "uk_key_all.csv"
CATEGORIES_DIR = ROOT / "categories"


def check_columns(path: Path, header: Sequence[str], columns: Sequence[str]) -> None:
    """Stops with a message when the export lacks a column of [volumes]."""
    if missing := [name for name in columns if name not in header]:
        sys.exit(
            f"❌ {path}: no column {', '.join(map(repr, missing))}, the file has "
            f"{', '.join(map(repr, header))}; set the names in [volumes] of project.toml"
        )


def read_csv_rows(csv_file: Path, columns: Sequence[str]) -> list[dict[str, str]]:
    """Строки CSV с колонками columns; без колонки или не в UTF-8 — сообщение и выход."""
    try:
        text = csv_file.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        print(f"❌ {csv_file}: not UTF-8; save the export as CSV in UTF-8", file=sys.stderr)
        sys.exit(2)
    readers = [csv.DictReader(io.StringIO(text), delimiter=separator) for separator in ",;"]
    # The separator that finds more of the columns in the header; a tie is a comma
    reader = max(readers, key=lambda r: len(set(columns) & set(r.fieldnames or [])))
    check_columns(csv_file, reader.fieldnames or [], columns)
    return list(reader)


def load_csv_volumes(csv_file: Path) -> dict[str, int]:
    """Загружает keyword_key -> volume из CSV; имена колонок: [volumes] в project.toml.

    Два написания одного ключа: берётся последнее по CSV; при разных volume печатается
    предупреждение с обоими написаниями. Строка с пустым volume или «-» пропускается:
    в export нет данных, это не 0.
    """
    project = get_project()
    columns = (project.keyword_column, project.volume_column)
    volumes: dict[str, int] = {}
    spellings: dict[str, str] = {}
    skipped = 0
    for row in read_csv_rows(csv_file, columns):
        keyword = row[project.keyword_column].strip().strip('"')
        cell = row[project.volume_column]
        if (cell or "").strip() in ("", "-"):
            skipped += 1
            continue
        # int() raises on a cell with no number
        volume = parse_volume(cell) or int(cell)
        key = keyword_key(keyword)
        if key in volumes and volumes[key] != volume:
            print(
                f"⚠️  Один ключ, разные volume: {spellings[key]!r} ({volumes[key]}) "
                f"и {keyword!r} ({volume}); берётся {volume}"
            )
        volumes[key] = volume
        spellings[key] = keyword
    if skipped:
        print(f"⚠️  Пропущено строк без частоты: {skipped}")
    return volumes


def update_category(clean_file: Path, volumes: dict[str, int]) -> tuple[dict, list[str], int]:
    """Готовит новые volume одного _clean.json, файл не пишет.

    volumes: {keyword_key: volume}, как возвращает load_csv_volumes.
    Возвращает (новые данные файла, строка вывода на каждый изменённый ключ, всего ключей).
    """
    data = read_json(clean_file)
    changes = []
    total = 0

    # keywords: dict групп (primary/secondary/...) или плоский список; затем synonyms
    lists = [
        ("keyword", f" [{group}]" if group else "", items)
        for group, items in keyword_groups(data).items()
    ]
    lists.append(("synonym", "", data.get("synonyms", [])))
    for kind, where, items in lists:
        for kw in items:
            total += 1
            old_vol = kw.get("volume")
            new_vol = volumes.get(keyword_key(kw["keyword"]))
            if new_vol is not None and new_vol != old_vol:
                kw["volume"] = new_vol
                changes.append(f"{kind} {kw['keyword']!r}{where}: volume {old_vol} → {new_vol}")

    return data, changes, total


def main(argv: Sequence[str] = ()) -> None:
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords volumes",
        description="Rewrite keyword volumes of the _clean.json files of --lang, in place, "
        "from key_all.csv (ru) or uk_key_all.csv (uk).",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    args = parser.parse_args(argv)
    exit_on_broken_project()
    uk = args.lang == "uk"
    csv_file = UK_CSV_FILE if uk else CSV_FILE
    categories_dir = UK_CATEGORIES_DIR if uk else CATEGORIES_DIR
    if not csv_file.is_file():
        sys.exit(f"❌ File not found: {csv_file}")
    if not categories_dir.is_dir():
        sys.exit(f"❌ Directory not found: {categories_dir}")

    volumes = load_csv_volumes(csv_file)
    print(f"📊 Обновление частотности из {csv_file.name}...\n")
    print(f"✅ Загружено {len(volumes)} ключей из CSV\n")

    total_updated = 0
    total_keywords = 0
    files_updated = 0

    # Сначала читаются все файлы: ошибка в одном останавливает запуск до первой записи
    plans = [
        (clean_file, *update_category(clean_file, volumes))
        for clean_file in sorted(categories_dir.rglob("*_clean.json"))
    ]

    for clean_file, data, changes, total in plans:
        total_updated += len(changes)
        total_keywords += total
        if changes:
            old_stats = copy.copy(data.get("stats"))
            refresh_stats_totals(data)
            write_json_atomic(clean_file, data)
            files_updated += 1
            slug = clean_file.stem.replace("_clean", "")
            print(f"  {slug}: {len(changes)} обновлено")
            for change in changes:
                print(f"    ~ {change}")
            if data.get("stats") != old_stats:
                print(f"    ~ stats {old_stats} → {data['stats']}")

    print(f"\n✅ Итого: {total_updated} из {total_keywords} ключей обновлено")
    print(f"✅ Файлов изменено: {files_updated}")


if __name__ == "__main__":
    main(sys.argv[1:])
