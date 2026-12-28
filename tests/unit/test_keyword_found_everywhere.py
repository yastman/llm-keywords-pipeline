"""One answer to "is the keyword in the text" in validate.meta, validate.content, check-seo, density."""

import json
from itertools import permutations

import pytest

from llm_keywords_pipeline.core.keywords import KeywordMatcher, keyword_tokens
from llm_keywords_pipeline.validate import density as density_module
from llm_keywords_pipeline.validate.content import (
    check_keyword_coverage,
    check_primary_keyword,
)
from llm_keywords_pipeline.validate.density import analyze_text, check_keyword_density
from llm_keywords_pipeline.validate.meta import (
    validate_description,
    validate_h1,
    validate_title,
)
from llm_keywords_pipeline.validate.seo import (
    check_keyword_in_intro,
    check_keywords_in_h2,
    contains_keyword,
    count_keyword_lemma_ngrams,
)


def _page(text: str) -> str:
    return f"# {text}\n\n{text}\n\n## {text}\n"


def _content_primary(text: str, keyword: str, lang: str) -> bool:
    result = check_primary_keyword(_page(text), keyword, lang)
    assert result["in_h1"]["passed"] == result["in_intro"]["passed"]
    return result["in_h1"]["passed"]


SURFACES = {
    "meta.title": lambda t, k, lang: validate_title(t, [k], lang)["checks"]["primary_keyword"][
        "passed"
    ],
    "meta.description": lambda t, k, lang: validate_description(t, [k], lang)["checks"][
        "primary_keyword"
    ]["passed"],
    "meta.h1": lambda t, k, lang: validate_h1(t, k, lang)["passed"],
    "content.primary": _content_primary,
    "content.coverage": lambda t, k, lang: check_keyword_coverage(t, [k], lang)["found"] == 1,
    "seo.intro": lambda t, k, lang: check_keyword_in_intro(_page(t), k, lang=lang)["passed"],
    "seo.h2": lambda t, k, lang: check_keywords_in_h2(_page(t), k, lang)["with_keyword"] == 1,
    "density": lambda t, k, lang: check_keyword_density(t, k, lang)["found"],
}

LINKED_RU = "Для подарка подойдут [шоколадные конфеты](/shokoladnye-konfety/) в коробках по 1 кг."
LINKED_UK = "Для подарунка є [шоколадні цукерки](/uk/shokoladni-tsukerky/) у коробках по 1 кг."

