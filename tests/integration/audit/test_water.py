"""Tests for audit/water.py"""

import math

import pytest

from llm_keywords_pipeline.audit.water import calculate_metrics_from_text, check_water
from llm_keywords_pipeline.validate.content import check_quality
from tests.fixtures.real_data import UK_FIXTURE_CONTENT


class TestCalculateMetrics:
    """Tests for calculate_metrics_from_text function."""

    def test_returns_dict_with_required_keys(self):
        """Should return dict with all required metrics."""
        text = """
        Активная пена для бесконтактной мойки автомобиля.
        Создаёт густую плотную пену, которая эффективно удаляет грязь.
        Подходит для использования с пеногенератором или пенной насадкой.
        """
        result = calculate_metrics_from_text(text, lang="ru")

        assert result is not None
        assert (result["total_words"], result["water_count"]) == (22, 5)
        assert result["water_percent"] == pytest.approx(5 / 22 * 240)
        assert result["classic_nausea"] == math.sqrt(2)
        assert result["academic_nausea"] == 100.0

    def test_water_percent_is_positive(self):
        """Water percent should be positive for normal text."""
        text = "Активная пена для бесконтактной мойки автомобиля удаляет грязь"
        result = calculate_metrics_from_text(text, lang="ru")

        assert result is not None
        assert result["water_percent"] == 30.0  # 1 of 8 words x 2.4

    def test_repeats_of_a_word_are_one_lemma_in_any_context(self):
        text = "Пена пена пена для мойки пена автомобиля пена"
        result = calculate_metrics_from_text(text, lang="ru")

        assert result is not None
        assert (result["most_common_lemma"], result["max_frequency"]) == ("пена", 5)
        assert result["classic_nausea"] == math.sqrt(5)

    def test_empty_text_returns_none(self):
        """Empty text should return None."""
        result = calculate_metrics_from_text("", lang="ru")
        assert result is None

    def test_non_cyrillic_text_returns_none(self):
        """Non-cyrillic text should return None."""
        result = calculate_metrics_from_text("Hello world this is English text", lang="ru")
        assert result is None

    def test_uk_language_works(self):
        """Should work with Ukrainian text."""
        text = "Активна піна для безконтактної мийки автомобіля видаляє бруд"
        result = calculate_metrics_from_text(text, lang="uk")

        assert result is not None
        assert (result["total_words"], result["water_count"]) == (8, 1)

    def test_uk_forms_share_one_lemma(self):
        """UK forms піна/піну/піною must be lemmatized by Ukrainian morphology."""
        text = "Активна піна для мийки. Наносимо піну на кузов. Кузов покритий піною."
        result = calculate_metrics_from_text(text, lang="uk")

        assert result is not None
        assert result["most_common_lemma"] == "піна"
        assert result["max_frequency"] == 3


class TestWaterCalculation:
    """Tests for water percentage calculation."""

    def test_high_stopword_text_has_high_water(self):
        """Text with many stopwords should have high water percent."""
        # Text with many stopwords
        text = "Это и есть то что нужно и для мойки и для кузова"
        result = calculate_metrics_from_text(text, lang="ru")

        assert result is not None
        # All but "мойки" and "кузова"
        assert (result["water_count"], result["total_words"]) == (10, 12)
        assert result["water_percent"] == 200.0

    def test_ru_forms_of_stopwords_are_water(self):
        text = "Это и есть то что нужно для того чтобы было хорошо и правильно"
        result = calculate_metrics_from_text(text, lang="ru")

        assert result is not None
        # All but "хорошо" and "правильно"
        assert (result["water_count"], result["total_words"]) == (11, 13)

    def test_ru_form_with_a_lemma_of_its_own_is_water(self):
        """«данной» alone gets the lemma «дать», not «данный»."""
        result = calculate_metrics_from_text("в данной статье", lang="ru")

        assert result is not None
        assert (result["water_count"], result["total_words"]) == (2, 3)
        assert result["most_common_lemma"] == "статья"

    @pytest.mark.parametrize(
        ("lang", "word", "water"),
        [
            ("ru", "нужно", 1),
            ("ru", "нужный", 0),
            ("ru", "позволяют", 1),  # the list has only the form «позволяет»
            ("ru", "нем", 1),  # «нём» without ё; its own lemma is «немой»
            ("ru", "скольких", 1),  # «сколько» has no forms in the dictionary
            ("ru", "кожная", 0),  # not a form of the UK stop word «кожний»
            ("uk", "кожний", 1),
            ("uk", "буде", 1),
            ("uk", "будуть", 0),  # UK water is counted by form only
        ],
    )
    def test_water_of_one_word(self, lang, word, water):
        result = calculate_metrics_from_text(f"Карамель {word}", lang)

        assert result is not None
        assert result["water_count"] == water


