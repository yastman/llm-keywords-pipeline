#!/usr/bin/env python3
"""
analyze/category.py — Category Analysis for LLM (Google 2025 Approach)

Анализирует категорию и выдаёт рекомендации для LLM.
НЕ использует tier-based подход. Вместо этого — адаптивный анализ.

D+E Fallback Pattern:
1. Сначала ищет _clean.json (12 clustered keywords)
2. Затем ищет raw .json (52 keywords)
3. Fallback на структурный CSV если JSON нет (только ru: ключи в нём русские)

Принцип (Google December 2025):
- Depth over length
- Editorial content = buying guide
- Intent matching > keyword density
- Relative usefulness

Output:
- JSON с метриками и рекомендациями для LLM

Usage:
    uv run llm-keywords brief <slug>
    uv run llm-keywords brief <slug> --json
    uv run llm-keywords brief <slug> --lang uk
    uv run llm-keywords brief --list [--lang uk]

For --lang uk only uk/categories JSON is read (no CSV fallback).
"""

import argparse
import csv
import io
import json
import sys
from datetime import UTC, datetime
from difflib import get_close_matches
from pathlib import Path

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.clean_json import (
    FLAT_GROUP,
    keyword_groups,
    main_keyword,
    parse_volume,
    read_clean_json,
)
from llm_keywords_pipeline.core.config import (
    PROJECT_ROOT,
    QUALITY_THRESHOLDS,
    get_adaptive_coverage_target,
)
from llm_keywords_pipeline.core.project import exit_on_broken_project, get_project, only_language
from llm_keywords_pipeline.core.seo import (
    get_commercial_modifiers,
    get_mappings_for_lang,
    slug_for,
)
from llm_keywords_pipeline.sync.update_volume import NO_VOLUME

# =============================================================================
# Configuration
# =============================================================================

DEFAULT_EDITORIAL_TONE = "эксперт-консультант магазина"
NO_CSV = "⚠️  [paths] semantics_csv of project.toml: no file {}"


# Language-specific paths
def get_categories_dir(lang: str = "ru") -> Path:
    """Get categories directory based on language."""
    if lang == "uk":
        return PROJECT_ROOT / "uk" / "categories"
    return PROJECT_ROOT / "categories"


# =============================================================================
# D+E Fallback: Load keywords from best available source
# =============================================================================


def load_keywords_file(slug: str, lang: str) -> tuple[list[dict], str, dict | None] | None:
    """Steps 1 and 2 of load_keywords_for_slug; None when the category has no JSON file."""
    categories_dir = get_categories_dir(lang)
    category_dir = categories_dir / slug / "data"

    # 1. Try _clean.json first (preferred)
    clean_json = category_dir / f"{slug}_clean.json"
    if clean_json.exists():
        data = read_clean_json(clean_json)

        # Extract keywords from clean format (clustered).
        # Clean JSON in this project includes 12 keywords total:
        # primary + secondary + supporting + commercial (meta-only).
        keywords = []
        groups = keyword_groups(data)
        for category in [FLAT_GROUP, "primary", "secondary", "supporting", "commercial"]:
            for kw in groups.get(category, []):
                # Commercial keywords are meta-only by convention.
                use_in = kw.get("use_in")
                target = 0 if use_in == "meta_only" else kw.get("target", 1)
                keywords.append(
                    {
                        "keyword": kw["keyword"],
                        "volume": kw.get("volume"),
                        "cluster": kw.get("cluster", "unknown"),
                        "target": target,
                        "group": category,
                        "use_in": use_in,
                    }
                )

        extra_data = {
            "name": data.get("name"),
            "entity_dictionary": data.get("entity_dictionary"),
            "content_rules": data.get("content_rules"),
            "stats": data.get("stats"),
        }

        return keywords, "clean_json", extra_data

    # 2. Try raw .json
    raw_json = category_dir / f"{slug}.json"
    if raw_json.exists():
        data = read_clean_json(raw_json)

        # Extract keywords from raw format
        keywords = []
        groups = keyword_groups(data)
        for category in [FLAT_GROUP, "primary", "secondary", "supporting", "commercial"]:
            for kw in groups.get(category, []):
                keywords.append(
                    {
                        "keyword": kw["keyword"],
                        "volume": kw.get("volume"),
                        "group": category,
                        "use_in": kw.get("use_in"),
                    }
                )

        return keywords, "raw_json", None

    return None


