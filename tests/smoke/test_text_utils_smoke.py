# tests/smoke/test_text_utils_smoke.py
"""Smoke tests for core.text on the hand-written category fixtures."""

import pytest

from llm_keywords_pipeline.core.text import (
    clean_markdown,
    count_words,
    extract_h1,
    extract_h2s,
    extract_intro,
    get_stopwords,
    tokenize,
)
from tests.fixtures.real_data import SLUG, fixture_file


class TestTextUtilsSmoke:
    """Smoke tests on whole category texts."""

    @pytest.fixture
    def real_ru_content(self):
        """The RU category text."""
        return fixture_file("ru", SLUG, "content").read_text(encoding="utf-8")

    @pytest.fixture
    def real_uk_content(self):
        """The UK category text."""
        return fixture_file("uk", SLUG, "content").read_text(encoding="utf-8")

    def test_clean_markdown_on_real_ru_content(self, real_ru_content):
        """The header and the heading marks go, the words stay."""
        result = clean_markdown(real_ru_content)

        assert result.startswith(
            "Активная пена для бесконтактной мойки Активная пена — это моющее средство"
        )
        assert "#" not in result
        assert "slug" not in result

    def test_clean_markdown_on_real_uk_content(self, real_uk_content):
        """The header and the heading marks go, the words stay."""
        result = clean_markdown(real_uk_content)

        assert result.startswith(
            "Активна піна для безконтактної мийки Активна піна — це мийний засіб"
        )
        assert "#" not in result
        assert "slug" not in result

    def test_extract_h1_on_real_content(self, real_ru_content):
        """extract_h1 finds the H1."""
        assert extract_h1(real_ru_content) == "Активная пена для бесконтактной мойки"

    def test_extract_h2s_on_real_content(self, real_ru_content):
        """extract_h2s finds every H2 in order."""
        assert extract_h2s(real_ru_content) == [
            "Как выбрать активную пену",
            "Как наносить",
            "Частые ошибки",
            "Уход после мойки",
        ]

    def test_extract_intro_on_real_content(self, real_ru_content):
        """The intro is the paragraph between the H1 and the first H2."""
        intro = extract_intro(real_ru_content)

        assert intro.startswith("Активная пена — это моющее средство")
        assert intro.endswith("а мойка занимает меньше времени.")

    def test_tokenize_ru_on_real_content(self, real_ru_content):
        """tokenize drops the RU stopwords and keeps the content words."""
        tokens = tokenize(clean_markdown(real_ru_content), lang="ru", remove_stopwords=True)

        assert len(tokens) == 189
        assert not {"и", "в"} & set(tokens)
        assert {"активная", "пена", "пеногенератор"} <= set(tokens)

    def test_tokenize_uk_on_real_content(self, real_uk_content):
        """tokenize drops the UK stopwords and keeps the content words."""
        tokens = tokenize(clean_markdown(real_uk_content), lang="uk", remove_stopwords=True)

        assert len(tokens) == 188
        assert not {"і", "та"} & set(tokens)
        assert {"активна", "піна", "піногенератор"} <= set(tokens)

    def test_count_words_on_real_content(self, real_ru_content):
        """count_words counts the words of the cleaned text."""
        assert count_words(clean_markdown(real_ru_content)) == 259

    def test_stopwords_ru_coverage(self):
        """RU stopwords set has adequate coverage."""
        stopwords = get_stopwords("ru")
        assert len(stopwords) >= 50
        # Common Russian stopwords
        assert "и" in stopwords
        assert "в" in stopwords
        assert "для" in stopwords

    def test_stopwords_uk_coverage(self):
        """UK stopwords set has adequate coverage."""
        stopwords = get_stopwords("uk")
        assert len(stopwords) >= 50
        # Common Ukrainian stopwords
        assert "і" in stopwords
        assert "та" in stopwords
        assert "для" in stopwords
