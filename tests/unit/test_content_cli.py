"""validate.content end to end: verdict, printed reasons, exit code and JSON of main()."""

import json
import sys

import pytest

from llm_keywords_pipeline.analyze import category
from llm_keywords_pipeline.audit import ner_brands
from llm_keywords_pipeline.audit.water import calculate_metrics_from_text, check_water
from llm_keywords_pipeline.core.project import load_project
from llm_keywords_pipeline.validate import content

KEYWORD = {"ru": "шоколадные конфеты", "uk": "шоколадні цукерки"}
H1 = {"ru": "# Шоколадные конфеты", "uk": "# Шоколадні цукерки"}
INTRO = {
    "ru": "Шоколадные конфеты выбирают для витрины, подарка и кофейни, поэтому в разделе собраны "
    "коробки, весовые позиции и небольшие упаковки разных фабрик с понятным составом, сроком "
    "годности и условиями хранения для каждого вида начинки.",
    "uk": "Шоколадні цукерки обирають для вітрини, подарунка та кав'ярні, тому в розділі зібрані "
    "коробки, вагові позиції та невеликі пакування різних фабрик зі зрозумілим складом, "
    "терміном придатності й умовами зберігання для кожного виду начинки.",
}
BODY = {
    "ru": "## Как выбрать\n\nСмотрите на состав и фасовку.",
    "uk": "## Як обрати\n\nДивіться на склад і фасування.",
}
LANGS = pytest.mark.parametrize("lang", ["ru", "uk"])


def page(lang, *, h1=None, intro=None, body=None):
    return "\n\n".join([h1 or H1[lang], intro or INTRO[lang], body or BODY[lang]]) + "\n"


def without_keyword(lang):
    """The intro names the goods with another word."""
    return (
        INTRO[lang]
        .replace("Шоколадные конфеты", "Сладости")
        .replace("Шоколадні цукерки", "Солодощі")
    )


@pytest.fixture
def run(data_root, monkeypatch, capsys):
    """Write the text, run main(), return (exit code, stdout)."""
    monkeypatch.setattr(category, "PROJECT_ROOT", data_root)
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", None)

    def _run(text, *args):
        md = data_root / "page.md"
        md.write_text(text, encoding="utf-8")
        monkeypatch.setattr(sys, "argv", ["content", str(md), *args])
        with pytest.raises(SystemExit) as exc:
            content.main()
        return exc.value.code, capsys.readouterr().out

    return _run


def write_clean(root, lang, body):
    prefix = root / "uk" if lang == "uk" else root
    data_dir = prefix / "categories" / "konfety" / "data"
    data_dir.mkdir(parents=True)
    (data_dir / "konfety_clean.json").write_text(body, encoding="utf-8")


# --- main keyword ---------------------------------------------------------------------


@LANGS
@pytest.mark.parametrize("mode", ["quality", "seo"])
def test_keyword_missing_in_intro_fails_and_is_named(run, lang, mode):
    text = page(lang, intro=without_keyword(lang))

    code, out = run(text, KEYWORD[lang], "--lang", lang, "--mode", mode)

    assert code == 2
    assert "In H1: ✓" in out
    assert "In Intro: ✗ keyword not found" in out
    assert "OVERALL: FAIL (primary_keyword)" in out


@LANGS
def test_keyword_in_h1_and_intro_passes(run, lang):
    code, out = run(page(lang), KEYWORD[lang], "--lang", lang, "--mode", "seo")

    assert (code, "In Intro: ✓" in out) == (0, True)


INFLECTED = {"ru": "шоколадных конфет", "uk": "шоколадних цукерок"}


@LANGS
def test_no_semantic_needs_the_exact_form(run, lang):
    args = ("--lang", lang, "--mode", "seo")

    assert run(page(lang), INFLECTED[lang], *args)[0] == 0
    assert run(page(lang), INFLECTED[lang], *args, "--no-semantic")[0] == 2
    assert run(page(lang), KEYWORD[lang], *args, "--no-semantic")[0] == 0


