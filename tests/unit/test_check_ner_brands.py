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
        "трудно|сложно|невозможно переоценить",
        "подводя итог|черту",
        "резюмируя",
        "исходя из вышеизложенного",
        "из всего вышесказанного",
        "нельзя не упомянуть|сказать",
        "стоит|важно|необходимо|следует подчеркнуть, что",
        "хочется отметить|подчеркнуть, что",
        "хотелось бы отметить|подчеркнуть, что",
        "реальность такова, что",
        "примечательно, что",
        "давайте рассмотрим|разберем|разберём|посмотрим|погрузимся|поговорим|обсудим",
        "в эпоху цифровизации|глобализации",
        "в эпоху цифровых|информационных технологий",
        "в быстро|динамично|стремительно меняющемся|развивающемся мире",
        "играет|играют важную|ключевую|решающую|значительную|огромную|большую роль",
        "открывает|открывают новые возможности|горизонты|перспективы",
        "на качественно новый уровень",
        "на сегодняшний день",
        "в связи с тем, что",
        "ввиду того, что",
        "в силу того, что",
        "вследствие того, что",
        "по причине того, что",
        "на ежедневной|регулярной|еженедельной|ежемесячной основе",
        "представляем вашему вниманию",
        "таким образом, можно сделать вывод",
        "таким образом, можно заключить|утверждать",
        "в целом, можно сказать",
        "вне всякого сомнения",
        "бесспорно",
        "откровенно|честно говоря",
        "одно можно сказать точно|наверняка",
        "краеугольный камень",
        "краеугольным камнем",
        "настоящий прорыв",
        "настоящим прорывом",
        "но и это не всё|все",
        "но и это ещё|еще не всё",
        "не проходите мимо",
        "как известно,",
    ],
    "uk": [
        "сьогодні як ніколи",
        "в|у сучасному суспільстві",
        "в|у цифрову епоху|еру|добу",
        "в|у світі, що стрімко|швидко розвивається|змінюється",
        "варто|слід|необхідно|важливо зауважити|відзначити|підкреслити|наголосити, що",
        "як відомо,",
        "відіграє|відіграють важливу|ключову|значну|провідну|центральну|велику роль",
        "відкриває|відкривають нові горизонти|можливості|перспективи",
        "підводячи підсумки",
        "підсумовуючи",
        "давайте подивимося|подивимось|зануримося|зануримось|почнемо|розглянемо",
        "почнемо з того, що",
        "ось що потрібно знати",
        "ось що вам потрібно знати",
        "на сьогоднішній день",
        "на даний момент",
        "в|у кінці кінців",
        "говорить|говорять сам|сама|саме|самі за себе",
        "справжній прорив",
        "справжнім проривом",
        "характеризується наявністю",
        "носить|носять характер",
        "з метою забезпечення",
        "шляхом проведення",
    ],
}

# One ordinary sentence next to each added pattern
ORDINARY_SENTENCES = {
    "ru": [
        "Трудно оценить оттенок по фото.",
        "Подводя стрелку, держите кисть под углом.",
        "В резюме теста указан срок высыхания.",
        "Исходя из площади, берите литр.",
        "Из всего набора нужен малый круг.",
        "Нельзя не закрывать крышку.",
        "Важно подчеркнуть глаза тонкой линией.",
        "Хочется отметить праздник дома.",
        "Реальность такова: краска темнеет.",
        "Примечательно выглядит матовый слой.",
        "Давайте краске высохнуть.",
        "Стиль сложился в эпоху барокко.",
        "Пятна видны в быстро меняющемся свете.",
        "Дети играют роль врача.",
        "Ключ открывает новые замки.",
        "Поставьте полку на новый уровень.",
        "Скидка действует на сегодняшний заказ.",
        "В связи с ремонтом склад закрыт.",
        "Паста на водной основе.",
        "Представляем новый вкус.",
        "Таким образом можно очистить и стекло.",
        "В целом можно взять и меньший круг.",
        "Вне сезона храните лодку в чехле.",
        "Бесспорное отличие в цвете.",
        "Честно говорим о составе.",
        "Одно можно взять на пробу.",
        "Отрежьте угольный край камня.",
        "Внутри настоящий шоколад.",
        "Но и это не всегда помогает.",
        "Не проходите круг дважды.",
        "Срок, как известно из этикетки, один год.",
    ],
    "uk": [
        "Сьогодні як завжди свіжа випічка.",
        "Меблі у сучасному дизайні.",
        "Вставте фото у цифрову рамку.",
        "Дитина вчиться у світі, що її оточує.",
        "Варто відзначити день народження тортом.",
        "Склад, як відомо з етикетки, простий.",
        "Дитина відіграє роль лікаря.",
        "Ключ відкриває нові замки.",
        "Підводячи стрілку, тримайте пензель під кутом.",
        "Підсумуйте бали після гри.",
        "Давайте дитині одну цукерку.",
        "Почнемо з того, щоб розтопити шоколад.",
        "Ось що потрібно для крему.",
        "Знижка діє на сьогоднішнє замовлення.",
        "Оберіть зручний момент.",
        "В кінці випікання вимкніть духовку.",
        "Лялька говорить сама.",
        "Усередині справжній шоколад.",
        "Сорт характеризується кислинкою.",
        "Лялька носить характерний капелюх.",
        "З метою економії беріть велику упаковку.",
        "Йдіть шляхом до парку.",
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
        for text in ("Подводя итоги, выбираем.", "Давайте разберёмся вместе."):
            assert len(check_blacklist(text)["ai_fluff"]) == 1

    @pytest.mark.parametrize(
        ("lang", "sentence"),
        [(lang, s) for lang, items in ORDINARY_SENTENCES.items() for s in items],
    )
    def test_similar_ordinary_sentence_is_not_found(self, lang, sentence):
        assert check_blacklist(sentence, lang)["ai_fluff"] == []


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