class TestNauseaCalculation:
    """Tests for nausea calculation."""

    def test_repeated_word_increases_nausea(self):
        """Repeated word should increase classic nausea."""
        # Normal text
        text1 = "Активная пена для мойки автомобиля удаляет грязь эффективно"
        result1 = calculate_metrics_from_text(text1, lang="ru")

        # Text with repeated word
        text2 = "Пена пена пена пена пена пена пена пена пена для мойки"
        result2 = calculate_metrics_from_text(text2, lang="ru")

        assert result1 is not None
        assert result2 is not None
        assert result2["classic_nausea"] > result1["classic_nausea"]


class TestUkTokenisation:
    """UK text: whole apostrophe words, no RU-only natasha tools."""

    def test_uk_apostrophe_words_counted_whole(self):
        text = "П'ять пір’їн. М'ясо та сімʼя."
        result = calculate_metrics_from_text(text, lang="uk")

        assert result is not None
        assert result["total_words"] == 5
        assert result["most_common_lemma"] != "п"

    def test_uk_water_forms_are_one_word_in_a_page(self):
        result = calculate_metrics_from_text(
            UK_FIXTURE_CONTENT.read_text(encoding="utf-8"), lang="uk"
        )

        assert result is not None
        assert (result["most_common_lemma"], result["max_frequency"]) == ("вода", 7)

    def test_uk_runs_no_natasha_segmenter_or_tag_morph(self, monkeypatch):
        from llm_keywords_pipeline.audit import water

        def no_doc(*args, **kwargs):
            raise AssertionError("natasha Doc used for uk")

        monkeypatch.setattr(water, "Doc", no_doc)
        result = calculate_metrics_from_text("Активна піна для мийки", lang="uk")

        assert result is not None
        assert result["total_words"] == 4


def test_ru_metrics_unchanged():
    """RU result pinned to the value main produced before the UK tokenisation change."""
    text = (
        "Активная пена для бесконтактной мойки автомобиля. Пена эффективно удаляет грязь, "
        "а густая пена держится на кузове. Это и есть то, что нужно для мойки."
    )
    result = calculate_metrics_from_text(text, lang="ru")

    assert result is not None
    assert {k: result[k] for k in ("total_words", "water_count", "most_common_lemma")} == {
        "total_words": 24,
        "water_count": 10,
        "most_common_lemma": "пена",
    }
    assert result["max_frequency"] == 3
    assert result["total_significant"] == 5
    assert result["repeated_words_count"] == 7
    assert result["unique_lemmas"] == 20


def _fake_metrics(water_percent):
    return {
        "total_words": 100,
        "unique_lemmas": 60,
        "water_percent": water_percent,
        "water_percent_raw": water_percent / 2.4,
        "water_count": 25,
        "classic_nausea": 2.0,
        "most_common_lemma": "пена",
        "max_frequency": 4,
        "academic_nausea": 8.0,
        "most_common_significant": "пена",
        "max_freq_significant": 4,
        "total_significant": 50,
        "lemma_repetition_index": 10.0,
        "repeated_words_count": 10,
    }


def test_check_water_default_range_comes_from_config(monkeypatch, capsys):
    """Default water target is config 40-75: 72% passes, not a WARNING."""
    from llm_keywords_pipeline.audit import water

    monkeypatch.setattr(water, "calculate_metrics", lambda *a, **k: _fake_metrics(72.0))

    assert water.check_water("x.md") == 0
    out = capsys.readouterr().out
    assert "Цель: 40-75%" in out
    assert "Превышение на" not in out


def test_check_water_above_config_max_warns(monkeypatch, capsys):
    from llm_keywords_pipeline.audit import water

    monkeypatch.setattr(water, "calculate_metrics", lambda *a, **k: _fake_metrics(76.0))

    assert water.check_water("x.md") == 0
    assert "Превышение на 1.0%" in capsys.readouterr().out


