# tests/fixtures/real_data.py
"""Hand-written fixtures for smoke, integration and unit tests."""

from pathlib import Path

# Hand-written UK fixture used when real UK data is absent
UK_FIXTURE_SLUG = "aktivnaya-pena"
UK_FIXTURE_DIR = Path(__file__).parent / "uk"
UK_FIXTURE_CONTENT = UK_FIXTURE_DIR / f"{UK_FIXTURE_SLUG}_uk.md"
UK_FIXTURE_META = UK_FIXTURE_DIR / f"{UK_FIXTURE_SLUG}_meta.json"
UK_FIXTURE_CLEAN = UK_FIXTURE_DIR / f"{UK_FIXTURE_SLUG}_clean.json"
