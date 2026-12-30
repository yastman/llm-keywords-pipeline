#!/usr/bin/env python3
"""Синхронизация master CSV → _clean.json файлы."""

import copy
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import (
    FLAT_GROUP,
    keyword_entries,
    keyword_groups,
    parse_volume,
    read_clean_json,
    refresh_stats_totals,
    set_keyword_groups,
    write_json_atomic,
)
from llm_keywords_pipeline.core.config import PROJECT_ROOT, UK_CATEGORIES_DIR
from llm_keywords_pipeline.core.coverage import keyword_key
from llm_keywords_pipeline.core.duplicate_key import duplicate_key
from llm_keywords_pipeline.core.project import exit_on_broken_project, only_language
from llm_keywords_pipeline.sync.update_volume import read_csv_rows

ROOT = PROJECT_ROOT
DEFAULT_CSV = ROOT / "data" / "ru_semantics_master.csv"
UK_CSV = ROOT / "data" / "uk_semantics_master.csv"
CATEGORIES_DIR = ROOT / "categories"

# Group of a keyword the CSV adds to a dict-of-groups file
NEW_KEYWORD_GROUP = "supporting"

ROW_TYPES = ("keyword", "synonym")
# use_in may be absent: then the files keep theirs
REQUIRED_COLUMNS = ("keyword", "volume", "category", "type")


def slug_error(slug: str | None) -> str | None:
    """Why slug cannot name a category folder; None when it can."""
    if not (slug or "").strip():
        return "category is empty"
    if slug in (".", "..") or re.search(r"[/\\*?\[\]]", slug or ""):
        return f"category {slug!r} has path or pattern characters"
    return None


def row_errors(rows: list[dict]) -> list[str]:
    """Rows that sync cannot place: a bad category."""
    errors = []
    for row in rows:
        if error := slug_error(row["category"]):
            errors.append(f"{row['keyword']!r}: {error}")
    return errors


def load_master_csv(csv_path: Path) -> list[dict]:
    """Загружает master CSV; файл, который не прочитать целиком, — сообщение и выход.

    Пустая ячейка volume читается как None, строка без ключа пропускается.
    """
    rows: list[dict] = []
    errors = []
    raw = read_csv_rows(csv_path, REQUIRED_COLUMNS, export=False)
    for row in raw:
        if not (row["keyword"] or "").strip():
            continue
        cell = (row["volume"] or "").strip()
        volume = parse_volume(cell)
        if cell and volume is None:
            errors.append(
                f"❌ {csv_path}: the volume of «{row['keyword']}» is not a number: {cell!r}"
            )
        elif row["type"] not in ROW_TYPES:
            errors.append(
                f"❌ {csv_path}: the type of «{row['keyword']}» is not keyword or synonym: "
                f"{row['type']!r}"
            )
        rows.append({**row, "volume": volume, "category": (row["category"] or "").strip()})
    if errors:
        sys.exit("\n".join(errors))
    if len(rows) < len(raw):
        print(f"⚠️  {csv_path}: rows without a keyword, skipped: {len(raw) - len(rows)}")
    return rows