# (lang, keyword, text, found)
EXAMPLES = [
    # 1. part of another word
    ("ru", "сок", "Напитки высокого качества", False),
    ("ru", "чай", "Скидка на случай праздника", False),
    ("ru", "контактной мойки", "Пена для бесконтактной мойки", False),
    ("ru", "сок", "Стакан сока на завтрак", True),
    ("uk", "сік", "Сікти капусту зручно", False),
    ("uk", "чай", "Подарунок на звичайний день", False),
    ("uk", "контактної мийки", "Піна для безконтактної мийки", False),
    ("uk", "контактної мийки", "Піна для контактної мийки", True),
    # 2. number and unit are part of the keyword
    ("ru", "конфеты 1 кг", "Конфеты в коробках", False),
    ("ru", "аккумулятор 60 ач", "Аккумуляторы для мотоцикла", False),
    ("ru", "аккумулятор 60 ач", "Аккумуляторы 60 Ач для авто", True),
    ("uk", "купити 1 шт", "Купити цукерки оптом", False),
    ("uk", "цукерки 1 кг", "Цукерки в коробках", False),
    ("uk", "цукерки 1 кг", "Цукерок 1 кг вистачить", True),
    # 3. hyphen
    ("ru", "интернет-магазин конфет", "О нашем интернет-магазине конфет", True),
    ("ru", "крем-мыло для рук", "Запас крем-мыла для рук", True),
    ("uk", "інтернет-магазин цукерок", "У нашому інтернет-магазині цукерок", True),
    ("uk", "крем-фарба для волосся", "Відтінки крем-фарби для волосся", True),
    # 4. Latin/digit token
    ("ru", "масло 5w30", "Канистра масел 5W30", True),
    ("ru", "масло 5w30", "Канистра масел 5W40", False),
    ("uk", "олива 5w30", "Каністра оливи 5W30", True),
    ("uk", "олива 5w30", "Каністра оливи 5W40", False),
    # 6. another quantity or unit
    ("ru", "50 г", "Расход 50 мл на литр", False),
    ("ru", "шампунь 5 л", "Шампунь 5 мл", False),
    ("ru", "конфеты 1 кг", "Конфеты в коробках 1 шт", False),
    ("ru", "конфеты 1 кг", "Конфеты 1 шт 5 кг", False),
    ("ru", "шампунь 5 л", "Шампуни по 5 л", True),
    ("uk", "50 г", "Витрата 50 мл на літр", False),
    ("uk", "шампунь 5 л", "Шампунь 5 мл", False),
    ("uk", "цукерки 1 кг", "Цукерки в коробках 1 шт", False),
    ("uk", "цукерки 1 кг", "Цукерки 1 шт 5 кг", False),
    # decision: any order, a number stays with its unit
    ("ru", "игрушки с конфетами оптом", "Конфеты с игрушкой оптом", True),
    ("uk", "іграшки з цукерками оптом", "Цукерки з іграшкою оптом", True),
    ("ru", "активная пена", "Пена очень активная", True),
    ("uk", "активна піна", "Піна дуже активна", True),
    ("ru", "конфеты 1 кг", "Пакет 1 кг конфет", True),
    ("uk", "цукерки 1 кг", "Пакет 1 кг цукерок", True),
    ("ru", "конфеты 1 кг", "Конфеты кг 1", False),
    ("ru", "кофе 3 в 1", "Набор 3 в 1 кофе", True),
    ("ru", "конфеты 1 кг оптом", "Конфеты оптом 1 кг", True),
    # a number takes only a token of 1-2 letters as its unit («в» is ignored)
    ("ru", "кофе 3 в 1 оптом", "Кофе оптом 3 в 1", True),
    ("uk", "кава 3 в 1 оптом", "Кава оптом 3 в 1", True),
    ("ru", "аккумулятор 12 В автомобильный", "Автомобильный аккумулятор 12 В", True),
    ("uk", "акумулятор 12 В автомобільний", "Автомобільний акумулятор 12 В", True),
    ("ru", "шампунь 5 литров", "Шампунь литров на 5", True),
    ("ru", "смазка wd 40", "WD 40 смазка", True),
    ("ru", "аккумулятор 12 В 60 Ач", "Аккумулятор 12 В, 60 А, 6 Ач", False),
    ("ru", "аккумулятор 12 В 60 Ач", "Аккумулятор 60 Ач, 12 В", True),
    ("ru", "аккумулятор 12 В 60 Ач", "Аккумуляторы 12 В 60 Ач", True),
    ("uk", "акумулятор 12 В 60 Ач", "Акумулятор 12 В, 60 А, 6 Ач", False),
    ("uk", "акумулятор 12 В 60 Ач", "Акумулятор 60 Ач, 12 В", True),
    ("uk", "акумулятор 12 В 60 Ач", "Акумулятори 12 В 60 Ач", True),
    ("ru", "активная пена", "Пена белая густая мягкая активная", False),
    # the first «зефир» is too far from «мармелад», the second is not
    ("ru", "конфеты зефир мармелад", "Конфеты зефир белый зефир розовый мармелад", True),
    # each keyword word needs its own place in the text
    ("ru", "конфеты к конфетам", "Конфеты оптом", False),
    # decision: a link gives its label only
    ("ru", "конфеты 1 кг", LINKED_RU, True),
    ("uk", "цукерки 1 кг", LINKED_UK, True),
    ("ru", "shop", "Смотрите [каталог](https://shop.example/a/)", False),
    # decision: decimals, function words, gap
    ("ru", "масло 1,5 л", "Масла 1.5 л", True),
    ("ru", "масло 1 л", "Масло 1,5 л", False),
    ("ru", "крем с маслом", "Крема на масле", True),
    ("uk", "крем з олією", "Креми на олії", True),
    # a stopword of 3+ letters stays part of the keyword, a shorter one is ignored
    ("ru", "конфеты без сахара", "Конфеты из сахара", False),
    ("uk", "книга про каву", "Книга на каву", False),
    ("uk", "книга про каву", "Книга про каву", True),
    ("uk", "лише цукерки", "Цукерки оптом", False),
    ("uk", "цукерки зі сливою", "Цукерки й слива", True),
    ("ru", "активная пена", "Активная белая густая пена", True),
    ("ru", "активная пена", "Активная белая и густая пена", True),
    ("ru", "активная пена", "Активная белая густая мягкая пена", False),
    # a text word is the keyword word if any of its parses gives the keyword's lemma
    ("ru", "детские ковры", "Большой выбор детских ковров", True),
    ("ru", "торты", "Доставка тортов на праздник", True),
    ("ru", "черный чай", "Набор с черным чаем", True),
    ("uk", "сухий корм", "Сухі корми для котів", True),
    ("ru", "чай", "Скидка по случаю праздника", False),
    ("uk", "чай", "Знижка на випадок свята", False),
    ("ru", "печенье", "Паштет из печени", False),
    ("ru", "печень", "Коробка печенья", False),
    ("uk", "печиво", "Паштет з печінки", False),
    ("ru", "торт", "Тортовый нож", False),
    ("uk", "торт", "Тортовий ніж", False),
    ("ru", "черным чаем", "Лимон к черному чаю", True),
    ("uk", "старий", "Старе крісло", True),
    ("ru", "зефира", "Пачка зефиров", True),
    # a surname parse does not count
    ("ru", "рубин", "Выставка Анны Рубиной", False),
    ("uk", "гель", "Подруга Геля", False),
    # but the keyword has one lemma
    ("ru", "мыло", "Как мыть руки", False),
    ("uk", "мило", "Як мити руки", False),
    # an inflected keyword: the common noun, not a short adjective, a verb or a name
    ("ru", "детских ковров", "Детские ковры", True),
    ("ru", "черным чаем", "Черный чай", True),
    ("ru", "зефира", "Коробка с зефиром", True),
    ("uk", "сухі корми", "Сухий корм для котів", True),
    ("uk", "куплю цукерки", "Де купити цукерки", True),
    # and still every form of its first parse
    ("uk", "брати участь", "Беремо участь", True),
    # a noun of a lower score is not meant
    ("ru", "куплю конфеты", "Купля конфет", False),
]
# 5. every apostrophe variant in the keyword against every variant in the text
EXAMPLES += [
    (lang, f"{word[0]} {noun}".replace("'", a), f"Беріть {word[1]} {noun}".replace("'", b), True)
    for lang, word, noun in [
        ("uk", ("м'який", "м'який"), "віск"),
        ("ru", ("д'артаньян", "д'артаньян"), "конфеты"),
    ]
    for a in "’ʼ'‘"
    for b in "’ʼ'‘"
]
EXAMPLES += [("uk", "м'який віск", "Шар м‘якого воску", True)]


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize(("lang", "keyword", "text", "found"), EXAMPLES)
def test_same_answer_on_every_surface(surface, lang, keyword, text, found):
    assert bool(SURFACES[surface](text, keyword, lang)) is found


