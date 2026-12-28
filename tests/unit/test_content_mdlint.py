"""validate/content.py markdown lint: real pymarkdownlnt run, and a skipped lint is not silent."""

import pytest

from llm_keywords_pipeline.validate import content

_CLEAN_DOC = "# Активная пена\n\nАктивная пена для мойки.\n"


def test_mdlint_reports_known_violation(tmp_path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("# Title\ntext with trailing spaces   \n", encoding="utf-8")

    result = content.check_markdown_lint(str(md))

    assert result["overall"] != "SKIPPED"
    assert {"MD022", "MD009"} <= {v["rule"] for v in result["violations"]}


def test_mdlint_unavailable_hint_names_uv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(content, "MDLINT_AVAILABLE", False)

    result = content.check_markdown_lint("missing.md")

    assert result["overall"] == "SKIPPED"
    assert "uv sync --group nlp" in result["note"]


@pytest.mark.parametrize(("available", "expected"), [(False, True), (True, False)])
def test_skipped_mdlint_appears_in_summary_warnings(
    monkeypatch: pytest.MonkeyPatch, tmp_path, available: bool, expected: bool
) -> None:
    monkeypatch.setattr(content, "MDLINT_AVAILABLE", available)
    md = tmp_path / "doc.md"
    md.write_text(_CLEAN_DOC, encoding="utf-8")

    result = content.validate_content(str(md), "активная пена", use_semantic=False)

    assert result["checks"]["md_lint"]["overall"] == ("PASS" if available else "SKIPPED")
    assert ("md_lint: skipped" in result["summary"]["warnings"]) is expected
    assert "grammar" not in result["checks"]


_LONG = {
    "ru": "Шоколадные конфеты для магазина и подарка, в коробках и на вес. " * 5,
    "uk": "Шоколадні цукерки для магазину та подарунка, у коробках і на вагу. " * 5,
}


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_paragraph_on_one_line_has_no_violations(tmp_path, lang) -> None:
    md = tmp_path / "doc.md"
    md.write_text("# H1\n\n" + f"{_LONG[lang].strip()}\n\n" * 7 + "Кінець.\n", encoding="utf-8")

    result = content.check_markdown_lint(str(md))

    assert (result["overall"], result["violations"]) == ("PASS", [])


@pytest.mark.parametrize("prefix", ["", "\ufeff", "\n"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("title", ["Купить конфеты", "Купити цукерки"])
def test_front_matter_is_not_linted_and_lines_stay(tmp_path, prefix, newline, title) -> None:
    text = f"{prefix}---\nslug: test\ntitle: {title}\n---\n\n# H1\n\nТекст   \n"
    md = tmp_path / "doc.md"
    md.write_bytes(text.replace("\n", newline).encode())

    violations = content.check_markdown_lint(str(md))["violations"]

    line = text.split("\n").index("Текст   ") + 1
    assert [(v["rule"], v["line"]) for v in violations] == [("MD009", line)]
