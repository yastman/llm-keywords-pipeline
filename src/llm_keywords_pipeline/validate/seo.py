#!/usr/bin/env python3
"""
SEO Structure Check — проверка структурных SEO-требований

Проверяет:
1. Main keyword в первых 150 символах (INTRO)
2. Main keyword frequency (не больше 7 раз по тексту, spam >10)

Справочно: H2 с main keyword

Usage:
    uv run llm-keywords-check-seo <file.md> "<main_keyword>"

Exit codes:
    0 - PASS
    1 - WARN (продолжать)
    2 - FAIL (стоп)
"""

import re
import sys
from pathlib import Path

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.config import QUALITY_THRESHOLDS
from llm_keywords_pipeline.core.keywords import KeywordMatcher, keyword_matches_text
from llm_keywords_pipeline.core.project import exit_on_broken_project
from llm_keywords_pipeline.core.text import (
    extract_h2s,
    extract_intro,
    read_or_exit,
    read_page,
    strip_link_destinations,
)

# A decimal number or a word (apostrophes inside it included)
_WHOLE_TOKEN_RE = re.compile(r"\d+[.,]\d+|[^\W_]+(?:['’‘ʼ][^\W_]+)*")
# A dot between two digits (1.5) does not end a sentence
_SENTENCE_DOT_RE = re.compile(r"(?<!\d)\.|\.(?!\d)")


def _cut_at_token(text: str, limit: int) -> str:
    """The first limit characters without the word or number that crosses the limit."""
    for token in _WHOLE_TOKEN_RE.finditer(text):
        if token.start() < limit < token.end():
            return text[: token.start()]
    return text[:limit]


def detect_language(file_path: str) -> str:
    """
    Определяет язык по пути файла.

    Args:
        file_path: Путь к файлу

    Returns:
        'uk' если в пути есть сегмент uk/ (начало uk/categories/ или /uk/), иначе 'ru';
        shop-uk/categories/ — не сегмент uk/. Путь файла в папке магазина — от этой папки:
        uk/ выше неё ничего не значит
    """
    # Normalize path separators for consistent matching
    normalized = file_path.replace("\\", "/")
    path = Path(normalized).resolve()
    if path.is_relative_to(config.PROJECT_ROOT):
        normalized = f"/{path.relative_to(config.PROJECT_ROOT).as_posix()}"
    if normalized.startswith("uk/categories/") or "/uk/" in normalized:
        return "uk"
    return "ru"


def contains_keyword(text: str, keyword: str, lang: str = "ru") -> bool:
    """True, если keyword есть в тексте по правилу KeywordMatcher; пустой keyword не найден."""
    return keyword_matches_text(keyword, text, lang)


def count_keyword_lemma_ngrams(text: str, keyword: str, lang: str = "ru") -> int:
    """Вхождения подряд идущих токенов keyword в тексте (падежи допустимы)."""
    return KeywordMatcher(lang).count_in_row(keyword, text)


def check_keyword_in_intro(text: str, keyword: str, limit: int = 150, lang: str = "ru") -> dict:
    """
    Проверка 1: Main keyword в первых N символах вступления (extract_intro)

    Args:
        text: Полный текст
        keyword: Main keyword
        limit: Лимит символов для проверки (default 150)
        lang: 'ru' или 'uk' для лемматизации

    Returns:
        Dict с результатами
    """
    # Links go before the limit: a cut link has no closing bracket
    intro_text = _cut_at_token(strip_link_destinations(extract_intro(text)), limit)

    # Проверяем наличие keyword (с учётом падежей)
    found = contains_keyword(intro_text, keyword, lang)

    # Проверяем позицию (в первом предложении)
    first_sentence = _SENTENCE_DOT_RE.split(intro_text, maxsplit=1)[0]
    in_first_sentence = contains_keyword(first_sentence, keyword, lang)

    return {
        "passed": found,
        "in_first_sentence": in_first_sentence,
        "intro_preview": intro_text[:100] + "..." if len(intro_text) > 100 else intro_text,
        "keyword": keyword,
        "message": f"Keyword {'найден' if found else 'НЕ НАЙДЕН'} в INTRO"
        + (f" (в первом предложении: {'да' if in_first_sentence else 'нет'})" if found else ""),
    }


def check_keywords_in_h2(text: str, keyword: str, lang: str = "ru") -> dict:
    """
    Справочно: H2 заголовки с keyword

    H2 засчитывается, если keyword найден в нём по правилу KeywordMatcher (падежи допустимы, RU или UK).

    Args:
        text: Полный текст
        keyword: Main keyword
        lang: 'ru' или 'uk' для выбора стеммера

    Returns:
        Dict с результатами
    """
    # Находим все H2 (core.text)
    h2_matches = extract_h2s(text)

    h2_with_keyword = []
    h2_without_keyword = []

    for h2 in h2_matches:
        if contains_keyword(h2, keyword, lang):
            h2_with_keyword.append(h2)
        else:
            h2_without_keyword.append(h2)

    total_h2 = len(h2_matches)
    with_keyword = len(h2_with_keyword)

    return {
        "total_h2": total_h2,
        "with_keyword": with_keyword,
        "h2_list": h2_matches,
        "h2_with_keyword": h2_with_keyword,
        "h2_without_keyword": h2_without_keyword,
        "message": f"H2 с keywords: {with_keyword}/{total_h2}",
    }