def test_tokens():
    assert keyword_tokens("Крем-мыло 1,5 л, 5W30 М‘який") == [
        *("крем", "мыло", "1.5", "л", "5w30", "м'який")
    ]


def test_match_exact_whole_tokens_in_a_row_without_lemmas():
    matcher = KeywordMatcher("ru")
    assert matcher.match_exact("крем-мыло 5 л", "Купить Крем мыло 5 л")
    assert not matcher.match_exact("сок", "высокого")
    assert not matcher.match_exact("щётка", "щётку")
    assert not matcher.match_exact("активная пена", "активная белая пена")
    assert not matcher.match_exact("", "текст")


def test_short_text_token_is_not_a_form_of_a_longer_keyword():
    morph = KeywordMatcher("ru").morph
    assert "ел" in morph.get_all_forms("есть")
    assert not morph.same_word("есть", "ел")


def test_form_of_the_keyword_with_another_lemma_is_the_same_word():
    morph = KeywordMatcher("ru").morph
    assert morph.get_lemma("зефира") != morph.get_lemma("зефир")
    assert morph.same_word("зефир", "зефира")


@pytest.mark.parametrize(
    ("h1", "keyword"),
    [("Активная пенал", "активная пена"), ("Губкин дом", "губка")],
)
def test_h1_exact_and_plural_need_whole_words(h1, keyword):
    result = validate_h1(h1, keyword, "ru")
    assert (result["passed"], result["form"]) == (False, None)


def test_exact_match_returns_the_keyword_as_written():
    assert KeywordMatcher("ru").find_in_text("крем-мыло", "Купить Крем-мыло") == (
        True,
        "крем-мыло",
    )


def test_keyword_of_function_words_only_is_not_counted():
    assert check_keyword_density("Крем на масле", "на", "ru")["exact_count"] == 0


def test_matched_form_keeps_function_words_of_the_text():
    matcher = KeywordMatcher("ru")
    assert matcher.find_in_text("крем с маслом", "Много крема на масле тут") == (
        True,
        "крема на масле",
    )


@pytest.mark.parametrize(
    ("lang", "keyword", "text", "count"),
    [
        ("ru", "50 г", "Расход 50 мл. Пачка 50 г.", 1),
        ("ru", "крем-мыло", "Крем-мыла много. Крем для рук и мыло.", 1),
        ("uk", "цукерки 1 кг", "Цукерки 1 шт. Цукерок 1 кг.", 1),
    ],
)
def test_density_counts_tokens_in_a_row(lang, keyword, text, count):
    assert check_keyword_density(text, keyword, lang)["exact_count"] == count


