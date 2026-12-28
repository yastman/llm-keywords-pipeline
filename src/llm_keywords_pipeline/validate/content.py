#!/usr/bin/env python3
"""
validate_content.py — Content Validation (Google 2025 Approach)

Валидирует контент категории по структуре и качеству.
НЕ использует жёсткие требования по объёму.

Подход:
- Структура важнее объёма
- Качество (water, nausea, blacklist)
- Coverage ключей (адаптивный)
- Primary keyword обязателен в H1 + intro

Usage:
    uv run python -m llm_keywords_pipeline.validate.content <file.md> "<primary_keyword>"
    uv run python -m llm_keywords_pipeline.validate.content <file.md> "<primary_keyword>" --json
    uv run python -m llm_keywords_pipeline.validate.content <file.md> --with-analysis <slug>
    uv run python -m llm_keywords_pipeline.validate.content <file.md> "<keyword>" --no-semantic
    uv run python -m llm_keywords_pipeline.validate.content <file.md> "<keyword>" --mode seo

Exit codes:
    0 = PASS (all checks passed)
    1 = WARNING (minor issues)
    2 = FAIL (blockers found), or the check could not run
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, NoReturn

# Fix Windows encoding issues for emojis/Cyrillic
if sys.platform == "win32":
    import io

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Core imports from llm_keywords_pipeline
from llm_keywords_pipeline.audit.ner_brands import check_blacklist
from llm_keywords_pipeline.audit.water import (
    calculate_metrics_from_text as calculate_water_and_nausea,
)
from llm_keywords_pipeline.core.config import QUALITY_THRESHOLDS
from llm_keywords_pipeline.core.keywords import (
    CoverageChecker,
    KeywordMatcher,
)
from llm_keywords_pipeline.core.project import ProjectConfigError, get_project
from llm_keywords_pipeline.core.seo import get_adaptive_requirements
from llm_keywords_pipeline.core.text import (
    clean_markdown,
    count_chars_no_spaces,
    count_words,
    extract_h1,
    extract_h2s,
    extract_intro,
    strip_front_matter,
)

# MD-Linting (pymarkdownlnt)
try:
    from pymarkdown.api import PyMarkdownApi

    MDLINT_AVAILABLE = True
except ImportError:
    MDLINT_AVAILABLE = False


VALIDATION_MODES = ("quality", "seo")


# =============================================================================
# Text Processing (extract_h1, extract_h2s, extract_intro imported from text_utils)
# =============================================================================


_FAQ_H2_RE = re.compile(r"^##\s.*(?:faq|вопрос|питан(?:ня|ь))", re.IGNORECASE)
_BOLD_Q_RE = re.compile(r"\*\*[QВ][:.]")
# An H3, or a bold phrase with a question mark that opens the line or the list item
_FAQ_QUESTION_RE = re.compile(r"###\s+\S|\s*(?:[-*+]\s+|\d+[.)]\s+)?\*\*[^*]+(?:\?\*\*|\*\*\s*\?)")


def count_faq(text: str) -> int:
    """Count FAQ questions: H3 and bold questions under a FAQ H2, `**Q:**`/`**В:**` anywhere."""
    count = 0
    in_faq = False
    for line in text.splitlines():
        if re.match(r"##?\s", line):
            in_faq = bool(_FAQ_H2_RE.match(line))
        elif _BOLD_Q_RE.search(line) or (in_faq and _FAQ_QUESTION_RE.match(line)):
            count += 1
    return count


# =============================================================================
# Validation Checks
# =============================================================================


def check_structure(text: str) -> dict:
    """
    Check content structure.

    Required:
    - H1 (one)
    - Intro (min 30 words)
    - At least 1 H2

    Optional (warnings):
    - FAQ section
    - Trust signals
    """
    h1_result: dict[str, Any] = {"passed": False, "value": None}
    h2_result: dict[str, Any] = {"passed": False, "count": 0}
    results: dict[str, Any] = {
        "h1": h1_result,
        "h1_count": {"passed": False, "count": 0},
        "intro": {"passed": False, "words": 0},
        "h2_count": h2_result,
        "faq_count": {"info": True, "count": 0},
        "overall": "FAIL",
    }

    # H1
    h1 = extract_h1(text)
    results["h1"]["value"] = h1
    results["h1"]["passed"] = h1 is not None
    h1_count = len(re.findall(r"^#\s+.+$", text, re.MULTILINE))
    results["h1_count"] = {"passed": h1_count == 1, "count": h1_count}

    # Intro
    intro = extract_intro(text)
    intro_words = count_words(intro)
    results["intro"]["words"] = intro_words
    results["intro"]["passed"] = intro_words >= 30

    # H2s
    h2s = extract_h2s(text)
    results["h2_count"]["count"] = len(h2s)
    results["h2_count"]["passed"] = len(h2s) >= 1
    results["h2_count"]["h2s"] = h2s

    # FAQ (informational)
    faq_count = count_faq(text)
    results["faq_count"]["count"] = faq_count

    # Overall
    blockers = [
        not results["h1"]["passed"],
        not results["h1_count"]["passed"],
        not results["intro"]["passed"],
        not results["h2_count"]["passed"],
    ]

    if any(blockers):
        results["overall"] = "FAIL"
    else:
        results["overall"] = "PASS"

    return results


def check_primary_keyword(
    text: str, primary_keyword: str, lang: str = "ru", use_semantic: bool = True
) -> dict:
    """
    Check primary keyword placement; use_semantic=False accepts only the exact form.

    BLOCKER:
    - Primary keyword in H1
    - Primary keyword in intro

    Uses KeywordMatcher for proper RU/UK morphology:
    - "губка для салону" matches "губку для салону" (case declension)
    - "чернитель шин" matches "чернителі шин" (singular/plural)
    """
    in_h1: dict[str, Any] = {"passed": False, "form": None}
    in_intro: dict[str, Any] = {"passed": False, "form": None}
    results: dict[str, Any] = {
        "in_h1": in_h1,
        "in_intro": in_intro,
        "frequency": {"count": 0, "status": "OK"},
        "overall": "FAIL",
    }

    matcher = KeywordMatcher(lang=lang)

    def find(part: str) -> tuple[bool, str | None]:
        if use_semantic:
            return matcher.find_in_text(primary_keyword, part)
        found = matcher.match_exact(primary_keyword, part)
        return found, primary_keyword if found else None

    # In H1
    h1 = extract_h1(text)
    if h1:
        found, form = find(h1)
        results["in_h1"]["passed"] = found
        results["in_h1"]["form"] = form

    # In intro
    intro = extract_intro(text)
    found_intro, form_intro = find(intro)
    results["in_intro"]["passed"] = found_intro
    results["in_intro"]["form"] = form_intro

    # Frequency (informational): the check-seo counter, inflected forms included
    count = matcher.count_in_row(primary_keyword, text)
    results["frequency"]["count"] = count

    if count < QUALITY_THRESHOLDS["keyword_freq_min"]:
        results["frequency"]["status"] = "LOW"
    elif count > QUALITY_THRESHOLDS["keyword_freq_max"]:
        results["frequency"]["status"] = "HIGH"
    else:
        results["frequency"]["status"] = "OK"

    # Overall (H1 + intro = blockers)
    if results["in_h1"]["passed"] and results["in_intro"]["passed"]:
        results["overall"] = "PASS"
    else:
        results["overall"] = "FAIL"

    return results


def check_keyword_coverage(
    text: str, keywords: list[str], lang: str = "ru", use_semantic: bool = True
) -> dict:
    """
    Check keyword coverage (legacy, for backwards compatibility).

    Uses CoverageChecker; use_semantic=False accepts only the exact form.

    WARNING (not blocker) if below the target of core.config.get_adaptive_coverage_target.
    """
    if not keywords:
        return {
            "total": 0,
            "found": 0,
            "coverage_percent": 0,
            "target": 0,
            "passed": True,
            "overall": "PASS",
            "found_keywords": [],
            "missing_keywords": [],
        }

    checker = CoverageChecker(lang=lang)
    result = checker.check(keywords, text, use_lemma=use_semantic)

    # Convert to legacy format (found_keywords as list of strings, not dicts)
    found_kw_strings = [item["keyword"] for item in result["found_keywords"]]

    return {
        "total": result["total"],
        "found": result["found"],
        "coverage_percent": result["coverage_percent"],
        "target": result["target"],
        "passed": result["passed"],
        "overall": "PASS" if result["passed"] else "WARNING",
        "found_keywords": found_kw_strings[:10],  # First 10
        "missing_keywords": result["missing_keywords"][:10],  # First 10
    }


def check_keyword_coverage_split(
    text: str,
    core_keywords: list[str],
    commercial_keywords: list[str],
    use_semantic: bool = True,
    lang: str = "ru",
) -> dict:
    """
    Check keyword coverage split by intent.

    Uses CoverageChecker with morphology-aware matching.

    Core keywords: target coverage applies (WARNING if below)
    Commercial keywords: INFO only (no penalty)

    Args:
        text: Content text
        core_keywords: Topic/editorial keywords
        commercial_keywords: Transactional keywords (купить, цена, etc.)
        use_semantic: Use semantic matching (default True)

    Returns:
        Dict with separate coverage metrics
    """
    checker = CoverageChecker(lang=lang)

    # Core coverage (with morphology if use_semantic=True)
    core_result = checker.check(core_keywords, text, use_lemma=use_semantic)

    # Commercial coverage (exact match only - these are transactional terms)
    comm_result = checker.check(commercial_keywords, text, use_lemma=False)

    # Overall based on core only
    overall = "PASS" if core_result["passed"] else "WARNING"

    return {
        "core": {
            "total": core_result["total"],
            "found": core_result["found"],
            "coverage_percent": core_result["coverage_percent"],
            "target": core_result["target"],
            "passed": core_result["passed"],
            "missing_keywords": core_result["missing_keywords"][:10],
        },
        "commercial": {
            "total": comm_result["total"],
            "found": comm_result["found"],
            "coverage_percent": comm_result["coverage_percent"],
            "note": "INFO only (for meta tags)",
            "missing_keywords": comm_result["missing_keywords"][:10],
        },
        "overall": overall,
        "passed": core_result["passed"],
    }


def check_quality(text: str, lang: str = "ru") -> dict:
    """
    Check content quality metrics.

    QA-only (not SEO). In `--mode quality` these metrics are informational and
    reported as WARNING when out of the recommended ranges.

    This check never returns FAIL: publication gating is handled by
    structure/keyword/strict-blacklist checks (and `--mode seo` disables this
    check entirely).

    Args:
        text: Markdown text to check
        lang: 'ru' or 'uk' for stopwords selection
    """
    results: dict[str, Any] = {
        "water": {"value": None, "passed": True, "status": "UNKNOWN"},
        "nausea_classic": {"value": None, "passed": True, "status": "UNKNOWN"},
        "nausea_academic": {"value": None, "passed": True, "status": "UNKNOWN"},
        "overall": "UNKNOWN",
    }

    try:
        metrics = calculate_water_and_nausea(text, lang=lang)
        if metrics is None:
            results["error"] = "The text has no Cyrillic words: water and nausea are not measured"
            results["overall"] = "ERROR"
            return results

        # Water
        water = metrics.get("water_percent", 0)
        results["water"]["value"] = round(water, 1)

        if (
            water < QUALITY_THRESHOLDS["water_target_min"]
            or water > QUALITY_THRESHOLDS["water_target_max"]
        ):
            results["water"]["status"] = "WARNING"
        else:
            results["water"]["status"] = "OK"

        # Classic Nausea
        nausea_classic = metrics.get("classic_nausea", 0)
        results["nausea_classic"]["value"] = round(nausea_classic, 2)

        if nausea_classic > QUALITY_THRESHOLDS["nausea_classic_target"]:
            results["nausea_classic"]["status"] = "WARNING"
        else:
            results["nausea_classic"]["status"] = "OK"

        # Academic Nausea
        nausea_academic = metrics.get("academic_nausea", 0)
        results["nausea_academic"]["value"] = round(nausea_academic, 1)

        if nausea_academic > QUALITY_THRESHOLDS["nausea_academic_max"]:
            results["nausea_academic"]["status"] = "WARNING"
        else:
            results["nausea_academic"]["status"] = "OK"

        # Overall
        warnings = [
            results["water"]["status"] == "WARNING",
            results["nausea_classic"]["status"] == "WARNING",
            results["nausea_academic"]["status"] == "WARNING",
        ]

        if any(warnings):
            results["overall"] = "WARNING"
        else:
            results["overall"] = "PASS"

    except Exception as e:
        results["error"] = str(e)
        results["overall"] = "ERROR"

    return results


def check_blacklist_phrases(text: str, lang: str = "ru") -> dict:
    """
    Check for blacklisted phrases.

    BLOCKER:
    - Strict blacklist phrases

    WARNING:
    - Brand mentions
    - City mentions
    - AI-fluff phrases
    """
    results: dict[str, Any] = {
        "strict_phrases": [],
        "brands": [],
        "cities": [],
        "ai_fluff": [],
        "overall": "PASS",
    }

    try:
        blacklist_results = check_blacklist(text, lang)

        results["strict_phrases"] = blacklist_results.get("strict_phrases", [])
        results["brands"] = blacklist_results.get("brands", [])
        results["cities"] = blacklist_results.get("cities", [])
        results["ai_fluff"] = blacklist_results.get("ai_fluff", [])

        # Only strict phrases = BLOCKER (AI-fluff like "в современном мире")
        # Brands/cities = WARNING only (LLM handles this via prompt, false positives common)
        if results["strict_phrases"]:
            results["overall"] = "FAIL"
        elif results["brands"] or results["cities"] or results["ai_fluff"]:
            results["overall"] = "WARNING"
        else:
            results["overall"] = "PASS"

    except Exception as e:
        results["error"] = str(e)

    return results


def check_strict_blacklist_only(text: str, lang: str = "ru") -> dict:
    """
    Strict-only blacklist check (SEO mode).

    BLOCKER:
    - Strict blacklist phrases

    Everything else is informational (brands/cities/ai_fluff are not used for overall).
    """
    results: dict[str, Any] = {
        "strict_phrases": [],
        "brands": [],
        "cities": [],
        "ai_fluff": [],
        "overall": "PASS",
        "note": "SEO mode: only strict phrases are enforced.",
    }

    try:
        blacklist_results = check_blacklist(text, lang)
        results["strict_phrases"] = blacklist_results.get("strict_phrases", [])

        # Keep for visibility, but don't use for overall.
        results["brands"] = blacklist_results.get("brands", [])
        results["cities"] = blacklist_results.get("cities", [])
        results["ai_fluff"] = blacklist_results.get("ai_fluff", [])

        results["overall"] = "FAIL" if results["strict_phrases"] else "PASS"

    except Exception as e:
        results["error"] = str(e)
        results["overall"] = "ERROR"

    return results


def check_length(text: str, keywords_count: int | None = None) -> dict:
    """
    Check content length (informational, not blocker).

    Adaptive recommended range by keywords count (if available).
    Default soft bounds (when keywords_count is unknown): 150-600 words.
    """
    clean_text = clean_markdown(text)
    words = count_words(clean_text)
    chars = count_chars_no_spaces(text)

    recommended_min = QUALITY_THRESHOLDS["words_soft_min"]
    recommended_max = QUALITY_THRESHOLDS["words_soft_max"]
    if keywords_count is not None:
        try:
            adaptive = get_adaptive_requirements(int(keywords_count))
            rec = adaptive.get("words_recommended")
            if rec and len(rec) == 2:
                recommended_min, recommended_max = int(rec[0]), int(rec[1])
        except Exception:  # noqa: S110
            pass

    status = "OK"
    if words < recommended_min:
        status = "WARNING_SHORT"
    elif words > recommended_max:
        status = "WARNING_LONG"

    return {
        "words": words,
        "chars_no_spaces": chars,
        "status": status,
        "keywords_count": keywords_count,
        "recommended_words": (recommended_min, recommended_max),
        "note": "Length is informational (adaptive by keywords_count when available).",
    }


def check_content_standards(text: str, lang: str = "ru") -> dict:
    """
    Check content against CONTENT_GUIDE.md requirements.

    Each check is required only when [content_standards] of <data root>/project.toml
    switches it on (safety_block, howto_steps, evergreen_math, warnings); none by default.

    Checks (in quality mode):
    - Safety block: ## Safety или test spot упоминание
    - How-to steps: нумерованные списки (1. 2. 3.)
    - Evergreen Math: расход/концентрация/разведение
    - "Так не делайте": никогда не, нельзя, не допускайте
    - Cross-links: внутренние ссылки ](/

    Returns:
        Dict with checks results
    """
    results: dict[str, Any] = {
        "safety_block": False,
        "howto_steps": False,
        "evergreen_math": False,
        "warnings_present": False,
        "crosslinks_count": 0,
        "issues": [],
        "overall": "OK",
    }

    text_lower = text.lower()

    # Patterns by language
    patterns = {
        "ru": {
            "safety": [
                r"##\s*важно\b",
                r"##\s*безопас",
                r"##\s*как\s+не\s+(сделать|испортить|навредить)",
                r"##\s*(частые\s+)?ошибк",
                r"##\s*предосторож",
                r"##\s*safety\b",  # language-independent
            ],
            "math": [r"расход", r"концентрац", r"разведен", r"\d+\s*(мл|литр|л\b|г\b)", r"\d+:\d+"],
            "warning": [
                r"никогда\s+не",
                r"нельзя",
                r"не\s+допускайте",
                r"не\s+наносите",
                r"не\s+используйте",
                r"не\s+работайте",
                r"так\s+не\s+делайте",
                r"не\s+пересушивайте",
                r"не\s+давайте\s+высохнуть",
                r"лучше\s+избегать",
                r"не\s+рекомендуется",
            ],
        },
        "uk": {
            "safety": [
                r"##\s*важливо\b",
                r"##\s*безпек",
                r"##\s*як\s+не\s+(зіпсувати|нашкодити)",
                r"##\s*(часті\s+)?помилк",
                r"##\s*застереж",
                r"##\s*safety\b",  # language-independent
            ],
            "math": [r"витрат", r"концентрац", r"розведен", r"\d+\s*(мл|літр|л\b|г\b)", r"\d+:\d+"],
            "warning": [
                r"ніколи\s+не",
                r"не\s+можна",
                r"не\s+допускайте",
                r"не\s+наносьте",
                r"не\s+використовуйте",
                r"не\s+працюйте",
                r"так\s+не\s+робіть",
                r"не\s+пересушуйте",
                r"не\s+давайте\s+висохнути",
                r"краще\s+уникати",
                r"не\s+рекомендується",
            ],
        },
    }

    # Fallback to RU if lang not found
    lang_patterns = patterns.get(lang, patterns["ru"])

    required = get_project().content_standards

    # 1. Safety block
    if any(re.search(p, text_lower) for p in lang_patterns["safety"]) or "test spot" in text_lower:
        results["safety_block"] = True
    elif required["safety_block"]:
        results["issues"].append("Нет блока про безопасность/ошибки (Safety/Важливо)")

    # 2. How-to steps: нумерованные списки (Language independent)
    if re.search(r"^\d+\.\s+", text, re.MULTILINE):
        results["howto_steps"] = True
    elif required["howto_steps"]:
        results["issues"].append("Нет нумерованных шагов (How-to)")

    # 3. Evergreen Math
    for pattern in lang_patterns["math"]:
        if re.search(pattern, text_lower):
            results["evergreen_math"] = True
            break
    if not results["evergreen_math"] and required["evergreen_math"]:
        results["issues"].append("Нет Evergreen Math (расход/разведение/витрата)")

    # 4. "Так не делайте": предупреждения
    for pattern in lang_patterns["warning"]:
        if re.search(pattern, text_lower):
            results["warnings_present"] = True
            break
    if not results["warnings_present"] and required["warnings"]:
        results["issues"].append("Нет предупреждений ('так не делайте/не можна')")

    # 5. Cross-links
    crosslinks = re.findall(r"\]\(/", text)
    results["crosslinks_count"] = len(crosslinks)

    results["overall"] = "WARNING" if results["issues"] else "OK"

    return results


def check_markdown_lint(file_path: str) -> dict:
    """
    Check Markdown structure using pymarkdownlnt.

    WARNING only (not blocker) - MD lint issues don't stop workflow.
    The YAML header is not linted; line numbers are those of the file.

    Returns:
        Dict with violations list and overall status
    """
    results = {"violations": [], "violation_count": 0, "overall": "UNKNOWN", "note": None}

    if not MDLINT_AVAILABLE:
        results["note"] = "MD-Lint check unavailable (install: uv sync --group nlp)"
        results["overall"] = "SKIPPED"
        return results

    try:
        raw = Path(file_path).read_text(encoding="utf-8")
        text = strip_front_matter(raw)
        header_lines = raw.count("\n") - text.count("\n")

        # MD013 (line length) is off: a paragraph is one line
        api = PyMarkdownApi().disable_rule_by_identifier("md013")
        scan_result = api.scan_string(text)

        # Check if scan was successful
        if not scan_result or not scan_result.scan_failures:
            results["overall"] = "PASS"
            return results

        # Parse violations (limit to 10)
        for failure in scan_result.scan_failures[:10]:
            results["violations"].append(
                {
                    "line": failure.line_number + header_lines,
                    "column": failure.column_number,
                    "rule": failure.rule_id,
                    "description": failure.rule_description,
                }
            )

        results["violation_count"] = len(scan_result.scan_failures)

        if len(scan_result.scan_failures) > 5:
            results["overall"] = "WARNING"
        else:
            results["overall"] = "PASS"

    except Exception as e:
        results["note"] = f"MD-Lint check error: {str(e)}"
        results["overall"] = "ERROR"

    return results


# =============================================================================
# Main Validation
# =============================================================================


def validate_content(
    file_path: str,
    primary_keyword: str,
    all_keywords: list[str] | None = None,
    core_keywords: list[str] | None = None,
    commercial_keywords: list[str] | None = None,
    use_semantic: bool = True,
    mode: str = "quality",
    lang: str = "ru",
) -> dict:
    """
    Full content validation.

    Args:
        file_path: Path to markdown file
        lang: 'ru' or 'uk' for stopwords selection
        primary_keyword: Target keyword
        all_keywords: List of all keywords for coverage check (legacy)
        core_keywords: Topic/editorial keywords (v8.4)
        commercial_keywords: Transactional keywords (v8.4)
        use_semantic: If True (default), inflected forms match; False needs the exact form
        mode: "quality" (default) or "seo" (simplified SEO mode)

    Returns:
        Dict with all check results and overall status
    """
    if mode not in VALIDATION_MODES:
        return {"error": f"Invalid mode: {mode}. Expected one of: {', '.join(VALIDATION_MODES)}"}

    path = Path(file_path)
    if not path.is_file():
        return {"error": f"File not found: {file_path}"}

    try:
        text = strip_front_matter(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        return {"error": f"Cannot read {file_path} as UTF-8 text: {e}"}

    # Run all checks
    # NOTE: In SEO mode, we keep structure output for visibility, but do not enforce
    # intro length / H2 count as blockers (blockers are defined below).
    structure = check_structure(text)

    primary_kw = check_primary_keyword(text, primary_keyword, lang=lang, use_semantic=use_semantic)

    # Coverage: use split if available (v8.4), otherwise legacy
    if core_keywords is not None or commercial_keywords is not None:
        coverage = check_keyword_coverage_split(
            text,
            core_keywords or [],
            commercial_keywords or [],
            use_semantic=use_semantic,
            lang=lang,
        )
    else:
        coverage = check_keyword_coverage(
            text, all_keywords or [], lang=lang, use_semantic=use_semantic
        )

    if mode == "seo":
        # SEO mode: don't enforce quality metrics, md-lint; keep coverage as INFO.
        if "core" in coverage:
            coverage["core"]["target"] = None
            coverage["core"]["passed"] = True
            coverage["commercial"]["note"] = (
                "SEO mode: commercial keywords belong to meta/structured data."
            )
        else:
            coverage["target"] = None
            coverage["passed"] = True
        coverage["overall"] = "INFO"
        coverage["note"] = "SEO mode: coverage is informational only (no targets, no warnings)."

        quality = {
            "water": {"value": None, "passed": True, "status": "SKIPPED"},
            "nausea_classic": {"value": None, "passed": True, "status": "SKIPPED"},
            "nausea_academic": {"value": None, "passed": True, "status": "SKIPPED"},
            "overall": "SKIPPED",
            "note": "SEO mode: Water/Nausea disabled.",
        }
        blacklist = check_strict_blacklist_only(text, lang)
    else:
        quality = check_quality(text, lang=lang)
        blacklist = check_blacklist_phrases(text, lang)
    inferred_keywords_count: int | None = None
    if core_keywords is not None or commercial_keywords is not None:
        inferred_keywords_count = len(set((core_keywords or []) + (commercial_keywords or [])))
    elif all_keywords:
        inferred_keywords_count = len(set(all_keywords))

    # Tests (and some integrations) monkeypatch `check_length` with a 1-arg lambda,
    # so keep the call signature tolerant.
    try:
        length = check_length(text, keywords_count=inferred_keywords_count)
    except TypeError:
        try:
            length = check_length(text, inferred_keywords_count)
        except TypeError:
            length = check_length(text)

    # Content standards ([content_standards] of project.toml), quality mode only
    if mode == "quality":
        try:
            content_standards = check_content_standards(text, lang=lang)
        except TypeError:
            content_standards = check_content_standards(text)
    else:
        content_standards = {
            "overall": "SKIPPED",
            "note": "SEO mode: content standards check disabled.",
            "issues": [],
        }

    if mode == "seo":
        length["status"] = "INFO"
        length["note"] = "SEO mode: length is informational only."
        md_lint = {
            "overall": "SKIPPED",
            "note": "SEO mode: markdown lint disabled.",
            "violations": [],
            "violation_count": 0,
        }
    else:
        md_lint = check_markdown_lint(file_path)

    # Determine overall status
    blockers = []
    warnings = []

    # Structure blockers (quality mode only)
    if mode != "seo" and structure["overall"] == "FAIL":
        blockers.append("structure")

    # Primary keyword blockers
    if primary_kw["overall"] == "FAIL":
        blockers.append("primary_keyword")

    # Quality blockers
    if quality["overall"] == "FAIL":
        blockers.append("quality")

    # Blacklist blockers
    if blacklist["overall"] == "FAIL":
        blockers.append("blacklist")

    # Warnings (quality mode only)
    if mode != "seo":
        if coverage["overall"] == "WARNING":
            warnings.append("coverage")
        if quality["overall"] == "WARNING":
            warnings.append("quality")
        if blacklist["overall"] == "WARNING":
            warnings.append("blacklist")
        if length["status"].startswith("WARNING"):
            warnings.append("length")
        if md_lint["overall"] == "WARNING":
            warnings.append("md_lint")
        elif md_lint["overall"] == "SKIPPED":
            warnings.append("md_lint: skipped")
        # FIX v8.5: Add content standards warnings
        if content_standards["overall"] == "WARNING":
            warnings.append("content_standards")

    # Overall
    if blockers:
        overall = "FAIL"
    elif warnings:
        overall = "WARNING"
    else:
        overall = "PASS"

    # SEO mode: do not emit WARNING status at all (INFO metrics only)
    if mode == "seo" and overall == "WARNING":
        overall = "PASS"

    return {
        "file": str(path),
        "primary_keyword": primary_keyword,
        "mode": mode,
        "checks": {
            "structure": structure,
            "primary_keyword": primary_kw,
            "coverage": coverage,
            "quality": quality,
            "blacklist": blacklist,
            "length": length,
            "content_standards": content_standards,  # FIX v8.5
            "md_lint": md_lint,
        },
        "summary": {"overall": overall, "blockers": blockers, "warnings": warnings},
    }


# =============================================================================
# CLI
# =============================================================================


def print_results(results: dict):
    """Print human-readable results."""
    print()
    print("=" * 60)
    print("CONTENT VALIDATION (Google 2025 Approach)")
    print("=" * 60)
    print(f"File: {results['file']}")
    print(f"Primary Keyword: {results['primary_keyword']}")
    if results.get("mode"):
        print(f"Mode: {results['mode']}")
    print()

    checks = results["checks"]

    # Structure
    struct = checks["structure"]
    icon = "✅" if struct["overall"] == "PASS" else "❌"
    print(f"{icon} STRUCTURE:")
    print(f"   H1: {'✓' if struct['h1']['passed'] else '✗'} {struct['h1']['value'] or 'missing'}")
    if struct["h1_count"]["count"] > 1:
        print(f"   H1 count: ✗ ({struct['h1_count']['count']}, exactly one is allowed)")
    print(
        f"   Intro: {'✓' if struct['intro']['passed'] else '✗'} ({struct['intro']['words']} words)"
    )
    print(
        f"   H2 count: {'✓' if struct['h2_count']['passed'] else '✗'} ({struct['h2_count']['count']})"
    )
    print(f"   FAQ questions: {struct['faq_count']['count']}")
    print()

    # Primary Keyword
    pk = checks["primary_keyword"]
    icon = "✅" if pk["overall"] == "PASS" else "❌"
    print(f"{icon} PRIMARY KEYWORD:")
    print(f"   In H1: {'✓' if pk['in_h1']['passed'] else '✗ keyword not found'}")
    print(f"   In Intro: {'✓' if pk['in_intro']['passed'] else '✗ keyword not found'}")
    print(f"   Frequency: {pk['frequency']['count']} ({pk['frequency']['status']})")
    print()

    # Coverage (v8.4: split or legacy)
    cov = checks["coverage"]
    if cov["overall"] == "PASS":
        icon = "✅"
    elif cov["overall"] == "WARNING":
        icon = "⚠️"
    else:
        icon = "ℹ️"
    print(f"{icon} KEYWORD COVERAGE:")

    # Check if split format (v8.4)
    if "core" in cov:
        core = cov["core"]
        comm = cov["commercial"]
        if core.get("target") is None:
            print(
                f"   ┌─ Core (topic): {core['found']}/{core['total']} ({core['coverage_percent']}%)"
            )
        else:
            print(
                f"   ┌─ Core (topic): {core['found']}/{core['total']} ({core['coverage_percent']}%) target={core['target']}%"
            )
        if core["missing_keywords"]:
            print(f"   │  Missing: {', '.join(core['missing_keywords'][:5])}...")
        print(
            f"   └─ Commercial: {comm['found']}/{comm['total']} ({comm['coverage_percent']}%) [INFO only]"
        )
        if comm["missing_keywords"]:
            print(f"      → For meta: {', '.join(comm['missing_keywords'][:3])}...")
    else:
        # Legacy format
        print(f"   Found: {cov['found']}/{cov['total']} ({cov['coverage_percent']}%)")
        if cov.get("target") is not None:
            print(f"   Target: {cov['target']}%")
        if cov.get("missing_keywords"):
            print(f"   Missing: {', '.join(cov['missing_keywords'][:5])}...")
    if cov.get("note"):
        print(f"   Note: {cov['note']}")
    print()

    # Quality
    qual = checks["quality"]
    icon = "✅" if qual["overall"] == "PASS" else ("❌" if qual["overall"] == "FAIL" else "⚠️")
    print(f"{icon} QUALITY:")
    if qual["water"]["value"] is not None:
        print(f"   Water: {qual['water']['value']}% ({qual['water']['status']})")
        print(
            f"   Classic Nausea: {qual['nausea_classic']['value']} ({qual['nausea_classic']['status']})"
        )
        print(
            f"   Academic Nausea: {qual['nausea_academic']['value']}% ({qual['nausea_academic']['status']})"
        )
    else:
        print(f"   {qual.get('error') or qual.get('note', 'Unavailable')}")
    print()

    # Blacklist
    bl = checks["blacklist"]
    icon = "✅" if bl["overall"] == "PASS" else ("❌" if bl["overall"] == "FAIL" else "⚠️")
    print(f"{icon} BLACKLIST:")
    if bl["strict_phrases"]:
        print(f"   ❌ Strict phrases: {len(bl['strict_phrases'])}")
    if bl["brands"]:
        print(f"   ❌ Brands: {len(bl['brands'])}")
    if bl["cities"]:
        names = ", ".join(sorted({c["entity"] for c in bl["cities"]}))
        print(f"   ⚠️  Cities: {len(bl['cities'])} ({names})")
    if bl["ai_fluff"]:
        print(f"   ⚠️  AI-fluff: {len(bl['ai_fluff'])}")
    if not (bl["strict_phrases"] or bl["brands"] or bl["cities"] or bl["ai_fluff"]):
        print("   No issues found")
    print()

    # Length
    length = checks["length"]
    icon = "ℹ️"
    print(f"{icon} LENGTH (informational):")
    print(f"   Words: {length['words']}")
    print(f"   Chars (no spaces): {length['chars_no_spaces']}")
    if length.get("recommended_words"):
        rec_min, rec_max = length["recommended_words"]
        kwc = length.get("keywords_count")
        if kwc is not None:
            print(f"   Target (by {kwc} keywords): {rec_min}-{rec_max} words")
        else:
            print(f"   Target: {rec_min}-{rec_max} words")
    print(f"   Status: {length['status']}")
    print()

    # Content standards
    standards = checks["content_standards"]
    if standards["issues"]:
        print("⚠️ CONTENT STANDARDS:")
        for issue in standards["issues"]:
            print(f"   - {issue}")
        print()

    # MD-Lint
    mdl = checks["md_lint"]
    if mdl["overall"] == "SKIPPED":
        icon = "⏭️"
    elif mdl["overall"] == "PASS":
        icon = "✅"
    elif mdl["overall"] == "WARNING":
        icon = "⚠️"
    else:
        icon = "ℹ️"
    print(f"{icon} MARKDOWN LINT:")
    if mdl.get("note"):
        print(f"   {mdl['note']}")
    elif mdl["violation_count"] > 0:
        print(f"   Found {mdl['violation_count']} violations")
        for viol in mdl["violations"][:3]:
            print(f"   - Line {viol['line']}: {viol['rule']} - {viol['description']}")
    else:
        print("   No issues found")
    print()

    # Summary
    summary = results["summary"]
    print("=" * 60)
    if summary["overall"] == "PASS":
        print("✅ OVERALL: PASS")
    elif summary["overall"] == "WARNING":
        print(f"⚠️  OVERALL: WARNING ({', '.join(summary['warnings'])})")
    else:
        print(f"❌ OVERALL: FAIL ({', '.join(summary['blockers'])})")
    print("=" * 60)
    print()


def _fail(message: str, output_json: bool) -> NoReturn:
    """Stop with exit 2; under --json the reason is a FAIL result on stdout."""
    if output_json:
        summary = {"overall": "FAIL", "blockers": ["error"], "warnings": []}
        print(json.dumps({"error": message, "summary": summary}, ensure_ascii=False, indent=2))
    else:
        print(f"❌ {message}")
    sys.exit(2)


def main():
    parser = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.validate.content",
        description="Category text validation. Exit codes: 0 PASS, 1 WARNING, 2 FAIL or an error.",
    )
    parser.add_argument("file", help="Markdown file")
    parser.add_argument(
        "keyword", nargs="?", help="primary keyword (default: taken from --with-analysis)"
    )
    parser.add_argument("--with-analysis", metavar="SLUG", help="load the category keywords")
    parser.add_argument(
        "--no-semantic", action="store_true", help="exact keyword form only, no inflected forms"
    )
    parser.add_argument("--mode", type=str.lower, choices=VALIDATION_MODES, default="quality")
    parser.add_argument("--lang", type=str.lower, choices=["ru", "uk"], default="ru")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    args = parser.parse_args()
    output_json = args.json

    try:
        get_project()
    except ProjectConfigError as exc:
        _fail(str(exc), output_json)

    primary_keyword = args.keyword
    core_keywords = None
    commercial_keywords = None

    if args.with_analysis is not None:
        from llm_keywords_pipeline.analyze.category import analyze_category

        slug = args.with_analysis
        try:
            analysis = analyze_category(slug, lang=args.lang)
        except Exception as e:
            _fail(f"Could not load analysis for {slug}: {type(e).__name__}: {e}", output_json)
        if "error" in analysis:
            _fail(f"Could not load analysis for {slug}: {analysis['error']}", output_json)
        keywords = analysis["keywords"]
        core_keywords = keywords["core_keywords"]
        commercial_keywords = keywords["commercial_keywords"]
        if primary_keyword is None:
            if not keywords["primary"]:
                _fail(f"{slug}: missing primary keyword, the `primary` group is empty", output_json)
            primary_keyword = keywords["primary"]["keyword"]

    if primary_keyword is None:
        parser.error("a primary keyword is required unless --with-analysis is given")

    results = validate_content(
        args.file,
        primary_keyword,
        core_keywords=core_keywords,
        commercial_keywords=commercial_keywords,
        use_semantic=not args.no_semantic,
        mode=args.mode,
        lang=args.lang,
    )

    if "error" in results:
        _fail(results["error"], output_json)

    if output_json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print_results(results)

    # Exit code contract:
    # - PASS    → 0
    # - WARNING → 1
    # - FAIL    → 2
    overall = results["summary"]["overall"]
    if overall == "PASS":
        sys.exit(0)
    if overall == "WARNING":
        sys.exit(1)
    sys.exit(2)


if __name__ == "__main__":
    main()
