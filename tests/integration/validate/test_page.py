"""llm-keywords check: one verdict from every check of a page."""

import json
import os
import re
import shutil
import subprocess
import sys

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
from tests.fixtures.real_data import (
    FAIL_SLUG,
    SLUG,
    WARNING_SLUG,
    fixture_file,
    place_category,
)

VERDICTS = ["PASS", "WARNING", "FAIL"]
# Verdict line of the page or of a separate command
FOOTER = re.compile(
    r"^.*(?:RESULT|OVERALL|SEO STRUCTURE): .*$|^\W*(?:PASS|WARNING|FAIL): (?:Найдено|Запрещ).*$",
    re.M,
)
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
    monkeypatch.setattr(config, "CATEGORIES_DIR", data_root / "categories")
    monkeypatch.setattr(structural, "CATEGORIES_DIR", data_root / "categories")
    (data_root / "brief.md").write_text("pH\n", encoding="utf-8")
    return data_root


@pytest.fixture
def passing(root):
    """Files of a UK page that every check passes."""
    return place_category(root, "uk", SLUG)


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
    assert FOOTER.findall(out) == [f"RESULT: {VERDICTS[code]} ({slug}, {lang})"]


def test_page_without_findings_exits_0(passing, capsys):
    code, table, out = _check(capsys)

    assert (code, table) == (0, dict.fromkeys(CHECKS, "PASS"))
    assert out.endswith(f"\nRESULT: PASS ({SLUG}, uk)\n")
    assert "#####" not in out


def test_strict_phrase_is_a_warning_of_audit_brands(passing, capsys):
    phrase = config.STRICT_BLACKLIST_PHRASES["uk"][0]
    with passing["content"].open("a", encoding="utf-8") as f:
        f.write(f"\n{phrase} Foamex\n")

    code, table, out = _check(capsys)

    assert (table["audit-brands"], table["validate.content"], code) == ("WARNING", "FAIL", 2)
    assert "STRICT-ФРАЗЫ (1)" in out
    assert "WARNING text: word «Foamex» has no source" in out
    assert FOOTER.findall(out) == [f"RESULT: FAIL ({SLUG}, uk)"]


def _set_h1(files, h1):
    data = json.loads(files["meta"].read_text(encoding="utf-8"))
    data["h1"] = h1
    files["meta"].write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_h1_of_the_meta_other_than_in_the_text_is_a_warning(passing, capsys):
    _set_h1(passing, "Активна піна для авто")

    code, table, out = _check(capsys)

    assert (code, table) == (1, {**dict.fromkeys(CHECKS, "PASS"), "validate.meta": "WARNING"})
    assert (
        "H1 differs: meta «Активна піна для авто», text «Активна піна для безконтактної мийки»"
        in out
    )


def test_markup_and_typography_of_the_h1_are_no_difference(passing, capsys):
    text = passing["content"].read_text(encoding="utf-8")
    h1 = "Активна піна для безконтактної мийки"
    assert f"# {h1}\n" in text
    passing["content"].write_text(
        text.replace(f"# {h1}\n", "# **Активна піна** для безконтактної мийки – «Х»\n"),
        encoding="utf-8",
    )
    _set_h1(passing, f'{h1} - "Х"')

    _, table, out = _check(capsys)

    assert table["validate.meta"] == "PASS"
    assert "H1 differs" not in out


def test_missing_h1_is_not_an_h1_difference(passing, capsys):
    text = passing["content"].read_text(encoding="utf-8")
    h1 = "Активна піна для безконтактної мийки"
    passing["content"].write_text(text.replace(f"# {h1}\n", ""), encoding="utf-8")
    _, table, out = _check(capsys)
    assert (table["validate.meta"], "H1 differs" in out) == ("PASS", False)

    passing["content"].write_text(text, encoding="utf-8")
    _set_h1(passing, "")
    _, table, out = _check(capsys)
    assert (table["validate.meta"], "H1 differs" in out) == ("FAIL", False)


def test_h1_difference_does_not_soften_a_fail(passing, capsys):
    _set_h1(passing, "Активна піна, широкий асортимент")

    code, table, out = _check(capsys)

    assert (code, table["validate.meta"]) == (2, "FAIL")
    assert "H1 differs" in out
    assert "h1: STRICT_BLACKLIST «широкий асортимент»" in out


