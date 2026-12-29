"""llm-keywords check: one verdict from every check of a page."""

import json
import shutil

import pytest

from llm_keywords_pipeline.analyze import category
from llm_keywords_pipeline.audit import ner_brands, water
from llm_keywords_pipeline.cli import main
from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.validate import (
    content,
    density,
    meta,
    page,
    seo,
    sources,
    structural,
    uniqueness,
)
from tests.fixtures.real_data import FAIL_SLUG, SLUG, WARNING_SLUG, place_category

VERDICTS = ["PASS", "WARNING", "FAIL"]
CHECKS = [
    "check-seo",
    "density",
    "audit-brands",
    "audit-water",
    "validate.content",
    "validate.meta",
    "validate.uniqueness",
    "validate.sources",
]


@pytest.fixture
def root(data_root, monkeypatch):
    monkeypatch.setattr(category, "PROJECT_ROOT", data_root)
    monkeypatch.setattr(category, "SEMANTICS_CSV", None)
    monkeypatch.setattr(config, "CATEGORIES_DIR", data_root / "categories")
    monkeypatch.setattr(structural, "CATEGORIES_DIR", data_root / "categories")
    (data_root / "brief.md").write_text("pH\n", encoding="utf-8")
    return data_root


@pytest.fixture
def passing(root):
    """Files of a UK page that every check passes."""
    files = place_category(root, "uk", SLUG)
    _replace(files["content"], "## Як наносити\n", "## Як наносити активну піну\n")
    return files


def _replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _check(capsys, slug=SLUG, lang="uk"):
    """Exit code, {check: verdict} of the table, whole output."""
    code = main(["check", slug, "--lang", lang])
    out = capsys.readouterr().out
    table = dict(line.split(" -> ") for line in out.split("\n\n")[0].splitlines() if " -> " in line)
    return code, {name.strip(): verdict for name, verdict in table.items()}, out


def _own(monkeypatch, capsys, command, *args):
    """Exit code and output of a separate command."""
    monkeypatch.setattr("sys.argv", ["prog", *map(str, args)])
    try:
        code = command()
    except SystemExit as exc:
        code = exc.code
    return code, capsys.readouterr().out


@pytest.mark.parametrize(
    ("lang", "slug"), [("ru", SLUG), ("ru", WARNING_SLUG), ("ru", FAIL_SLUG), ("uk", SLUG)]
)
def test_verdicts_equal_the_separate_commands(root, monkeypatch, capsys, lang, slug):
    files = place_category(root, lang, slug)
    text, clean = files["content"], files["clean"]
    keyword = json.loads(clean.read_text(encoding="utf-8"))["keywords"]["primary"][0]["keyword"]
    commands = {
        "check-seo": (seo.main, text, keyword),
        "density": (
            *(density.main, text, "--slug", slug, "--with-keywords", slug),
            *("--lang", lang),
        ),
        "audit-brands": (ner_brands.main, text),
        "validate.content": (content.main, text, keyword, "--with-analysis", slug, "--lang", lang),
        "validate.meta": (meta.main, files["meta"], "--keywords", clean, "--lang", lang),
        "validate.uniqueness": (uniqueness.main, "--lang", lang),
        "validate.sources": (sources.main, text, "--meta", files["meta"]),
    }
    own = {
        name: VERDICTS[_own(monkeypatch, capsys, *command)[0]] for name, command in commands.items()
    }
    code, out = _own(monkeypatch, capsys, water.main, text, "--lang", lang)
    own["audit-water"] = "FAIL" if code else "WARNING" if "WARNING" in out else "PASS"

    code, table, out = _check(capsys, slug, lang)

    assert list(table) == CHECKS
    assert table == own
    assert VERDICTS[code] == max(own.values(), key=VERDICTS.index)
    shown = [line[6:].split(":")[0] for line in out.splitlines() if line.startswith("##### ")]
    assert shown == [name for name in CHECKS if own[name] != "PASS"]


def test_page_without_findings_exits_0(passing, capsys):
    code, table, out = _check(capsys)

    assert (code, table) == (0, dict.fromkeys(CHECKS, "PASS"))
    assert out.endswith(f"\nRESULT: PASS ({SLUG}, uk)\n")
    assert "#####" not in out


def test_strict_phrase_is_a_warning_of_audit_brands(passing, capsys):
    phrase = config.STRICT_BLACKLIST_PHRASES["uk"][0]
    with passing["content"].open("a", encoding="utf-8") as f:
        f.write(f"\n{phrase}\n")

    code, table, out = _check(capsys)

    assert (table["audit-brands"], table["validate.content"], code) == ("WARNING", "FAIL", 2)
    assert "STRICT-ФРАЗЫ (1)" in out


@pytest.mark.parametrize("kind", ["content", "meta", "clean"])
def test_missing_file_exits_2_with_its_path(passing, capsys, kind):
    passing[kind].unlink()

    assert main(["check", SLUG, "--lang", "uk"]) == 2
    assert capsys.readouterr().out == f"❌ File not found: {passing[kind]}\n"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ('{"keywords": {"primary": []}}', "no main keyword"),
        ('{"keywords": {"primary": [{"keyword": ""}]}}', "no main keyword"),
        ('{"keywords": ', "JSONDecodeError"),
    ],
)
def test_no_main_keyword_exits_2_with_the_path(passing, capsys, body, reason):
    passing["clean"].write_text(body, encoding="utf-8")

    assert main(["check", SLUG, "--lang", "uk"]) == 2
    out = capsys.readouterr().out
    assert out.startswith(f"❌ {passing['clean']}: {reason}")
    assert "PASS" not in out