@LANGS
@pytest.mark.parametrize(("use_semantic", "found"), [(True, 1), (False, 0)])
def test_no_semantic_applies_to_plain_coverage(tmp_path, lang, use_semantic, found):
    md = tmp_path / "page.md"
    md.write_text(page(lang), encoding="utf-8")

    result = content.validate_content(
        str(md), KEYWORD[lang], [INFLECTED[lang]], use_semantic=use_semantic, mode="seo", lang=lang
    )

    assert result["checks"]["coverage"]["found"] == found


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ru", "Активная пена густая. Наносите активную пену. Остатки активной пены смойте."),
        ("uk", "Активна піна густа. Наносьте активну піну. Залишки активної піни змийте."),
    ],
)
def test_frequency_counts_each_form_once_in_any_case(lang, text):
    keyword = {"ru": "активная пена", "uk": "активна піна"}[lang]

    def count(key):
        return content.check_primary_keyword(text, key, lang)["frequency"]["count"]

    assert [count(keyword), count(keyword.capitalize()), count(keyword.upper())] == [3, 3, 3]


SHORT = {"ru": "Шоколадные конфеты для подарка.", "uk": "Шоколадні цукерки для подарунка."}


@LANGS
def test_length_is_shown_and_never_changes_the_verdict(run, lang):
    """A 4-word opening and a text far from the former 150-600 words."""
    args = (KEYWORD[lang], "--lang", lang)

    _, out = run(page(lang, intro=SHORT[lang]), *args)
    assert "Intro: ✓ (4 words)" in out
    assert "(structure" not in out
    for text in (page(lang), page(lang) + "\nСклад." * 700):
        out = run(text, *args)[1]
        length = out.split("LENGTH (informational):\n")[1].split("\n\n")[0]
        assert [line.split(":")[0].strip() for line in length.splitlines()] == [
            "Words",
            "Chars (no spaces)",
        ]
        assert "length" not in out.split("OVERALL:")[1]


@LANGS
@pytest.mark.parametrize("use_in", [{"use_in": "meta_only"}, {}], ids=["meta_only", "no use_in"])
def test_commercial_phrase_in_the_text_is_named_and_missing_one_is_not(
    run, data_root, lang, use_in
):
    found = {"ru": "купить конфеты", "uk": "купити цукерки"}[lang]
    missing = {"ru": "конфеты цена", "uk": "цукерки ціна"}[lang]
    groups = {
        "primary": [{"keyword": KEYWORD[lang], "volume": 10}],
        "commercial": [{"keyword": k, "volume": 1, **use_in} for k in (found, missing)],
    }
    write_clean(data_root, lang, json.dumps({"keywords": groups}))
    args = ("--with-analysis", "konfety", "--lang", lang)

    clean_code, clean_out = run(page(lang), *args)
    code, out = run(page(lang) + f"\n{found.capitalize()}.\n", *args)

    assert "Take out of the text" not in clean_out
    line = "Take out of the text (`commercial` or `use_in: meta_only`):"
    assert f"{line}\n        - {found}\n" in out
    assert missing not in out
    assert code == clean_code


# --- analysis and launch errors -------------------------------------------------------


@LANGS
@pytest.mark.parametrize("broken", [None, '{"keywords": '], ids=["no_data", "broken_json"])
@pytest.mark.parametrize("with_keyword", [True, False])
def test_failed_analysis_stops_with_json(run, data_root, lang, broken, with_keyword):
    if broken:
        write_clean(data_root, lang, broken)
    args = [KEYWORD[lang]] if with_keyword else []

    code, out = run(page(lang), *args, "--with-analysis", "konfety", "--lang", lang, "--json")

    assert code == 2
    result = json.loads(out)
    assert "Could not load analysis for konfety" in result["error"]
    assert result["summary"]["overall"] == "FAIL"


@LANGS
@pytest.mark.parametrize("with_keyword", [True, False])
@pytest.mark.parametrize("cleared", [True, False])
def test_analysis_without_a_main_keyword_fails(run, data_root, lang, with_keyword, cleared):
    entries = [] if cleared else [{"keyword": KEYWORD[lang], "volume": 10}]
    groups = {"primary": [], "secondary": entries}
    write_clean(data_root, lang, json.dumps({"keywords": groups}))
    keyword = [KEYWORD[lang]] if with_keyword else []

    code, out = run(page(lang), *keyword, "--with-analysis", "konfety", "--lang", lang, "--json")

    assert code == 2
    assert "konfety: missing primary keyword" in json.loads(out).get("error", "")


@LANGS
def test_failed_analysis_is_named_in_text_output(run, lang):
    code, out = run(page(lang), KEYWORD[lang], "--with-analysis", "konfety", "--lang", lang)

    assert code == 2
    assert "Could not load analysis for konfety: No " in out


