# tests/unit/test_text_utils.py
"""Tests for core.text — SSOT for text processing."""

import pytest

from llm_keywords_pipeline.core.text import (
    clean_markdown,
    extract_intro,
    get_stopwords,
    strip_front_matter,
    tokenize,
)


def test_get_stopwords_ru_returns_frozenset():
    """get_stopwords('ru') returns frozenset with Russian stopwords."""
    from llm_keywords_pipeline.core.text import get_stopwords

    stopwords = get_stopwords("ru")
    assert isinstance(stopwords, frozenset)
    assert "и" in stopwords
    assert "в" in stopwords
    assert len(stopwords) >= 50


def test_get_stopwords_uk_returns_frozenset():
    """get_stopwords('uk') returns frozenset with Ukrainian stopwords."""
    from llm_keywords_pipeline.core.text import get_stopwords

    stopwords = get_stopwords("uk")
    assert isinstance(stopwords, frozenset)
    assert "і" in stopwords
    assert "та" in stopwords
    assert len(stopwords) >= 50


def test_clean_markdown_removes_yaml_front_matter():
    """clean_markdown removes YAML front matter."""
    from llm_keywords_pipeline.core.text import clean_markdown

    text = """---
title: Test
---

# Hello World
"""
    result = clean_markdown(text)
    assert "title" not in result
    assert "Hello World" in result


def test_clean_markdown_removes_headers_markup():
    """clean_markdown removes header markers but keeps text."""
    from llm_keywords_pipeline.core.text import clean_markdown

    text = "# Header 1\n## Header 2\nSome text"
    result = clean_markdown(text)
    assert "#" not in result
    assert "Header 1" in result
    assert "Header 2" in result


def test_clean_markdown_removes_bold_italic():
    """clean_markdown removes bold/italic markers."""
    from llm_keywords_pipeline.core.text import clean_markdown

    text = "**bold** and *italic* text"
    result = clean_markdown(text)
    assert "**" not in result
    assert "*" not in result
    assert "bold" in result
    assert "italic" in result


def test_clean_markdown_removes_links():
    """clean_markdown removes link syntax but keeps text."""
    from llm_keywords_pipeline.core.text import clean_markdown

    text = "Click [here](https://example.com) for more"
    result = clean_markdown(text)
    assert "[" not in result
    assert "](" not in result
    assert "here" in result


def test_extract_h1_returns_heading():
    """extract_h1 returns H1 text without markup."""
    from llm_keywords_pipeline.core.text import extract_h1

    text = "# Main Title\n\nSome content"
    result = extract_h1(text)
    assert result == "Main Title"


def test_extract_h1_returns_none_if_missing():
    """extract_h1 returns None if no H1."""
    from llm_keywords_pipeline.core.text import extract_h1

    text = "## Only H2\n\nSome content"
    result = extract_h1(text)
    assert result is None


def test_extract_h2s_returns_list():
    """extract_h2s returns list of H2 headings."""
    from llm_keywords_pipeline.core.text import extract_h2s

    text = "# Title\n## First\nText\n## Second\nMore text"
    result = extract_h2s(text)
    assert result == ["First", "Second"]


def test_extract_h2s_returns_empty_if_none():
    """extract_h2s returns empty list if no H2s."""
    from llm_keywords_pipeline.core.text import extract_h2s

    text = "# Title\nNo H2 here"
    result = extract_h2s(text)
    assert result == []


def test_extract_intro_returns_first_paragraph():
    """extract_intro returns first paragraph after H1."""
    from llm_keywords_pipeline.core.text import extract_intro

    text = "# Title\n\nThis is the intro paragraph.\n\n## Section"
    result = extract_intro(text)
    assert "This is the intro paragraph" in result


@pytest.mark.parametrize(
    ("h1", "words"),
    [
        ("Шоколадные конфеты", "Шоколадные конфеты на вес и в коробках для магазина"),
        ("Шоколадні цукерки", "Шоколадні цукерки на вагу та в коробках для магазину"),
    ],
)
class TestExtractIntro:
    """The opening: from H1 to the next heading, whatever the line wraps."""

    @pytest.mark.parametrize("separator", ["\n", "\r\n", "\n\n"])
    @pytest.mark.parametrize("level", ["#", "##", "###", "  ####"])
    def test_reads_to_the_next_heading(self, h1, words, separator, level):
        text = f"# {h1}\n\n{separator.join(words.split())}\n\n{level} Дальше\n\nХвост\n"
        assert extract_intro(text) == words

    @pytest.mark.parametrize("level", ["##", "###"])
    def test_heading_is_not_the_opening(self, h1, words, level):
        assert extract_intro(f"# {h1}\n\n{level} {h1}\n\n{words}\n") == ""

    def test_without_h1_starts_with_the_text(self, h1, words):
        assert extract_intro(f"{words}\n\n## {h1}\n\nХвост\n") == words
        assert extract_intro(f"## {h1}\n\n{words}\n") == ""

    def test_table_is_not_part_of_it(self, h1, words):
        table = f"| {h1} | Вес |\n| --- | --- |\n| Коробка | 1 кг |"
        assert extract_intro(f"# {h1}\n\n{words}\n\n{table}\n\n## Дальше\n") == words


