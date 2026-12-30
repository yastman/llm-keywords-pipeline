"""Each separate check names a file it cannot use in one line, exit 2; none passes on nothing."""

import importlib
import json
import os
import subprocess
import sys

import pytest

from llm_keywords_pipeline.core import config

SLUG = "konfety"
KEYWORD = "шоколадные конфеты"
TEXT = f"# {KEYWORD.capitalize()}\n\n{KEYWORD.capitalize()} в коробках.\n\n## Виды\n\nТрюфели.\n"
# module -> arguments after the file of the text; validate.structural takes no argument
CHECKS = {
    "validate.seo": [KEYWORD],
    "validate.density": ["--with-keywords", SLUG],
    "audit.ner_brands": [],
    "audit.water": [],
    "validate.content": [KEYWORD, "--with-analysis", SLUG],
    "validate.sources": [],
    "validate.structural": None,
    "validate.uniqueness": None,
}


@pytest.fixture
def shop(data_root, monkeypatch):
    """Files of one RU page, with a rule that makes validate.structural read the text."""
    monkeypatch.setattr(config, "CATEGORIES_DIR", data_root / "categories")
    for module in ("validate.structural", "analyze.category"):
        module = importlib.import_module(f"llm_keywords_pipeline.{module}")
        monkeypatch.setattr(module, "PROJECT_ROOT", data_root, raising=False)
        monkeypatch.setattr(module, "CATEGORIES_DIR", data_root / "categories", raising=False)
    page = data_root / "categories" / SLUG
    files = {
        "text": page / "content" / f"{SLUG}_ru.md",
        "clean": page / "data" / f"{SLUG}_clean.json",
        "brief": data_root / "brief.md",
        "project": data_root / "project.toml",
    }
    for path in files.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    files["text"].write_text(TEXT, encoding="utf-8")
    clean = {"keywords": {"primary": [{"keyword": KEYWORD}]}}
    files["clean"].write_text(json.dumps(clean), encoding="utf-8")
    files["brief"].write_text("# Brief\n", encoding="utf-8")
    files["project"].write_text(f'[structure.l2_forbidden]\n{SLUG} = ["вафл"]\n', encoding="utf-8")
    return files


@pytest.fixture
def run(shop, monkeypatch, capsys):
    def _run(module, *args):
        args = args or ([str(shop["text"]), *CHECKS[module]] if CHECKS[module] is not None else [])
        monkeypatch.setattr("sys.argv", ["prog", *args])
        try:
            code = importlib.import_module(f"llm_keywords_pipeline.{module}").main()
        except SystemExit as exc:
            code = exc.code
        out, err = capsys.readouterr()
        return code, out + err

    return _run


def _stops(result, path):
    """Exit 2 and one line with the path; validate.structural goes on to the end of its table."""
    code, out = result
    lines = out.splitlines()
    if lines[0].startswith("CATEGORY"):
        lines = [line for line in lines if line.startswith("   (!)")]
    assert (code, len(lines)) == (2, 1), out
    assert str(path) in lines[0]


@pytest.mark.parametrize("module", CHECKS)
def test_good_page_does_not_stop(run, module):
    code, out = run(module)
    assert code in (0, 1), out


@pytest.mark.parametrize("bad", ["cp1251", "utf-16", "folder"])
@pytest.mark.parametrize("module", CHECKS)
def test_text_that_is_not_utf8_or_not_a_file(shop, run, module, bad):
    path = shop["text"]
    if bad == "folder":
        path.unlink()
        path.mkdir()
    else:
        path.write_bytes(TEXT.encode(bad))

    _stops(run(module), path)


@pytest.mark.parametrize("text", ["", "\n \n", "---\nslug: konfety\n---\n"])
@pytest.mark.parametrize(
    "module",
    ["validate.seo", "validate.density", "audit.ner_brands", "validate.sources"]
    + ["validate.structural"],
)
def test_file_with_no_text_is_not_a_pass(shop, run, module, text):
    shop["text"].write_text(text, encoding="utf-8")

    _stops(run(module), shop["text"])


@pytest.mark.parametrize("module", ["audit.water", "validate.content"])
def test_empty_file_fails_the_other_checks(shop, run, module):
    shop["text"].write_text("", encoding="utf-8")

    assert run(module)[0] == (1 if module == "audit.water" else 2)


UNREADABLE = {
    "empty": b"",
    "broken": b'{"keywords": {',
    "list": b"[]",
    "cp1251": '{"keywords": {"primary": [{"keyword": "конфеты"}]}}'.encode("cp1251"),
    "strings": b'{"keywords": {"primary": ["a"]}}',
    "no keyword field": b'{"keywords": {"primary": [{"volume": 5}]}}',
    "number": b'{"keywords": {"primary": [{"keyword": 123}]}}',
    "blank": b'{"keywords": {"primary": [{"keyword": " "}]}}',
    "null group": b'{"keywords": {"primary": [{"keyword": "a"}], "supporting": null}}',
    "no keys": b"{}",
    "cleared": b'{"keywords": {"primary": [], "supporting": []}}',
    "only synonyms": b'{"keywords": [], "synonyms": [{"keyword": "a"}]}',
}
CLEAN_READERS = ["validate.density", "validate.structural", "validate.uniqueness"]
CLEAN_READERS += ["validate.content", "validate.meta"]