def test_wrong_type_in_the_meta_is_named(passing, capsys):
    passing["meta"].write_text('{"h1": "x", "meta": null}', encoding="utf-8")

    code, table, out = _check(capsys)

    assert (code, table["validate.meta"]) == (2, "FAIL")
    shown = out.split("##### validate.meta: FAIL")[1].split("#####")[0]
    reason = "Wrong meta file: meta must be an object, not null"
    assert shown.strip() == f"❌ {passing['meta']}: {reason}"
    assert "TypeError" not in shown


@pytest.fixture
def no_water_limits(monkeypatch):
    """The word lists of one language count the words of the other wrong."""
    for key in ("water_target_max", "nausea_classic_target", "nausea_academic_max"):
        monkeypatch.setitem(config.QUALITY_THRESHOLDS, key, 1000)
    for key in ("water_target_min", "nausea_academic_min"):
        monkeypatch.setitem(config.QUALITY_THRESHOLDS, key, 0)


@pytest.mark.parametrize(("lang", "other"), [("ru", "uk"), ("uk", "ru")])
def test_page_in_the_other_language_is_named(root, capsys, no_water_limits, lang, other):
    files = place_category(root, lang, SLUG)
    code, table, out = _check(capsys, lang=lang)
    assert (table["validate.content"], table["validate.meta"]) == ("PASS", "PASS")
    assert "Language of" not in out

    for kind, path in files.items():
        path.write_bytes(fixture_file(other, SLUG, kind).read_bytes())
    code, table, out = _check(capsys, lang=lang)

    assert (table["validate.content"], table["validate.meta"], code) == ("WARNING", "WARNING", 1)
    for what in ("text", "meta"):
        assert f"Language of the {what}: looks like {other}, the page is {lang}" in out

    # The language warning does not soften a FAIL
    with files["content"].open("a", encoding="utf-8") as f:
        f.write(f"\n{config.STRICT_BLACKLIST_PHRASES[lang][0]}\n")
    _, table, out = _check(capsys, lang=lang)
    assert table["validate.content"] == "FAIL"
    assert f"Language of the text: looks like {other}" in out


def test_brand_of_the_other_language_is_not_a_language_warning(root, capsys):
    files = place_category(root, "ru", SLUG)
    data = json.loads(files["meta"].read_text(encoding="utf-8"))
    data["meta"] = {name: f"{value} Світоч" for name, value in data["meta"].items()}
    files["meta"].write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    _, _, out = _check(capsys, lang="ru")

    assert "Language of" not in out


def test_numbers_of_the_report_are_shown_on_pass(passing, capsys):
    _, table, out = _check(capsys)

    assert (table["density"], table["audit-water"]) == ("PASS", "PASS")
    assert out.split("\n\n")[1].splitlines() == [
        "Numbers:",
        "main keyword «активна піна»: 1.56% OK",
        "water: 62.8%",
        "classic nausea: 2.65",
        "academic nausea: 7.1%",
    ]


META_ONLY = {"ru": "купить активную пену", "uk": "купити активну піну"}


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize("use_in", ["meta_only", None])
@pytest.mark.parametrize("in_text", [True, False])
def test_commercial_phrase_in_the_text_is_named_on_pass(root, capsys, lang, use_in, in_text):
    files = place_category(root, lang, SLUG)
    clean = json.loads(files["clean"].read_text(encoding="utf-8"))
    for entry in clean["keywords"]["commercial"]:
        entry.pop("use_in")
        if use_in:
            entry["use_in"] = use_in
    files["clean"].write_text(json.dumps(clean), encoding="utf-8")
    phrase = META_ONLY[lang]
    text = re.sub(phrase, "", files["content"].read_text(encoding="utf-8"), flags=re.I)
    files["content"].write_text(text, encoding="utf-8")
    without = _check(capsys, lang=lang)
    if in_text:
        files["content"].write_text(f"{text}\n{phrase.capitalize()}.\n", encoding="utf-8")

    code, table, out = _check(capsys, lang=lang)

    assert table["validate.content"] == "PASS"
    assert (code, table) == without[:2]
    lines = [line for line in out.splitlines() if "Take out of the text" in line]
    expected = [f"Take out of the text (`commercial` or `use_in: meta_only`): {phrase}"]
    assert lines == (expected if in_text else [])


