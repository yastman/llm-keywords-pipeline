import json
import tempfile
from itertools import product
from pathlib import Path
from unittest.mock import patch

import pytest

from llm_keywords_pipeline.audit import ner_brands
from llm_keywords_pipeline.audit.ner_brands import (
    analyze_file,
    check_blacklist,
    clean_markdown,
    is_false_positive_location,
)
from llm_keywords_pipeline.core.project import ProjectConfig

# Phrases from the two MIT lists named in core/config.py, "a|b" for the variants of a word
ADDED_FLUFF = {
    "ru": [
        "резюмируя",
        "исходя из вышеизложенного",
        "из всего вышесказанного",
        "нельзя не сказать",
        "стоит|важно|необходимо|следует подчеркнуть, что",
        "хочется отметить|подчеркнуть, что",
        "хотелось бы отметить|подчеркнуть, что",
        "реальность такова, что",
        "примечательно, что",
        "давайте рассмотрим|разберем|разберём|посмотрим|погрузимся|поговорим",
        "открывает|открывают новые горизонты",
        "на качественно новый уровень",
        "представляем вашему вниманию",
        "таким образом, можно сделать вывод",
        "таким образом, можно заключить|утверждать",
        "в целом, можно сказать",
        "в целом можно сказать",
        "вне всякого сомнения",
        "бесспорно",
        "откровенно|честно говоря,",
        "одно можно сказать точно|наверняка",
        "но и это не всё:",
        "но и это не все.",
        "но и это ещё|еще не всё!",
        "как известно,",
    ],
    "uk": [
        "сьогодні як ніколи",
        "варто|слід|необхідно|важливо зауважити|відзначити|підкреслити|наголосити, що",
        "як відомо,",
        "відкриває|відкривають нові горизонти",
        "давайте подивимося|подивимось|зануримося|зануримось|почнемо|розглянемо",
        "в|у кінці кінців",
    ],
}

# Ordinary sentences that share words with the source lists
ORDINARY_SENTENCES = {
    "ru": [
        "В резюме теста указан срок высыхания.",
        "Исходя из площади, берите литр.",
        "Из всего набора нужен малый круг.",
        "Нельзя не закрывать крышку.",
        "Важно подчеркнуть глаза тонкой линией.",
        "Стоит подчеркнуть что-то одно.",
        "Если хочется отметить что-то особенное вдвоём, возьмите небольшую коробку трюфелей.",
        "Реальность такова: краска темнеет.",
        "Примечательно выглядит матовый слой.",
        "Давайте краске высохнуть.",
        "Ключ открывает новые замки.",
        "Поставьте полку на новый уровень.",
        "Представляем новый вкус.",
        "Таким образом можно заключить картину в рамку.",
        "В целом можно взять и меньший круг.",
        "Вне сезона храните лодку в чехле.",
        "Бесспорное отличие в цвете.",
        "Выбирайте марку, честно говорящую о составе.",
        "Одно можно взять на пробу.",
        "На полке три вида, но и это не все вкусы.",
        "Берите набор без орехов, так как известно, что они вызывают аллергию.",
        "Срок, как известно из этикетки, один год.",
        "При выборе конфет для подарка упаковка играет важную роль, а для выпечки важнее состав.",
    ],
    "uk": [
        "Сьогодні як завжди свіжа випічка.",
        "Варто відзначити день народження тортом.",
        "Варто підкреслити щось одне.",
        "Якщо важливо відзначити щось особисте, оберіть набір цукерок із листівкою для власного побажання.",
        "Склад, як відомо з етикетки, простий.",
        "Ключ відкриває нові замки.",
        "Давайте дитині одну цукерку.",
        "В кінці випікання вимкніть духовку.",
        "Для подарунка паковання відіграє важливу роль, а для випічки важливіший склад.",
    ],
}


def _variants(phrase: str) -> list[str]:
    """Each phrase of the "a|b c|d" notation; a comma after a group belongs to every variant."""
    words = []
    for word in phrase.split():
        comma = "," if word.endswith(",") else ""
        words.append([variant + comma for variant in word.removesuffix(",").split("|")])
    return [" ".join(combo) for combo in product(*words)]


class TestAddedFluff:
    @pytest.mark.parametrize(
        ("lang", "phrase"), [(lang, p) for lang, items in ADDED_FLUFF.items() for p in items]
    )
    def test_added_phrase_is_found_once(self, lang, phrase):
        for variant in _variants(phrase):
            results = check_blacklist(f"Первый абзац.\n\n{variant.capitalize()} текст.", lang)
            assert [item["entity"] for item in results["ai_fluff"]] == [variant]
            assert results["strict_phrases"] == []

    def test_phrase_of_an_older_pattern_is_counted_once(self):
        assert len(check_blacklist("Давайте разберёмся вместе.")["ai_fluff"]) == 1

    @pytest.mark.parametrize(
        ("lang", "sentence"),
        [(lang, s) for lang, items in ORDINARY_SENTENCES.items() for s in items],
    )
    def test_similar_ordinary_sentence_is_not_found(self, lang, sentence):
        assert check_blacklist(sentence, lang)["ai_fluff"] == []