def group_by_category(rows: list[dict]) -> dict[str, list[dict]]:
    """Группирует строки по категориям."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["category"]].append(row)
    return dict(grouped)


def shared_keywords(rows: list[dict], lang: str) -> list[dict[str, str]]:
    """Keywords that stand in several categories, each as {category: its spelling}.

    Synonyms are not counted: they only reword a keyword.
    """
    found: dict[tuple[str, ...], dict[str, str]] = defaultdict(dict)
    for row in rows:
        if row["type"] == "keyword" and row["category"] != "uncategorized":
            places = found[duplicate_key(row["keyword"], lang)]
            places.setdefault(row["category"], row["keyword"])
    return [places for places in found.values() if len(places) > 1]


def find_clean_json_path(category: str, categories_dir: Path) -> Path | None:
    """Находит путь к _clean.json для категории."""
    # Direct path
    direct = categories_dir / category / "data" / f"{category}_clean.json"
    if direct.exists():
        return direct

    # Search nested
    for path in categories_dir.rglob(f"{category}_clean.json"):
        return path

    return None


def build_keywords_list(rows: list[dict]) -> list[dict]:
    """Строит список keywords из строк CSV."""
    keywords = []
    for row in rows:
        if row["type"] == "keyword":
            kw = {"keyword": row["keyword"], "volume": row["volume"]}
            if row.get("use_in"):
                kw["use_in"] = row["use_in"]
            keywords.append(kw)

    return sorted(keywords, key=lambda x: x["volume"] or 0, reverse=True)


def build_synonyms_list(rows: list[dict]) -> list[dict]:
    """Строит список synonyms из строк CSV."""
    synonyms = []
    for row in rows:
        if row["type"] == "synonym":
            syn = {"keyword": row["keyword"], "volume": row["volume"]}
            if row.get("use_in"):
                syn["use_in"] = row["use_in"]
            synonyms.append(syn)

    return sorted(synonyms, key=lambda x: x["volume"] or 0, reverse=True)


def merge_entries(
    old_groups: dict[str, list[dict]], csv_entries: list[dict], new_group: str
) -> tuple[dict[str, list[dict]], list[tuple[str, str]]]:
    """Applies CSV entries (volume DESC) to the file's groups; returns (groups, changes).

    A CSV entry matches a file entry by exact spelling first, then by keyword_key. A
    matched entry keeps its place and its other fields (intent, ...); keyword, volume and
    a non-empty use_in come from the CSV; an empty volume cell (None) is null, never 0. A CSV
    entry the file lacks is appended to new_group; one whose keyword_key is already used is
    a repeat: it only raises the volume to the highest.

    A file entry the CSV lacks is dropped, but a second spelling of a used key stays:
    merge_master writes one row for all spellings of a key. It stays as is, only a key with
    no volume in the CSV loses it in every spelling, else merge_master brings it back.

    changes: (sign, text) with "+" added, "-" dropped, "~" changed, "=" note, no change.
    """
    by_spelling: dict[str, tuple[str, int]] = {}
    by_key: dict[str, tuple[str, int]] = {}
    for group in sorted(old_groups, key=lambda g: g != "primary"):
        for i, entry in enumerate(old_groups[group]):
            by_spelling.setdefault(entry["keyword"], (group, i))
            by_key.setdefault(keyword_key(entry["keyword"]), (group, i))

    matched: dict[tuple[str, int], dict] = {}
    used: dict[str, dict] = {}
    rest = []
    for row in csv_entries:
        pos = by_spelling.get(row["keyword"])
        if pos is None or pos in matched:
            rest.append(row)
        else:
            matched[pos] = row
            used.setdefault(keyword_key(row["keyword"]), row)

    added = []
    changes = []
    for row in rest:
        key = keyword_key(row["keyword"])
        if key in used:
            if row["volume"] is not None:
                used[key]["volume"] = max(used[key]["volume"] or 0, row["volume"])
            changes.append(("=", f"{row['keyword']!r} ({row['volume']}): repeated CSV row"))
            continue
        used[key] = row
        if key in by_key:
            matched[by_key[key]] = row
        else:
            added.append(row)

    result: dict[str, list[dict]] = {}
    for group, items in old_groups.items():
        result[group] = []
        where = f" [{group}]" if group else ""
        for i, old in enumerate(items):
            name = f"{old['keyword']!r}{where}"
            if (group, i) in matched:
                row = matched[(group, i)]
                if row["volume"] is None and "volume" not in old:
                    row = {field: row[field] for field in row if field != "volume"}
                new = {**old, **row}
                diff = [
                    f"{field} {old.get(field)!r} → {new.get(field)!r}"
                    for field in ("keyword", "volume", "use_in")
                    if old.get(field) != new.get(field)
                ]
                if diff:
                    changes.append(("~", f"{name}: {', '.join(diff)}"))
                result[group].append(new)
            elif keyword_key(old["keyword"]) in used and by_spelling[old["keyword"]] == (group, i):
                changes.append(("=", f"{name}: kept, the CSV has another spelling of it"))
                volume = old.get("volume")
                if volume is not None and used[keyword_key(old["keyword"])]["volume"] is None:
                    changes.append(("~", f"{name}: volume {volume} → None"))
                    old = {**old, "volume": None}
                result[group].append(old)
            else:
                changes.append(("-", f"{name} ({old.get('volume')})"))

    if added:
        result.setdefault(new_group, []).extend(added)
        where = f" [{new_group}]" if new_group else ""
        changes += [("+", f"{row['keyword']!r}{where} ({row['volume']})") for row in added]
    return result, changes


def sync_category(category: str, rows: list[dict], categories_dir: Path) -> dict:
    """Готовит синхронизацию одной категории, файл не пишет. Возвращает статистику.

    CSV задаёт состав ключей и синонимов, их volume и непустой use_in; всё прочее в файле
    (группы keywords, порядок и поля ключей вроде intent, meta, excluded) сохраняется.
    Старый плоский список keywords сортируется по volume: его главный ключ — самый частотный;
    stats.total_volume и stats.after (если ключ есть) пересчитываются по новым ключам,
    если stats есть.

    path и data в статистике: файл и его новые данные; updated: данные изменились.

    changes в статистике: (sign, kind, text), знаки см. merge_entries; new: файла ещё нет.
    """
    clean_path = find_clean_json_path(category, categories_dir)
    new = clean_path is None

    if not clean_path:
        # Create new file: keywords as a dict of groups
        clean_path = categories_dir / category / "data" / f"{category}_clean.json"
        existing: dict = {"id": category, "name": category}
    else:
        existing = read_clean_json(clean_path)

    # Build new keywords/synonyms
    new_keywords = build_keywords_list(rows)
    new_synonyms = build_synonyms_list(rows)

    # Stats
    old_kw_count = len(keyword_entries(existing))
    old_syn_count = len(existing.get("synonyms", []))

    # Update in place of the file's own shape: dict of groups stays dict, flat stays flat
    old_groups = keyword_groups(existing)
    new_group = FLAT_GROUP if FLAT_GROUP in old_groups else NEW_KEYWORD_GROUP
    updated = copy.deepcopy(existing)
    groups, kw_changes = merge_entries(old_groups, new_keywords, new_group)
    changes = [(sign, "keyword", text) for sign, text in kw_changes]
    if new_group == FLAT_GROUP:
        by_volume = sorted(groups[FLAT_GROUP], key=lambda x: x.get("volume") or 0, reverse=True)
        if by_volume != groups[FLAT_GROUP]:
            changes.append(("~", "order", "of the flat keywords list: by volume, highest first"))
            groups[FLAT_GROUP] = by_volume
    set_keyword_groups(updated, groups)
    if new_synonyms or "synonyms" in existing:
        synonyms, syn_changes = merge_entries(
            {FLAT_GROUP: existing.get("synonyms", [])}, new_synonyms, FLAT_GROUP
        )
        updated["synonyms"] = synonyms[FLAT_GROUP]
        changes += [(sign, "synonym", text) for sign, text in syn_changes]
    refresh_stats_totals(updated)
    if updated.get("stats") != existing.get("stats"):
        changes.append(("~", "stats", f"{existing['stats']} → {updated['stats']}"))

    return {
        "category": category,
        "new": new,
        "path": clean_path,
        "data": updated,
        "keywords_before": old_kw_count,
        "keywords_after": len(keyword_entries(updated)),
        "synonyms_before": old_syn_count,
        "synonyms_after": len(updated.get("synonyms", [])),
        "updated": updated != existing,
        "changes": changes,
    }


def main(argv: list[str] | None = None):
    import argparse

    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords sync",
        description="Sync master CSV to _clean.json files",
    )
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    parser.add_argument("--csv", type=Path, help="Master CSV path (default: of --lang)")
    parser.add_argument("--categories-dir", type=Path, help="Categories dir (default: of --lang)")
    parser.add_argument("--apply", action="store_true", help="Apply changes (default: dry-run)")
    parser.add_argument("--categories", type=str, help="Comma-separated list of categories to sync")
    args = parser.parse_args(argv)
    exit_on_broken_project()
    uk = args.lang == "uk"
    csv_path = args.csv or (UK_CSV if uk else DEFAULT_CSV)
    categories_dir = args.categories_dir or (UK_CATEGORIES_DIR if uk else CATEGORIES_DIR)

    if not csv_path.exists():
        sys.exit(f"❌ Master CSV of --lang {args.lang} not found: {csv_path.absolute()}")

    dry_run = not args.apply

    if dry_run:
        print("🔍 DRY-RUN mode (use --apply to make changes)\n")
    else:
        print("📝 APPLYING changes\n")

    print(f"Loading {csv_path}...")
    rows = load_master_csv(csv_path)
    print(f"Loaded {len(rows)} rows")

    selected = None
    if args.categories is not None:
        selected = {slug.strip() for slug in args.categories.split(",")}

    grouped = group_by_category(rows)
    in_files = {
        path.name.removesuffix("_clean.json"): path for path in categories_dir.rglob("*_clean.json")
    }

    errors = [f"{csv_path}: {error}" for error in row_errors(rows)]
    for slug in sorted(selected or ()):
        if error := slug_error(slug):
            errors.append(f"--categories: {error}")
        elif slug not in grouped and slug not in in_files:
            errors.append(f"--categories: {slug}: no CSV rows and no _clean.json")
    if errors:
        sys.exit("Nothing written, fix the input first:\n  " + "\n  ".join(errors))

    print(f"Found {len(grouped)} categories\n")

    # A full sync only reports these, by file name: it never reads them
    without_rows = sorted(set(in_files) - set(grouped)) if selected is None else []

    # Filter categories if specified; a selected file without CSV rows gets cleared
    if selected is not None:
        grouped = {slug: grouped.get(slug, []) for slug in selected}
        print(f"Filtering to {len(grouped)} categories\n")

    # Skip uncategorized
    if "uncategorized" in grouped:
        print(f"⚠️  Skipping {len(grouped['uncategorized'])} uncategorized keywords\n")
        del grouped["uncategorized"]

    # Read every file before the first write: a broken one stops the run with nothing written
    try:
        plans = [
            (cat_rows, sync_category(category, cat_rows, categories_dir))
            for category, cat_rows in sorted(grouped.items())
        ]
    except ValueError as e:
        sys.exit(f"❌ {e}")

    updated = 0
    totals: Counter[tuple[str, str]] = Counter()

    for cat_rows, stats in plans:
        if not dry_run and stats["updated"]:
            write_json_atomic(stats["path"], stats["data"])
        updated += stats["updated"]
        totals.update((sign, kind) for sign, kind, _ in stats["changes"])

        if stats["updated"] or stats["changes"] or not cat_rows:
            print(
                f"  {stats['category']}: kw {stats['keywords_before']}→{stats['keywords_after']}, "
                f"syn {stats['synonyms_before']}→{stats['synonyms_after']}"
                + ("" if cat_rows else " (no CSV rows)")
                + (" (new category)" if stats["new"] else "")
            )
            for sign, kind, text in stats["changes"]:
                print(f"    {sign} {kind} {text}")

    for slug in without_rows:
        if error := slug_error(slug):
            print(f"⚠️  {in_files[slug]}: bad file name, {error}; file left as is")
        else:
            print(f"⚠️  {slug}: no CSV rows, file left as is; to clear it: --categories {slug}")

    for places in shared_keywords(rows, args.lang):
        if selected is None or selected & set(places):
            where = ", ".join(f"{keyword!r} [{slug}]" for slug, keyword in places.items())
            print(f"⚠️  same keyword in {len(places)} categories: {where}")

    print(f"\n{'Would update' if dry_run else 'Updated'}: {updated} categories")
    for title, kind in (("Keywords", "keyword"), ("Synonyms", "synonym")):
        print(f"{title}: +{totals['+', kind]} / -{totals['-', kind]} / ~{totals['~', kind]}")

    if dry_run:
        print("\n💡 Run with --apply to make changes")


if __name__ == "__main__":
    main()
