"""TDD test: issue #15 — prompts must reflect actual code thresholds.

Confirmed discrepancies:
1. seo.py docstring says "100 символов" but limit=150.
2. deliver.md uses density values that don't match SPAM/WARNING_THRESHOLD in density.py.
Fix: update seo.py docstring to 150; add a note in deliver.md that thresholds come from code.
"""

import importlib
import math
import re
import sys
from pathlib import Path

import pytest

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.config import QUALITY_THRESHOLDS as Q
from llm_keywords_pipeline.generate import all_meta
from llm_keywords_pipeline.sync import semantics, update_volume
from llm_keywords_pipeline.validate.density import (
    SPAM_THRESHOLD,
    WARNING_THRESHOLD,
)
from llm_keywords_pipeline.validate.meta import validate_description

ROOT = Path(__file__).parents[2]
SEO_PY = ROOT / "src" / "llm_keywords_pipeline" / "validate" / "seo.py"
DELIVER_MD = ROOT / "prompts" / "deliver.md"
DENSITY_PY = ROOT / "src" / "llm_keywords_pipeline" / "validate" / "density.py"


class TestCodeThresholdsConsistency:
    """Code constants must be self-consistent across modules."""

    def test_seo_intro_limit_in_docstring(self):
        """seo.py docstring must not claim 100 chars when code uses 150."""
        content = SEO_PY.read_text()
        # The docstring incorrectly says "в первых 100 символах"
        assert "в первых 100 символах" not in content, (
            "seo.py docstring claims 100-char intro limit but code uses 150"
        )

    def test_seo_frequency_in_docstring(self):
        """seo.py docstring states the keyword frequency limits from config."""
        content = SEO_PY.read_text(encoding="utf-8")
        hi, spam = Q["keyword_freq_max"], Q["keyword_freq_spam"]
        assert f"(не больше {hi} раз по тексту, spam >{spam})" in content

    def test_density_thresholds_documented(self):
        """density.py must have SPAM_THRESHOLD and WARNING_THRESHOLD as named constants."""
        content = DENSITY_PY.read_text()
        assert "SPAM_THRESHOLD" in content
        assert "WARNING_THRESHOLD" in content

    def test_deliver_md_acknowledges_code_thresholds(self):
        """deliver.md must note that actual thresholds come from code, not the table."""
        content = DELIVER_MD.read_text()
        # After fix: deliver.md should note SPAM/WARNING come from density.py
        assert "density.py" in content or "SPAM_THRESHOLD" in content or "код" in content.lower(), (
            "deliver.md must reference that density thresholds come from code constants"
        )


PROMPTS = ROOT / "prompts"
_NUM = r"(\d+(?:\.\d+)?)"
_RANGE = re.compile(_NUM + r"-" + _NUM + r"%")


def _lines(name: str, marker: str) -> list[str]:
    lines = [ln for ln in (PROMPTS / name).read_text(encoding="utf-8").splitlines() if marker in ln]
    assert lines, f"{name}: no line with {marker!r}"
    return lines


def _ranges(lines: list[str]) -> set[tuple[float, float]]:
    return {(float(a), float(b)) for ln in lines for a, b in _RANGE.findall(ln)}


class TestPromptNumbersMatchCode:
    """Threshold numbers in prompts equal core/config.py and validate/density.py."""

    def test_deliver_water_range(self):
        lines = _lines("deliver.md", "Water")
        water = (Q["water_target_min"], Q["water_target_max"])
        assert _ranges(lines) == {water}
        maxes = {float(m) for ln in lines for m in re.findall(r">" + _NUM + "%", ln)}
        assert maxes == {Q["water_target_max"]}

    def test_deliver_nausea(self):
        classic = _lines("deliver.md", "Classic Nausea")
        assert all(f"≤{Q['nausea_classic_target']:g}" in ln for ln in classic)
        assert f"BLOCKER >{Q['nausea_classic_blocker']}" in classic[0]
        academic = _lines("deliver.md", "Academic Nausea")
        expected = f"≤{Q['nausea_academic_max']:g}%"
        assert all(expected in ln for ln in academic)

    def test_density_numbers(self):
        main_kw = _lines("deliver.md", "Main keyword:")
        assert not _ranges(main_kw)
        assert all(
            f"warning >{WARNING_THRESHOLD}%" in ln and f"spam >{SPAM_THRESHOLD}%" in ln
            for ln in main_kw
        )
        assert f"from the {Q['keyword_freq_max'] + 1}th use" in main_kw[0]
        spam = _lines("deliver.md", "(SPAM)")
        assert f">{SPAM_THRESHOLD}%" in spam[0]
        assert f"more than {Q['keyword_freq_max']} times" in spam[0]

    def test_produce_keyword_frequency(self):
        times = _lines("produce.md", "whole phrase")
        assert f"at most {Q['keyword_freq_max']} times" in times[0]
        assert f"over {Q['keyword_freq_spam']} times a FAIL" in times[0]
        density = _lines("produce.md", "stem group")
        assert f"more than {Q['keyword_freq_max']} times" in density[0]
        assert f"over {SPAM_THRESHOLD}% of the words" in density[0]
        first_spam = Q["keyword_freq_max"] + 1
        words = math.ceil(100 * first_spam / SPAM_THRESHOLD)
        short_text = _lines("produce.md", "text under")
        assert f"under {words} words the {first_spam}th use already fails" in short_text[0]

    def test_produce_meta_lengths(self):
        title = _lines("produce.md", "`title`:")
        assert f"{Q['title_min']}-{Q['title_max']} chars including the" in title[0]
        desc = _lines("produce.md", "`description`:")
        assert f"{Q['description_min']}-{Q['description_max']} chars" in desc[0]