def load_keywords_for_slug(slug: str, lang: str = "ru") -> tuple[list[dict], str, dict | None]:
    """
    D+E Fallback Pattern: Load keywords from best available source.

    Priority:
    1. {slug}_clean.json — clustered (12 keywords)
    2. {slug}.json — raw parsed (52 keywords)
    3. CSV fallback (ru only)

    Args:
        slug: Category slug
        lang: Language code ("ru" or "uk")

    Returns:
        Tuple[List[Dict], str, Optional[Dict]]:
            - keywords list (normalized to {keyword, volume}; JSON entries also carry "group")
            - source: "clean_json", "raw_json", "csv", or "none" (uk, no JSON)
            - extra_data: name, entity_dictionary, content_rules, stats (from clean.json)
    """
    loaded = load_keywords_file(slug, lang)
    if loaded:
        return loaded

    # 3. Fallback to the structure CSV; its keywords are Russian, so never for uk
    semantics_csv = config.SEMANTICS_CSV
    if lang == "uk" or semantics_csv is None:
        return [], "none", None
    if not semantics_csv.is_file():
        print(NO_CSV.format(semantics_csv), file=sys.stderr)
        return [], "none", None

    categories = read_semantics_csv(str(semantics_csv))
    slugs = {name: slug_for(name) for name in categories}
    print_slug_hints(slugs, slug)
    keywords = next((kws for name, kws in categories.items() if slugs[name] == slug), [])

    return keywords, "csv", None


# =============================================================================
# CSV Parser
# =============================================================================