@pytest.mark.parametrize(
    ("lang", "text", "found"),
    [
        ("ru", "Магазин с широким ассортиментом сладостей.", "широким ассортиментом"),
        ("ru", "Выбор из широкого\nассортимента.", "широкого ассортимента"),
        ("ru", "Какао являлось неотъемлемой частью меню.", "являлось неотъемлемой частью"),
        ("uk", "Крамниця з широким асортиментом.", "широким асортиментом"),
        ("uk", "Какао було невід’ємною частиною меню.", "було невід’ємною частиною"),
    ],
)
def test_strict_phrase_is_found_in_every_form(lang, text, found):
    assert [s["entity"] for s in check_blacklist(text, lang)["strict_phrases"]] == [found]


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ru", "Чем шире ассортимент, тем дольше выбор."),
        ("ru", "Широкий ассортиментный перечень."),
        ("uk", "Пошив сучасному світі не заважає."),
    ],
)
def test_words_like_a_strict_phrase_are_not_found(lang, text):
    assert check_blacklist(text, lang)["strict_phrases"] == []


def test_strict_phrase_is_found_as_written_without_morphology():
    class NoMorph:
        _morph = None

        def __init__(self, lang):
            pass

    ner_brands._strict_regex.cache_clear()
    try:
        with patch.object(ner_brands, "MorphAnalyzer", NoMorph):
            found = check_blacklist("Тут широкий ассортимент.")["strict_phrases"]
        assert [s["entity"] for s in found] == ["широкий ассортимент"]
    finally:
        ner_brands._strict_regex.cache_clear()


