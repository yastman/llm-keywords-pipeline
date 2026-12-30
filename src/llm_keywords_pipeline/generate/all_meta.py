#!/usr/bin/env python3
"""
Batch generate meta tags for all categories.
Formula: {ВЧ Ключ} — {ending} | {brand}; ending from <data root>/project.toml
[meta] title_tail.<lang>, else "купить" / "купити"; brand from its [project] brand,
none = no suffix. Description: [meta] description_template.<lang>
of project.toml ({keyword}, {name}, {types}, {brand}), else "{keyword}. {types}." plus a
neutral filler up to 100 chars. Types skip [meta] type_skip_brands of project.toml.

Usage:
    uv run llm-keywords meta [--dry-run] [--force] [--lang ru|uk]

Options:
    --dry-run   Show what would be generated without writing files
    --force     Regenerate ALL meta files, even existing ones
    --lang      Language: ru or uk (default: the only one in [project] languages, else ru)
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from llm_keywords_pipeline.core.clean_json import main_keyword, read_clean_json, read_json
from llm_keywords_pipeline.core.config import PROJECT_ROOT, QUALITY_THRESHOLDS
from llm_keywords_pipeline.core.project import (
    exit_on_broken_project,
    load_project,
    only_language,
)
from llm_keywords_pipeline.validate.meta import validate_h1

TITLE_MIN_LENGTH = int(QUALITY_THRESHOLDS["title_min"])
TITLE_MAX_LENGTH = int(QUALITY_THRESHOLDS["title_max"])
DESC_MIN_LENGTH = int(QUALITY_THRESHOLDS["description_min"])
DESC_MAX_LENGTH = int(QUALITY_THRESHOLDS["description_max"])

# No default text promises prices or availability: not every shop can keep that promise.
TITLE_TAIL = {"ru": "купить", "uk": "купити"}
# Added to the tail of a title shorter than TITLE_MIN_LENGTH.
TITLE_FILLER = {"ru": ", виды и характеристики", "uk": ", види та характеристики"}

# Neutral sentences added, in order, to a description shorter than DESC_MIN_LENGTH.
DESCRIPTION_FILLER = {
    "ru": [
        "Виды и характеристики товаров — в каталоге.",
        "Подберите подходящий вариант по описанию и параметрам.",
    ],
    "uk": [
        "Види та характеристики товарів — у каталозі.",
        "Оберіть відповідний варіант за описом і параметрами.",
    ],
}


def load_json(filepath: Path) -> dict | None:
    """Load JSON file safely."""
    try:
        return read_json(filepath)
    except FileNotFoundError:
        return None
    except ValueError as e:
        print(f"  ❌ JSON error in {filepath.name}: {e}")
        return None


def save_json(filepath: Path, data: dict) -> bool:
    """Save JSON file with pretty formatting."""
    try:
        filepath.parent.mkdir(parents=True, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")  # trailing newline
        return True
    except Exception as e:
        print(f"  ❌ Error saving {filepath}: {e}")
        return False


def get_primary_keyword(data: dict) -> str:
    """The main keyword of a _clean.json; empty when it has none."""
    return (main_keyword(data) or {}).get("keyword", "")


def get_types_from_entities(data: dict) -> list[str]:
    """Extract product types from entities (max 3, skip brands)."""
    # entity_dictionary: {group: [terms]}; old files keep a flat "entities" list.
    entity_dictionary = data.get("entity_dictionary") or {}
    entities = [term for terms in entity_dictionary.values() for term in terms] or data.get(
        "entities", []
    )
    types = []
    brands = load_project(PROJECT_ROOT).meta_type_skip_brands
    for entity in entities:
        if any(brand in entity.lower() for brand in brands):
            continue
        if any(char.isdigit() for char in entity):
            continue
        types.append(entity)
    return types[:3]


def get_name(slug: str, data: dict, primary_kw: str) -> str:
    """The category name; sync.semantics writes the slug there, then the main keyword."""
    name = data.get("name", slug)
    return capitalize_first(primary_kw if name == slug else name)


def build_h1(lang: str, primary_kw: str, name: str) -> str:
    """The category name; the main keyword when validate.meta would not find it there."""
    return name if validate_h1(name, primary_kw, lang=lang)["passed"] else primary_kw


def build_title(lang: str, primary_kw: str) -> str:
    """{kw} — {tail} | {brand} within the title limits.

    A long title takes the default tail for the shop's own, then loses the tail, then the
    brand; the keyword is never cut.
    """
    project = load_project(PROJECT_ROOT)
    suffix = f" | {project.brand}" if project.brand else ""
    default, filler = TITLE_TAIL[lang], TITLE_FILLER[lang]
    own = project.title_tail.get(lang) or default
    tails = (own, own + filler, default, default + filler)
    for title in (*(f"{primary_kw} — {tail}{suffix}" for tail in tails), f"{primary_kw}{suffix}"):
        if TITLE_MIN_LENGTH <= len(title) <= TITLE_MAX_LENGTH:
            return title
    return primary_kw


def capitalize_first(text: str) -> str:
    """Capitalize first letter only."""
    return text[0].upper() + text[1:] if text else text


def build_description(lang: str, primary_kw: str, name: str, types: list[str]) -> str:
    """[meta] description_template of project.toml, else keyword, types and a neutral filler."""
    project = load_project(PROJECT_ROOT)
    types_str = capitalize_first(", ".join(types))
    template = project.description_template.get(lang)
    if template:
        description = template.format(
            keyword=primary_kw, name=name, types=types_str, brand=project.brand
        ).strip()
        # An empty placeholder: "SweetCo. ." and "SweetCo: ." -> "SweetCo."
        description = re.sub(r"[\s.,:;—–-]*\s\.", ".", description)
    else:
        description = f"{primary_kw}. {types_str}." if types_str else f"{primary_kw}."
        for sentence in DESCRIPTION_FILLER[lang]:
            if len(description) >= DESC_MIN_LENGTH:
                break
            description = f"{description} {sentence}"
    if len(description) > DESC_MAX_LENGTH:
        description = description[: DESC_MAX_LENGTH - 3] + "..."
    return description


def generate_meta_ru(slug: str, data: dict) -> dict:
    """Generate Russian meta tags following Front-Loading principle."""
    primary_kw = capitalize_first(get_primary_keyword(data))
    name = get_name(slug, data, primary_kw)
    types = get_types_from_entities(data)

    title = build_title("ru", primary_kw)

    h1 = build_h1("ru", primary_kw, name)

    description = build_description("ru", primary_kw, name, types)

    return {
        "slug": slug,
        "language": "ru",
        "meta": {"title": title, "description": description},
        "h1": h1,
        "status": "generated",
        "updated_at": str(date.today()),
    }


def generate_meta_uk(slug: str, data: dict) -> dict:
    """Generate Ukrainian meta tags following Front-Loading principle."""
    primary_kw = capitalize_first(get_primary_keyword(data))
    name = get_name(slug, data, primary_kw)
    types = get_types_from_entities(data)

    title = build_title("uk", primary_kw)

    h1 = build_h1("uk", primary_kw, name)

    description = build_description("uk", primary_kw, name, types)

    return {
        "slug": slug,
        "language": "uk",
        "meta": {"title": title, "description": description},
        "h1": h1,
        "status": "generated",
        "updated_at": str(date.today()),
    }


def process_categories(
    lang: str = "ru", dry_run: bool = False, force: bool = False
) -> tuple[int, int, int]:
    """Process all categories for given language."""
    categories_dir = PROJECT_ROOT / ("categories" if lang == "ru" else "uk/categories")
    meta_generator = generate_meta_ru if lang == "ru" else generate_meta_uk

    if not categories_dir.exists():
        sys.exit(f"❌ Directory not found: {categories_dir}")

    generated, skipped, preserved = 0, 0, 0
    previewed = 0
    no_main_keyword: list[str] = []
    broken: list[str] = []
    own_tail = load_project(PROJECT_ROOT).title_tail.get(lang) or TITLE_TAIL[lang]

    for category_dir in sorted(categories_dir.iterdir()):
        if not category_dir.is_dir():
            continue

        slug = category_dir.name
        data_file = category_dir / "data" / f"{slug}_clean.json"
        meta_file = category_dir / "meta" / f"{slug}_meta.json"

        if not data_file.exists():
            print(f"  ⚠️ {slug}: No _clean.json, skipping")
            skipped += 1
            continue
        try:
            data = read_clean_json(data_file)
        except ValueError as e:
            broken.append(f"❌ No meta: {e}")
            continue

        if not get_primary_keyword(data):
            no_main_keyword.append(slug)
            skipped += 1
            continue

        existing_meta = load_json(meta_file)

        # Skip existing unless --force
        if meta_file.exists() and not force:
            print(f"  ℹ️ {slug}: Preserved (existing meta)")
            preserved += 1
            continue

        meta = meta_generator(slug, data)

        if dry_run:
            action = "Would regenerate" if existing_meta else "Would generate"
            print(f"  📝 {slug}: {action}")
            print(f"      Title: {meta['meta']['title']}")
            previewed += 1
        else:
            if save_json(meta_file, meta):
                action = "Regenerated" if existing_meta else "Generated"
                print(f"  ✅ {slug}: {action}")
                generated += 1
            else:
                skipped += 1
                continue

        title, description = meta["meta"]["title"], meta["meta"]["description"]
        if not TITLE_MIN_LENGTH <= len(title) <= TITLE_MAX_LENGTH:
            limits = f"{TITLE_MIN_LENGTH}-{TITLE_MAX_LENGTH}"
            print(f"      ⚠️ title: {len(title)} chars, the limits are {limits}: {title}")
        elif f" — {own_tail}" not in title:
            print(f"      ⚠️ title: no room for the ending «{own_tail}»: {title}")
        if not DESC_MIN_LENGTH <= len(description) <= DESC_MAX_LENGTH:
            limits = f"{DESC_MIN_LENGTH}-{DESC_MAX_LENGTH}"
            print(f"      ⚠️ description: {len(description)} chars, the limits are {limits}")
        elif len(description) == DESC_MAX_LENGTH and description.endswith("..."):
            print(f"      ⚠️ description: cut at {DESC_MAX_LENGTH} chars")

    if no_main_keyword:
        print(
            "\n⚠️ Skipped, no main keyword (the `primary` group is empty): "
            + ", ".join(no_main_keyword)
        )

    if broken:
        sys.exit("\n".join(broken))

    if not (generated or preserved or previewed):
        sys.exit(f"❌ No meta generated or preserved in {categories_dir}")

    return generated, skipped, preserved


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords meta",
        description="Generate meta tags for all categories of one language.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="show what would be generated, write nothing"
    )
    parser.add_argument(
        "--force", action="store_true", help="regenerate all meta files, even existing ones"
    )
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    # Same dest as --lang; SUPPRESS keeps an absent token from overwriting it.
    parser.add_argument(
        "lang",
        nargs="?",
        choices=["ru", "uk"],
        default=argparse.SUPPRESS,
        help="same as --lang",
    )
    args = parser.parse_args(argv)
    exit_on_broken_project()
    dry_run, force, lang = args.dry_run, args.force, args.lang

    print(f"\n{'=' * 60}")
    print(f"Meta Generation for {lang.upper()} categories")
    print(f"{'=' * 60}")
    flags = []
    if dry_run:
        flags.append("DRY RUN")
    if force:
        flags.append("FORCE")
    if flags:
        print(f"Flags: {', '.join(flags)}\n")
    else:
        print("")

    generated, skipped, preserved = process_categories(lang=lang, dry_run=dry_run, force=force)

    print(f"\n{'=' * 60}")
    print(f"Results: Generated {generated}, Preserved {preserved}, Skipped {skipped}")
    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    main()
