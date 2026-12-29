"""Integration tests for llm_keywords_pipeline.validate.content module."""

from pathlib import Path

import pytest


class TestCheckStructure:
    """Tests for check_structure function."""

    def test_valid_structure_passes(self, tmp_path: Path):
        """Content with H1, intro, and H2s should pass."""
        from llm_keywords_pipeline.validate.content import check_structure

        content = """# Активная пена для авто

Активная пена — это современное средство для бесконтактной мойки автомобиля.
Она эффективно удаляет грязь и дорожную пыль без механического воздействия.
Использование активной пены позволяет сократить время мойки и улучшить результат.

## Как выбрать активную пену

Выбор зависит от типа загрязнений и материала кузова.

## Применение

Разведите концентрат согласно инструкции.
"""
        result = check_structure(content)

        assert result["h1"]["passed"]
        assert result["h1"]["value"] == "Активная пена для авто"
        assert result["intro"]["passed"]
        assert result["h2_count"]["passed"]
        assert result["overall"] == "PASS"

    def test_missing_h1_fails(self, tmp_path: Path):
        """Content without H1 should fail."""
        from llm_keywords_pipeline.validate.content import check_structure

        content = """## Раздел без H1

Текст без заголовка первого уровня.
"""
        result = check_structure(content)

        assert not result["h1"]["passed"]
        assert result["overall"] == "FAIL"

    @pytest.mark.parametrize(
        ("opening", "words", "verdict"), [("Короткое intro.", 2, "PASS"), ("", 0, "FAIL")]
    )
    def test_only_an_empty_opening_fails(self, opening, words, verdict):
        from llm_keywords_pipeline.validate.content import check_structure

        result = check_structure(f"# Заголовок\n\n{opening}\n\n## Раздел\n")

        assert result["intro"] == {"passed": verdict == "PASS", "words": words}
        assert result["overall"] == verdict


class TestCheckPrimaryKeyword:
    """Tests for check_primary_keyword function."""

    def test_keyword_in_h1_and_intro(self):
        """Keyword found in both H1 and intro should pass."""
        from llm_keywords_pipeline.validate.content import check_primary_keyword

        content = """# Активная пена для авто

Активная пена — это современное средство для бесконтактной мойки.
Она эффективно удаляет грязь без механического воздействия.
Использование активной пены позволяет сократить время мойки.

## Как выбрать
"""
        result = check_primary_keyword(content, "активная пена")

        assert result["in_h1"]["passed"]
        assert result["in_intro"]["passed"]
        assert result["overall"] == "PASS"

    def test_frequency_status_has_only_an_upper_limit(self):
        """Frequency HIGH above keyword_freq_max 7, no LOW."""
        from llm_keywords_pipeline.validate.content import check_primary_keyword

        def status(n: int) -> str:
            text = "# Пена\n\n" + " ".join(["пена"] * (n - 1)) + " и всё.\n\n## Как выбрать\n"
            result = check_primary_keyword(text, "пена")
            assert result["frequency"]["count"] == n
            return result["frequency"]["status"]

        assert [status(n) for n in (1, 7, 8)] == ["OK", "OK", "HIGH"]

    def test_keyword_missing_fails(self):
        """Content without keyword should fail."""
        from llm_keywords_pipeline.validate.content import check_primary_keyword

        content = """# Моющее средство

Моющее средство для автомобиля. Удаляет грязь и пыль.
Использование позволяет сократить время мойки.

## Как выбрать
"""
        result = check_primary_keyword(content, "активная пена")

        assert not result["in_h1"]["passed"]
        assert result["overall"] == "FAIL"


class TestCheckKeywordCoverage:
    """Tests for check_keyword_coverage function."""

    def test_full_coverage(self):
        """All keywords found should result in high coverage."""
        from llm_keywords_pipeline.validate.content import check_keyword_coverage

        content = """
        Активная пена для мойки автомобиля. Бесконтактная мойка позволяет
        быстро очистить кузов. Автошампунь и пена работают вместе.
        """
        keywords = ["активная пена", "бесконтактная мойка", "автошампунь"]

        result = check_keyword_coverage(content, keywords)

        assert (result["found"], result["total"]) == (3, 3)
        assert result["coverage_percent"] == 100.0
        assert result["overall"] == "PASS"

    def test_low_coverage_warns(self):
        """One keyword of two is below the 70% target."""
        from llm_keywords_pipeline.validate.content import check_keyword_coverage

        result = check_keyword_coverage("Активная пена для авто.", ["активная пена", "автошампунь"])

        assert (result["found"], result["coverage_percent"], result["target"]) == (1, 50.0, 70)
        assert (result["passed"], result["overall"]) == (False, "WARNING")

    def test_no_keywords(self):
        """Empty keywords list should pass."""
        from llm_keywords_pipeline.validate.content import check_keyword_coverage

        result = check_keyword_coverage("Текст без ключей", [])

        assert result["passed"]
        assert result["total"] == 0


