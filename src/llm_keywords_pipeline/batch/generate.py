#!/usr/bin/env python3
"""
batch_generate.py — Batch Content Generation Orchestrator

Масштабирование генерации контента на 50+ категорий.

Features:
- Batch processing of multiple categories
- Progress logging (batch_log.json)
- Fix prompt on validation errors (written to a file; the LLM run is manual)
- Resume: rerun every category whose last status is FAIL
- Exit code 1 when any processed category failed or the structure CSV gives no category;
  a category still without a text is reported as pending, not as failed

Workflow per category:
1. llm_keywords_pipeline.analyze.category → context for LLM
2. (External) LLM generation
3. llm_keywords_pipeline.validate.content → quality check
4. If FAIL → write {slug}_fix_prompt.md for a manual LLM fix

Usage:
    uv run python -m llm_keywords_pipeline.batch.generate --list
    uv run python -m llm_keywords_pipeline.batch.generate --analyze-all
    uv run python -m llm_keywords_pipeline.batch.generate <slug>
    uv run python -m llm_keywords_pipeline.batch.generate --all
    uv run python -m llm_keywords_pipeline.batch.generate --pending
    uv run python -m llm_keywords_pipeline.batch.generate --resume
"""

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime

from llm_keywords_pipeline.core.config import PROJECT_ROOT, SEMANTICS_CSV, require_semantics_csv
from llm_keywords_pipeline.core.seo import slug_for

# =============================================================================
# Configuration
# =============================================================================

CATEGORIES_DIR = PROJECT_ROOT / "categories"
TASKS_DIR = PROJECT_ROOT / "data" / "tasks"
BATCH_LOG = TASKS_DIR / "batch_log.json"

# =============================================================================
# Batch Log Management
# =============================================================================


def load_batch_log() -> dict:
    """Load batch processing log."""
    if BATCH_LOG.exists():
        with open(BATCH_LOG, encoding="utf-8") as f:
            return json.load(f)
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "last_updated": None,
        "total_processed": 0,
        "total_success": 0,
        "total_failed": 0,
        "total_pending": 0,
        "categories": {},
    }


def save_batch_log(log: dict):
    """Save batch processing log."""
    log["last_updated"] = datetime.now(UTC).isoformat()
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    with open(BATCH_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)


def update_category_status(
    log: dict, slug: str, stage: str, status: str, details: dict | None = None
):
    """Update category status in batch log."""
    if slug not in log["categories"]:
        log["categories"][slug] = {"first_run": datetime.now(UTC).isoformat(), "runs": []}

    run = {
        "timestamp": datetime.now(UTC).isoformat(),
        "stage": stage,
        "status": status,
        "details": details or {},
    }

    log["categories"][slug]["runs"].append(run)

    if stage == "analyze" and status == "PASS":
        # A passed analysis says nothing about the text: keep the last result it had
        for previous in reversed(log["categories"][slug]["runs"]):
            if previous["stage"] != "analyze":
                stage, status = previous["stage"], previous["status"]
                break

    log["categories"][slug]["last_status"] = status
    log["categories"][slug]["last_stage"] = stage

    save_batch_log(log)


# =============================================================================
# Category Discovery
# =============================================================================


