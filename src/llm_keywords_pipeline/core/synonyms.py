#!/usr/bin/env python3
"""
core/synonyms.py — Unified tool for synonym analysis and cleanup.

Usage:
    uv run llm-keywords synonyms report   # write the duplicates report
    uv run llm-keywords synonyms analyze  # same as report
    uv run llm-keywords synonyms cleanup  # move the duplicates to synonyms

Each command takes --lang ru|uk after its name (default: the only one in
[project] languages of project.toml, else ru).
"""

import argparse
import copy
import sys
from collections import defaultdict
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import (
    FLAT_GROUP,
    keyword_groups,
    main_keyword,
    read_clean_json,
    refresh_stats_totals,
    write_json_atomic,
)
from llm_keywords_pipeline.core.config import PROJECT_ROOT, TASKS_DIR, UK_CATEGORIES_DIR
from llm_keywords_pipeline.core.duplicate_key import duplicate_key
from llm_keywords_pipeline.core.project import exit_on_broken_project, only_language

# =============================================================================
# Configuration
# =============================================================================

CATEGORIES_DIR = PROJECT_ROOT / "categories"
REPORT_FILE = TASKS_DIR / "synonym_cleanup_report.md"
UK_REPORT_FILE = TASKS_DIR / "uk_synonym_cleanup_report.md"

# Groups whose duplicates are looked for, and the flat list of an old file; any other group stays
SECTIONS = (FLAT_GROUP, "primary", "secondary", "supporting", "commercial")

# =============================================================================
# Logic: Analysis & Proposal
# =============================================================================


def analyze_category(category_path: Path, lang: str) -> dict | None:
    """
    Analyzes a category for synonym clusters.
    Returns dict with proposed changes, or None, with a message, when it has no _clean.json.
    """
    slug = category_path.name
    clean_json_path = category_path / "data" / f"{slug}_clean.json"

    if not clean_json_path.exists():
        print(f"⚠️  {slug}: skipped, no {clean_json_path}")
        return None

    data = read_clean_json(clean_json_path)

    keywords_flat = []

    # Flatten all keywords with metadata
    groups = keyword_groups(data)
    main = main_keyword(data)
    for section in SECTIONS:
        for index, k in enumerate(groups.get(section, [])):
            # Work with copy to not mutate original immediately if we passed a ref
            k_copy = k.copy()
            k_copy["original_section"] = section
            k_copy["original_index"] = index
            k_copy["is_main"] = k is main
            keywords_flat.append(k_copy)

    clusters = defaultdict(list)
    for k in keywords_flat:
        clusters[duplicate_key(k["keyword"], lang)].append(k)

    proposed_changes = []

    for norm, group in clusters.items():
        if len(group) < 2:
            continue

        # Sort group to find winner:
        # the main keyword, then primary, then high volume, then shorter length
        group.sort(
            key=lambda x: (
                not x["is_main"],
                x["original_section"] != "primary",
                -(x.get("volume") or 0),
                len(x["keyword"]),
            )
        )

        winner = group[0]
        losers = group[1:]

        # Create change record
        change_record = {"winner": winner, "losers": losers, "norm_key": norm}
        proposed_changes.append(change_record)

    return {
        "slug": slug,
        "path": category_path,
        "changes": proposed_changes,
        "total_keywords": len(keywords_flat),
        "clean_json_path": clean_json_path,
        "original_data": data,
    }


def generate_report(lang: str = "ru"):
    """Generates a Markdown report of potential duplicate synonyms."""
    categories_dir = UK_CATEGORIES_DIR if lang == "uk" else CATEGORIES_DIR
    report_file = UK_REPORT_FILE if lang == "uk" else REPORT_FILE
    print("generating report...")
    report_lines = ["# Synonym Cleanup Report\n"]
    report_lines.append("| Category | Total Keys | Clusters Found | Details |")
    report_lines.append("|---|---|---|---|")

    cats = sorted([d for d in categories_dir.iterdir() if d.is_dir()])
    failed = []

    count_cats = 0
    count_clusters = 0

    for cat_path in cats:
        try:
            result = analyze_category(cat_path, lang)
        except (OSError, ValueError) as e:
            failed.append(f"❌ Not in the report: {e}")
            continue
        if not result or not result["changes"]:
            continue

        count_cats += 1
        count_clusters += len(result["changes"])

        # Detailed breakdown
        details_list = []
        for c in result["changes"]:
            w = c["winner"]
            # "-": the volume is not known, it is not 0
            keep, *move = [
                f"`{k['keyword']}` ({'-' if k.get('volume') is None else k['volume']})"
                for k in (w, *c["losers"])
            ]
            details_list.append(f"**Keep**: {keep} vs **Move to synonyms**: {', '.join(move)}")

        details_str = "<br>".join(details_list)
        report_lines.append(
            f"| {result['slug']} | {result['total_keywords']} | {len(result['changes'])} | {details_str} |"
        )

    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"✅ Report generated at {report_file}")
    print(f"Found {count_clusters} clusters in {count_cats} categories.")
    if failed:
        sys.exit("\n".join(failed))