def check_keyword_frequency(text: str, keyword: str, lang: str = "ru") -> dict:
    """
    Проверка 2: Частота main keyword (антиспам), только верхняя граница

    Args:
        text: Полный текст
        keyword: Main keyword
        lang: 'ru' или 'uk' для лемматизации

    Returns:
        Dict с результатами
    """
    count = count_keyword_lemma_ngrams(text, keyword, lang)

    max_freq = QUALITY_THRESHOLDS["keyword_freq_max"]
    spam_threshold = QUALITY_THRESHOLDS["keyword_freq_spam"]

    if count > spam_threshold:
        status = "SPAM"
        message = f"Keyword '{keyword}' встречается {count} раз (СПАМ! макс. {max_freq})"
    elif count > max_freq:
        status = "HIGH"
        message = f"Keyword '{keyword}' встречается {count} раз (многовато, макс. {max_freq})"
    else:
        status = "OK"
        message = f"Keyword '{keyword}' встречается {count} раз"

    return {
        "passed": status == "OK",
        "count": count,
        "max_freq": max_freq,
        "spam_threshold": spam_threshold,
        "status": status,
        "is_spam": status == "SPAM",
        "message": message,
    }


def check_seo_structure(file_path: str, keyword: str) -> tuple[str, dict]:
    """
    Полная проверка SEO-структуры

    Args:
        file_path: Путь к MD файлу
        keyword: Main keyword

    Returns:
        (status, results) где status = 'PASS'/'WARN'/'FAIL'
    """
    # Определяем язык по пути файла
    lang = detect_language(file_path)

    # Читаем файл
    text = read_or_exit(file_path, read_page)

    # Запускаем проверки
    intro_check = check_keyword_in_intro(text, keyword, lang=lang)
    h2_check = check_keywords_in_h2(text, keyword, lang)
    freq_check = check_keyword_frequency(text, keyword, lang)

    results = {"intro": intro_check, "h2": h2_check, "frequency": freq_check}

    # Определяем общий статус
    if freq_check["is_spam"]:
        status = "FAIL"  # Спам = блокер
    elif not intro_check["passed"]:
        status = "FAIL"  # Keyword не в INTRO = блокер
    elif not freq_check["passed"]:
        status = "WARN"  # HIGH = предупреждение
    else:
        status = "PASS"

    results["overall_status"] = status

    return status, results


def main(argv: list[str] | None = None, footer: bool = True) -> int:
    """CLI entry point (returns exit code); footer: print the overall verdict."""
    argv = sys.argv[1:] if argv is None else argv

    help_requested = "-h" in argv or "--help" in argv
    if help_requested or len(argv) != 2 or any(arg.startswith("-") for arg in argv):
        print('Usage: uv run llm-keywords-check-seo <file.md> "<main_keyword>"')
        print('Example: uv run llm-keywords-check-seo content.md "активная пена"')
        if help_requested:
            return 0
        print(f"❌ Нужны файл и ключ в кавычках, получено: {' '.join(argv) or 'ничего'}")
        return 2

    exit_on_broken_project()

    file_path = argv[0]
    keyword = argv[1]

    if not Path(file_path).exists():
        print(f"❌ File not found: {file_path}")
        return 2

    status, results = check_seo_structure(file_path, keyword)

    lang = detect_language(file_path)
    print(f"\n{'=' * 60}")
    print("SEO Structure Check")
    print(f"{'=' * 60}")
    print(f"File: {file_path}")
    print(f"Keyword: {keyword}")
    print(f"Language: {lang.upper()}")
    print(f"{'=' * 60}\n")

    # Вывод результатов
    print("1. KEYWORD В INTRO:")
    intro = results["intro"]
    icon = "✅" if intro["passed"] else "❌"
    print(f"   {icon} {intro['message']}")
    if intro["passed"] and intro["in_first_sentence"]:
        print("   ✅ В первом предложении: да")
    elif intro["passed"]:
        print("   ⚠️  В первом предложении: нет (лучше переместить)")
    print(f'   Preview: "{intro["intro_preview"]}"')

    print("\n2. KEYWORDS В H2 (справочно):")
    h2 = results["h2"]
    print(f"   {h2['message']}")
    if h2["h2_with_keyword"]:
        print(f"   С keyword: {h2['h2_with_keyword']}")
    if h2["h2_without_keyword"]:
        print(f"   Без keyword: {h2['h2_without_keyword']}")

    print("\n3. ЧАСТОТА KEYWORD:")
    freq = results["frequency"]
    if freq["status"] == "OK":
        icon = "✅"
    elif freq["status"] == "SPAM":
        icon = "❌"
    else:
        icon = "⚠️"
    print(f"   {icon} {freq['message']}")

    exit_code, verdict = {
        "PASS": (0, "✅ SEO STRUCTURE: PASS"),
        "WARN": (1, "⚠️  SEO STRUCTURE: WARNING"),
        "FAIL": (2, "❌ SEO STRUCTURE: FAIL"),
    }[status]
    if footer:
        print(f"\n{'=' * 60}\n{verdict}\n{'=' * 60}\n")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
