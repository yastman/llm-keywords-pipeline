#!/usr/bin/env python3
"""Обновление частотности keywords из CSV файла."""

import argparse
import codecs
import copy
import csv
import io
import sys
from collections.abc import Sequence
from itertools import islice, zip_longest
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import (
    keyword_groups,
    parse_volume,
    read_clean_json,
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

# A volume cell with no data
NO_VOLUME = ("", "-", "–", "—")
# The column names stand in the first rows: Google Ads puts two lines of the report above them
HEADER_ROWS = 10


def check_columns(
    path: Path, header: Sequence[str], columns: Sequence[str], export: bool = True
) -> None:
    """Stops with a message when the file is empty or lacks a column; export: see read_csv_rows."""
    if not header:
        sys.exit(f"❌ {path}: the file is empty")
    if missing := [name for name in columns if name not in header]:
        sys.exit(
            f"❌ {path}: no column {', '.join(map(repr, missing))}, the file has "
            f"{', '.join(map(repr, header))}"
            + ("; set the names in [volumes] of project.toml" if export else "")
        )


def read_csv_rows(
    csv_file: Path, columns: Sequence[str], export: bool = True
) -> list[dict[str, str | None]]:
    """Строки CSV с колонками columns; файл, который не прочитать целиком, — сообщение и выход.

    export=False: master CSV, а не выгрузка: только UTF-8, имена колонок не из [volumes],
    строк под шапкой может не быть.
    """
    with open(csv_file, "rb") as f:
        utf16 = export and f.read(2) in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
    try:
        text = csv_file.read_text(encoding="utf-16" if utf16 else "utf-8-sig")
    except UnicodeDecodeError:
        what = "the export" if export else "it"
        print(f"❌ {csv_file}: not UTF-8; save {what} as CSV in UTF-8", file=sys.stderr)
        sys.exit(2)
    # The last line may have no line end: with one, a quote open there is seen as anywhere else
    lines = list(io.StringIO(text + "\n"))
    # The header is the row with most of the columns, then with most cells; a tie is the first one
    header: list[str] = []
    header_end, delimiter = 0, ","
    rows = []
    line = 1  # the first line of the row that is read
    try:
        for separator in "\t;,":
            reader = csv.reader(lines, delimiter=separator)
            line = 1
            for cells in islice(reader, HEADER_ROWS):
                line = reader.line_num + 1
                found = len(set(columns) & set(cells)), len(cells)
                if found > (len(set(columns) & set(header)), len(header)):
                    header, header_end, delimiter = cells, reader.line_num, separator
        check_columns(csv_file, header, columns, export)

        reader = csv.reader(lines, delimiter=delimiter)
        while reader.line_num < header_end:
            next(reader)
        line = header_end + 1
        for cells in reader:
            if any("\n" in cell for cell in cells):
                # A quote that is not closed takes the next rows into its cell: strict stops at it
                list(
                    csv.reader(lines[line - 1 : reader.line_num], delimiter=delimiter, strict=True)
                )
            if len(cells) > len(header):
                sys.exit(
                    f"❌ {csv_file}, line {line}: more cells than columns: {cells}; "
                    "put a cell that holds the separator in quotes"
                )
            if cells:
                row = dict(zip_longest(header, cells))
                for name in columns:
                    if "\n" in (row[name] or ""):
                        sys.exit(
                            f"❌ {csv_file}, line {line}: a line break inside the cell {name!r}"
                        )
                rows.append(row)
            line = reader.line_num + 1
    except csv.Error as exc:
        sys.exit(f"❌ {csv_file}, line {line}: cannot read the file, is a quote not closed: {exc}")
    if export and not rows:
        sys.exit(f"❌ {csv_file}: the file is empty, no rows under the column names")
    return rows


def load_csv_volumes(csv_file: Path) -> dict[str, int]:
    """Загружает keyword_key -> volume из CSV; имена колонок: [volumes] в project.toml.

    Два написания одного ключа: берётся последнее по CSV; при разных volume печатается
    предупреждение с обоими написаниями. Строка с пустым volume или тире пропускается:
    в export нет данных, это не 0.
    """
    project = get_project()
    columns = (project.keyword_column, project.volume_column)
    volumes: dict[str, int] = {}
    spellings: dict[str, str] = {}
    skipped = 0
    no_keyword = 0
    for row in read_csv_rows(csv_file, columns):
        keyword = (row[project.keyword_column] or "").strip().strip('"')
        cell = (row[project.volume_column] or "").strip()
        if not keyword:
            no_keyword += 1
            continue
        if cell in NO_VOLUME:
            skipped += 1
            continue
        volume = parse_volume(cell)
        if volume is None:
            sys.exit(f"❌ {csv_file}: the volume of «{keyword}» is not a number: {cell!r}")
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
    if no_keyword:
        print(f"⚠️  Пропущено строк без ключа: {no_keyword}")
    return volumes


def update_category(clean_file: Path, volumes: dict[str, int]) -> tuple[dict, list[str], int]:
    """Готовит новые volume одного _clean.json, файл не пишет.

    volumes: {keyword_key: volume}, как возвращает load_csv_volumes.
    Возвращает (новые данные файла, строка вывода на каждый изменённый ключ, всего ключей).
    """
    data = read_clean_json(clean_file)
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
            # Without the outer quotes, as load_csv_volumes stores the key
            new_vol = volumes.get(keyword_key(kw["keyword"].strip('"')))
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
    try:
        plans = [
            (clean_file, *update_category(clean_file, volumes))
            for clean_file in sorted(categories_dir.rglob("*_clean.json"))
        ]
    except ValueError as e:
        sys.exit(f"❌ {e}")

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
