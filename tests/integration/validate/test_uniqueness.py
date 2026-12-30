"""validate.uniqueness: the same keywords, meta and texts in two categories."""

import json

import pytest

from llm_keywords_pipeline.validate.uniqueness import main
from tests.fixtures.real_data import FAIL_SLUG, SLUG, WARNING_SLUG, fixture_file, place_category
from tests.helpers.file_builders import CategoryBuilder


def _category(root, slug, keywords=None, lang="ru", content=None, **meta):
    fields = {"title": f"title {slug}", "description": f"description {slug}", "h1": f"h1 {slug}"}
    builder = CategoryBuilder().with_slug(slug).with_lang(lang).with_meta(**{**fields, **meta})
    builder.with_keywords(keywords or {"primary": [{"keyword": slug}]})
    if content is not None:
        builder.with_content(content)
    return builder.build(root)


def _run(capsys, *args):
    """Exit code and the finding lines."""
    code = main(list(args))
    lines = capsys.readouterr().out.splitlines()
    return code, [ln for ln in lines if ln.startswith(("FAIL", "WARNING"))]


def _groups(main_kw, **groups):
    lists = {"primary": [main_kw], **{group: [kw] for group, kw in groups.items()}}
    return {group: [{"keyword": kw} for kw in kws] for group, kws in lists.items()}


@pytest.mark.parametrize("other", ["шоколадные конфеты", "Конфеты шоколадные", "конфет шоколадных"])
def test_same_main_keyword_fails(data_root, capsys, other):
    _category(data_root, "aaa", _groups("шоколадные конфеты"))
    _category(data_root, "bbb", _groups(other))

    assert _run(capsys) == (
        2,
        [f"FAIL [ru] aaa / bbb: same main keyword «шоколадные конфеты» = «{other}»"],
    )


@pytest.mark.parametrize(
    ("one", "other"),
    [("цукерки від кашлю", "цукерки для кашлю"), ("коробки для цукерок", "цукерки в коробках")],
)
def test_main_keywords_that_differ_in_a_preposition_warn(data_root, capsys, one, other):
    _category(data_root, "aaa", _groups(one), lang="uk")
    _category(data_root, "bbb", _groups(other), lang="uk")

    assert _run(capsys) == (1, [f"WARNING [uk] aaa / bbb: same keyword «{one}» = «{other}»"])


@pytest.mark.parametrize(
    ("lang", "one", "other"),
    [
        ("uk", "коробки для цукерок", "для цукерок коробка"),
        ("uk", "без цукру цукерки", "цукерки без цукру"),
        ("ru", "конфеты без сахара", "без сахара конфеты"),
    ],
)
def test_main_keywords_of_the_same_words_fail(data_root, capsys, lang, one, other):
    _category(data_root, "aaa", _groups(one, secondary="мармелад"), lang=lang)
    _category(data_root, "bbb", _groups(other, secondary="мармелад"), lang=lang)

    assert _run(capsys) == (
        2,
        [
            f"FAIL [{lang}] aaa / bbb: same main keyword «{one}» = «{other}»",
            f"WARNING [{lang}] aaa / bbb: same keyword «мармелад» = «мармелад»",
        ],
    )


def test_main_keyword_is_shown_as_primary_spells_it(data_root, capsys):
    _category(data_root, "aaa", _groups("шоколадные конфеты", secondary="Конфеты шоколадные"))
    _category(data_root, "bbb", _groups("шоколадные конфеты"))

    assert _run(capsys) == (
        2,
        ["FAIL [ru] aaa / bbb: same main keyword «шоколадные конфеты» = «шоколадные конфеты»"],
    )


@pytest.mark.parametrize("group", ["primary", "secondary", "supporting", "commercial"])
def test_same_other_keyword_warns(data_root, capsys, group):
    keywords = _groups("мармелад")
    keywords.setdefault(group, []).append({"keyword": "конфеты шоколадные"})
    _category(data_root, "aaa", _groups("шоколадные конфеты"))
    _category(data_root, "bbb", keywords)

    assert _run(capsys) == (
        1,
        ["WARNING [ru] aaa / bbb: same keyword «шоколадные конфеты» = «конфеты шоколадные»"],
    )


def test_category_without_a_main_keyword_is_compared(data_root, capsys):
    keywords = {"primary": [], "secondary": [{"keyword": "мармелад"}]}
    _category(data_root, "aaa", keywords)
    _category(data_root, "bbb", keywords)

    assert _run(capsys) == (1, ["WARNING [ru] aaa / bbb: same keyword «мармелад» = «мармелад»"])


@pytest.mark.parametrize("cleared", [["aaa"], ["aaa", "bbb"]])
def test_cleared_categories_are_named_and_exit_2(data_root, capsys, cleared):
    for slug in ("aaa", "bbb", "ccc"):
        groups = {"primary": [], "supporting": []} if slug in cleared else _groups(slug)
        _category(data_root, slug, groups)

    assert main([]) == 2
    paths = [data_root / "categories" / slug / "data" / f"{slug}_clean.json" for slug in cleared]
    assert capsys.readouterr().out.splitlines() == [f"❌ {path}: no keywords" for path in paths]


def test_different_keywords_and_unused_lists_pass(data_root, capsys):
    _category(data_root, "aaa", _groups("шоколадные конфеты"))
    path = _category(data_root, "bbb", _groups("шоколадное печенье")) / "data" / "bbb_clean.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["synonyms"] = data["excluded"] = [{"keyword": "шоколадные конфеты"}]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    assert _run(capsys) == (0, [])


