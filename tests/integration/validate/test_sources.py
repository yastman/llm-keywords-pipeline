"""validate.sources: numbers, Latin words, markers and links of a page against brief.md."""

import json

import pytest

from llm_keywords_pipeline.core.project import load_project
from llm_keywords_pipeline.validate.sources import main
from tests.helpers.file_builders import CategoryBuilder


@pytest.fixture
def check(data_root, capsys):
    """Run the command on a page of the category "candy"; exit code and finding lines."""

    def run(text, brief="", lang="uk", project="", **meta):
        (data_root / "brief.md").write_text(brief, encoding="utf-8")
        (data_root / "project.toml").write_text(project, encoding="utf-8")
        load_project.cache_clear()
        fields = {"title": "", "description": "", "h1": "", **meta}
        category = (CategoryBuilder().with_slug("candy").with_lang(lang).with_meta(**fields)).build(
            data_root
        )
        path = category / "content" / f"candy_{lang}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        code = main([str(path), "--meta", str(category / "meta" / "candy_meta.json")])
        return code, capsys.readouterr().out.splitlines()[:-1]

    return run


def _warning(what, place="text"):
    return 1, [f"WARNING {place}: {what} has no source"]


@pytest.mark.parametrize(
    ("text", "brief"),
    [
        ("Ціна 3000 грн.", "Ціна 3000 грн"),
        ("Ціна 3 000 грн.", "Ціна 3000 грн"),
        ("Ціна 3\u00a0000\u00a0грн.", "Ціна 3000 грн"),
        ("Ціна 3000 грн.", "Ціна 3 000 грн"),
        ("Вага 1,5 кг.", "Вага 1.5 кг"),
        ("Вага **500** г.", "Вага 500 г"),
        ("Вага 500г.", "Вага 500\nг"),
        ("У ящику 36 мішків.", "По 36 мішки"),
        ("Знижка 15%.", "15 % знижки"),
        ("Від 100 до 200 г.", "Фасування: 100, 200 г"),
        ("## Топ 10\nЦукерки", "Топ 10"),
        ("1. Перший\n2) Другий\n\n## 3. Третій", ""),
        ("Код A4 і 5w30.", "Код A4, 5W30"),
    ],
)
def test_sourced_number_passes(check, text, brief):
    assert check(text, brief) == (0, [])


@pytest.mark.parametrize(
    ("text", "brief", "number"),
    [
        ("Вага 500 г.", "У ящику 500 шт", "500 г"),
        ("Вага 500 г.", "Рядок 500", "500 г"),
        ("Об'єм 24 мл.", "Об'єм 240 мл", "24 мл"),
        ("Знижка 15%.", "У ящику 15 шт", "15 %"),
        ("Від 100 до 200 г.", "Вага 200 г", "100"),
        ("У ящику 7 цукерок.", "7. Цукерок багато", "7 цукерок"),
    ],
)
def test_unsourced_number_warns(check, text, brief, number):
    assert check(text, brief) == _warning(f"number «{number}»")


BRIEF = """# Brief
## Facts
{facts}
## {bans}
- Never name Zorka.
### Weight
- Never write 500 г.
## Keyword rules
- Drop Milka.
## {questions}
- Is Lumen sold? See /lumen.
"""


@pytest.mark.parametrize(
    ("bans", "questions"),
    [
        ("Bans", "Open questions"),
        ("Заборони", "Відкриті питання"),
        ("Запреты", "Открытые вопросы"),
        ("BANS", "Open Questions"),
    ],
)
def test_bans_and_open_questions_are_no_source(check, bans, questions):
    text = "Zorka, Lumen і Milka, 500 г, [сюди](/lumen)."
    brief = BRIEF.format(facts="", bans=bans, questions=questions)
    assert check(text, brief) == (
        1,
        [
            f"WARNING text: {what} has no source"
            for what in ("number «500 г»", "word «Zorka»", "word «Lumen»", "link /lumen")
        ],
    )

    facts = "- Zorka 500 г, Lumen: /lumen"
    assert check(text, BRIEF.format(facts=facts, bans=bans, questions=questions)) == (0, [])