def test_project_toml_example_passes_validate_meta(tmp_path, monkeypatch):
    """A description generated by project.toml.example passes that config's rules."""
    (tmp_path / "project.toml").write_bytes((ROOT / "project.toml.example").read_bytes())
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(all_meta, "PROJECT_ROOT", tmp_path)

    data = {"name": "Цукерки", "keywords": {"primary": [{"keyword": "шоколадні цукерки"}]}}
    description = all_meta.generate_meta_uk("shokoladnye-konfety", data)["meta"]["description"]

    result = validate_description(description, ["шоколадні цукерки"], lang="uk")
    assert result["overall"] == "PASS", result


@pytest.mark.parametrize(
    ("module", "command"),
    [
        ("cli", "llm-keywords"),
        ("validate.seo", "llm-keywords-check-seo"),
        ("validate.density", "llm-keywords-density"),
        ("audit.water", "llm-keywords-audit-water"),
        ("audit.ner_brands", "llm-keywords-audit-brands"),
        ("analyze.category", "llm-keywords brief"),
        ("core.synonyms", "llm-keywords synonyms"),
        ("extract.export_uk_texts", None),
        ("generate.all_meta", "llm-keywords meta"),
        ("generate.sql", None),
        ("sync.merge_master", "llm-keywords merge"),
        ("sync.semantics", "llm-keywords sync"),
        ("validate.content", None),
        ("validate.links", "llm-keywords links"),
        ("validate.meta", None),
        ("validate.sources", None),
        ("validate.structural", None),
        ("validate.uniqueness", None),
    ],
)
def test_usage_names_a_runnable_command(module, command, monkeypatch, capsys):
    """Usage text shows the `uv run` command and no removed script or option."""
    main = importlib.import_module(f"llm_keywords_pipeline.{module}").main
    monkeypatch.setattr(sys, "argv", [module, "--help"])
    try:
        main()
    except SystemExit:
        pass
    out = " ".join(capsys.readouterr().out.split())
    assert f"uv run {command or f'python -m llm_keywords_pipeline.{module}'}" in out
    assert "python3 " not in out
    assert "--fix" not in out


def test_density_command_loads_the_category_keywords():
    """Only --with-keywords makes density report the main keyword phrase."""
    validators = (ROOT / "docs" / "validators.md").read_text(encoding="utf-8")
    assert (
        "`uv run llm-keywords-density <file.md> --slug <slug> --with-keywords <slug>`" in validators
    )


def test_docs_name_the_keyword_files_of_both_languages():
    """AGENTS.md lists every input file the keyword commands read by default."""
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    layout = agents.split("```text\n")[1].split("```")[0]
    for path in (
        semantics.DEFAULT_CSV,
        semantics.UK_CSV,
        update_volume.CSV_FILE,
        update_volume.UK_CSV_FILE,
    ):
        assert f"\n  {path.relative_to(config.PROJECT_ROOT).as_posix()} " in layout


def test_prepare_commands_pass_the_language():
    """A command without --lang would change the Russian files of a Ukrainian page."""
    commands = _lines("prepare.md", "uv run llm-keywords ")
    assert all(" --lang {lang}" in line for line in commands), commands


def test_only_deliver_tells_how_to_run_the_checks():
    """A second copy of the run and ready rules would drift from deliver.md."""
    assert _lines("deliver.md", "uv run llm-keywords check {slug} --lang {lang}")
    for path in (ROOT / "AGENTS.md", ROOT / "docs" / "validators.md", PROMPTS / "produce.md"):
        text = path.read_text(encoding="utf-8")
        assert "uv run llm-keywords check" not in text, path.name
        assert "prompts/deliver.md" in text, path.name


def test_synonym_cleanup_is_never_confirmed_automatically():
    commands = _lines("prepare.md", "llm-keywords synonyms cleanup --lang")
    assert all(line.startswith("uv run ") for line in commands), commands


def test_review_list_has_at_most_six_lines():
    deliver = (PROMPTS / "deliver.md").read_text(encoding="utf-8")
    assert "\n## 3. Review\n" in deliver
    review = deliver.split("\n## 3. Review\n")[1].split("\n## ")[0]
    items = [line for line in review.splitlines() if line.startswith("- ")]
    assert 5 <= len(items) <= 6, items


def test_docs_name_the_brand_as_a_source():
    """validate.sources takes Latin words from [project] brand too, not only from brief.md."""
    assert "`[project] brand`" in (ROOT / "docs" / "validators.md").read_text(encoding="utf-8")