def read_semantics_csv(csv_path: str) -> dict[str, list[dict]]:
    """
    Читает CSV семантики и возвращает keywords по категориям L3.

    Тире вместо частоты: нет данных, volume None. Ключ с другой ячейкой без числа пропускается
    и называется в stderr. Файл не в UTF-8 или с «;»: ValueError с путём.
    """
    categories: dict[str, list[dict]] = {}
    current_l3: str | None = None
    skipped: list[str] = []

    try:
        text = Path(csv_path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        raise ValueError(f"{csv_path}: not UTF-8; save it as CSV in UTF-8") from e
    # A row phrase;count;volume, whatever commas the phrase holds; «;» inside a phrase gives none
    for cells in csv.reader(io.StringIO(text), delimiter=";"):
        if len(cells) < 3:
            continue
        count, volume = cells[1].strip(), cells[2].strip()
        if (not count or count.isdigit()) and (
            volume in NO_VOLUME or parse_volume(volume) is not None
        ):
            raise ValueError(f"{csv_path}: the separator is «;»; save it as CSV with commas")

    with io.StringIO(text) as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or all((not cell) or (not cell.strip()) for cell in row):
                continue

            if not row[0] or not row[0].strip():
                continue

            phrase = row[0].strip()
            volume_str = row[2].strip() if len(row) > 2 else ""

            # Detect L3 category
            if phrase.startswith("L3:"):
                current_l3 = phrase.replace("L3:", "").strip()
                if current_l3 not in categories:
                    categories[current_l3] = []
                continue

            # Skip L1, L2 headers
            if phrase.startswith("L1:") or phrase.startswith("L2:"):
                current_l3 = None
                continue

            # Skip SEO filter headers
            if phrase.startswith("SEO-Фильтр:"):
                continue

            # Skip boundary rows
            count_str = row[1].strip() if len(row) > 1 else ""
            if (
                current_l3
                and phrase.lower() == "категория"
                and count_str.isdigit()
                and not volume_str
            ):
                current_l3 = None
                continue

            if not current_l3:
                continue

            # Skip subsection headers
            if count_str and not volume_str:
                continue

            volume = parse_volume(volume_str)
            if volume is None and (not volume_str or volume_str not in NO_VOLUME):
                skipped.append(f"«{phrase}» {volume_str!r}")
                continue

            categories[current_l3].append({"keyword": phrase, "volume": volume})

    if skipped:
        print(
            f"⚠️  {csv_path}: keywords skipped, the volume is not a number: {', '.join(skipped)}",
            file=sys.stderr,
        )
    return categories


# =============================================================================
# Intent-based Keyword Split (v8.4)
# =============================================================================


def is_commercial_keyword(keyword: str, lang: str = "ru") -> bool:
    """Check if keyword has commercial intent (купить, цена, etc.)."""
    kw_lower = keyword.lower()
    modifiers = get_commercial_modifiers(lang)
    return any(mod in kw_lower for mod in modifiers)


def split_keywords_by_intent(
    keywords: list[dict], lang: str = "ru"
) -> tuple[list[dict], list[dict]]:
    """
    Split keywords into core (topic/editorial) and commercial (transactional).

    Commercial: use_in meta_only or the commercial group. Any other group is core.
    Only entries without a group are split by commercial modifiers (купить/цена/заказать/etc.).

    Returns:
        Tuple[core_keywords, commercial_keywords]
    """
    core = []
    commercial = []

    for kw in keywords:
        group = kw.get("group", FLAT_GROUP)
        if (
            kw.get("use_in") == "meta_only"
            or group == "commercial"
            or (group == FLAT_GROUP and is_commercial_keyword(kw["keyword"], lang))
        ):
            commercial.append(kw)
        else:
            core.append(kw)

    return core, commercial


# =============================================================================
# Analysis Functions (Google 2025 Approach)
# =============================================================================


def analyze_keywords(keywords: list[dict], lang: str = "ru") -> dict:
    """
    Анализирует семантику категории.

    Args:
        keywords: List of keyword dicts
        lang: Language code ("ru" or "uk")

    Returns:
        Dict с метриками и рекомендациями
    """
    count = len(keywords)
    total_volume = sum(kw["volume"] or 0 for kw in keywords)

    # Sort by volume
    sorted_kws = sorted(keywords, key=lambda x: -(x["volume"] or 0))

    # High volume keywords (>100)
    high_volume = [kw for kw in keywords if (kw["volume"] or 0) > 100]

    # Split by intent (v8.4)
    core_keywords, commercial_keywords = split_keywords_by_intent(keywords, lang)

    groups: dict[str, list[dict]] = {}
    for kw in keywords:
        groups.setdefault(kw.get("group", FLAT_GROUP), []).append(kw)
    primary = main_keyword({"keywords": groups})

    # Determine semantic depth
    if count == 0:
        semantic_depth = "empty"
    elif count <= 5:
        semantic_depth = "shallow"
    elif count <= 15:
        semantic_depth = "medium"
    else:
        semantic_depth = "deep"

    # Need clustering?
    need_clustering = count > 20 or primary is None

    return {
        "count": count,
        "total_volume": total_volume,
        "primary": primary,
        "high_volume_count": len(high_volume),
        "commercial_count": len(commercial_keywords),
        "core_count": len(core_keywords),
        "semantic_depth": semantic_depth,
        "need_clustering": need_clustering,
        "all_keywords": sorted_kws,
        "groups": groups,
        # v8.4: Split by intent
        "core_keywords": core_keywords,
        "commercial_keywords": commercial_keywords,
    }


def editorial_tone() -> str:
    """Tone of the brief: [niche] tone of project.toml, else neutral."""
    return get_project().tone or DEFAULT_EDITORIAL_TONE


def generate_content_guidelines(analysis: dict) -> dict:
    """
    Генерирует рекомендации для контента на основе анализа.

    Google 2025 подход:
    - Editorial content (buying guide)
    - Depth over length
    - Intent matching
    """
    # Keyword requirements
    coverage_target = get_adaptive_coverage_target(analysis["core_count"])
    keyword_requirements = {
        "coverage_target": f"{coverage_target}%",
        "density": "не контролируем (natural writing)",
        "note": "Если тема раскрыта — ключи появятся естественно",
    }

    # Quality requirements (Google 2025)
    quality = {
        "water_percent": {
            "min": QUALITY_THRESHOLDS["water_target_min"],
            "max": QUALITY_THRESHOLDS["water_target_max"],
        },
        "nausea_classic": {"max": 3.5},
        "blacklist_phrases": 0,
        "unique_content": True,
        "editorial_tone": editorial_tone(),
    }

    return {
        "keyword_requirements": keyword_requirements,
        "quality": quality,
    }


def category_name(slug: str, extra_data: dict | None, fallback: str) -> str:
    """`name` of the _clean.json; sync.semantics writes the slug there, then the fallback."""
    name = (extra_data or {}).get("name")
    return name if name and name != slug else fallback


def analyze_category(slug: str, lang: str = "ru") -> dict:
    """
    Полный анализ категории для LLM.
    Uses D+E Fallback Pattern to load keywords.

    Args:
        slug: Category slug
        lang: Language code ("ru" or "uk")
    """
    # Load keywords using D+E Fallback
    keywords_raw, source, extra_data = load_keywords_for_slug(slug, lang)

    # Get L3 name for display (use correct mapping for lang)
    _, slug_to_l3 = get_mappings_for_lang(lang)
    l3_name = category_name(slug, extra_data, slug_to_l3.get(slug, slug))

    data_dir = get_categories_dir(lang) / slug / "data"
    # A JSON file with no keywords is a category to group, not a missing one
    missing = not keywords_raw and source in ["none", "csv"]
    if missing and lang == "uk":
        return {
            "error": f"No uk keywords for slug: {slug}. Missing {data_dir / f'{slug}_clean.json'} "
            f"(or {data_dir / f'{slug}.json'})."
        }

    if missing:
        return {
            "error": f"No keywords found for slug: {slug} (lang={lang}) in "
            f"{data_dir / f'{slug}_clean.json'}, {data_dir / f'{slug}.json'} "
            "or the structure CSV ([paths] semantics_csv of project.toml)."
        }

    # Analyze
    keyword_analysis = analyze_keywords(keywords_raw, lang)
    content_guidelines = generate_content_guidelines(keyword_analysis)

    # Determine if clustering is needed: no main keyword, or a long raw source
    needs_clean = keyword_analysis["primary"] is None or (
        source in ["raw_json", "csv"] and keyword_analysis["count"] > 15
    )

    # Build result
    result = {
        "meta": {
            "slug": slug,
            "category_name": l3_name,
            "analyzed_at": datetime.now(UTC).isoformat(),
            "approach": "Google 2025 (Depth over Length)",
            "source": source,
            "needs_clean": needs_clean,
        },
        "keywords": {
            "count": keyword_analysis["count"],
            "total_volume": keyword_analysis["total_volume"],
            "primary": keyword_analysis["primary"],
            "high_volume_count": keyword_analysis["high_volume_count"],
            "commercial_count": keyword_analysis["commercial_count"],
            "core_count": keyword_analysis["core_count"],
            "semantic_depth": keyword_analysis["semantic_depth"],
            "need_clustering": keyword_analysis["need_clustering"],
            "all_keywords": keyword_analysis["all_keywords"][:20],  # Top 20 for display
            "groups": keyword_analysis["groups"],  # every keyword, in file order
            # v8.4: Split by intent for coverage calculation
            "core_keywords": [kw["keyword"] for kw in keyword_analysis["core_keywords"]],
            "commercial_keywords": [
                kw["keyword"] for kw in keyword_analysis["commercial_keywords"]
            ],
        },
        "content": {
            "keyword_requirements": content_guidelines["keyword_requirements"],
            "quality": content_guidelines["quality"],
        },
        "llm_prompt_hints": {
            "page_type": "категория интернет-магазина",
            "content_type": "buying guide (не SEO-текст)",
            "tone": editorial_tone(),
            "goal": "помочь выбрать товар",
            "avoid": ["вода ради объёма", "универсальные фразы", "история категории", "AI-fluff"],
        },
    }

    # Add extra data from clean.json if available
    if extra_data:
        result["entity_dictionary"] = extra_data.get("entity_dictionary")
        result["content_rules"] = extra_data.get("content_rules")
        result["clustering_stats"] = extra_data.get("stats")

    return result


# =============================================================================
# CLI
# =============================================================================


def print_slug_hints(slugs: dict[str, str], only: str | None = None) -> None:
    """Name each structure CSV category with no RU folder, while some folder has no CSV category.

    slugs: {category name: slug}; only: name just the category of this slug. Goes to stderr.
    """
    categories_dir = get_categories_dir()
    folders = {d.name for d in categories_dir.glob("*/")}
    unmatched = sorted(folders - set(slugs.values()))
    missing = {
        name: slug for name, slug in slugs.items() if slug not in folders and only in (None, slug)
    }
    if not unmatched or not missing:
        return
    for name, slug in missing.items():
        folder = (get_close_matches(slug, unmatched, n=1) or ["<folder>"])[0]
        print(
            f"⚠️  {name}: no folder {slug}. If it has another folder, "
            "set in [slugs.ru] of project.toml: "
            f"{json.dumps(name, ensure_ascii=False)} = {json.dumps(folder, ensure_ascii=False)}",
            file=sys.stderr,
        )
    print(f"Folders with no category in the CSV: {', '.join(unmatched)}", file=sys.stderr)


def list_all_categories(lang: str = "ru"):
    """Показать все категории с анализом."""
    print("=" * 70)
    print("АНАЛИЗ ВСЕХ КАТЕГОРИЙ (Google 2025 Approach)")
    print("=" * 70)
    print()

    semantics_csv = config.SEMANTICS_CSV
    if lang != "uk" and semantics_csv is not None and not semantics_csv.is_file():
        print(NO_CSV.format(semantics_csv), file=sys.stderr)
        semantics_csv = None
    if lang == "uk" or semantics_csv is None:
        # No structure CSV, or uk, which never reads it: list categories from their JSON files
        _, slug_to_name = get_mappings_for_lang(lang)
        entries = []
        source = categories_dir = get_categories_dir(lang)
        slug_dirs = sorted(categories_dir.iterdir()) if categories_dir.is_dir() else []
        for slug_dir in slug_dirs:
            slug = slug_dir.name
            loaded = load_keywords_file(slug, lang)
            if loaded:
                keywords, _, extra_data = loaded
                name = category_name(slug, extra_data, slug_to_name.get(slug, slug))
                entries.append((slug, name, keywords))
    else:
        source = semantics_csv
        categories = read_semantics_csv(str(semantics_csv))
        entries = []
        for l3_name, csv_keywords in categories.items():
            slug = slug_for(l3_name)
            loaded = load_keywords_file(slug, lang)
            keywords, _, extra_data = loaded or (csv_keywords, "csv", None)
            name = category_name(slug, extra_data, l3_name)
            entries.append((slug, name, keywords))
        print_slug_hints({name: slug_for(name) for name in categories})

    if not entries:
        sys.exit(f"No {lang} categories with keywords in: {source}")

    # Analyze all
    results: list[dict] = []
    for slug, l3_name, keywords in entries:
        analysis = analyze_keywords(keywords, lang)
        results.append(
            {
                "slug": slug,
                "name": l3_name,
                "count": analysis["count"],
                "volume": analysis["total_volume"],
                "depth": analysis["semantic_depth"],
                "clustering": analysis["need_clustering"],
            }
        )

    # Sort by keyword count
    results.sort(key=lambda x: -x["count"])

    # Print table
    print(f"{'Slug':<25} {'Name':<30} {'Keywords':>8} {'Volume':>7} {'Depth':<10} {'Cluster'}")
    print("-" * 97)

    for r in results:
        cluster = "YES" if r["clustering"] else "no"
        print(
            f"{r['slug']:<25} {r['name']:<30} {r['count']:>8} {r['volume']:>7} {r['depth']:<10} {cluster}"
        )

    print("-" * 97)
    print(f"Total: {len(results)} categories")
    print()
    print("Semantic Depth:")
    print("  empty: 0 kw")
    print("  shallow: 1-5 kw")
    print("  medium: 6-15 kw")
    print("  deep: 16+ kw")


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords brief",
        description="Category analysis for LLM content generation.",
    )
    parser.add_argument("slug", nargs="?", help="category slug")
    parser.add_argument("--json", action="store_true", help="print the analysis as JSON")
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    parser.add_argument(
        "--list", action="store_true", help="list all categories of --lang with analysis"
    )
    args = parser.parse_args(argv)
    exit_on_broken_project()

    if args.list:
        try:
            list_all_categories(args.lang)
        except ValueError as e:
            sys.exit(f"❌ {e}")
        sys.exit(0)

    if not args.slug:
        parser.error("a slug is required unless --list is given")

    slug = args.slug
    output_json = args.json
    lang = args.lang

    try:
        result = analyze_category(slug, lang)
    except ValueError as e:
        sys.exit(f"❌ {e}")

    if "error" in result:
        print(f"❌ {result['error']}")
        sys.exit(1)

    if output_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        # Human-readable output
        print()
        print("=" * 60)
        print(f"АНАЛИЗ КАТЕГОРИИ: {result['meta']['category_name']}")
        print(f"Slug: {result['meta']['slug']}")
        print("=" * 60)
        print()

        # Source info
        meta = result["meta"]
        source_emoji = {"clean_json": "✓", "raw_json": "○", "csv": "△"}
        source_label = {
            "clean_json": "Clean JSON (clustered)"
            if result["keywords"]["primary"]
            else "Clean JSON (not grouped yet)",
            "raw_json": "Raw JSON",
            "csv": "CSV fallback",
        }
        print(
            f"📂 SOURCE: {source_emoji.get(meta['source'], '?')} {source_label.get(meta['source'], meta['source'])}"
        )
        if meta.get("needs_clean"):
            slug_clean = f"{result['meta']['slug']}_clean.json"
            print(f"   ⚠️  Рекомендуется: сгруппировать ключи в {slug_clean} (AGENTS.md, шаг 4)")
        print()

        kw = result["keywords"]
        print("📊 KEYWORDS:")
        print(f"   Count: {kw['count']}")
        print(f"   Total Volume: {kw['total_volume']}")
        if kw["primary"]:
            volume = "-" if kw["primary"]["volume"] is None else kw["primary"]["volume"]
            print(f'   Primary: "{kw["primary"]["keyword"]}" (vol: {volume})')
        else:
            print("   Primary: not set (the `primary` group is empty)")
        print(f"   High Volume (>100): {kw['high_volume_count']}")
        print(f"   ┌─ Core (topic): {kw['core_count']} ← target coverage")
        print(f"   └─ Commercial: {kw['commercial_count']} (INFO only)")
        print(f"   Semantic Depth: {kw['semantic_depth']}")
        print(f"   Need Clustering: {'Yes' if kw['need_clustering'] else 'No'}")
        print()

        print("🔑 KEYWORDS BY GROUP:")
        for group, items in kw["groups"].items():
            print(f"   {group or 'no group'} ({len(items)}):")
            for item in items:
                meta_only = ", meta only" if item.get("use_in") == "meta_only" else ""
                volume = "-" if item["volume"] is None else item["volume"]
                print(f"      - {item['keyword']} (vol: {volume}{meta_only})")
        print()

        # Show clustering stats if from clean.json; every key of stats is optional
        stats = result.get("clustering_stats") or {}
        stats_lines = []
        if "before" in stats and "after" in stats:
            stats_lines.append(f"Before: {stats['before']} → After: {stats['after']} keywords")
        if "reduction_percent" in stats:
            stats_lines.append(f"Reduction: {stats['reduction_percent']}%")
        if "clusters_count" in stats:
            stats_lines.append(f"Clusters: {stats['clusters_count']}")
        if stats_lines:
            print("🔄 CLUSTERING STATS:")
            for line in stats_lines:
                print(f"   {line}")
            print()

        content = result["content"]
        print("📝 CONTENT RECOMMENDATIONS:")
        print(f"   Coverage Target: {content['keyword_requirements']['coverage_target']}")
        print()

        # Show entity dictionary if available
        if result.get("entity_dictionary"):
            print("📖 ENTITY DICTIONARY:")
            for key, values in result["entity_dictionary"].items():
                print(f"   {key}: {', '.join(values[:3])}{'...' if len(values) > 3 else ''}")
            print()


if __name__ == "__main__":
    main()