def test_subsection_of_bans_ends_at_a_higher_heading(check):
    brief = "## Page\n### Bans\n- Zorka\n## Facts\n- Milka"
    assert check("Zorka і Milka", brief) == _warning("word «Zorka»")


@pytest.mark.parametrize("field", ["h1", "title", "description"])
def test_meta_fields_are_checked(check, field):
    assert check("Цукерки", **{field: "Цукерки 24 мл"}) == _warning("number «24 мл»", field)
    assert check("Цукерки", **{field: "Цукерки Zorka"}) == _warning("word «Zorka»", field)
    assert check("Цукерки", **{field: "{main_keyword}"}) == (
        2,
        [f"FAIL {field}: leftover marker {{main_keyword}}"],
    )


@pytest.mark.parametrize(
    ("lang", "word"),
    [
        *(("ru", word) for word in ("против", "вместо", "кроме", "либо", "лишь", "и")),
        *(("uk", word) for word in ("проти", "замість", "крім", "серед", "навіть", "та")),
    ],
)
def test_function_word_is_not_a_unit(check, lang, word):
    assert check(f"5 {word} 10.", "5, 10", lang) == (0, [])
    assert check(f"6 {word} 10.", "5, 10", lang) == _warning("number «6»")


@pytest.mark.parametrize(
    ("lang", "word"), [("ru", "раз"), ("uk", "разів"), ("ru", "мм"), ("uk", "шт"), ("ru", "грн")]
)
def test_unit_that_can_be_read_as_a_function_word_is_a_unit(check, lang, word):
    assert check(f"5 {word}.", "5 кг", lang) == _warning(f"number «5 {word}»")


def test_russian_page_uses_russian_word_forms(check):
    assert check("В ящике 36 мешка.", "По 36 мешков", lang="ru") == (0, [])


def test_latin_words(check):
    project = '[project]\nbrand = "SweetBox"\n'
    text = "---\ntitle: Hidden 77\n---\n\n# FAQ\n\nZORKA, SweetBox і [торти](https://other.example/cakes)."
    assert check(text, "Марка Zorka", project=project) == (0, [])
    assert check(text, "Марка Zorkabox", project=project) == _warning("word «ZORKA»")
    assert check(text, "Марка Zorka") == _warning("word «SweetBox»")


@pytest.mark.parametrize("word", ["A4", "5w30", "500ml"])
def test_digits_of_a_latin_word_are_not_a_number(check, word):
    assert check(f"Код {word}") == _warning(f"word «{word}»")


def test_digit_after_a_cyrillic_letter_is_not_a_number(check):
    assert check("Папір А4") == (0, [])


def test_repeated_finding_is_shown_once(check):
    assert check("Nestlé та Nestlé") == _warning("word «Nestlé»")


@pytest.mark.parametrize(
    "marker", ["[ПІДТВЕРДИТИ]", "[ПОДТВЕРДИТЬ]", "[ПІДТВЕРДИТИ: 500 г]", "{main_keyword}"]
)
def test_leftover_marker_fails(check, marker):
    assert check(f"Цукерки {marker}.") == (2, [f"FAIL text: leftover marker {marker}"])


@pytest.mark.parametrize("label", ["Доставка", "Підтвердити"])
def test_link_label_is_not_a_marker(check, label):
    assert check(f"[{label}](/dostavka-kyiv)", "Сторінка /dostavka-kyiv") == (0, [])


SITE = '[project]\nsite = "{}"\n'


@pytest.mark.parametrize("site", ["shop.example", "https://shop.example", "www.shop.example"])
@pytest.mark.parametrize(
    "address",
    [
        "/candy",
        "/uk/candy/",
        "https://shop.example/candy",
        "/delivery",
        "https://shop.example/delivery",
        "/page?id=7",
        "https://other.example/tea",
        "//cdn.example/tea",
        "mailto:a@other.example",
        "tel:+380000000000",
        "#types",
        "candy",
        "./delivery",
        "https://www.shop.example/candy",
        "https://www.other.example/tea",
    ],
)
def test_known_or_external_link_passes(check, site, address):
    brief = "Доставка: /delivery, реєстрація: `/page?id=7`."
    assert check(f"[Сюди]({address})", brief, project=SITE.format(site)) == (0, [])


