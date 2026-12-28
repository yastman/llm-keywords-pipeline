"""Integration tests for llm_keywords_pipeline.validate.seo module."""

import pytest

from llm_keywords_pipeline.validate.seo import check_seo_structure


class TestCheckSeoStructure:
    """Tests for check_seo_structure function."""

    def test_keyword_in_intro_passes(self, tmp_path):
        """Content with keyword in intro should pass intro check."""
        from llm_keywords_pipeline.validate.seo import check_seo_structure

        content_file = tmp_path / "test.md"
        content = """# Активная пена

Активная пена — это средство для бесконтактной мойки автомобиля.

## Как выбрать активную пену

Выбор зависит от типа загрязнений.

## Применение активной пены

Разведите концентрат согласно инструкции.
"""
        content_file.write_text(content, encoding="utf-8")

        # Returns tuple[str, dict] - (status, details)
        status, details = check_seo_structure(str(content_file), "активная пена")

        assert status in ["PASS", "WARN", "FAIL"]
        # details["intro"]["passed"] indicates keyword found
        assert details["intro"]["passed"]

    def test_keyword_missing_intro_fails(self, tmp_path):
        """Content without keyword in intro should fail intro check."""
        from llm_keywords_pipeline.validate.seo import check_seo_structure

        content_file = tmp_path / "test.md"
        content = """# Моющее средство

Это средство для бесконтактной мойки автомобиля.

## Как выбрать

Выбор зависит от типа.
"""
        content_file.write_text(content, encoding="utf-8")

        status, details = check_seo_structure(str(content_file), "активная пена")

        assert not details["intro"]["passed"]


class TestDetectLanguage:
    """Tests for detect_language function."""

    def test_ru_path(self):
        """Russian path should return 'ru'."""
        from llm_keywords_pipeline.validate.seo import detect_language

        assert detect_language("categories/test/content/test_ru.md") == "ru"

    def test_uk_path(self):
        """Ukrainian path should return 'uk'."""
        from llm_keywords_pipeline.validate.seo import detect_language

        assert detect_language("uk/categories/test/content/test_uk.md") == "uk"


OPENING = {
    "ru": ("активная пена", "Для мойки машины без контакта нужна\nактивная\nпена."),
    "uk": ("активна піна", "Для миття машини без контакту потрібна\nактивна\nпіна."),
}


@pytest.fixture
def check(tmp_path):
    def _check(lang, text):
        folder = tmp_path / lang
        folder.mkdir(exist_ok=True)
        md = folder / "page.md"
        md.write_text(text, encoding="utf-8")
        return check_seo_structure(str(md), OPENING[lang][0])

    return _check


def _page(keyword, opening):
    h2 = "".join(f"## {keyword} {n}\n\nТекст.\n\n" for n in (1, 2, 3))
    return f"# {keyword}\n\n{opening}\n\n{h2}"


@pytest.mark.parametrize("lang", ["ru", "uk"])
class TestOpening:
    def test_line_wraps_change_nothing(self, check, lang):
        keyword, opening = OPENING[lang]
        wrapped = check(lang, _page(keyword, opening))
        assert wrapped[1]["intro"]["passed"]
        assert wrapped == check(lang, _page(keyword, opening.replace("\n", " ")))

    def test_heading_is_not_the_opening(self, check, lang):
        status, details = check(lang, _page(OPENING[lang][0], ""))
        assert (status, details["intro"]["passed"]) == ("FAIL", False)
        assert details["intro"]["intro_preview"] == ""

    @pytest.mark.parametrize("prefix", ["", "\ufeff", "\n"])
    def test_front_matter_is_not_counted(self, check, lang, prefix):
        keyword, opening = OPENING[lang]
        text = _page(keyword, opening)
        header = f"{prefix}---\ntitle: {keyword}\n---\n"
        assert check(lang, header + text) == check(lang, text)
