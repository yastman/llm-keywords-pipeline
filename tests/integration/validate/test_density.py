"""Integration tests for llm_keywords_pipeline.validate.density module."""

from tests.fixtures.real_data import UK_FIXTURE_CONTENT


class TestCheckKeywordDensity:
    """Tests for check_keyword_density function."""

    def test_single_keyword_density(self):
        """Calculate density of a single keyword."""
        from llm_keywords_pipeline.validate.density import check_keyword_density

        text = "Активная пена для мойки. Активная пена эффективно удаляет грязь."
        result = check_keyword_density(text, "активная пена")

        assert result["keyword"] == "активная пена"
        assert (result["exact_count"], result["total_words"]) == (2, 9)
        assert (result["exact_density"], result["status"]) == (22.22, "OK")

    def test_keyword_not_found(self):
        """Keyword not in text should have zero density."""
        from llm_keywords_pipeline.validate.density import check_keyword_density

        text = "Текст без искомого ключевого слова."
        result = check_keyword_density(text, "активная пена")

        assert result["exact_count"] == 0
        assert result["exact_density"] == 0.0


class TestAnalyzeText:
    """Tests for analyze_text function."""

    def test_basic_analysis(self):
        """Analyze text and get word frequencies."""
        from llm_keywords_pipeline.validate.density import analyze_text

        text = """
        Активная пена для бесконтактной мойки автомобиля.
        Пена образует густую текстуру и эффективно удаляет грязь.
        Активная пена безопасна для лакокрасочного покрытия.
        Используйте пену для регулярной мойки кузова.
        """
        result = analyze_text(text, top_n=10)

        assert (result["total_words"], result["content_words"]) == (26, 22)
        assert len(result["word_frequencies"]) == 10
        assert result["word_frequencies"][0] == {
            "word": "пена",
            "count": 3,
            "density": 11.54,
            "status": "OK",
        }

    def test_stem_frequencies(self):
        """Stem-based analysis should group word forms."""
        from llm_keywords_pipeline.validate.density import analyze_text

        text = """
        Полировка кузова. Полировальная машинка для полировки.
        Полировочные пасты и круги под полировку.
        """
        result = analyze_text(text, top_n=10)

        [stem] = result["stem_frequencies"]
        assert (stem["stem"], stem["count"]) == ("полировк*", 3)
        assert stem["forms"] == "полировка, полировки, полировку"


class TestGetDensityStatus:
    """Tests for get_density_status function."""

    def test_ok_status(self):
        """Low density, or a high one within the 7 allowed uses, should return OK."""
        from llm_keywords_pipeline.validate.density import get_density_status

        assert get_density_status(10, 1000) == "OK"
        assert get_density_status(20, 1000) == "OK"
        assert get_density_status(7, 100) == "OK"

    def test_warning_status(self):
        """Medium density should return WARNING."""
        from llm_keywords_pipeline.validate.density import get_density_status

        assert get_density_status(26, 1000) == "WARNING"
        assert get_density_status(29, 1000) == "WARNING"

    def test_spam_status(self):
        """High density should return SPAM."""
        from llm_keywords_pipeline.validate.density import get_density_status

        assert get_density_status(31, 1000) == "SPAM"
        assert get_density_status(8, 100) == "SPAM"


class TestCalculateDensity:
    """Tests for calculate_density function."""

    def test_calculation(self):
        """Density = (count / total_words) * 100."""
        from llm_keywords_pipeline.validate.density import calculate_density

        # 10 occurrences in 100 words = 10%
        assert calculate_density(10, 100) == 10.0
        # 2 occurrences in 100 words = 2%
        assert calculate_density(2, 100) == 2.0

    def test_zero_words(self):
        """Zero total words should return 0."""
        from llm_keywords_pipeline.validate.density import calculate_density

        assert calculate_density(5, 0) == 0.0


class TestCountStemFrequencies:
    """Tests for count_stem_frequencies function."""

    def test_russian_stems(self):
        """Russian stems should be grouped (MIN_STEM_FREQUENCY=3)."""
        from llm_keywords_pipeline.validate.density import count_stem_frequencies

        # Need at least 3 words with same stem (declensions, not derivatives)
        words = [
            "машина",
            "машины",
            "машину",  # 3 declensions -> машин
            "полировка",
            "полировки",
            "полировку",  # 3 declensions -> полировк
        ]
        result = count_stem_frequencies(words, lang="ru")

        assert {k: (v["count"], v["forms"]) for k, v in result.items()} == {
            "машин": (3, {"машина", "машины", "машину"}),
            "полировк": (3, {"полировка", "полировки", "полировку"}),
        }

    def test_ukrainian_lang(self):
        """Ukrainian language should work (MIN_STEM_FREQUENCY=3)."""
        from llm_keywords_pipeline.validate.density import count_stem_frequencies

        # Need at least 3 words with same stem (declensions)
        words = [
            "машина",
            "машини",
            "машину",  # 3 declensions -> машин
            "полірування",
            "полірування",
            "полірування",  # repeat to reach threshold
        ]
        result = count_stem_frequencies(words, lang="uk")

        assert {k: v["count"] for k, v in result.items()} == {"машина": 3, "полірування": 3}

    def test_ukrainian_forms_grouped_by_lemma(self):
        """UK word forms of one lemma form one group (audit C4)."""
        from llm_keywords_pipeline.validate.density import count_stem_frequencies

        result = count_stem_frequencies(["піна", "піну", "піною"], lang="uk")

        assert {k: v["count"] for k, v in result.items()} == {"піна": 3}
        assert result["піна"]["forms"] == {"піна", "піну", "піною"}

    def test_ukrainian_water_forms_are_one_word_in_a_page(self):
        from llm_keywords_pipeline.validate.density import analyze_text

        result = analyze_text(UK_FIXTURE_CONTENT.read_text(encoding="utf-8"), lang="uk")

        assert result["total_words"] == 257
        water = [s for s in result["stem_frequencies"] if s["stem"] in ("вода*", "водити*")]
        assert [(s["stem"], s["count"], s["density"]) for s in water] == [("вода*", 7, 2.72)]


class TestSubstringAnalysisLang:
    """Car-care project.toml has only ru substrings: uk text gets none (audit C10)."""

    def test_uk_text_skips_russian_substrings(self, ultimate_root):
        from llm_keywords_pipeline.validate.density import analyze_text

        result = analyze_text("Активна піна для миття авто.", slug="aktivnaya-pena", lang="uk")

        assert result["substring_analysis"] is None

    def test_ru_text_keeps_substrings(self, ultimate_root):
        from llm_keywords_pipeline.validate.density import analyze_text

        result = analyze_text("Активная пена для мойки авто.", slug="aktivnaya-pena", lang="ru")

        assert result["substring_analysis"]["primary"]["пен"]["count"] == 1

    def test_uk_file_report_has_no_substring_line(self, tmp_path, capsys):
        from llm_keywords_pipeline.validate.density import main

        md = tmp_path / "aktivnaya-pena" / "content" / "aktivnaya-pena_uk.md"
        md.parent.mkdir(parents=True)
        md.write_text("Активна піна для миття авто.", encoding="utf-8")

        main([str(md), "--lang", "uk"])

        out = capsys.readouterr().out
        assert "Substring Analysis" not in out
        assert "'пен*'" not in out


def test_report_names_no_word_absent_from_the_page():
    """The advice once showed a car-battery stem to every shop."""
    from llm_keywords_pipeline.validate.density import analyze_text, format_report

    report = format_report(analyze_text("Шоколадные конфеты оптом. " * 8))

    assert "Рекомендации" in report
    assert "аккумулятор" not in report
