"""Smoke test for the llm-keywords-density CLI entry point (audit C11)."""

import json

import pytest

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.validate.density import main


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])

    assert exc.value.code == 0
    assert "--lang" in capsys.readouterr().out


FOLDER = {"ru": "categories", "uk": "uk/categories"}
KEYWORD = {"ru": "шоколадные конфеты", "uk": "шоколадні цукерки"}
# Each word form stands once, so only the phrase or the substring repeats
INFLECTED = {
    "ru": "Шоколадные конфеты. Шоколадных конфет",
    "uk": "Шоколадні цукерки. Шоколадних цукерок",
}
# Eight occurrences of the keyword that no word or stem group repeats: the RU forms have two
# stems, a word of two letters is in no group
ONLY_KEYWORD = {"ru": ("подарок", "Подарок. Подарки. " * 4), "uk": ("тв", "Тв. " * 8)}
# Eight different words with the first substring, one of them with the second too
SUBSTRINGS = {
    "ru": ("конфетный " + " ".join(f"конфета{n}" for n in range(7)), '["конфет", "конфетн"]'),
    "uk": ("цукерковий " + " ".join(f"цукерка{n}" for n in range(7)), '["цукерк", "цукерков"]'),
}
# Eight occurrences in 200, 300 and 400 words: 4%, 2.67%, 2%
VERDICTS = [(200, 2, "SPAM DETECTED"), (300, 1, "WARNING"), (400, 0, "OK")]


@pytest.fixture
def root(data_root, monkeypatch):
    monkeypatch.setattr(config, "CATEGORIES_DIR", data_root / "categories")
    return data_root


def _keywords_file(root, lang, keyword=None):
    path = root / FOLDER[lang] / "konfety" / "data" / "konfety_clean.json"
    path.parent.mkdir(parents=True)
    keywords = {
        "primary": [{"keyword": keyword or KEYWORD[lang]}],
        "commercial": [{"keyword": f"{KEYWORD[lang]} оптом", "use_in": "meta_only"}],
    }
    path.write_text(json.dumps({"keywords": keywords}, ensure_ascii=False), encoding="utf-8")


def _page(root, text, total):
    """A page of total words; the added ones are all different."""
    filler = " ".join(f"abc{n}" for n in range(total - len(text.split())))
    md = root / "page.md"
    md.write_text(f"{text}. {filler}\n", encoding="utf-8")
    return str(md)


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_with_keywords_reads_the_file_of_the_language(root, capsys, lang):
    _keywords_file(root, "ru")
    _keywords_file(root, "uk")

    main(
        [_page(root, INFLECTED[lang], 100), "--with-keywords", "konfety", "--lang", lang, "--json"]
    )

    checked = json.loads(capsys.readouterr().out)["keywords_check"]
    assert [(k["keyword"], k["exact_count"]) for k in checked] == [(KEYWORD[lang], 2)]


@pytest.mark.parametrize(("lang", "other"), [("ru", "uk"), ("uk", "ru")])
def test_missing_keywords_file_is_exit_2(root, capsys, lang, other):
    _keywords_file(root, other)

    with pytest.raises(SystemExit) as stop:
        main([_page(root, "Текст", 100), "--with-keywords", "konfety", "--lang", lang])

    assert stop.value.code == 2
    [line] = capsys.readouterr().out.splitlines()
    assert str(root / FOLDER[lang] / "konfety" / "data" / "konfety_clean.json") in line


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize(("total", "code", "result"), VERDICTS)
def test_keyword_density_sets_the_verdict(root, capsys, lang, total, code, result):
    keyword, text = ONLY_KEYWORD[lang]
    _keywords_file(root, lang, keyword)
    page = _page(root, text, total)

    assert main([page, "--lang", lang]) == 0
    capsys.readouterr()
    assert main([page, "--lang", lang, "--with-keywords", "konfety"]) == code
    assert f"RESULT: {result}" in capsys.readouterr().out


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize(("total", "code", "result"), VERDICTS)
def test_primary_substring_density_sets_the_verdict(root, capsys, lang, total, code, result):
    text, substrings = SUBSTRINGS[lang]
    (root / "project.toml").write_text(
        f"[density.category_substrings.{lang}]\n"
        f"primary = {{ primary = {substrings} }}\nanti = {{ anti = {substrings} }}\n",
        encoding="utf-8",
    )
    for slug in ("primary", "anti"):
        (root / FOLDER[lang] / slug).mkdir(parents=True)
    page = _page(root, text, total)

    assert main([page, "--lang", lang, "--slug", "anti"]) == 0
    assert "Итого anti: 8 =" in capsys.readouterr().out
    assert main([page, "--lang", lang, "--slug", "primary"]) == code
    out = capsys.readouterr().out
    assert f"RESULT: {result}" in out
    assert "Итого primary: 8 =" in out


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize(
    ("uses", "total", "code"),
    [
        (4, 128, 0),  # 3.12%
        (5, 163, 0),  # 3.07%
        (7, 128, 0),  # 5.47%, the most that produce.md allows
        (8, 128, 2),  # 6.25%
        (8, 300, 1),  # 2.67%
        (13, 400, 2),  # 3.25%
    ],
)
def test_only_more_uses_than_the_limit_are_spam(root, capsys, lang, uses, total, code):
    _keywords_file(root, lang)
    page = _page(root, f"{KEYWORD[lang]}. " * uses, total)

    assert main([page, "--lang", lang, "--with-keywords", "konfety", "--json"]) == code

    result = json.loads(capsys.readouterr().out)
    [phrase] = result["keywords_check"]
    counted = [
        phrase["exact_count"],
        result["analysis"]["word_frequencies"][0]["count"],
        result["analysis"]["stem_frequencies"][0]["count"],
    ]
    assert (counted, result["analysis"]["total_words"]) == ([uses] * 3, total)


@pytest.mark.parametrize(("lang", "word"), [("ru", "конфеты"), ("uk", "цукерки")])
def test_top_prints_that_many_words(root, capsys, lang, word):
    main([_page(root, word, 100), "--lang", lang, "--top", "18"])

    table = capsys.readouterr().out.split("Top Word Frequencies:")[1].split("=" * 70)[0]
    assert table.count("%") == 18