@pytest.mark.parametrize(
    ("lang", "keyword", "text"),
    [("ru", "конфеты 1 кг", LINKED_RU), ("uk", "цукерки 1 кг", LINKED_UK)],
)
def test_linked_text_gives_the_intro_result_of_the_plain_text(lang, keyword, text):
    label = text[text.index("[") + 1 : text.index("]")]
    plain = text[: text.index("[")] + label + text[text.index(")") + 1 :]
    linked = check_keyword_in_intro(_page(text), keyword, lang=lang)
    assert linked == check_keyword_in_intro(_page(plain), keyword, lang=lang)


def test_intro_limit_counts_the_visible_text_of_a_link():
    text = "Берите [сладости](https://shop.example/" + "a" * 150 + "/) и конфеты."
    result = check_keyword_in_intro(_page(text), "конфеты")
    assert (result["passed"], result["in_first_sentence"]) == (True, True)


def test_counts_keep_keyword_order():
    text = "Конфеты с игрушкой оптом. Игрушки с конфетами оптом."
    assert check_keyword_density(text, "игрушки с конфетами оптом", "ru")["exact_count"] == 1


TABLE_RU = "Сравнение:\n\n| {} | {} |\n| --- | --- |\n| Мармелад | Пакет |\n"
TABLE_UK = "Порівняння:\n\n| {} | {} |\n| --- | --- |\n| Мармелад | Пакет |\n"


@pytest.mark.parametrize("column", [1, 2])
@pytest.mark.parametrize(
    ("lang", "keyword", "table", "cell", "other"),
    [
        ("ru", "конфеты 1 кг", TABLE_RU, "Конфет 1 кг", "Коробка"),
        ("uk", "цукерки 1 кг", TABLE_UK, "Цукерок 1 кг", "Коробка"),
    ],
)
def test_keyword_in_a_table_cell(lang, keyword, table, cell, other, column):
    text = table.format(*((cell, other) if column == 1 else (other, cell)))
    density = check_keyword_density(text, keyword, lang)
    assert density["found"] is True
    assert check_keyword_coverage(text, [keyword], lang)["found"] == 1
    assert contains_keyword(text, keyword, lang)
    assert count_keyword_lemma_ngrams(text, keyword, lang) == 1
    assert (density["exact_count"], density["partial_count"]) == (0, 0)


def test_table_cells_stay_out_of_the_word_total():
    text = "Коробка конфет.\n\n" + TABLE_RU.format("Конфеты", "Вес")
    assert (
        check_keyword_density(text, "конфеты", "ru")["total_words"]
        == (analyze_text(text, lang="ru")["total_words"])
    )


@pytest.mark.parametrize("cells", [("Конфеты", "Вес", "Цена"), ("Вага", "Цукерки", "Ціна")])
def test_column_order_does_not_change_density(cells):
    lang = "ru" if "Вес" in cells else "uk"

    def analysis(order):
        row = f"| {' | '.join(order)} |\n"
        return analyze_text(
            "Коробка на вес.\n\n" + row + "| --- | --- | --- |\n" + row * 6, lang=lang
        )

    assert analysis(cells) == analysis(cells[::-1]) == analysis([cells[1], cells[0], cells[2]])


@pytest.mark.parametrize(
    ("lang", "keyword", "text"),
    [
        ("ru", "шоколадные конфеты", "Шоколадные конфеты в коробках."),
        ("uk", "шоколадні цукерки", "Шоколадні цукерки в коробках."),
    ],
)
def test_density_command_skips_front_matter(tmp_path, monkeypatch, capsys, lang, keyword, text):
    monkeypatch.setattr(density_module, "load_keywords_from_json", lambda slug, lang: [keyword])
    md = tmp_path / "page.md"
    md.write_text(f"\ufeff---\ntitle: {keyword}\n---\n{text}\n", encoding="utf-8")
    density_module.main([str(md), "--lang", lang, "--with-keywords", "konfety", "--json"])
    (checked,) = json.loads(capsys.readouterr().out)["keywords_check"]
    assert (checked["exact_count"], checked["total_words"]) == (1, 4)


@pytest.mark.parametrize(
    ("lang", "intro", "flavor"),
    [
        ("ru", "Выберите вкус и размер упаковки.", "Яблоко"),
        ("uk", "Оберіть смак і розмір пакування.", "Яблуко"),
    ],
)
def test_keyword_density_ignores_the_column_order(lang, intro, flavor):
    """In one order the neighbour cells read as the keyword, in the others they do not."""
    results = [
        check_keyword_density(
            f"# Мармелад 1 кг\n\n{intro}\n\n| {' | '.join(row)} |\n", "мармелад 1 кг", lang
        )
        for row in permutations(["Мармелад", "1 кг", flavor])
    ]
    assert [(r["exact_count"], r["partial_count"], r["exact_density"]) for r in results] == [
        (1, 3, 12.5)
    ] * 6