def get_all_categories() -> list[dict]:
    """Get all categories from CSV with metadata."""
    import csv

    categories = []
    current_l3 = None
    current_keywords: list[dict] = []

    with open(require_semantics_csv(SEMANTICS_CSV), encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or not row[0].strip():
                continue

            phrase = row[0].strip()

            # Detect L3 category
            if phrase.startswith("L3:"):
                # Save previous category
                if current_l3 and current_keywords:
                    slug = slug_for(current_l3)
                    categories.append(
                        {
                            "slug": slug,
                            "name": current_l3,
                            "keywords_count": len(current_keywords),
                            "total_volume": sum(kw.get("volume", 0) for kw in current_keywords),
                        }
                    )

                current_l3 = phrase.replace("L3:", "").strip()
                current_keywords = []
                continue

            # Skip L1, L2 headers
            if phrase.startswith("L1:") or phrase.startswith("L2:"):
                if current_l3 and current_keywords:
                    slug = slug_for(current_l3)
                    categories.append(
                        {
                            "slug": slug,
                            "name": current_l3,
                            "keywords_count": len(current_keywords),
                            "total_volume": sum(kw.get("volume", 0) for kw in current_keywords),
                        }
                    )
                current_l3 = None
                current_keywords = []
                continue

            # Parse keyword
            if current_l3:
                volume_str = row[2].strip() if len(row) > 2 else ""
                if volume_str.isdigit():
                    current_keywords.append({"keyword": phrase, "volume": int(volume_str)})

    # Don't forget the last category
    if current_l3 and current_keywords:
        slug = slug_for(current_l3)
        categories.append(
            {
                "slug": slug,
                "name": current_l3,
                "keywords_count": len(current_keywords),
                "total_volume": sum(kw.get("volume", 0) for kw in current_keywords),
            }
        )

    return categories


def get_category_status(slug: str, log: dict) -> dict:
    """Get current status of a category."""
    cat_log = log.get("categories", {}).get(slug, {})

    # Check files existence
    category_dir = CATEGORIES_DIR / slug
    has_clean_json = (category_dir / "data" / f"{slug}_clean.json").exists()
    has_raw_json = (category_dir / "data" / f"{slug}.json").exists()
    has_content = (category_dir / "content" / f"{slug}_ru.md").exists()
    has_meta = (category_dir / "meta" / f"{slug}_meta.json").exists()

    validated = cat_log.get("last_stage") == "validate" and cat_log.get("last_status") in (
        "PASS",
        "WARNING",
    )

    # Determine stage
    if has_content and has_meta and validated:
        stage = "completed"
    elif has_content:
        stage = "content_generated"
    elif has_clean_json or has_raw_json:
        stage = "data_ready"
    else:
        stage = "pending"

    return {
        "slug": slug,
        "stage": stage,
        "has_clean_json": has_clean_json,
        "has_raw_json": has_raw_json,
        "has_content": has_content,
        "has_meta": has_meta,
        "last_status": cat_log.get("last_status", "unknown"),
        "runs_count": len(cat_log.get("runs", [])),
    }


# =============================================================================
# Pipeline Steps
# =============================================================================


def run_analyze(slug: str) -> tuple[bool, dict]:
    """Run llm_keywords_pipeline.analyze.category for a slug."""
    try:
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "llm_keywords_pipeline.analyze.category", slug, "--json"],
            capture_output=True,
            text=True,
            timeout=60,
        )

        if result.returncode == 0:
            try:
                analysis = json.loads(result.stdout)
                return True, analysis
            except json.JSONDecodeError:
                return True, {"output": result.stdout}
        else:
            # analyze.category prints its errors to stdout; stderr always has a runpy warning
            return False, {"error": result.stdout or result.stderr}

    except subprocess.TimeoutExpired:
        return False, {"error": "Timeout"}
    except Exception as e:
        return False, {"error": str(e)}