class TestValidateContent:
    """Tests for main validate_content function."""

    def test_valid_content_passes(self, tmp_path: Path):
        """Valid content should pass all checks."""
        from llm_keywords_pipeline.validate.content import validate_content

        content_file = tmp_path / "test.md"
        content = """# Активная пена для авто

Активная пена — это современное средство для бесконтактной мойки автомобиля.
Она эффективно удаляет грязь и дорожную пыль без механического воздействия.
Использование активной пены позволяет сократить время мойки и улучшить результат.
Активная пена безопасна для лакокрасочного покрытия.

## Как выбрать активную пену

1. Определите тип загрязнений
2. Выберите концентрацию
3. Проверьте совместимость

## Важно

Никогда не используйте пену на горячем кузове. Расход составляет 50 мл на 1 литр воды.
"""
        content_file.write_text(content, encoding="utf-8")

        result = validate_content(str(content_file), "активная пена", mode="seo")

        assert result["summary"] == {"overall": "PASS", "blockers": [], "warnings": []}

    def test_missing_file_returns_error(self, tmp_path: Path):
        """Non-existent file should return error."""
        from llm_keywords_pipeline.validate.content import validate_content

        result = validate_content("/nonexistent/file.md", "keyword")

        assert "error" in result

    def test_seo_mode_disables_quality(self, tmp_path: Path):
        """SEO mode should skip quality checks."""
        from llm_keywords_pipeline.validate.content import validate_content

        content_file = tmp_path / "test.md"
        content = """# Заголовок

Текст контента для проверки режима SEO валидации текста.
Текст должен быть достаточно длинным для прохождения проверок.
Добавляем больше текста чтобы было минимум тридцать слов.

## Раздел
"""
        content_file.write_text(content, encoding="utf-8")

        result = validate_content(str(content_file), "заголовок", mode="seo")

        assert result["checks"]["quality"]["overall"] == "SKIPPED"


class TestCheckContentStandards:
    """Tests for check_content_standards function."""

    def test_safety_block_detected(self):
        """Content with safety section should pass."""
        from llm_keywords_pipeline.validate.content import check_content_standards

        content = """# Заголовок

Intro текст.

## Важно

Не используйте на горячем кузове.

1. Шаг первый
2. Шаг второй

Расход: 50 мл на литр.
"""
        result = check_content_standards(content, lang="ru")

        assert result["safety_block"]
        assert result["howto_steps"]
        assert result["evergreen_math"]

    def test_uk_patterns(self):
        """Ukrainian patterns should be detected."""
        from llm_keywords_pipeline.validate.content import check_content_standards

        content = """# Заголовок

## Важливо

Ніколи не наносьте на гарячий кузов.

1. Крок перший
2. Крок другий

Витрата: 50 мл на літр.
"""
        result = check_content_standards(content, lang="uk")

        assert result["safety_block"]
        assert result["warnings_present"]
        assert result["evergreen_math"]

    @pytest.mark.parametrize(
        ("lang", "heading", "expected"),
        [
            ("ru", "Частые ошибки", True),
            ("uk", "Часті помилки", True),
            ("ru", "Частые вопросы", False),
            ("uk", "Часті запитання", False),
        ],
    )
    def test_frequent_mistakes_section_is_a_safety_block(self, lang, heading, expected):
        from llm_keywords_pipeline.validate.content import check_content_standards

        result = check_content_standards(f"# Заголовок\n\n## {heading}\n\nТекст.\n", lang=lang)

        assert result["safety_block"] is expected


class TestValidateContentUkBlacklist:
    """validate_content checks UK text against the UK blacklist lists."""

    BODY = "\n\nЗасіб для миття авто легко наноситься і швидко змивається водою.\n"

    def _run(self, tmp_path: Path, sentence: str, mode: str = "quality") -> dict:
        from llm_keywords_pipeline.validate.content import validate_content

        content_file = tmp_path / "uk.md"
        content_file.write_text(f"# Засіб для миття{self.BODY}{sentence}\n", encoding="utf-8")
        return validate_content(str(content_file), "засіб для миття", lang="uk", mode=mode)

    def test_uk_strict_phrase_fails(self, tmp_path: Path):
        for mode in ("quality", "seo"):
            result = self._run(tmp_path, "Магазин пропонує широкий асортимент засобів.", mode)
            assert result["checks"]["blacklist"]["overall"] == "FAIL"
            assert "blacklist" in result["summary"]["blockers"]

    def test_uk_fluff_warns(self, tmp_path: Path):
        result = self._run(tmp_path, "Підбиваючи підсумки, засіб добре миє.")
        assert result["checks"]["blacklist"]["overall"] == "WARNING"
        assert "blacklist" in result["summary"]["warnings"]