@pytest.mark.parametrize("field", ["h1", "title", "description"])
def test_same_meta_field_fails(data_root, capsys, field):
    _category(data_root, "aaa", **{field: "Конфеты оптом"})
    _category(data_root, "bbb", **{field: " конфеты  ОПТОМ"})

    assert _run(capsys) == (2, [f"FAIL [ru] aaa / bbb: same {field} «Конфеты оптом»"])


@pytest.mark.parametrize("blank", ["", "  ", None])
def test_blank_meta_fields_are_not_the_same(data_root, capsys, blank):
    _category(data_root, "aaa", h1=blank)
    _category(data_root, "bbb", h1=blank)

    assert _run(capsys) == (0, [])


@pytest.mark.parametrize(("blank", "no_meta"), [("aaa", "bbb"), ("bbb", "aaa")])
def test_blank_h1_is_not_the_same_as_no_meta(data_root, capsys, blank, no_meta):
    _category(data_root, blank, h1="  ")
    (_category(data_root, no_meta) / "meta" / f"{no_meta}_meta.json").unlink()

    assert _run(capsys) == (0, [])


@pytest.mark.parametrize("field", ["h1", "title", "description"])
@pytest.mark.parametrize("value", [["a"], []])
def test_meta_field_of_a_wrong_type_exits_2_with_the_path(data_root, capsys, field, value):
    path = _category(data_root, "aaa", **{field: value}) / "meta" / "aaa_meta.json"
    _category(data_root, "bbb", **{field: value})

    with pytest.raises(SystemExit) as stop:
        main([])

    assert stop.value.code == 2
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert str(path) in lines[0]


def test_text_with_only_the_name_replaced_warns(data_root, capsys):
    text = fixture_file("ru", WARNING_SLUG, "content").read_text(encoding="utf-8")
    copy = text.replace("олировальн", "ащитн").replace("паст", "плёнк").replace("Паст", "Плёнк")
    assert copy != text
    _category(data_root, "aaa", content=text)
    _category(data_root, "bbb", content=copy)

    code, findings = _run(capsys)

    assert code == 1
    assert findings == ["WARNING [ru] aaa / bbb: same text, 86% overlap"]


def test_independent_fixture_categories_pass(data_root, capsys):
    for slug in (SLUG, WARNING_SLUG, FAIL_SLUG):
        place_category(data_root, "ru", slug)

    assert _run(capsys) == (0, [])


def test_languages_are_checked_apart(data_root, capsys):
    _category(data_root, "aaa", _groups("мармелад"), lang="ru", h1="Мармелад")
    _category(data_root, "bbb", _groups("мармелад"), lang="uk", h1="Мармелад")
    assert _run(capsys) == (0, [])

    _category(data_root, "ccc", _groups("мармелад"), lang="uk")
    finding = "FAIL [uk] bbb / ccc: same main keyword «мармелад» = «мармелад»"
    assert _run(capsys) == (2, [finding])
    assert _run(capsys, "--lang", "uk") == (2, [finding])
    assert _run(capsys, "--lang", "ru") == (0, [])


def test_category_is_compared_by_what_it_has(data_root, capsys):
    text = "Мармелад продаём коробками по всей стране."
    no_meta = _category(data_root, "aaa", _groups("мармелад"), content=text)
    (no_meta / "meta" / "aaa_meta.json").unlink()
    no_keywords = _category(data_root, "bbb", content=text)
    (no_keywords / "data" / "bbb_clean.json").unlink()
    _category(data_root, "ccc", _groups("мармелад"))

    assert _run(capsys) == (
        2,
        [
            "WARNING [ru] aaa / bbb: same text, 100% overlap",
            "FAIL [ru] aaa / ccc: same main keyword «мармелад» = «мармелад»",
        ],
    )


@pytest.mark.parametrize(
    ("args", "missing"),
    [([], ["categories", "uk/categories"]), (["--lang", "uk"], ["uk/categories"])],
)
def test_no_category_exits_2(data_root, capsys, args, missing):
    assert main(args) == 2
    paths = ", ".join(str(data_root / path) for path in missing)
    assert capsys.readouterr().out == f"❌ No categories in {paths}\n"


@pytest.mark.parametrize("name", ["data/aaa_clean.json", "meta/aaa_meta.json"])
@pytest.mark.parametrize(
    "body",
    [b"{", '{"h1": "Ц"}'.encode("cp1251"), b"[]"],
    ids=["broken JSON", "not UTF-8", "not an object"],
)
def test_unreadable_file_exits_2_with_its_path(data_root, capsys, name, body):
    path = _category(data_root, "aaa") / name
    path.write_bytes(body)

    with pytest.raises(SystemExit) as stop:
        main([])

    assert stop.value.code == 2
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert str(path) in lines[0]


@pytest.mark.parametrize("other", [500, "500"])
def test_main_keyword_of_a_flat_list_goes_by_the_number(data_root, capsys, other):
    flat = [{"keyword": "вафли", "volume": other}, {"keyword": "конфеты", "volume": "1 900"}]
    _category(data_root, "aaa", _groups("конфеты"))
    path = _category(data_root, "bbb", _groups("вафли")) / "data" / "bbb_clean.json"
    path.write_text(json.dumps({"keywords": flat}), encoding="utf-8")

    assert _run(capsys) == (2, ["FAIL [ru] aaa / bbb: same main keyword «конфеты» = «конфеты»"])


def test_a_volume_that_is_no_number_is_one_line_with_one_path(data_root, capsys):
    path = _category(data_root, "aaa") / "data" / "aaa_clean.json"
    path.write_text('{"keywords": [{"keyword": "a", "volume": "1K"}]}', encoding="utf-8")

    with pytest.raises(SystemExit) as exc:
        main([])

    assert exc.value.code == 2
    assert capsys.readouterr().out == f"❌ {path}: the volume of «a» is not a number: '1K'\n"