def test_uniqueness_counts_only_pairs_of_the_page(passing, root, capsys):
    categories = root / "uk" / "categories"
    for slug in ("aaa", "bbb"):
        shutil.copytree(categories / SLUG, categories / slug)
        for path in sorted((categories / slug).glob(f"*/{SLUG}*")):
            path.rename(path.with_name(path.name.replace(SLUG, slug)))
    shutil.rmtree(categories / "bbb")
    code, table, out = _check(capsys)
    assert (code, table["validate.uniqueness"]) == (2, "FAIL")
    assert f"FAIL [uk] {SLUG} / aaa: same main keyword" in out

    # Two other pages with the same H1 do not concern this one
    shutil.rmtree(categories / "aaa")
    for slug in ("aaa", "bbb"):
        path = categories / slug / "meta" / f"{slug}_meta.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"h1": "Мармелад"}', encoding="utf-8")
    assert uniqueness.main(["--lang", "uk"]) == 2
    capsys.readouterr()
    code, table, _ = _check(capsys)
    assert (code, table["validate.uniqueness"]) == (0, "PASS")


@pytest.mark.parametrize(
    ("pattern", "verdict", "exit_code"), [("мармелад", "PASS", 0), ("піногенератор", "FAIL", 2)]
)
def test_structural_runs_with_l2_forbidden(passing, root, capsys, pattern, verdict, exit_code):
    (root / "project.toml").write_text(
        f'[structure.l2_forbidden]\n{SLUG} = ["{pattern}"]\n', encoding="utf-8"
    )

    code, table, out = _check(capsys)

    assert list(table) == [*CHECKS, "validate.structural"]
    assert (table["validate.structural"], code) == (verdict, exit_code)
    assert ("L2 Forbidden in text" in out) == (verdict == "FAIL")


def _raise(*args, **kwargs):
    raise RuntimeError("no model")


def test_check_that_raises_is_a_fail(passing, monkeypatch, capsys):
    monkeypatch.setattr(ner_brands, "check_ner", _raise)

    code, table, out = _check(capsys)

    assert (code, table) == (2, {**dict.fromkeys(CHECKS, "PASS"), "audit-brands": "FAIL"})
    assert "❌ RuntimeError: no model" in out


def test_check_that_stops_is_a_fail(passing, root, capsys):
    (root / "brief.md").unlink()

    code, table, out = _check(capsys)

    assert (code, table) == (2, {**dict.fromkeys(CHECKS, "PASS"), "validate.sources": "FAIL"})
    assert str(root / "brief.md") in out


def test_unreadable_text_names_the_reason(passing, capsys):
    passing["content"].write_bytes("# Активна піна\n".encode("cp1251"))

    code, table, out = _check(capsys)

    assert (code, table["validate.content"]) == (2, "FAIL")
    assert f"ValueError: Cannot read {passing['content']} as UTF-8 text" in out


def test_broken_part_of_content_is_not_a_pass(passing, monkeypatch, capsys):
    class BrokenLint:
        def disable_rule_by_identifier(self, rule):
            _raise()

    monkeypatch.setattr(content, "PyMarkdownApi", BrokenLint)

    code, table, out = _check(capsys)

    assert (code, table) == (1, {**dict.fromkeys(CHECKS, "PASS"), "validate.content": "WARNING"})
    assert "MD-Lint check error: no model" in out


def test_missing_library_exits_2(passing, monkeypatch, capsys):
    monkeypatch.setattr(page, "find_spec", lambda name: None if name == "natasha" else True)

    assert main(["check", SLUG, "--lang", "uk"]) == 2
    assert capsys.readouterr().out == "❌ Not installed: natasha; run `uv sync`\n"


@pytest.mark.parametrize(
    ("water_percent", "classic", "academic", "verdict"),
    [
        (50, 3, 8, "PASS"),
        (50, 3, 1, "PASS"),
        (80, 3, 8, "WARNING"),
        (30, 3, 8, "WARNING"),
        (50, 3.8, 8, "WARNING"),
        (50, 3, 12, "WARNING"),
        (50, 4.1, 8, "FAIL"),
        (80, 4.1, 12, "FAIL"),
    ],
)
def test_water_verdict(monkeypatch, water_percent, classic, academic, verdict):
    metrics = {
        **water.calculate_metrics_from_text("Пена и пена для мойки", "ru"),
        "water_percent": water_percent,
        "classic_nausea": classic,
        "academic_nausea": academic,
    }
    monkeypatch.setattr(water, "calculate_metrics", lambda *args: metrics)

    assert water.water_verdict("x.md") == verdict
    assert water.check_water("x.md") == (1 if verdict == "FAIL" else 0)


def test_text_without_cyrillic_words_is_a_water_fail(monkeypatch):
    monkeypatch.setattr(water, "calculate_metrics", lambda *args: None)

    assert water.water_verdict("x.md") == "FAIL"
