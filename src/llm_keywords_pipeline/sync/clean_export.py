"""Duplicates and doubtful rows of a raw keyword export, before any category exists."""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from llm_keywords_pipeline.core.clean_json import parse_volume
from llm_keywords_pipeline.core.duplicate_key import duplicate_key, spelling_key
from llm_keywords_pipeline.core.project import exit_on_broken_project, get_project, only_language
from llm_keywords_pipeline.sync.update_volume import NO_VOLUME, check_columns, read_csv_rows

RESULT_COLUMNS = ["keyword", "volume", "status", "merged_into", "marks"]
# Letters the language does not have
FOREIGN_LETTERS = {"ru": set("іїєґ"), "uk": set("ыэъё")}
# What a tidy spelling lacks: a capital, a sign at the edge of a word («1,5» and «usb-c» are fine),
# an apostrophe other than ', a second space
UNTIDY_RE = re.compile(r"(?<!\w)[^\w\s]|[^\w\s](?!\w)|[ʼʹ′`’‘´‛\"”“]|\s(?=\s)")


@dataclass
class Row:
    keyword: str
    volume: int | None  # None = the export has no data
    kept: "Row | None" = None  # the row this one is merged into
    marks: list[str] = field(default_factory=list)


def read_excel_rows(path: Path, columns: Sequence[str]) -> list[dict[str, Any]]:
    """Rows of the first sheet as {column: cell}, without the empty ones; names the other sheets.

    Of two columns with one name the first is read.
    """
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    if not path.stat().st_size:
        sys.exit(f"❌ {path}: the file is empty")
    try:
        sheets = load_workbook(path, data_only=True).worksheets
    except (BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        sys.exit(f"❌ {path}: not a readable .xlsx file: {exc}")
    rows, *others = (
        [
            (number, row)
            for number, row in enumerate(sheet.iter_rows(values_only=True), 1)
            if any(cell is not None for cell in row)
        ]
        for sheet in sheets
    )
    for sheet, other in zip(sheets[1:], others, strict=True):
        if other:
            print(f"⚠️  Sheet «{sheet.title}» is not read, rows in it: {len(other)}")
    header = ["" if cell is None else str(cell) for cell in rows[0][1]] if rows else []
    check_columns(path, header, columns)
    if not rows[1:]:
        sys.exit(f"❌ {path}: the sheet is empty, no rows under the column names")
    # openpyxl pads every row to the widest one of the sheet, the header too
    while not header[-1].strip():
        header.pop()
    result = []
    for number, row in rows[1:]:
        beyond = [str(cell) for cell in row[len(header) :] if cell is not None]
        if any(map(str.strip, beyond)):
            sys.exit(
                f"❌ {path}, row {number}: cells to the right of the last column name: {beyond}"
            )
        cells: dict[str, Any] = {}
        for name, cell in zip(header, row, strict=False):
            cells.setdefault(name, cell)
        for name in columns:
            if "\n" in str(cells[name]):
                sys.exit(f"❌ {path}, row {number}: a line break inside the cell {name!r}")
        result.append(cells)
    return result


def load_export(path: Path) -> tuple[list[Row], int]:
    """Rows with a keyword in the order of the file, and the number of rows without one."""
    project = get_project()
    columns = (project.keyword_column, project.volume_column)
    excel = path.suffix.lower() in (".xlsx", ".xlsm", ".xls")
    try:
        raw = (read_excel_rows if excel else read_csv_rows)(path, columns)
    except FileNotFoundError:
        sys.exit(f"❌ File not found: {path}")
    except OSError as exc:
        sys.exit(f"❌ {path}: cannot read the file: {exc}")
    rows = []
    for cells in raw:
        keyword, cell = ("" if cells[c] is None else str(cells[c]).strip() for c in columns)
        if not keyword:
            continue
        # The cell itself, not its text: Excel may hold 90.0
        volume = parse_volume(cells[project.volume_column])
        if volume is None and cell not in NO_VOLUME:
            sys.exit(f"❌ {path}: the volume of «{keyword}» is not a number: {cell!r}")
        rows.append(Row(keyword, volume))
    return rows, len(raw) - len(rows)


def clean(rows: list[Row], lang: str) -> None:
    """Merge duplicates into the row with the highest volume and mark doubtful rows, in place.

    Of equal volumes the tidiest spelling stays, then the first one.
    """

    def rank(row: Row) -> tuple[int, int]:
        untidy = sum(map(str.isupper, row.keyword)) + len(UNTIDY_RE.findall(row.keyword))
        return -1 if row.volume is None else row.volume, -untidy

    groups: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    volumes: dict[str, set[int]] = defaultdict(set)
    for row in rows:
        groups[duplicate_key(row.keyword, lang)].append(row)
        if row.volume is not None:
            volumes[spelling_key(row.keyword)].add(row.volume)
    for group in groups.values():
        kept = max(group, key=rank)
        for row in group:
            row.kept = None if row is kept else kept
    for row in rows:
        if FOREIGN_LETTERS[lang] & set(row.keyword.lower()):
            row.marks.append("other_language")
        if len(volumes[spelling_key(row.keyword)]) > 1:
            row.marks.append("different_volumes")


def print_report(rows: list[Row], empty: int) -> None:
    def show(row: Row) -> str:
        return f"«{row.keyword}» ({'no volume' if row.volume is None else row.volume})"

    merged: dict[int, list[Row]] = defaultdict(list)
    for row in rows:
        if row.kept:
            merged[id(row.kept)].append(row)
    if merged:
        print("Merged:")
    for row in rows:
        if id(row) in merged:
            print(f"  {show(row)}")
            for other in merged[id(row)]:
                print(f"    ← {show(other)}")
    marks = Counter(mark for row in rows for mark in row.marks)
    for mark, count in marks.items():
        print(f"Marked {mark}: {count}")
        for row in rows:
            if mark in row.marks:
                print(f"  {show(row)}")
    merged_rows = sum(row.kept is not None for row in rows)
    print(
        f"Rows with a keyword: {len(rows)} = {len(rows) - merged_rows} kept + {merged_rows} merged"
    )
    print(f"Rows without a keyword: {empty}")


def write_result(path: Path, rows: list[Row]) -> None:
    """One line per row, in the order of the export; a file that exists is never replaced."""
    try:
        with open(path, "x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(RESULT_COLUMNS)
            for row in rows:
                status, into = ("merged", row.kept.keyword) if row.kept else ("kept", "")
                writer.writerow([row.keyword, row.volume, status, into, ";".join(row.marks)])
    except FileExistsError:
        sys.exit(f"❌ {path} exists; name a new file, nothing is written")
    except OSError as exc:
        sys.exit(f"❌ {path}: cannot write the file: {exc}")


def main(argv: Sequence[str] = ()) -> None:
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords clean",
        description="Group the duplicate keywords of a raw export, keep the one with the highest "
        "volume and mark doubtful rows. Prints a report; the export is never changed.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "export", type=Path, help="CSV or .xlsx; its columns: [volumes] of project.toml"
    )
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language(),
        help="language of the export; optional when [project] languages lists one",
    )
    parser.add_argument(
        "--output",
        type=Path,
        metavar="CSV",
        help=f"also write the result to this new file, columns {','.join(RESULT_COLUMNS)}",
    )
    args = parser.parse_args(argv)
    exit_on_broken_project()
    if args.lang is None:
        parser.error("the following arguments are required: --lang")

    rows, empty = load_export(args.export)
    clean(rows, args.lang)
    print_report(rows, empty)
    if args.output:
        write_result(args.output, rows)
        print(f"✅ Written: {args.output}")
    else:
        print("Nothing written; --output FILE writes the result")


if __name__ == "__main__":
    main(sys.argv[1:])