class TestCheckNerBrands:
    def test_is_false_positive_location(self):
        # "ровно" is in FALSE_POSITIVE_CITIES

        # 1. No preposition -> False Positive (True)
        assert is_false_positive_location("ровно", "отрезал ровно половину")
        assert is_false_positive_location("Ровно", "Лежит Ровно посередине")

        # 2. With preposition -> Real City (False)
        assert not is_false_positive_location("ровно", "поехал в ровно на машине")
        assert not is_false_positive_location("Ровно", "из Ровно привезли")
        assert not is_false_positive_location("ровно", "до ровно пять километров")

        # 3. "суми" (mistake for "суммы" or city)
        assert is_false_positive_location("суми", "большие суми денег")
        assert not is_false_positive_location("суми", "в суми отличная погода")

        # 4. Word NOT in false positive list -> Always Real City (False)
        assert not is_false_positive_location("киев", "просто киев стоит")

    def test_check_blacklist_brands(self):
        # Test detection of banned brands
        text = "Мы продаем технику Karcher и химию Grass для авто."
        project = ProjectConfig(blacklist_brands=("karcher", "grass"))
        with patch.object(ner_brands, "get_project", return_value=project):
            results = check_blacklist(text)

        brands_found = [item["entity"] for item in results["brands"]]
        assert "karcher" in brands_found
        assert "grass" in brands_found
        assert len(results["brands"]) == 2

    def test_check_blacklist_cities(self):
        # Test detection of banned cities
        text = "Доставка в Киев, Харьков и Одессу возможна."
        results = check_blacklist(text)

        cities_found = [item["entity"] for item in results["cities"]]
        assert "киев" in cities_found
        assert "харьков" in cities_found
        # "одесса" is not a substring of "одессу"; the lemma pass catches it
        assert "одесса" in cities_found

        # Let's test exact match
        text2 = "Город Одесса красивый."
        results2 = check_blacklist(text2)
        assert "одесса" in [item["entity"] for item in results2["cities"]]

    def test_city_parse_skips_language_without_morph(self):
        """A language whose analyzer has no `_morph` is skipped, not dereferenced."""
        from llm_keywords_pipeline.audit import ner_brands

        real = ner_brands.MorphAnalyzer

        class Stub:
            def __init__(self, lang):
                self._morph = None if lang == "uk" else real(lang)._morph

        ner_brands._city_parse.cache_clear()
        try:
            with patch.object(ner_brands, "MorphAnalyzer", Stub):
                assert ner_brands._city_parse("києві") is None
                assert ner_brands._city_parse("киеву")[0] == "киев"
        finally:
            ner_brands._city_parse.cache_clear()

    def test_check_blacklist_ai_fluff(self):
        # Test AI fluff detection
        text = "В заключение, стоит отметить, что этот товар уникален."
        results = check_blacklist(text)

        fluff_found = [item["entity"] for item in results["ai_fluff"]]
        # expected matches based on patterns
        # "в заключение"
        # "стоит отметить"

        assert any("в заключение" in f for f in fluff_found)
        assert any("стоит отметить" in f for f in fluff_found)

    def test_clean_markdown(self):
        md_text = """
# Header
Some [link](url) here.
**Bold** text.
---
Frontmatter
---
* List item
"""
        cleaned = clean_markdown(md_text)
        assert "# Header" not in cleaned  # Headers usually removed or hash removed
        assert "[link](url)" not in cleaned  # Links simplified
        assert "**Bold**" not in cleaned  # Formatting removed
        assert "Some link here" in cleaned
        assert "Bold text" in cleaned

    def test_analyze_file_safe_pass(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_file = Path(tmpdir) / "safe.md"
            temp_file.write_text(
                "Хороший текст про полировку автомобиля. Без брендов.", encoding="utf-8"
            )

            with patch("builtins.print"):
                exit_code = analyze_file(str(temp_file))

        assert exit_code == 0

    def test_analyze_file_warning(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_file = Path(tmpdir) / "warning.md"
            temp_file.write_text("Мы продаем Karcher в Киеве. В заключение...", encoding="utf-8")

            with patch("builtins.print"):
                exit_code = analyze_file(str(temp_file))

        assert exit_code == 1

    def test_check_blacklist_uk_lists(self):
        text = (
            "У цій статті ви дізнаєтеся, як мити авто. Варто зазначити: "
            "широкий асортимент є невід’ємною частиною магазину."
        )
        results = check_blacklist(text, "uk")

        fluff_found = [item["entity"] for item in results["ai_fluff"]]
        assert "у цій статті" in fluff_found
        assert "ви дізнаєтеся" in fluff_found
        assert "варто зазначити" in fluff_found
        strict_found = [item["entity"] for item in results["strict_phrases"]]
        assert strict_found == ["широкий асортимент", "є невід’ємною частиною"]

    def test_check_blacklist_ru_lists_unchanged(self):
        text = "В современном мире, стоит отметить, широкий ассортимент безусловно важен."
        results = check_blacklist(text)

        assert results == check_blacklist(text, "ru")
        assert [item["entity"] for item in results["ai_fluff"]] == ["стоит отметить", "безусловно"]
        assert [item["entity"] for item in results["strict_phrases"]] == [
            "в современном мире",
            "широкий ассортимент",
        ]
        # RU text is not checked against the UK lists.
        uk_results = check_blacklist(text, "uk")
        assert uk_results["ai_fluff"] == []
        assert uk_results["strict_phrases"] == []

    def test_analyze_file_uses_uk_lists_for_uk_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_file = Path(tmpdir) / "uk" / "categories" / "x" / "content.md"
            temp_file.parent.mkdir(parents=True)
            temp_file.write_text("Підбиваючи підсумки, засіб добре миє.", encoding="utf-8")

            with patch("builtins.print"):
                exit_code = analyze_file(str(temp_file))

        assert exit_code == 1

    def test_check_blacklist_uk_fluff_both_reflexive_forms(self):
        for text in ("Ви дізнаєтеся все.", "Ви дізнаєтесь все."):
            fluff_found = [item["entity"] for item in check_blacklist(text, "uk")["ai_fluff"]]
            assert fluff_found == [text.lower().removesuffix(" все.")]

    def _analyze_uk_strict_only(self, output_json: bool) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_file = Path(tmpdir) / "uk" / "categories" / "x" / "content.md"
            temp_file.parent.mkdir(parents=True)
            temp_file.write_text("Магазин пропонує широкий асортимент засобів.", encoding="utf-8")

            with patch("builtins.print") as mock_print:
                exit_code = analyze_file(str(temp_file), output_json=output_json)
        printed = "\n".join(str(c.args[0]) for c in mock_print.call_args_list if c.args)
        return exit_code, printed

    def test_analyze_file_uk_strict_only_json(self):
        exit_code, printed = self._analyze_uk_strict_only(output_json=True)

        summary = json.loads(printed)["summary"]
        assert exit_code == 1
        assert summary["strict_count"] == 1
        assert summary["total_issues"] == 1
        assert summary["status"] == "FAIL"

    def test_analyze_file_fluff_without_strict_is_warning(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_file = Path(tmpdir) / "ru.md"
            temp_file.write_text("В заключение, средство хорошо моет.", encoding="utf-8")

            with patch("builtins.print") as mock_print:
                exit_code = analyze_file(str(temp_file), output_json=True)
        summary = json.loads(mock_print.call_args.args[0])["summary"]

        assert exit_code == 1
        assert summary["strict_count"] == 0
        assert summary["status"] == "WARNING"

    def test_analyze_file_uk_strict_only_text(self):
        exit_code, printed = self._analyze_uk_strict_only(output_json=False)

        assert exit_code == 1
        assert "STRICT-ФРАЗЫ (1)" in printed
        assert '"широкий асортимент"' in printed
        assert "FAIL" in printed
        assert "PASS" not in printed