@pytest.mark.parametrize("body", UNREADABLE.values(), ids=UNREADABLE)
@pytest.mark.parametrize("module", CLEAN_READERS)
def test_broken_clean_json(shop, run, module, body):
    shop["clean"].write_bytes(body)
    args = []
    if module == "validate.meta":
        file = shop["project"].with_name("meta.json")
        file.write_text('{"h1": "a", "meta": {"title": "a", "description": "a"}}', encoding="utf-8")
        args = [str(file), "--keywords", str(shop["clean"])]

    result = run(module, *args)

    _stops(result, shop["clean"])
    if module in ("validate.meta", "validate.content"):
        code, out = run(module, *(args or [str(shop["text"]), *CHECKS[module]]), "--json")
        found = json.loads(out)
        reason = found["errors"][0] if module == "validate.meta" else found["error"]
        assert code == 2
        assert reason in result[1]
        assert str(shop["clean"]) in reason


def test_content_names_the_raw_json_with_no_main_keyword(shop, run):
    raw = shop["clean"].with_name(f"{SLUG}.json")
    shop["clean"].rename(raw)
    raw.write_text("{}", encoding="utf-8")

    _stops(run("validate.content"), raw)


def test_legacy_flat_list_gives_density_its_keywords_without_the_synonyms(shop, run):
    data = {"keywords": [{"keyword": KEYWORD}], "synonyms": [{"keyword": "трюфели"}]}
    shop["clean"].write_text(json.dumps(data), encoding="utf-8")

    _, out = run("validate.density", *[str(shop["text"]), *CHECKS["validate.density"]], "--json")

    assert [row["keyword"] for row in json.loads(out)["keywords_check"]] == [KEYWORD]


@pytest.mark.parametrize(
    "data",
    [
        {"keywords": None},
        {"keywords": {"primary": [], "secondary": [{"keyword": "трюфели"}]}},
        {"keywords": {"primary": [{"keyword": "a"}], "supporting": [{"volume": 5}]}},
        {"keywords_detailed": [{"phrase": "a"}]},
    ],
    ids=str,
)
def test_density_with_keywords_needs_keywords(shop, run, data):
    shop["clean"].write_text(json.dumps(data), encoding="utf-8")

    _stops(run("validate.density"), shop["clean"])


@pytest.mark.parametrize("module", CHECKS)
def test_output_of_a_cp1251_console(shop, module):
    args = [shop["text"], *CHECKS[module]] if CHECKS[module] is not None else []
    result = subprocess.run(
        [sys.executable, "-m", f"llm_keywords_pipeline.{module}", *map(str, args)],
        env={
            **os.environ,
            "LLM_KEYWORDS_PROJECT_ROOT": str(shop["project"].parent),
            "PYTHONIOENCODING": "cp1251",
        },
        capture_output=True,
        encoding="cp1251",
    )

    assert "Traceback" not in result.stderr
    assert result.returncode in (0, 1), result.stderr
    assert result.stdout


@pytest.mark.parametrize(
    "extra", [["--lang", "uk"], ["--json"], ["конфеты"]], ids=["lang", "json", "no quotes"]
)
def test_check_seo_refuses_an_extra_argument(shop, run, extra):
    code, out = run("validate.seo", str(shop["text"]), KEYWORD, *extra)

    assert code == 2
    assert extra[0] in out.splitlines()[-1]


def test_check_seo_refuses_a_flag_instead_of_the_keyword(shop, run):
    code, out = run("validate.seo", str(shop["text"]), "--lang")

    assert code == 2
    assert "--lang" in out.splitlines()[-1]


@pytest.mark.parametrize(
    ("rule", "args", "named"),
    [
        ('konfety = { primary = ["конфет"] }', [], None),
        ('konfeti = { primary = ["конфет"] }', [], "category_substrings.ru.konfeti: no such"),
        ("", ["--slug", "konfeti"], "--slug konfeti: no such category"),
        ("", ["--slug", "konfety"], None),
    ],
    ids=["known", "typo in project.toml", "typo in --slug", "known --slug"],
)
def test_density_names_a_slug_with_no_category(shop, run, rule, args, named):
    text = f"[density.category_substrings.ru]\n{rule}\n"
    shop["project"].write_text(text, encoding="utf-8")

    code, out = run("validate.density", str(shop["text"]), *args)

    assert code == (1 if named else 0), out
    assert ("no such category" in out) is bool(named)
    assert (named or "") in out
    assert ("RESULT: OK" in out) is not bool(named)
    code, out = run("validate.density", str(shop["text"]), *args, "--json")
    found = json.loads(out[out.index("{") : out.rindex("}") + 1])["analysis"]["unknown_slugs"]
    assert found == (["konfeti"] if named else [])


@pytest.mark.parametrize("folders", [["categories"], ["uk/categories"], []])
def test_structural_without_categories_is_not_a_pass(data_root, monkeypatch, capsys, folders):
    from llm_keywords_pipeline.validate import structural

    monkeypatch.setattr(structural, "CATEGORIES_DIR", data_root / "categories")
    for folder in folders:
        (data_root / folder).mkdir(parents=True)

    assert structural.main([]) == 2
    trees = f"{data_root / 'categories'}, {data_root / 'uk/categories'}"
    assert capsys.readouterr().out == f"❌ No categories in {trees}\n"


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_uniqueness_with_nothing_to_compare_is_not_a_pass(data_root, capsys, lang):
    from llm_keywords_pipeline.validate import uniqueness

    tree = data_root / ("uk/categories" if lang == "uk" else "categories")
    for slug in ("aaa", "bbb"):
        (tree / slug).mkdir(parents=True)

    assert uniqueness.main(["--lang", lang]) == 2
    assert capsys.readouterr().out == f"❌ No keywords, meta or texts in {tree}\n"
