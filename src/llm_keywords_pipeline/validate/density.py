#!/usr/bin/env python3
"""
validate/density.py — Keyword Density & Spam Checker

Проверяет плотность ключевых слов и переспам в тексте.
Работает с Markdown файлами (.md) и JSON файлами (_clean.json).

Метрики:
- Плотность ключа = (вхождения ключа / общее кол-во слов) * 100%
- Переспам (>3%) по слову, stem-группе, подстроке primary и заданному ключу;
  до keyword_freq_max повторов включительно процент не проверяется
- Stem-based анализ (аккумулятор* = аккумулятор, аккумуляторная, аккумуляторный, ...)

Usage:
    uv run llm-keywords-density <file.md>
    uv run llm-keywords-density <file.md> --with-keywords <slug>
    uv run llm-keywords-density <file.md> --top 20
    uv run llm-keywords-density <file.md> --json

Exit codes:
    0 = OK (no spam detected)
    1 = WARNING (density 2.5-3%, or a slug with no category folder)
    2 = SPAM (density >3%), a missing file, or one with no readable text or keywords
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from llm_keywords_pipeline.core import config

# Import from core
from llm_keywords_pipeline.core.clean_json import keyword_groups, read_json
from llm_keywords_pipeline.core.config import QUALITY_THRESHOLDS, get_data_path
from llm_keywords_pipeline.core.keywords import KeywordMatcher, MorphAnalyzer, significant_tokens
from llm_keywords_pipeline.core.project import (
    PROJECT_FILE,
    exit_on_broken_project,
    get_project,
    only_language,
)
from llm_keywords_pipeline.core.text import (
    clean_markdown,
    get_stopwords,
    read_or_exit,
    read_page,
    tokenize,
)

# Snowball Stemmer для группировки русских словоформ по корню.
# Snowball не знает украинский: украинские словоформы группируются по лемме (MorphAnalyzer).
try:
    from snowballstemmer import stemmer as snowball_stemmer

    STEMMER_RU = snowball_stemmer("russian")
    HAS_STEMMER = True
except ImportError:
    HAS_STEMMER = False
    STEMMER_RU = None


# =============================================================================
# Constants
# =============================================================================

SPAM_THRESHOLD = 3.0  # % - above this is spam
WARNING_THRESHOLD = 2.5  # % - above this is warning
OPTIMAL_RANGE = (1.0, 2.5)  # % - ideal keyword density

# Минимальная частота для включения stem-группы в отчёт
MIN_STEM_FREQUENCY = 3

# Ключевые подстроки для проверки каннибализации и основных ключей:
# [density.category_substrings.<lang>] <slug> = { primary = [...], anti = [...] }
# в <data root>/project.toml; по умолчанию нет.


# =============================================================================
# Density Analysis
# =============================================================================


def count_word_frequencies(words: list[str], top_n: int = 30) -> list[tuple[str, int]]:
    """Count word frequencies, return top N."""
    counter = Counter(words)
    return counter.most_common(top_n)


def count_stem_frequencies(words: list[str], lang: str = "ru") -> dict[str, dict]:
    """
    Count frequencies by stem (root): Snowball Stemmer for ru, lemma (MorphAnalyzer) for uk.

    Returns dict: {stem: {'count': N, 'forms': set(), 'example': str}}

    v3.0: Count ALL words (including stopwords) for accurate density.
    Stopwords are only excluded from stem grouping display, not from counting.
    """
    stopwords = get_stopwords(lang)

    if lang == "uk":
        group_key = MorphAnalyzer("uk").get_lemma
    elif HAS_STEMMER and STEMMER_RU:
        group_key = STEMMER_RU.stemWord
    else:
        # No stemmer: each word form is its own group
        def group_key(word: str) -> str:
            return word

    stem_groups: dict[str, dict] = {}

    for word in words:
        # Skip only very short words (1-2 chars) - они не несут смысла
        if len(word) < 3:
            continue

        stem = group_key(word)

        # Не группируем стоп-слова в отчёт, но они уже учтены в total_words
        if word in stopwords:
            continue

        if stem not in stem_groups:
            stem_groups[stem] = {"count": 0, "forms": set(), "example": word}

        stem_groups[stem]["count"] += 1
        stem_groups[stem]["forms"].add(word)

    # Фильтруем: только stem-группы с частотой >= MIN_STEM_FREQUENCY
    return {stem: data for stem, data in stem_groups.items() if data["count"] >= MIN_STEM_FREQUENCY}


def calculate_density(count: int, total_words: int) -> float:
    """Calculate keyword density as percentage."""
    if total_words == 0:
        return 0.0
    return (count / total_words) * 100


def count_substring_frequencies(words: list[str], substrings: Sequence[str]) -> dict[str, int]:
    """
    Count words containing each substring (user's methodology).

    This matches the user's analysis script:
    sum(1 for w in words if substring in w)
    """
    result = {}
    for substr in substrings:
        count = sum(1 for w in words if substr in w)
        result[substr] = count
    return result


def check_keyword_density(text: str, keyword: str, lang: str = "ru") -> dict[str, Any]:
    """Check density of a specific keyword (exact + partial match by whole-token lemmas)."""
    clean_text = clean_markdown(text)
    words = tokenize(clean_text, lang=lang, remove_stopwords=False)
    total_words = len(words)

    # Presence reads the raw text, table cells included, as validate.content and check-seo do.
    # The counts read the text of total_words, so table cells are not in the density.
    matcher = KeywordMatcher(lang)
    found, _ = matcher.find_in_text(keyword, text)
    # Exact: consecutive keyword tokens in the text (inflected forms count, longer words do not)
    exact_count = matcher.count_in_row(keyword, clean_text)
    # Partial: text tokens equal to one of the keyword's tokens
    kw_tokens = significant_tokens(keyword)
    partial_count = sum(
        any(matcher.morph.same_word(k, t) for k in kw_tokens)
        for t in significant_tokens(clean_text)
    )

    exact_density = calculate_density(exact_count, total_words)

    return {
        "keyword": keyword,
        "found": found,
        "exact_count": exact_count,
        "partial_count": partial_count,
        "total_words": total_words,
        "exact_density": round(exact_density, 2),
        "status": get_density_status(exact_count, total_words),
    }


def get_density_status(count: int, total_words: int) -> str:
    """Status by density; a count within keyword_freq_max is never over the limit."""
    density = calculate_density(count, total_words)
    over_count = count > QUALITY_THRESHOLDS["keyword_freq_max"]
    if over_count and density > SPAM_THRESHOLD:
        return "SPAM"
    elif over_count and density > WARNING_THRESHOLD:
        return "WARNING"
    elif density >= OPTIMAL_RANGE[0]:
        return "OK"
    else:
        return "LOW"


# =============================================================================
# Full Analysis
# =============================================================================


def analyze_text(
    text: str, top_n: int = 20, slug: str | None = None, lang: str = "ru"
) -> dict[str, Any]:
    """Full keyword density analysis of text."""
    clean_text = clean_markdown(text)
    all_words = tokenize(clean_text, lang=lang, remove_stopwords=False)
    words = tokenize(clean_text, lang=lang, remove_stopwords=True)

    total_words = len(all_words)
    content_words = len(words)

    # Word frequencies
    word_freq = count_word_frequencies(words, top_n)

    # Stem frequencies
    stem_freq = count_stem_frequencies(all_words, lang)

    # Substring analysis (user's methodology) - if slug provided and configured for lang.
    substring_analysis: dict[str, Any] | None = None
    category_substrings = get_project().category_substrings.get(lang, {})
    if slug and slug in category_substrings:
        primary_subs, anti_subs = category_substrings[slug]
        primary_counts = count_substring_frequencies(all_words, primary_subs)
        anti_counts = count_substring_frequencies(all_words, anti_subs)
        # A word with two of the substrings is one word of the total
        primary_total = sum(any(sub in w for sub in primary_subs) for w in all_words)
        anti_total = sum(any(sub in w for sub in anti_subs) for w in all_words)

        substring_analysis = {
            "primary": {
                sub: {
                    "count": cnt,
                    "density": round(calculate_density(cnt, total_words), 2),
                    "status": get_density_status(cnt, total_words),
                }
                for sub, cnt in primary_counts.items()
            },
            "anti": {
                sub: {
                    "count": cnt,
                    "density": round(calculate_density(cnt, total_words), 2),
                }
                for sub, cnt in anti_counts.items()
            },
            "primary_total": primary_total,
            "primary_density": round(calculate_density(primary_total, total_words), 2),
            "anti_total": anti_total,
            "anti_density": round(calculate_density(anti_total, total_words), 2),
        }

    # Build results
    word_analysis = []
    spam_detected = False
    warning_detected = False

    for word, count in word_freq:
        density = calculate_density(count, total_words)
        status = get_density_status(count, total_words)

        if status == "SPAM":
            spam_detected = True
        elif status == "WARNING":
            warning_detected = True

        word_analysis.append(
            {
                "word": word,
                "count": count,
                "density": round(density, 2),
                "status": status,
            }
        )

    stem_analysis = []
    for stem, data in sorted(stem_freq.items(), key=lambda x: -x[1]["count"]):
        count = data["count"]
        density = calculate_density(count, total_words)
        status = get_density_status(count, total_words)

        if status == "SPAM":
            spam_detected = True
        elif status == "WARNING":
            warning_detected = True

        # Формируем читаемое представление stem-группы
        forms_sample = sorted(data["forms"])[:3]  # Показываем до 3 форм
        forms_str = ", ".join(forms_sample)
        if len(data["forms"]) > 3:
            forms_str += f" (+{len(data['forms']) - 3})"

        stem_analysis.append(
            {
                "stem": stem + "*",
                "count": count,
                "density": round(density, 2),
                "status": status,
                "forms": forms_str,
                "example": data["example"],
            }
        )

    if substring_analysis:
        statuses = {data["status"] for data in substring_analysis["primary"].values()}
        spam_detected = spam_detected or "SPAM" in statuses
        warning_detected = warning_detected or "WARNING" in statuses

    return {
        "total_words": total_words,
        "content_words": content_words,
        "stopwords_removed": total_words - content_words,
        "word_frequencies": word_analysis,
        "stem_frequencies": stem_analysis,
        "substring_analysis": substring_analysis,
        "spam_detected": spam_detected,
        "warning_detected": warning_detected,
    }


def load_keywords_from_json(slug: str, lang: str = "ru") -> list[str]:
    """Load the text keywords (not commercial: they are meta_only) of the language's _clean.json.

    A file without them, or with an entry that has no phrase, is an error.
    """
    json_file = get_data_path(slug, clean=True, lang=lang)
    data = read_json(json_file)

    # Legacy form: keywords is a flat list
    if isinstance(data.get("keywords"), list):
        keywords = [kw["keyword"] for kw in data["keywords"]]
        for kw in data.get("synonyms", []):
            if isinstance(kw, dict):
                keywords.append(kw.get("keyword", ""))

    # Canonical form: keywords is a dict of groups
    elif isinstance(data.get("keywords"), dict):
        groups = keyword_groups(data)
        if not groups.get("primary"):
            raise ValueError("no main keyword")
        roles = ("primary", "secondary", "supporting")
        keywords = [kw["keyword"] for role in roles for kw in groups.get(role, [])]

    # Oldest form: keywords_detailed
    else:
        keywords = [kw["phrase"] for kw in data.get("keywords_detailed", [])]

    keywords = [k for k in keywords if k]
    if not keywords:
        raise ValueError("no keywords")
    return keywords


# =============================================================================
# Output Formatting
# =============================================================================


def format_report(
    analysis: dict[str, Any], keywords_check: list[dict] | None = None, footer: bool = True
) -> str:
    """Format analysis as human-readable report; footer: the overall verdict."""
    lines = []

    lines.append("\n" + "=" * 70)
    lines.append("📊 KEYWORD DENSITY REPORT")
    lines.append("=" * 70)

    lines.append("\n📝 Text Statistics:")
    lines.append(f"   Total words: {analysis['total_words']}")
    lines.append(f"   Content words: {analysis['content_words']}")
    lines.append(f"   Stopwords removed: {analysis['stopwords_removed']}")

    # Stem analysis (most important for spam detection)
    lines.append("\n🌿 Stem Frequencies (grouped by root):")
    if HAS_STEMMER:
        lines.append("   ✅ Словоформы сгруппированы (ru: Snowball stem, uk: лемма)")
    else:
        lines.append("   ⚠️  Fallback mode — только захардкоженные паттерны")

    lines.append(f"   {'Stem':<15} {'Count':>5} {'Density':>7} {'Status':<8} {'Forms'}")
    lines.append("   " + "-" * 70)

    for item in analysis["stem_frequencies"][:15]:  # Top 15 stem groups
        status_icon = (
            "🔴" if item["status"] == "SPAM" else "🟡" if item["status"] == "WARNING" else "🟢"
        )
        forms_str = item.get("forms", item.get("example", ""))
        lines.append(
            f"   {item['stem']:<15} {item['count']:>5} {item['density']:>6.2f}% {status_icon} {item['status']:<7} {forms_str}"
        )

    # Word frequencies
    lines.append("\n📖 Top Word Frequencies:")
    lines.append(f"   {'Word':<25} {'Count':>6} {'Density':>8} {'Status':<10}")
    lines.append("   " + "-" * 55)

    for item in analysis["word_frequencies"]:
        status_icon = (
            "🔴" if item["status"] == "SPAM" else "🟡" if item["status"] == "WARNING" else "🟢"
        )
        lines.append(
            f"   {item['word']:<25} {item['count']:>6} {item['density']:>7.2f}% {status_icon} {item['status']:<10}"
        )

    # Substring analysis (user's methodology)
    if analysis.get("substring_analysis"):
        sa = analysis["substring_analysis"]
        lines.append("\n🎯 Substring Analysis (по методологии аудита):")
        lines.append("   Primary Keywords (целевые):")
        for sub, data in sa["primary"].items():
            status_icon = (
                "🔴" if data["status"] == "SPAM" else "🟡" if data["status"] == "WARNING" else "🟢"
            )
            lines.append(
                f"      '{sub}*': {data['count']} раз = {data['density']}% {status_icon} {data['status']}"
            )
        lines.append(f"   → Итого primary: {sa['primary_total']} = {sa['primary_density']}%")

        if sa["anti"]:
            lines.append("   Anti Keywords (каннибализация):")
            for sub, data in sa["anti"].items():
                lines.append(f"      '{sub}*': {data['count']} раз = {data['density']}%")
            lines.append(f"   → Итого anti: {sa['anti_total']} = {sa['anti_density']}%")

    # Specific keywords check
    if keywords_check:
        lines.append("\n🔑 Target Keywords Check:")
        lines.append(f"   {'Keyword':<40} {'Count':>6} {'Density':>8} {'Status':<10}")
        lines.append("   " + "-" * 70)

        for item in keywords_check:
            status_icon = (
                "🔴"
                if item["status"] == "SPAM"
                else "🟡"
                if item["status"] == "WARNING"
                else "🟢"
                if item["status"] == "OK"
                else "⚪"
            )
            lines.append(
                f"   {item['keyword']:<40} {item['exact_count']:>6} {item['exact_density']:>7.2f}% {status_icon} {item['status']:<10}"
            )

    if footer:
        lines.append("\n" + "=" * 70)
        if analysis["spam_detected"]:
            lines.append("❌ RESULT: SPAM DETECTED — плотность >3%, требуется оптимизация")
        elif analysis["warning_detected"]:
            lines.append("⚠️  RESULT: WARNING — плотность 2.5-3%, близко к порогу")
        else:
            lines.append("✅ RESULT: OK — плотность в норме")
        lines.append("=" * 70)

    # Recommendations
    if analysis["spam_detected"] or analysis["warning_detected"]:
        lines.append("\n💡 Рекомендации:")
        lines.append("   1. Используйте синонимы вместо повторения одного слова")
        lines.append("   2. Замените часть вхождений на местоимения или описательные фразы")
        lines.append("   3. Оптимальная плотность: 1-2.5% для основного ключа")
        lines.append(
            "   4. Stem-группа не должна превышать 3%, если повторов больше "
            f"{QUALITY_THRESHOLDS['keyword_freq_max']}"
        )

    return "\n".join(lines) + "\n"


# =============================================================================
# CLI
# =============================================================================


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords-density",
        description="Check keyword density and spam in markdown content",
    )
    parser.add_argument("file", help="Path to markdown file")
    parser.add_argument(
        "--slug",
        metavar="SLUG",
        help="Category slug for substring analysis (e.g., shokoladnye-konfety)",
    )
    parser.add_argument("--with-keywords", metavar="SLUG", help="Load keywords from category slug")
    parser.add_argument(
        "--top", type=int, default=20, help="Number of top words to show (default: 20)"
    )
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="Language (default: %(default)s)",
    )
    return parser


def main(argv: list[str] | None = None, footer: bool = True) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    exit_on_broken_project()

    file_path = Path(args.file)
    if not file_path.exists():
        print(f"❌ File not found: {file_path}")
        return 2

    text = read_or_exit(file_path, read_page)

    # Auto-detect slug from file path if not provided
    slug = args.slug
    if not slug:
        # Try to extract slug from path like .../shokoladnye-konfety/content/...
        parts = file_path.parts
        for i, part in enumerate(parts):
            if part == "content" and i > 0:
                slug = parts[i - 1]
                break

    keywords = []
    if args.with_keywords:
        keywords = read_or_exit(
            get_data_path(args.with_keywords, lang=args.lang),
            lambda _: load_keywords_from_json(args.with_keywords, args.lang),
        )

    # A slug with a typo turns its substrings off
    where = f"{config.PROJECT_ROOT / PROJECT_FILE}: density.category_substrings.{args.lang}."
    names = {slug: where for slug in get_project().category_substrings.get(args.lang, {})}
    if args.slug:
        names.setdefault(args.slug, "--slug ")
    unknown = [n for n in names if not get_data_path(n, lang=args.lang).parents[1].is_dir()]
    for name in unknown:
        print(f"⚠️  {names[name]}{name}: no such category", file=sys.stderr)

    # Main analysis
    analysis = analyze_text(text, top_n=args.top, slug=slug, lang=args.lang)

    # Check specific keywords if slug provided
    keywords_check = None
    if keywords:
        keywords_check = [check_keyword_density(text, kw, lang=args.lang) for kw in keywords]
        statuses = {item["status"] for item in keywords_check}
        analysis["spam_detected"] = analysis["spam_detected"] or "SPAM" in statuses
        analysis["warning_detected"] = analysis["warning_detected"] or "WARNING" in statuses

    # Output
    if args.json:
        output = {
            "analysis": analysis,
            "keywords_check": keywords_check,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(format_report(analysis, keywords_check, footer))

    # Exit code
    if analysis["spam_detected"]:
        return 2
    elif analysis["warning_detected"] or unknown:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