def test_check_water_excess_single_warning_without_tier(monkeypatch, capsys):
    """Water above target_max: one WARNING message, no Tier wording (tiers are gone)."""
    from llm_keywords_pipeline.audit import water

    monkeypatch.setattr(water, "calculate_metrics", lambda *a, **k: _fake_metrics(78.0))

    assert water.check_water("x.md") == 0
    out = capsys.readouterr().out
    assert "   ⚠️ WARNING: Превышение на 3.0%\n" in out
    assert "Tier" not in out


def test_cli_accepts_float_water_bounds(monkeypatch, tmp_path):
    from llm_keywords_pipeline.audit import water

    md = tmp_path / "a.md"
    md.write_text("текст", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(
        water, "check_water", lambda p, lo, hi, lang: seen.update(lo=lo, hi=hi) or 0
    )

    assert water.main([str(md), "40", "62.5"]) == 0
    assert seen == {"lo": 40.0, "hi": 62.5}


@pytest.mark.parametrize(
    ("lang", "cells"), [("ru", ["это", "карамель", "и"]), ("uk", ["це", "карамель", "та"])]
)
def test_column_order_does_not_change_the_metrics(lang, cells):
    def metrics(order):
        rows = "\n".join(f"| {' | '.join(order)} |" for _ in range(6))
        return calculate_metrics_from_text(f"Карамель на вес для магазина\n\n{rows}\n", lang)

    assert metrics(cells) == metrics(cells[::-1]) == metrics([cells[1], cells[0], cells[2]])
    assert metrics(cells)["total_words"] == 5


@pytest.mark.parametrize(
    ("lang", "function_words"),
    [
        ("ru", "есть есть есть был были"),
        ("ru", "будут будут быть быть"),
        ("ru", "позволяют позволяют позволяют"),
        ("uk", "є є є був були"),
        ("uk", "будуть будуть бути бути"),
        ("uk", "може може можуть можуть"),
        ("uk", "його його його його"),
        ("uk", "кожного кожного кожному кожен"),
        ("uk", "й й й й"),
        ("uk", "зі зі щодо щодо щодо"),
        ("uk", "про про про лише лише лише"),
        ("uk", "ні ні ні же же же всі всі всі"),
    ],
)
def test_function_word_is_never_the_top_word(lang, function_words):
    """By form («його» has the lemma «йога») and by lemma («будуть» is «бути»)."""
    metrics = calculate_metrics_from_text(f"Карамель {function_words} карамель", lang)

    assert metrics["most_common_lemma"] == metrics["most_common_significant"] == "карамель"
    assert metrics["classic_nausea"] == math.sqrt(2)
    assert metrics["total_significant"] == 2


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ru", "Есть ли минимальный заказ? Есть коробки для витрины и подарков."),
        ("uk", "Чи є мінімальне замовлення? Є коробки для вітрини, були подарунки."),
    ],
)
def test_only_function_words_repeat(tmp_path, capsys, lang, text):
    md = tmp_path / "faq.md"
    md.write_text(text, encoding="utf-8")

    assert check_water(md, lang=lang) == 0
    assert "Нет повторяющихся значимых слов" in capsys.readouterr().out


# One function word in six: 1 / 6 × 2.4 is exactly 40%; one in seven is below the minimum
@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ru", "Скидка действует до суммы заказа 1000 грн"),
        ("uk", "Знижка діє до суми замовлення 1000 грн"),
    ],
)
@pytest.mark.parametrize(("extra", "warns"), [("", False), (" разом", True)])
def test_exactly_the_minimum_water_passes(tmp_path, capsys, lang, text, extra, warns):
    md = tmp_path / "page.md"
    md.write_text(text + extra, encoding="utf-8")

    check_water(md, lang=lang)

    assert ("Ниже минимума" in capsys.readouterr().out) is warns


SHORT_TEXT = {
    "ru": (
        "конфета",
        "коробка витрина магазин подарок начинка фабрика упаковка полка вкус орех сахар молоко "
        "фрукт",
        "и",
    ),
    "uk": (
        "цукерка",
        "коробка вітрина магазин подарунок начинка фабрика упаковка полиця смак горіх цукор "
        "молоко фрукт",
        "і",
    ),
}


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_four_uses_in_a_short_text_are_no_blocker(tmp_path, capsys, lang):
    main_word, others, filler = SHORT_TEXT[lang]
    words = [main_word] * 4 + others.split() * 2
    text = " ".join(words + [filler] * (146 - len(words)))
    metrics = calculate_metrics_from_text(text, lang)
    assert (metrics["total_words"], metrics["max_freq_significant"]) == (146, 4)
    assert round(metrics["academic_nausea"], 1) == 13.3
    md = tmp_path / "page.md"
    md.write_text(text, encoding="utf-8")

    assert check_water(md, lang=lang) == 0
    assert "WARNING: Начинается переспам (13.34% > 9.5%)" in capsys.readouterr().out