def run_validate(slug: str, primary_keyword: str) -> tuple[bool, dict]:
    """Run llm_keywords_pipeline.validate.content for a slug.

    FIX v8.5: Использует --json для надёжного парсинга результата
    вместо поиска строки "PASS" в output.
    """
    content_file = CATEGORIES_DIR / slug / "content" / f"{slug}_ru.md"

    if not content_file.exists():
        return False, {"error": f"Content file not found: {content_file}"}

    try:
        # FIX: Используем --json для structured output
        result = subprocess.run(  # noqa: S603
            [
                sys.executable,
                "-m",
                "llm_keywords_pipeline.validate.content",
                str(content_file),
                primary_keyword,
                "--with-analysis",
                slug,
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )

        # Пытаемся распарсить JSON output
        try:
            data = json.loads(result.stdout)
            status = data.get("summary", {}).get("overall", "UNKNOWN")
            return status != "FAIL", {"status": status, "data": data}
        except json.JSONDecodeError:
            return False, {"status": "FAIL", "error": result.stdout or result.stderr}

    except subprocess.TimeoutExpired:
        return False, {"error": "Timeout"}
    except Exception as e:
        return False, {"error": str(e)}


# =============================================================================
# Fix Prompt
# =============================================================================


def extract_issues_from_validation(validation: dict) -> list[str]:
    """Extract fixable issues from validation output."""
    issues = []
    data = validation.get("data")

    if data:
        checks = data.get("checks", {})

        quality = checks.get("quality", {})
        water = quality.get("water", {})
        nausea = quality.get("nausea_classic", {})

        from llm_keywords_pipeline.core.config import QUALITY_THRESHOLDS

        water_value = water.get("value")
        if water_value is not None and water_value > QUALITY_THRESHOLDS["water_target_max"]:
            issues.append("water_high")

        nausea_value = nausea.get("value")
        if nausea_value is not None and nausea_value > QUALITY_THRESHOLDS["nausea_classic_target"]:
            issues.append("nausea_high")

        coverage = checks.get("coverage", {})
        if coverage.get("core", {}).get("passed") is False or coverage.get("passed") is False:
            issues.append("coverage_low")

        structure = checks.get("structure", {})
        h1_present = structure.get("h1", {}).get("passed", True)
        if not h1_present:
            issues.append("h1_missing")
        if not structure.get("intro", {}).get("passed", True):
            issues.append("intro_short")
        if not structure.get("h2_count", {}).get("passed", True):
            issues.append("h2_missing")

        primary_kw = checks.get("primary_keyword", {})
        if h1_present and not primary_kw.get("in_h1", {}).get("passed", True):
            issues.append("h1_keyword_missing")
        if not primary_kw.get("in_intro", {}).get("passed", True):
            issues.append("intro_keyword_missing")

        blacklist = checks.get("blacklist", {})
        if blacklist.get("overall") == "FAIL":
            issues.append("blacklist_violation")

    return issues


def generate_fix_prompt(slug: str, issues: list[str], content: str) -> str:
    """Generate prompt for LLM to fix issues."""
    fix_instructions = []

    if "water_high" in issues:
        fix_instructions.append(
            "- Уменьшить воду: убрать водянистые фразы ('является', 'представляет собой', 'на сегодняшний день')"
        )

    if "nausea_high" in issues:
        fix_instructions.append("- Снизить тошноту: использовать синонимы для самого частого слова")

    if "coverage_low" in issues:
        fix_instructions.append(
            "- Повысить coverage: добавить больше ключевых слов естественно в текст"
        )

    if "h1_missing" in issues:
        fix_instructions.append("- Добавить H1 с primary keyword в начало")

    if "h1_keyword_missing" in issues:
        fix_instructions.append("- Добавить primary keyword в H1")

    if "h2_missing" in issues:
        fix_instructions.append("- Добавить хотя бы один подзаголовок H2")

    if "intro_short" in issues:
        fix_instructions.append("- Удлинить вступление: не меньше 30 слов")

    if "intro_keyword_missing" in issues:
        fix_instructions.append("- Добавить primary keyword в первые 100 слов (intro)")

    if "blacklist_violation" in issues:
        fix_instructions.append("- Удалить запрещённые фразы (бренды, города, AI-fluff)")

    return f"""
## Задача: Исправить контент для категории {slug}

### Обнаруженные проблемы:
{chr(10).join(fix_instructions)}

### Текущий контент:
```markdown
{content}
```

### Инструкции:
1. Исправь указанные проблемы
2. Сохрани структуру (H1, H2, FAQ)
3. Не добавляй новые секции без необходимости
4. Верни ПОЛНЫЙ исправленный markdown
"""


def write_fix_prompt(slug: str, validation: dict) -> str:
    """
    Write a fix prompt for the validation errors; the LLM run is manual.

    Returns:
        status message
    """
    issues = extract_issues_from_validation(validation)
    if not issues:
        return validation.get("error") or "No fixable issues detected"

    print("\n   [FIX PROMPT]")
    print(f"   Issues detected: {', '.join(issues)}")

    # Read current content
    content_file = CATEGORIES_DIR / slug / "content" / f"{slug}_ru.md"
    if not content_file.exists():
        return "Content file not found"

    content = content_file.read_text(encoding="utf-8")

    fix_prompt = generate_fix_prompt(slug, issues, content)

    prompt_file = CATEGORIES_DIR / slug / "content" / f"{slug}_fix_prompt.md"
    prompt_file.write_text(fix_prompt, encoding="utf-8")

    print(f"   Fix prompt saved to: {prompt_file.name}")
    print(f"   Run LLM manually or use: 'исправь {slug}'")

    return "Fix prompt generated. Manual intervention required."


# =============================================================================
# Batch Processing
# =============================================================================


def process_category(slug: str, log: dict, analyze_only: bool = False) -> str:
    """Process a single category; returns PASS, WARNING, FAIL or PENDING (no text yet)."""
    print(f"\n{'=' * 60}")
    print(f"Processing: {slug}")
    print(f"{'=' * 60}")

    # Step 1: Analyze
    print("\n[1/3] Analyzing category...")
    success, analysis = run_analyze(slug)

    if not success:
        print(f"   Analysis FAILED: {analysis.get('error')}")
        update_category_status(log, slug, "analyze", "FAIL", analysis)
        return "FAIL"

    keywords = analysis.get("keywords", {})
    print(f"   Keywords: {keywords.get('count', 'N/A')}")
    print(f"   Semantic Depth: {keywords.get('semantic_depth', 'N/A')}")
    update_category_status(log, slug, "analyze", "PASS", analysis)

    if analyze_only:
        print("   (analyze-only mode, skipping generation)")
        return "PASS"

    # Step 2: Check if content exists (generation is external)
    content_file = CATEGORIES_DIR / slug / "content" / f"{slug}_ru.md"
    if not content_file.exists():
        print("\n[2/3] Content not found. Generate with LLM:")
        print(f"   Use: 'контент для {slug}' command")
        update_category_status(log, slug, "generate", "PENDING")
        return "PENDING"

    print(f"\n[2/3] Content exists: {content_file.name}")

    # Step 3: Validate
    print("\n[3/3] Validating content...")
    # FIX: Правильный путь к primary keyword в структуре analyze_category.py
    keywords_data = analysis.get("keywords", {})
    primary_data = keywords_data.get("primary") or {}
    primary_kw = primary_data.get("keyword", "") or slug.replace("-", " ")
    success, validation = run_validate(slug, primary_kw)

    status = validation.get("status", "UNKNOWN")
    if status == "PASS":
        print("   Validation: PASS")
        update_category_status(log, slug, "validate", "PASS", validation)
        return "PASS"
    elif status == "WARNING":
        print("   Validation: WARNING (acceptable)")
        update_category_status(log, slug, "validate", "WARNING", validation)
        return "WARNING"
    else:
        print("   Validation: FAIL")
        update_category_status(log, slug, "validate", "FAIL", validation)
        print(f"   Fix prompt: {write_fix_prompt(slug, validation)}")
        return "FAIL"


def run_batch(slugs: list[str], log: dict, analyze_only: bool = False) -> int:
    """Process the slugs, save this run's totals and return the exit code."""
    results = [process_category(slug, log, analyze_only) for slug in slugs]
    failed = results.count("FAIL")
    pending = results.count("PENDING")
    success = len(results) - failed - pending

    log["total_processed"] = len(results)
    log["total_success"] = success
    log["total_failed"] = failed
    log["total_pending"] = pending
    save_batch_log(log)

    # Final report
    print("\n" + "=" * 60)
    print("BATCH PROCESSING COMPLETE")
    print("=" * 60)
    print(f"Total processed: {len(results)}")
    print(f"Success: {success}")
    print(f"Failed: {failed}")
    print(f"Pending (no text): {pending}")
    print(f"\nLog saved to: {BATCH_LOG}")

    return 1 if failed else 0


def process_all(only_pending: bool = False, analyze_only: bool = False) -> int:
    """Process all categories; returns the exit code."""
    log = load_batch_log()
    categories = get_all_categories()
    if not categories:
        print(
            f"{SEMANTICS_CSV}: no categories found; a category is an 'L3: <name>' row followed by"
            " keyword rows with a whole-number volume in the third column",
            file=sys.stderr,
        )
        return 1

    print(f"\nFound {len(categories)} categories in CSV")
    print("=" * 60)

    slugs = []
    for cat in categories:
        slug = cat["slug"]

        # Skip completed if only_pending
        if only_pending and get_category_status(slug, log)["stage"] == "completed":
            print(f"Skipping {slug} (already completed)")
            continue

        slugs.append(slug)

    return run_batch(slugs, log, analyze_only)


def list_all_categories():
    """List all categories with status."""
    log = load_batch_log()
    categories = get_all_categories()

    print("\n" + "=" * 80)
    print("ALL CATEGORIES STATUS")
    print("=" * 80)
    print(f"{'Slug':<25} {'Keywords':>8} {'Stage':<18} {'Last Status':<12} {'Source'}")
    print("-" * 80)

    for cat in sorted(categories, key=lambda x: -x["keywords_count"]):
        slug = cat["slug"]
        status = get_category_status(slug, log)

        source = "clean" if status["has_clean_json"] else "raw" if status["has_raw_json"] else "csv"

        print(
            f"{slug:<25} {cat['keywords_count']:>8} {status['stage']:<18} {status['last_status']:<12} {source}"
        )

    print("-" * 80)
    print(f"Total: {len(categories)} categories")

    # Summary
    stages = {}
    for cat in categories:
        slug = cat["slug"]
        status = get_category_status(slug, log)
        stage = status["stage"]
        stages[stage] = stages.get(stage, 0) + 1

    print("\nSummary:")
    for stage, count in sorted(stages.items()):
        print(f"  {stage}: {count}")


# =============================================================================
# CLI
# =============================================================================


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="uv run python -m llm_keywords_pipeline.batch.generate",
        description="Analyze and validate RU category texts in batch.",
        allow_abbrev=False,
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("slug", nargs="?", help="process one category")
    mode.add_argument("--list", action="store_true", help="list all categories with status")
    mode.add_argument("--analyze-all", action="store_true", help="only analyze every category")
    mode.add_argument("--all", action="store_true", help="process every category")
    mode.add_argument(
        "--pending", action="store_true", help="process categories without meta or a validated text"
    )
    mode.add_argument("--resume", action="store_true", help="rerun categories whose status is FAIL")
    args = parser.parse_args(argv)

    if args.list:
        list_all_categories()

    elif args.analyze_all:
        return process_all(only_pending=False, analyze_only=True)

    elif args.all:
        return process_all(only_pending=False)

    elif args.pending:
        return process_all(only_pending=True)

    elif args.resume:
        log = load_batch_log()
        failed = [
            slug
            for slug, cat_log in log.get("categories", {}).items()
            if cat_log.get("last_status") == "FAIL"
        ]
        if not failed:
            print("No failed categories to resume")
            return 0
        print(f"Resuming failed categories: {', '.join(failed)}")
        return run_batch(failed, log)

    elif args.slug is not None:
        return run_batch([args.slug], load_batch_log())

    else:
        print(__doc__)

    return 0


if __name__ == "__main__":
    sys.exit(main())