@pytest.mark.parametrize(
    ("groups", "named"),
    [
        ({"supporting": "meta_only"}, True),
        ({"supporting": None}, False),
        ({"supporting": "meta_only", "commercial": None}, True),
    ],
)
def test_phrase_of_another_group_is_named_once_and_only_with_use_in(passing, capsys, groups, named):
    clean = json.loads(passing["clean"].read_text(encoding="utf-8"))
    phrase = "проста вода їх не змиває"
    clean["keywords"]["commercial"] = []
    for group, use_in in groups.items():
        entry = {"keyword": phrase, "volume": 1} | ({"use_in": use_in} if use_in else {})
        clean["keywords"][group].append(entry)
    passing["clean"].write_text(json.dumps(clean), encoding="utf-8")

    _, _, out = _check(capsys)

    lines = [line for line in out.splitlines() if "Take out of the text" in line]
    expected = [f"Take out of the text (`commercial` or `use_in: meta_only`): {phrase}"]
    assert lines == (expected if named else [])


def test_low_main_keyword_is_named(passing, capsys):
    body = passing["content"].read_text(encoding="utf-8")
    passing["content"].write_text(body + "\nМийте кузов частіше." * 200, encoding="utf-8")

    _, _, out = _check(capsys)

    assert re.search(r"^main keyword «активна піна»: 0\.\d\d% LOW$", out, re.M)


def test_text_without_cyrillic_words_has_no_water_numbers(passing, capsys):
    passing["content"].write_text("# Foam\n\nFoam\n", encoding="utf-8")

    code, table, out = _check(capsys)

    assert (code, table["audit-water"]) == (2, "FAIL")
    assert out.split("\n\n")[1] == "Numbers:\nmain keyword «активна піна»: 0.00% LOW"


# The libraries come first: they must not take the win32 branches of their own
WINDOWS = """
import importlib, sys
import natasha, pymarkdown.api, pymorphy3, snowballstemmer
sys.platform = "win32"
module, *sys.argv[1:] = sys.argv[1:]
raise SystemExit(importlib.import_module("llm_keywords_pipeline." + module).main())
"""


def _windows(root, module, *args):
    """Run a command with the win32 branches of the package on a console that is not UTF-8."""
    return subprocess.run(
        [sys.executable, "-c", WINDOWS, module, *map(str, args)],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "ascii"},
        capture_output=True,
        encoding="utf-8",
    )


@pytest.mark.parametrize("missing", [False, True])
def test_windows_prints_the_same_report(passing, root, capsys, missing):
    if missing:
        passing["meta"].unlink()
    code = main(["check", SLUG, "--lang", "uk"])
    out = capsys.readouterr().out

    result = _windows(root, "cli", "check", SLUG, "--lang", "uk")

    assert (result.returncode, result.stdout) == (code, out), result.stderr


def test_windows_names_a_broken_project_toml(root):
    (root / "project.toml").write_text("[", encoding="utf-8")

    result = _windows(root, "cli", "check", SLUG, "--lang", "uk")

    assert (result.returncode, result.stdout[:1]) == (2, "❌"), result.stderr


@pytest.mark.parametrize(
    ("module", "args", "shown"),
    [
        ("validate.density", [], "Словоформы сгруппированы"),
        ("validate.content", ["активна піна"], "Активна піна"),
    ],
)
def test_windows_separate_command_prints_utf8(passing, root, module, args, shown):
    result = _windows(root, module, passing["content"], *args, "--lang", "uk")

    assert result.returncode == 0, result.stderr
    assert shown in result.stdout


@pytest.mark.parametrize("kind", ["content", "meta", "clean"])
def test_missing_file_exits_2_with_its_path(passing, capsys, kind):
    passing[kind].unlink()

    assert main(["check", SLUG, "--lang", "uk"]) == 2
    assert capsys.readouterr().out == f"❌ File not found: {passing[kind]}\n"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ('{"keywords": {"primary": []}}', "no main keyword"),
        ('{"keywords": {"primary": [{"keyword": ""}]}}', 'primary: must be {"keyword"'),
        ('{"keywords": ', "Expecting value"),
        ('{"keywords": [{"keyword": "піна", "volume": "1K"}]}', "the volume of «піна» is not a"),
    ],
)
def test_no_main_keyword_exits_2_with_the_path(passing, capsys, body, reason):
    passing["clean"].write_text(body, encoding="utf-8")

    assert main(["check", SLUG, "--lang", "uk"]) == 2
    out = capsys.readouterr().out
    assert out.startswith(f"❌ {passing['clean']}: {reason}")
    assert out.count(str(passing["clean"])) == 1
    assert "PASS" not in out