TABLES = [
    "| {0} | {1} | {2} |\n| --- | :-: | --- |\n| {2} | {0} | {1} |",
    "{0} | {1} | {2}\n--- | --- | ---\n{2} | {0} | {1}",
    "{0} | {1} | {2}\r\n|---|---|---|\r\n{2} | {0} | {1}\r",
    "| {0} | {1} |",
]


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize(
    "cells",
    [
        ("карамель", "коробка", "вес"),
        ("вес", "карамель", "коробка"),
        ("цукерки", "пакунок", "вага"),
    ],
)
def test_whole_table_rows_are_dropped(table, cells):
    assert (
        clean_markdown(f"Текст до\n\n{table.format(*cells)}\n\nтекст після")
        == "Текст до текст після"
    )


@pytest.mark.parametrize("line", ["Опт | розница | доставка", "Опт | роздріб | доставка"])
def test_bars_of_an_ordinary_line_keep_the_text(line):
    assert clean_markdown(f"{line}\n\nТекст") == f"{line} Текст"


@pytest.mark.parametrize("prefix", ["", "\ufeff", "\n", "\ufeff\n\n"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize(
    ("title", "body"),
    [("Купить конфеты", "# Конфеты\n\nТекст\n"), ("Купити цукерки", "# Цукерки\n\nТекст\n")],
)
def test_front_matter_is_dropped(prefix, newline, title, body):
    header = f"{prefix}---\nslug: test\ntitle: {title}\n---\n"
    text = (header + body).replace("\n", newline)
    assert strip_front_matter(text) == body.replace("\n", newline)
    assert clean_markdown(text) == clean_markdown(body)


@pytest.mark.parametrize("title", ["Конфеты", "Цукерки"])
def test_text_between_two_rules_is_not_front_matter(title):
    text = f"---\n\n# {title}\n\nТекст\n\n---\n\nХвост\n"
    assert strip_front_matter(text) == text
    assert strip_front_matter("\ufeff" + text) == text


@pytest.mark.parametrize("apostrophe", "'’‘ʼ")
@pytest.mark.parametrize(("lang", "word"), [("uk", "м{}який"), ("ru", "д{}артаньян")])
def test_apostrophe_keeps_the_word_whole(apostrophe, lang, word):
    assert tokenize(word.format(apostrophe), lang=lang) == [word.format("'")]


def test_count_words_basic():
    """count_words returns word count."""
    from llm_keywords_pipeline.core.text import count_words

    assert count_words("one two three") == 3
    assert count_words("  spaces  around  ") == 2


def test_count_words_empty():
    """count_words returns 0 for empty text."""
    from llm_keywords_pipeline.core.text import count_words

    assert count_words("") == 0
    assert count_words("   ") == 0


def test_count_chars_no_spaces():
    """count_chars_no_spaces excludes whitespace."""
    from llm_keywords_pipeline.core.text import count_chars_no_spaces

    assert count_chars_no_spaces("hello world") == 10  # no space
    assert count_chars_no_spaces("a b c") == 3


def test_tokenize_basic():
    """tokenize splits text into lowercase words."""
    from llm_keywords_pipeline.core.text import tokenize

    result = tokenize("Hello World", lang="ru", remove_stopwords=False)
    assert result == ["hello", "world"]


def test_tokenize_removes_stopwords():
    """tokenize removes stopwords when requested."""
    from llm_keywords_pipeline.core.text import tokenize

    result = tokenize("это и то", lang="ru", remove_stopwords=True)
    # "это", "и", "то" are all stopwords
    assert result == []


def test_tokenize_keeps_content_words():
    """tokenize keeps content words after stopword removal."""
    from llm_keywords_pipeline.core.text import tokenize

    result = tokenize("купить активную пену для авто", lang="ru", remove_stopwords=True)
    assert "купить" in result
    assert "активную" in result
    assert "пену" in result
    # "для" should be removed as stopword
    assert "для" not in result


def test_tokenize_keeps_uk_apostrophe_words_whole():
    """UK words with ' ’ ʼ stay whole, the apostrophe normalised to '."""
    from llm_keywords_pipeline.core.text import tokenize

    result = tokenize("п'ять м’ясо пірʼя", lang="uk", remove_stopwords=False)
    assert result == ["п'ять", "м'ясо", "пір'я"]


def test_uk_function_words_are_stopwords():
    text = "Й зі про щодо лише ні же всі цукерки"

    assert tokenize(text, lang="uk") == ["цукерки"]
    assert get_stopwords("uk") >= {"й", "зі", "ні", "же"}


@pytest.mark.parametrize("space", [" ", "  ", "\t", ""])
def test_empty_heading_does_not_take_the_next_paragraph(space):
    from llm_keywords_pipeline.core.text import extract_h1, extract_h2s

    assert extract_h1(f"#{space}\n\nАбзац.\n") is None
    assert extract_h2s(f"##{space}\n\nАбзац.\n\n## Виды\n") == ["Виды"]
