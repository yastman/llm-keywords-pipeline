#!/usr/bin/env python3
"""
synonym_tools.py — Unified tool for synonym analysis and cleanup.

Usage:
    uv run python -m llm_keywords_pipeline.core.synonyms report   # write the duplicates report
    uv run python -m llm_keywords_pipeline.core.synonyms analyze  # same as report
    uv run python -m llm_keywords_pipeline.core.synonyms cleanup  # remove the duplicates
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import refresh_stats_totals
from llm_keywords_pipeline.core.config import PROJECT_ROOT, TASKS_DIR
from llm_keywords_pipeline.core.coverage import keyword_key
from llm_keywords_pipeline.core.project import get_project

# =============================================================================
# Configuration
# =============================================================================

CATEGORIES_DIR = PROJECT_ROOT / "categories"
REPORT_FILE = TASKS_DIR / "synonym_cleanup_report.md"

# Niche terms dropped before comparing and word stems: [synonyms] strip_terms / stems of
# <data root>/project.toml (none by default).
STOP_WORDS = {"для", "в", "на", "под", "с", "от"}

# =============================================================================
# Logic: Normalization
# =============================================================================


def normalize_keyword(keyword: str) -> str:
    """
    Creates a canonical fingerprint of the keyword for comparison.
    1. keyword_key (casefold, NFKC, apostrophes, ё->е, spaces)
    2. Remove [synonyms] strip_terms of project.toml
    3. Remove stop words
    4. Stem by [synonyms] stems of project.toml (word prefix -> stem)
    5. Sort words
    """
    project = get_project()
    text = keyword_key(keyword)

    # 1. Remove configured niche terms
    # Sort by length desc to handle multi-word phrases first
    sorted_synonyms = sorted(project.synonym_strip_terms, key=len, reverse=True)
    for syn in sorted_synonyms:
        text = re.sub(rf"\b{re.escape(syn)}\b", " ", text)

    # 2. Remove stop words
    # Use word boundaries to avoid replacing inside words
    for sw in STOP_WORDS:
        text = re.sub(rf"\b{sw}\b", " ", text)

    # 3. Clean up spaces and split
    words = [w for w in re.split(r"\s+", text) if w.strip()]

    # 4. Handle configured stemming/variations
    normalized_words = []
    for w in words:
        stem = next((s for p, s in project.synonym_stems.items() if w.startswith(p)), w)
        normalized_words.append(stem)

    # 5. Sort to handle word order
    normalized_words.sort()

    return " ".join(normalized_words)


# =============================================================================
# Logic: Analysis & Proposal
# =============================================================================


def analyze_category(category_path: Path) -> dict | None:
    """
    Analyzes a category for synonym clusters.
    Returns dict with proposed changes or None.
    """
    slug = category_path.name
    clean_json_path = category_path / "data" / f"{slug}_clean.json"

    if not clean_json_path.exists():
        return None

    try:
        data = json.loads(clean_json_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Error reading {clean_json_path}: {e}")
        return None

    keywords_flat = []

    # Flatten all keywords with metadata
    sections = ["primary", "secondary", "supporting", "commercial"]
    for section in sections:
        if section in data.get("keywords", {}):
            for index, k in enumerate(data["keywords"][section]):
                # Work with copy to not mutate original immediately if we passed a ref
                k_copy = k.copy()
                k_copy["original_section"] = section
                k_copy["original_index"] = index
                keywords_flat.append(k_copy)

    # Group by normalized key
    clusters = defaultdict(list)
    for k in keywords_flat:
        norm = normalize_keyword(k["keyword"])
        if not norm:  # If empty (e.g. just "avto"), use original
            norm = keyword_key(k["keyword"])
        clusters[norm].append(k)

    proposed_changes = []

    for norm, group in clusters.items():
        if len(group) < 2:
            continue

        # Sort group to find winner:
        # primary[0] (the main keyword), then primary, then high volume, then shorter length
        group.sort(
            key=lambda x: (
                (x["original_section"], x["original_index"]) != ("primary", 0),
                x["original_section"] != "primary",
                -x.get("volume", 0),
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


def generate_report():
    """Generates a Markdown report of potential duplicate synonyms."""
    print("generating report...")
    report_lines = ["# Synonym Cleanup Report\n"]
    report_lines.append("| Category | Total Keys | Clusters Found | Details |")
    report_lines.append("|---|---|---|---|")

    # glob, not iterdir: a new data root may have no categories/ yet
    cats = sorted([d for d in CATEGORIES_DIR.glob("*") if d.is_dir()])

    count_cats = 0
    count_clusters = 0

    for cat_path in cats:
        result = analyze_category(cat_path)
        if not result or not result["changes"]:
            continue

        count_cats += 1
        count_clusters += len(result["changes"])

        # Detailed breakdown
        details_list = []
        for c in result["changes"]:
            w = c["winner"]
            l_str = ", ".join(
                [f"`{loser['keyword']}` ({loser['volume']})" for loser in c["losers"]]
            )
            details_list.append(f"**Keep**: `{w['keyword']}` ({w['volume']}) vs **Drop**: {l_str}")

        details_str = "<br>".join(details_list)
        report_lines.append(
            f"| {result['slug']} | {result['total_keywords']} | {len(result['changes'])} | {details_str} |"
        )

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"✅ Report generated at {REPORT_FILE}")
    print(f"Found {count_clusters} clusters in {count_cats} categories.")


# =============================================================================
# Logic: Fix / Cleanup
# =============================================================================


def apply_cleanup(category_path: Path):
    """
    Applies synonym cleanup to a single category.
    Merges losers into winner (sum volume?) or just drops losers.
    Current logic: Keep winner, drop losers.
    """
    result = analyze_category(category_path)
    if not result or not result["changes"]:
        return 0

    data = result["original_data"]

    # Entries to remove by position: the winner may have the same spelling as a loser
    positions_to_remove = set()
    for c in result["changes"]:
        for loser in c["losers"]:
            positions_to_remove.add((loser["original_section"], loser["original_index"]))

    for section in {section for section, _ in positions_to_remove}:
        data["keywords"][section] = [
            k
            for index, k in enumerate(data["keywords"][section])
            if (section, index) not in positions_to_remove
        ]

    refresh_stats_totals(data)

    # Save
    with open(result["clean_json_path"], "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    for c in result["changes"]:
        winner = c["winner"]
        for loser in c["losers"]:
            print(
                f"   {result['slug']}: removed '{loser['keyword']}' ({loser['original_section']}), "
                f"kept '{winner['keyword']}' ({winner['original_section']})"
            )

    return len(positions_to_remove)


def run_cleanup():
    """Runs cleanup for all categories."""
    print("🧹 Running synonym cleanup...")
    cats = sorted([d for d in CATEGORIES_DIR.iterdir() if d.is_dir()])

    total_removed = 0
    categories_affected = 0

    for cat_path in cats:
        removed = apply_cleanup(cat_path)
        if removed > 0:
            print(f"   Fixed {cat_path.name}: removed {removed} duplicates")
            total_removed += removed
            categories_affected += 1

    print("\n✅ Cleanup complete.")
    print(f"Categories affected: {categories_affected}")
    print(f"Total duplicates removed: {total_removed}")


# =============================================================================
# Main
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.core.synonyms",
        description="Synonym Analysis & Cleanup Tool",
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # Command: report
    subparsers.add_parser("report", help="Generate synonym overlap report")

    # Command: cleanup
    subparsers.add_parser("cleanup", help="Apply cleanup to remove duplicates")

    # Command: analyze (same as report)
    subparsers.add_parser("analyze", help="Same as report: writes the report file")

    args = parser.parse_args()

    if args.command == "report":
        generate_report()
    elif args.command == "cleanup":
        print("⚠️  This will modify _clean.json files. Make sure you have a backup!")
        confirm = input("Type 'yes' to proceed: ")
        if confirm.lower() == "yes":
            run_cleanup()
        else:
            print("Aborted.")
    elif args.command == "analyze":
        generate_report()  # Reuse report logic
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
