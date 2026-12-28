# tests/fixtures/real_data.py
"""Hand-written category fixtures for smoke, integration and unit tests.

Tests read only these files, never data under the repo root, so their verdicts are exact.
"""

import shutil
from pathlib import Path

SLUG = "aktivnaya-pena"  # RU and UK: meta and content PASS; density warns in RU only
WARNING_SLUG = "polirovalnye-pasty"  # RU: low coverage, a title over the limit
FAIL_SLUG = "ochistiteli-stekol"  # RU: no main keyword in the intro, a colon in the title


def fixture_file(lang: str, slug: str, kind: str) -> Path:
    """The fixture of a category; kind is "content", "meta" or "clean"."""
    name = f"{slug}_{lang}.md" if kind == "content" else f"{slug}_{kind}.json"
    return Path(__file__).parent / lang / name


def place_category(root: Path, lang: str, slug: str) -> dict[str, Path]:
    """Copy the fixtures of a category into the documented layout under root."""
    category = root / ("uk/categories" if lang == "uk" else "categories") / slug
    placed = {}
    for kind, folder in (("content", "content"), ("meta", "meta"), ("clean", "data")):
        source = fixture_file(lang, slug, kind)
        placed[kind] = category / folder / source.name
        placed[kind].parent.mkdir(parents=True)
        shutil.copyfile(source, placed[kind])
    return placed


UK_FIXTURE_SLUG = SLUG
UK_FIXTURE_CONTENT = fixture_file("uk", SLUG, "content")
UK_FIXTURE_META = fixture_file("uk", SLUG, "meta")
UK_FIXTURE_CLEAN = fixture_file("uk", SLUG, "clean")
