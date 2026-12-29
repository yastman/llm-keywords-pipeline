"""Integration tests for llm_keywords_pipeline.validate.seo module."""

import pytest

from llm_keywords_pipeline.validate.seo import check_keyword_in_intro, check_seo_structure, main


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

        assert status == "PASS"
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

        assert status == "FAIL"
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

    @pytest.mark.parametrize(
        ("count", "status", "code"),
        [(7, "OK", 0), (8, "HIGH", 1), (10, "HIGH", 1), (11, "SPAM", 2)],
    )
    def test_high_frequency_is_a_warning(self, check, tmp_path, lang, count, status, code):
        keyword, opening = OPENING[lang]
        text = _page(keyword, opening) + f"{keyword.capitalize()}.\n\n" * (count - 5)
        frequency = check(lang, text)[1]["frequency"]
        assert (frequency["count"], frequency["status"]) == (count, status)
        assert frequency["passed"] is (code == 0)
        assert main([str(tmp_path / lang / "page.md"), keyword]) == code

    @pytest.mark.parametrize(("h1_with_keyword", "h2_with_keyword"), [(1, 1), (1, 0), (0, 1)])
    def test_no_minimum_of_repeats_or_h2(
        self, tmp_path, capsys, lang, h1_with_keyword, h2_with_keyword
    ):
        """95 words: the opening holds the keyword, H1 and the only H2 hold it or not."""
        keyword, opening = OPENING[lang]
        h2 = keyword if h2_with_keyword else "FAQ"
        h1 = keyword if h1_with_keyword else "Каталог"
        text = f"# {h1}\n\n{opening}\n\n## {h2}\n\n"
        text += "слово " * (95 - len(text.replace("#", "").split()))
        page = tmp_path / lang / "page.md"
        page.parent.mkdir()
        page.write_text(text, encoding="utf-8")

        assert main([str(page), keyword]) == 0

        out = capsys.readouterr().out
        assert "SEO STRUCTURE: PASS" in out
        assert f"встречается {1 + h1_with_keyword + h2_with_keyword} раз\n" in out
        assert f"H2 с keywords: {h2_with_keyword}/1\n" in out
        assert f"keyword: ['{h2}']" in out


@pytest.mark.parametrize(
    ("lang", "keyword", "before", "tail", "found"),
    [
        ("ru", "сок", 147, "соковыжималка", False),
        ("uk", "мед", 147, "медовик", False),
        ("ru", "сок", 147, "сок и лёд", True),
        ("uk", "мед", 147, "мед і лід", True),
        ("ru", "крем 1", 144, "крем 1.5 л", False),
        ("uk", "крем 1", 144, "крем 1,5 л", False),
        ("ru", "крем 1", 144, "крем 1. Вес", True),
        ("uk", "сім", 146, "сім'ї", False),
    ],
)
def test_the_150_character_cut_keeps_words_whole(lang, keyword, before, tail, found):
    text = f"# H1\n\n{'x' * (before - 1)} {tail}\n"
    assert check_keyword_in_intro(text, keyword, lang=lang)["passed"] is found


@pytest.mark.parametrize(
    ("lang", "keyword", "opening", "in_first"),
    [
        ("ru", "масло 1.5 л", "Масло 1.5 л в бутылке. Вес.", True),
        ("uk", "олія 1.5 л", "Олія 1.5 л у пляшці. Вага.", True),
        ("ru", "масло", "Вес 5. Масло в бутылке.", False),
        ("uk", "олія", "Вага 5. Олія у пляшці.", False),
        ("ru", "масло", "Новинка.5 л масла.", False),
    ],
)
def test_a_dot_inside_a_number_does_not_end_the_sentence(lang, keyword, opening, in_first):
    result = check_keyword_in_intro(f"# H1\n\n{opening}\n", keyword, lang=lang)
    assert (result["passed"], result["in_first_sentence"]) == (True, in_first)
