"""validate/content.py markdown lint: real pymarkdownlnt run, and a skipped lint is not silent."""

import re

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
    assert "(install: uv sync)" in result["note"]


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


_HEADINGS = {
    "ru": ("Активная пена", "Виды пены", "Для ручной мойки"),
    "uk": ("Активна піна", "Види піни", "Для ручного миття"),
}


@pytest.mark.parametrize("header", ["", "---\nslug: test\n---\n\n"])
@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize(
    ("levels", "skipped_line"),
    [("123", None), ("12", None), ("132", 5), ("124", 9)],
)
def test_skipped_heading_level_is_a_warning(
    tmp_path, capsys, header, lang, levels, skipped_line
) -> None:
    h1, h2, h3 = _HEADINGS[lang]
    title = {"1": h1, "2": h2, "3": h3, "4": h3}
    md = tmp_path / "doc.md"
    body = "\n".join(f"{'#' * int(n)} {title[n]}\n\n{h1}.\n" for n in levels)
    md.write_text(header + body, encoding="utf-8")

    result = content.validate_content(str(md), h1.lower(), lang=lang)
    content.print_results(result)

    out = capsys.readouterr().out
    assert ("md_lint" in result["summary"]["warnings"]) is (skipped_line is not None)
    shown = re.findall(r"Line (\d+): MD001 .*«#+ (.+)»$", out, re.M)
    line = skipped_line and skipped_line + header.count("\n")
    assert shown == ([(str(line), h3)] if skipped_line else [])
    stored = [v for v in result["checks"]["md_lint"]["violations"] if v["rule"] == "MD001"]
    assert [(v["line"], h3 in v["description"]) for v in stored] == (
        [(line, True)] if skipped_line else []
    )


def test_skipped_heading_level_is_shown_before_other_violations(tmp_path, capsys) -> None:
    md = tmp_path / "doc.md"
    md.write_text("# H1\n\n" + "Текст   \n\n" * 12 + "### H3\n\nТекст.\n", encoding="utf-8")

    content.print_results(content.validate_content(str(md), "пена"))

    shown = [line for line in capsys.readouterr().out.splitlines() if "- Line " in line]
    assert "- Line 27: MD001" in shown[0]
    assert ["«" in line for line in shown] == [True, False, False]


def test_lint_that_breaks_is_a_warning_without_a_traceback(tmp_path, caplog) -> None:
    md = tmp_path / "doc.md"
    md.write_text(f"{_CLEAN_DOC}\n## Виды\n\n1. * 1. \t\n", encoding="utf-8")

    result = content.validate_content(str(md), "активная пена")

    assert result["checks"]["md_lint"]["overall"] == "ERROR"
    assert "md_lint: error" in result["summary"]["warnings"]
    assert result["summary"]["overall"] == "WARNING"
    assert "Traceback" not in caplog.text


def test_empty_headings_are_not_counted() -> None:
    result = content.check_structure("# Пена\n\nВступление.\n\n# \n\n## \n\nАбзац.\n")

    assert (result["h1_count"]["count"], result["h2_count"]["count"]) == (1, 0)
    assert result["overall"] == "FAIL"