# =============================================================================
# Logic: Fix / Cleanup
# =============================================================================


def add_synonym(data: dict, entry: dict) -> None:
    """Add a keyword entry to the synonyms list; one it has only gets what it lacks.

    Compared by exact spelling: sync keeps every spelling of one key. The highest known
    volume stays.
    """
    synonyms = data.setdefault("synonyms", [])
    old = next((s for s in synonyms if s["keyword"] == entry["keyword"]), None)
    if old is None:
        synonyms.append(entry)
        return
    volumes = [e["volume"] for e in (old, entry) if e.get("volume") is not None]
    old.update({**entry, **old})
    if volumes:
        old["volume"] = max(volumes)


def _named(entry: dict) -> str:
    section = entry["original_section"]
    return f"'{entry['keyword']}'" + (f" ({section})" if section else "")


def apply_cleanup(result: dict) -> int:
    """
    Applies the changes analyze_category found in a single category: the winner stays as it is,
    the losers move to the top-level synonyms list.
    """
    data = result["original_data"]
    groups = keyword_groups(data)

    # Entries to move by position: the winner may have the same spelling as a loser
    positions_to_move = set()
    for c in result["changes"]:
        for loser in c["losers"]:
            position = (loser["original_section"], loser["original_index"])
            positions_to_move.add(position)
            add_synonym(data, groups[position[0]][position[1]])

    for section in {section for section, _ in positions_to_move}:
        groups[section][:] = [
            k
            for index, k in enumerate(groups[section])
            if (section, index) not in positions_to_move
        ]

    old_stats = copy.copy(data.get("stats"))
    refresh_stats_totals(data)

    write_json_atomic(result["clean_json_path"], data)

    for c in result["changes"]:
        winner = c["winner"]
        for loser in c["losers"]:
            print(f"   {result['slug']}: moved {_named(loser)} to synonyms, kept {_named(winner)}")

    if data.get("stats") != old_stats:
        print(f"   {result['slug']}: stats {old_stats} → {data['stats']}")

    return len(positions_to_move)


def run_cleanup(lang: str = "ru"):
    """Runs cleanup for all categories of the language."""
    categories_dir = UK_CATEGORIES_DIR if lang == "uk" else CATEGORIES_DIR
    print("🧹 Running synonym cleanup...")
    cats = sorted([d for d in categories_dir.iterdir() if d.is_dir()])

    total_moved = 0
    categories_affected = 0

    # Read every file before the first write: a broken one stops the run with nothing written
    try:
        results = [analyze_category(cat_path, lang) for cat_path in cats]
    except ValueError as e:
        sys.exit(f"❌ Nothing written: {e}")

    for result in results:
        if result and result["changes"]:
            moved = apply_cleanup(result)
            print(f"   Fixed {result['slug']}: moved {moved} duplicates to synonyms")
            total_moved += moved
            categories_affected += 1

    print("\n✅ Cleanup complete.")
    print(f"Categories affected: {categories_affected}")
    print(f"Total duplicates moved to synonyms: {total_moved}")


# =============================================================================
# Main
# =============================================================================


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords synonyms",
        description="Synonym Analysis & Cleanup Tool",
    )
    lang_option = argparse.ArgumentParser(add_help=False)
    lang_option.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # Command: report
    subparsers.add_parser("report", parents=[lang_option], help="Generate synonym overlap report")

    # Command: cleanup
    subparsers.add_parser("cleanup", parents=[lang_option], help="Move the duplicates to synonyms")

    # Command: analyze (same as report)
    subparsers.add_parser(
        "analyze", parents=[lang_option], help="Same as report: writes the report file"
    )

    args = parser.parse_args(argv)
    exit_on_broken_project()

    if args.command:
        categories_dir = UK_CATEGORIES_DIR if args.lang == "uk" else CATEGORIES_DIR
        if not categories_dir.is_dir():
            sys.exit(f"❌ Directory not found: {categories_dir}")

    if args.command == "report":
        generate_report(args.lang)
    elif args.command == "cleanup":
        print("⚠️  This will modify _clean.json files. Make sure you have a backup!")
        try:
            confirm = input("Type 'yes' to proceed: ")
        except EOFError:
            print()
            sys.exit(
                "❌ Nothing written, no answer. Check the report, then without a terminal: "
                f"echo yes | uv run llm-keywords synonyms cleanup --lang {args.lang}"
            )
        if confirm.lower() == "yes":
            run_cleanup(args.lang)
        else:
            print("Aborted.")
    elif args.command == "analyze":
        generate_report(args.lang)  # Reuse report logic
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