@LANGS
def test_analysis_gives_keyword_and_coverage(run, data_root, lang):
    entry = {"keyword": KEYWORD[lang], "volume": 10}
    write_clean(data_root, lang, json.dumps({"keywords": {"primary": [entry]}}))

    _, out = run(page(lang), "--with-analysis", "konfety", "--lang", lang, "--json")

    result = json.loads(out)
    assert result["primary_keyword"] == KEYWORD[lang]
    assert result["checks"]["coverage"]["core"]["found"] == 1


@pytest.mark.parametrize(
    "args",
    [
        ("конфеты", "--lang", "ua"),
        ("конфеты", "--mode", "fast"),
        ("конфеты", "--with-analysis"),
        (),
    ],
    ids=["lang", "mode", "no_slug", "no_keyword"],
)
def test_wrong_arguments_exit_2(run, args):
    assert run(page("ru"), *args)[0] == 2


@pytest.mark.parametrize("name", ["missing.md", "."], ids=["missing", "directory"])
def test_wrong_file_exits_2_with_json(tmp_path, monkeypatch, capsys, name):
    monkeypatch.setattr(sys, "argv", ["content", str(tmp_path / name), "конфеты", "--json"])

    with pytest.raises(SystemExit) as exc:
        content.main()

    result = json.loads(capsys.readouterr().out)
    assert (exc.value.code, result["summary"]["overall"]) == (2, "FAIL")
    assert "File not found" in result["error"]


@LANGS
@pytest.mark.parametrize("output", [(), ("--json",)], ids=["text", "json"])
@pytest.mark.parametrize("problem", ["windows-1251", "no_access"])
def test_unreadable_file_exits_2_and_is_named(tmp_path, monkeypatch, capsys, lang, output, problem):
    md = tmp_path / "page.md"
    if problem == "no_access":
        md.write_text(page(lang), encoding="utf-8")
        md.chmod(0)
    else:
        md.write_text(page(lang), encoding=problem)
    monkeypatch.setattr(sys, "argv", ["content", str(md), KEYWORD[lang], *output])
    code = None

    try:
        content.main()
    except (SystemExit, OSError, UnicodeDecodeError) as e:
        code = getattr(e, "code", None)

    out = capsys.readouterr().out
    assert code == 2
    assert f"Cannot read {md}" in (json.loads(out)["error"] if output else out)


# --- structure and FAQ ----------------------------------------------------------------


@LANGS
def test_second_h1_fails_structure(run, lang):
    text = page(lang, body=f"{BODY[lang]}\n\n{H1[lang]}")

    code, out = run(text, KEYWORD[lang], "--lang", lang)

    assert code == 2
    assert "H1 count: ✗ (2" in out
    assert "OVERALL: FAIL (structure)" in out


@pytest.mark.parametrize(
    ("faq", "count"),
    [
        ("## FAQ\n\n### Какая пена лучше?\n\nГустая.\n\n### Сколько хранить\n\nГод.", 2),
        ("## Частые вопросы\n\n**Есть минимум?** Да.\n\n- **Как хранить**? В тени.", 2),
        ("## Питання закупників\n\n### Який термін?\n\nРік.\n\n**Чи є мінімум?**\n\nТак.", 2),
        ("## Поширені запитання\n\n1. **Як зберігати?** У тіні.", 1),
        ("## Склад\n\n**Q:** Що всередині?\n\n**В:** Из чего?", 2),
        # not questions of a FAQ section
        ("## FAQ\n\n**Важно:** берите запас.\n\n## Виды\n\n### Весовые", 0),
        ("## Спортивное питание\n\n### Батончики", 0),
    ],
)
def test_faq_questions_are_counted(faq, count):
    assert content.check_structure(page("ru", body=faq))["faq_count"]["count"] == count


@LANGS
def test_faq_count_is_printed(run, lang):
    text = page(lang, body="## FAQ\n\n### Перше?\n\nА.\n\n### Друге?\n\nБ.")

    assert "FAQ questions: 2" in run(text, KEYWORD[lang], "--lang", lang)[1]


# --- content standards, blacklist, empty text -----------------------------------------


@LANGS
@pytest.mark.parametrize(
    ("key", "issue"),
    [
        ("safety_block", "Safety"),
        ("howto_steps", "How-to"),
        ("evergreen_math", "Evergreen Math"),
        ("warnings", "так не делайте"),
    ],
)
def test_violated_standard_warns_and_is_printed(run, data_root, lang, key, issue):
    (data_root / "project.toml").write_text(f"[content_standards]\n{key} = true\n")
    load_project.cache_clear()

    code, out = run(page(lang), KEYWORD[lang], "--lang", lang)

    assert code == 1
    assert "CONTENT STANDARDS:" in out
    assert issue in out.split("CONTENT STANDARDS:")[1].split("MARKDOWN LINT:")[0]
    assert "content_standards" in out.split("OVERALL: WARNING")[1]