UNITS = "см мм м мл л г кг шт грн".split()


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize("unit", UNITS)
def test_unit_is_never_the_top_word(lang, unit):
    text = "Карамель коробка карамель коробка карамель" + f" 10 {unit}" * 9
    metrics = calculate_metrics_from_text(text, lang)

    assert metrics["most_common_lemma"] == metrics["most_common_significant"] == "карамель"
    assert (metrics["max_frequency"], metrics["total_significant"]) == (3, 5)
    assert metrics["total_words"] == 14


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize("unit", UNITS)
def test_text_of_sizes_only_has_no_top_word(tmp_path, capsys, lang, unit):
    md = tmp_path / "page.md"
    md.write_text(", ".join(f"{n} {unit}" for n in range(5, 90, 5)), encoding="utf-8")
    metrics = calculate_metrics_from_text(md.read_text(encoding="utf-8"), lang)

    assert (metrics["most_common_lemma"], metrics["max_frequency"]) == (None, 0)
    assert metrics["classic_nausea"] == metrics["academic_nausea"] == 0
    assert check_water(md, lang=lang) == 0
    out = capsys.readouterr().out
    assert "Нет значимых слов" in out
    assert '"сухой" (0.00% < 7.0%)' in out


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_function_word_next_to_sizes_is_no_top_word(lang):
    metrics = calculate_metrics_from_text("10 см на 15 см на 20 см", lang)
    assert (metrics["most_common_lemma"], metrics["max_frequency"]) == (None, 0)


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_function_words_alone_still_have_a_top_word(lang):
    metrics = calculate_metrics_from_text("на на для", lang)
    assert (metrics["most_common_lemma"], metrics["max_frequency"]) == ("на", 2)


# 9.502% and 6.999% rounded to a tenth equal the limit; 14% and 3.6% are exact
@pytest.mark.parametrize(
    ("top", "total", "message"),
    [
        (21, 221, "9.51% > 9.5%"),
        (350, 5001, "6.99% < 7.0%"),
        (7, 50, "14.00% > 9.5%"),
        (9, 250, "3.60% < 7.0%"),
    ],
)
def test_message_rounds_the_share_away_from_the_limit(monkeypatch, capsys, top, total, message):
    from llm_keywords_pipeline.audit import water

    metrics = _fake_metrics(50.0) | {
        "academic_nausea": top / total * 100,
        "max_freq_significant": top,
        "total_significant": total,
    }
    monkeypatch.setattr(water, "calculate_metrics", lambda *a, **k: metrics)

    assert water.check_water("x.md") == 0
    assert message in capsys.readouterr().out


# 45 function words of 144 are exactly 75%, 46 of 147 are 75.1%
@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize(
    ("function_words", "other_words", "status"), [(45, 99, "OK"), (46, 101, "WARNING")]
)
def test_water_maximum_is_75_and_only_warns(
    tmp_path, capsys, lang, function_words, other_words, status
):
    main_word, others, filler = SHORT_TEXT[lang]
    words = ([main_word, *others.split()] * 8)[:other_words]
    text = " ".join(words + [filler] * function_words)
    md = tmp_path / "page.md"
    md.write_text(text, encoding="utf-8")

    assert check_water(md, lang=lang) == 0
    assert ("Превышение на 0.1%" in capsys.readouterr().out) is (status == "WARNING")
    quality = check_quality(text, lang)
    assert (quality["water"]["status"], quality["overall"]) == (
        status,
        "PASS" if status == "OK" else "WARNING",
    )


@pytest.mark.parametrize(("lang", "word"), [("ru", "конфета"), ("uk", "цукерка")])
def test_classic_nausea_still_blocks(tmp_path, lang, word):
    md = tmp_path / "page.md"
    md.write_text(" ".join([word] * 17), encoding="utf-8")

    assert check_water(md, lang=lang) == 1