@pytest.mark.parametrize(
    ("address", "brief"),
    [
        ("/tea", ""),
        ("/delivery", "/delivery-kyiv, docs/delivery і https://other.example/delivery"),
        ("/page?id=7", "/page?id=8"),
        ("https://shop.example/tea", ""),
        ("https://www.shop.example/tea", ""),
        ("tea", ""),
        ("./tea", ""),
    ],
)
def test_unknown_internal_link_warns(check, address, brief):
    project = SITE.format("shop.example")
    assert check(f"[Сюди]({address})", brief, project=project) == _warning(f"link {address}")


@pytest.mark.parametrize("link", ["[Чай]()", "[Чай]( )"])
def test_link_without_an_address_warns(check, link):
    assert check(link) == (1, ["WARNING text: link «Чай» has no address"])


def test_bare_address_is_a_link_not_words(check):
    project = SITE.format("shop.example")
    text = "Каталог: https://shop.example/tea-2024."
    assert check(text, project=project) == _warning("link https://shop.example/tea-2024")


def test_category_of_the_other_language_is_not_a_target(check, data_root):
    CategoryBuilder().with_slug("tea").with_lang("ru").build(data_root)

    assert check("[Чай](/tea)") == _warning("link /tea")
    assert check("[Чай](/tea)", lang="ru") == (0, [])


@pytest.mark.parametrize(
    ("name", "body"),
    [
        *((name, None) for name in ("brief.md", "page.md", "meta.json")),
        *((name, "Ціна".encode("cp1251")) for name in ("brief.md", "page.md", "meta.json")),
        ("meta.json", b"[]"),
        ("meta.json", b"{"),
        ("meta.json", b"{}"),
        ("meta.json", b'{"h1": "H1", "title": "Title"}'),
    ],
)
def test_unreadable_file_exits_2_with_its_path(data_root, capsys, name, body):
    files = {"brief.md": b"", "page.md": b"text", "meta.json": b'{"meta": {}}', name: body}
    for file, content in files.items():
        if content is not None:
            (data_root / file).write_bytes(content)

    with pytest.raises(SystemExit) as stop:
        main([str(data_root / "page.md"), "--meta", str(data_root / "meta.json")])

    assert stop.value.code == 2
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert str(data_root / name) in lines[0]


def test_no_brief_is_a_file_not_found(data_root, capsys):
    page = data_root / "page.md"
    page.write_text("Вага 9 г", encoding="utf-8")

    with pytest.raises(SystemExit) as stop:
        main([str(page)])

    assert stop.value.code == 2
    assert capsys.readouterr().out == f"❌ File not found: {data_root / 'brief.md'}\n"


def test_meta_field_of_a_wrong_type_exits_2(data_root, capsys):
    (data_root / "brief.md").write_bytes(b"")
    (data_root / "page.md").write_bytes(b"text")
    path = data_root / "meta.json"
    path.write_text(json.dumps({"h1": ["a"], "meta": {}}), encoding="utf-8")

    with pytest.raises(SystemExit) as stop:
        main([str(data_root / "page.md"), "--meta", str(path)])

    assert stop.value.code == 2
    assert capsys.readouterr().out == f"❌ {path}: TypeError: h1 is not a string\n"


def test_page_without_meta(data_root, capsys):
    (data_root / "brief.md").write_text("Вага 9 г", encoding="utf-8")
    page = data_root / "page.md"
    page.write_text("Вага 9 г", encoding="utf-8")

    assert main([str(page)]) == 0
    assert capsys.readouterr().out == "RESULT: PASS (FAIL 0, WARNING 0)\n"