@pytest.mark.parametrize(
    ("lang", "sentence", "city"),
    [("ru", "Склад находится в Харькове.", "харьков"), ("uk", "Склад працює у Львові.", "львів")],
)
@pytest.mark.parametrize("mode", ["quality", "seo"])
def test_cities_are_named(run, lang, sentence, city, mode):
    text = page(lang, body=f"{BODY[lang]} {sentence}")

    out = run(text, KEYWORD[lang], "--lang", lang, "--mode", mode)[1]

    block = out.split("BLACKLIST:")[1].split("LENGTH")[0]
    assert f"Cities: 1 ({city})" in block
    assert "No issues found" not in block


@LANGS
@pytest.mark.parametrize("text", ["", "# Sweet box\n\nOnly Latin words here.\n"])
def test_text_without_cyrillic_words_gives_a_reason(run, lang, text):
    code, out = run(text, KEYWORD[lang], "--lang", lang, "--json")

    assert code == 2
    assert "no Cyrillic words" in json.loads(out)["checks"]["quality"]["error"]
    assert "no Cyrillic words" in run(text, KEYWORD[lang], "--lang", lang)[1]


@LANGS
def test_water_names_the_reason_only_in_its_own_report(tmp_path, capsys, lang):
    assert calculate_metrics_from_text("", lang) is None
    assert capsys.readouterr().out == ""

    md = tmp_path / "empty.md"
    md.write_text("", encoding="utf-8")
    assert check_water(md, lang=lang) == 1
    assert "не содержит кириллических слов" in capsys.readouterr().out


TABLE = {
    "ru": "| Вид | Упаковка | Вес |\n| --- | --- | --- |\n| Трюфель | Коробка | Кило |",
    "uk": "| Вид | Пакування | Вага |\n| --- | --- | --- |\n| Трюфель | Коробка | Кіло |",
}


@LANGS
def test_water_equals_audit_water(run, tmp_path, lang):
    """A second cleaning would read the one-line text after a bar as a table row."""
    body = "\n\n".join([BODY[lang], TABLE[lang], INTRO[lang], "Опт | і | в | на", TABLE[lang]])
    text = page(lang, h1=H1[lang].replace("# ", "# | "), body=body)
    _, out = run(text, KEYWORD[lang], "--lang", lang, "--json")
    quality = json.loads(out)["checks"]["quality"]
    audit = calculate_metrics_from_text(text, lang)
    plain = calculate_metrics_from_text(text.replace(TABLE[lang], ""), lang)
    assert quality["water"]["value"] == round(audit["water_percent"], 1)
    assert quality["nausea_classic"]["value"] == round(audit["classic_nausea"], 2)
    assert audit == plain


@pytest.mark.parametrize("prefix", ["", "\ufeff", "\n"])
@LANGS
def test_front_matter_changes_no_check(run, data_root, lang, prefix):
    header = {
        "ru": "title: Шоколадные конфеты, купить трюфель в Одессе",
        "uk": "title: Шоколадні цукерки, купити трюфель в Одесі",
    }[lang]
    write_clean(
        data_root,
        lang,
        json.dumps(
            {
                "keywords": {
                    "primary": [{"keyword": KEYWORD[lang], "volume": 10}],
                    "secondary": [{"keyword": "трюфель", "volume": 5}],
                }
            }
        ),
    )
    args = ("--with-analysis", "konfety", "--lang", lang, "--json")
    plain = run(page(lang), *args)
    assert run(f"{prefix}---\nslug: test\n{header}\n---\n{page(lang)}", *args) == plain
    assert json.loads(plain[1])["checks"]["coverage"]["core"]["missing_keywords"] == ["трюфель"]
    assert ner_brands.analyze_file(str(data_root / "page.md")) == 0


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ru", "Скидка действует до суммы заказа 1000 грн"),
        ("uk", "Знижка діє до суми замовлення 1000 грн"),
    ],
)
def test_exactly_the_minimum_water_is_ok(lang, text):
    """One function word in six is exactly 40%; one in seven is below the minimum."""
    assert content.check_quality(text, lang)["water"]["status"] == "OK"
    assert content.check_quality(f"{text} разом", lang)["water"]["status"] == "WARNING"