@pytest.mark.parametrize("other", [500, "500"])
def test_flat_list_takes_its_main_keyword_by_the_number(passing, capsys, other):
    data = json.loads(passing["clean"].read_text(encoding="utf-8"))
    main_kw = data["keywords"]["primary"][0]["keyword"]
    entries = [{"keyword": "віск", "volume": other}, {"keyword": main_kw, "volume": "1 900"}]
    passing["clean"].write_text(json.dumps({**data, "keywords": entries}), encoding="utf-8")

    _, table, out = _check(capsys)

    assert f"main keyword «{main_kw}»" in out
    assert (table["validate.meta"], table["validate.uniqueness"]) == ("PASS", "PASS")


def test_uniqueness_counts_only_pairs_of_the_page(passing, root, capsys):
    categories = root / "uk" / "categories"
    shutil.copytree(categories / SLUG, categories / "aaa")
    for path in sorted((categories / "aaa").glob(f"*/{SLUG}*")):
        path.rename(path.with_name(path.name.replace(SLUG, "aaa")))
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


def _neighbour(root, slug, body):
    path = root / "uk" / "categories" / slug / "data" / f"{slug}_clean.json"
    path.parent.mkdir(parents=True)
    path.write_text(body, encoding="utf-8")
    return path


CLEARED = '{"keywords": {"primary": [], "supporting": []}}'


def test_cleared_neighbour_is_named_and_the_page_passes(passing, root, capsys):
    path = _neighbour(root, "aaa", CLEARED)

    code, table, out = _check(capsys)

    assert (code, table["validate.uniqueness"]) == (0, "PASS")
    assert f"⚠️  {path}: no keywords" in out
    assert out.count("#####") == 1


def test_conflict_behind_a_cleared_neighbour_is_found(passing, root, capsys):
    path = _neighbour(root, "aaa", CLEARED)
    _neighbour(root, "zzz", passing["clean"].read_text(encoding="utf-8"))

    code, table, out = _check(capsys)

    assert (code, table["validate.uniqueness"]) == (2, "FAIL")
    assert f"⚠️  {path}: no keywords" in out
    assert f"FAIL [uk] {SLUG} / zzz: same main keyword" in out


def test_broken_neighbour_still_fails_the_page(passing, root, capsys):
    path = _neighbour(root, "aaa", '{"keywords": ')

    code, table, out = _check(capsys)

    assert (code, table["validate.uniqueness"]) == (2, "FAIL")
    assert f"❌ {path}: Expecting value" in out


def test_cleared_page_itself_exits_2(passing, capsys):
    passing["clean"].write_text(CLEARED, encoding="utf-8")

    assert main(["check", SLUG, "--lang", "uk"]) == 2
    assert capsys.readouterr().out == f"❌ {passing['clean']}: no main keyword\n"


@pytest.mark.parametrize(
    ("one", "other", "verdict"),
    [
        ("коробки для цукерок", "цукерки в коробках", "WARNING"),
        ("коробки для цукерок", "Для цукерок коробки", "FAIL"),
        ("без цукру цукерки", "цукерки без цукру", "FAIL"),
    ],
)
def test_main_keywords_fail_the_page_only_when_their_words_are_the_same(
    passing, root, capsys, one, other, verdict
):
    def set_main(path, keyword):
        path.parent.mkdir(parents=True, exist_ok=True)
        body = {"keywords": {"primary": [{"keyword": keyword}]}}
        path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")

    set_main(passing["clean"], one)
    set_main(root / "uk" / "categories" / "aaa" / "data" / "aaa_clean.json", other)

    _, table, out = _check(capsys)

    assert table["validate.uniqueness"] == verdict
    name = "main keyword" if verdict == "FAIL" else "keyword"
    line = f"{verdict} [uk] {SLUG} / aaa: same {name} «{one}» = «{other}»"
    assert line in out.splitlines()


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
