#!/usr/bin/env python3
"""
core/seo.py - Unified SEO utilities for validation and fixing

RULES 2025 v8.0 (Google December 2025 Update — Adaptive Approach):

ПРИНЦИП: Depth over Length, Editorial Content, Intent Matching

НЕ используем жёсткие tier-based требования по объёму!
Вместо этого:
- Структура важнее объёма (H1, Intro, H2, FAQ)
- Качество (Water 40-75%, Nausea ≤3.5)
- Адаптивный coverage по количеству ключей
- LLM определяет длину по теме

Функции:
- parse_front_matter() - парсинг YAML + body
"""

import re
from typing import Any

import yaml

# Config imports
from llm_keywords_pipeline.core.config import COMMERCIAL_MODIFIERS
from llm_keywords_pipeline.core.project import get_project

# Commercial modifiers by language
# RU modifiers are imported from llm_keywords_pipeline.core.config.

COMMERCIAL_MODIFIERS_UK = [
    "купити",
    "ціна",
    "вартість",
    "замовити",
    "в наявності",
    "доставка",
    "недорого",
    "дешево",
    "інтернет-магазин",
    "магазин",
    "каталог",
]


# Category name -> slug: [slugs.<lang>] of <data root>/project.toml, else slugify().
def get_mappings_for_lang(lang: str = "ru") -> tuple[dict[str, str], dict[str, str]]:
    """Category name -> slug and slug -> name from [slugs.<lang>] of project.toml."""
    names = get_project().slugs.get(lang, {})
    return dict(names), {slug: name for name, slug in names.items()}


def slug_for(name: str, lang: str = "ru") -> str:
    """Slug of a category name: [slugs.<lang>] of project.toml, else slugify(name)."""
    return get_project().slugs.get(lang, {}).get(name) or slugify(name)


def get_commercial_modifiers(lang: str = "ru") -> list[str]:
    """Generic commercial words of lang plus [markers] commercial.<lang> of project.toml."""
    generic = COMMERCIAL_MODIFIERS_UK if lang == "uk" else COMMERCIAL_MODIFIERS
    extra = get_project().commercial_markers.get(lang, ())
    return generic + [m for m in extra if m not in generic]


# ============================================================================
# Transliteration for Dynamic Slug Generation
# ============================================================================

CYRILLIC_TO_LATIN = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
    # Ukrainian specific
    "і": "i",
    "ї": "yi",
    "є": "ye",
    "ґ": "g",
}


def slugify(text: str) -> str:
    """
    Convert text to URL-safe slug.

    Handles:
    - Cyrillic to Latin transliteration
    - Spaces to hyphens
    - Remove special characters
    - Lowercase

    Args:
        text: Input text (e.g., "Садовые качели")

    Returns:
        URL-safe slug (e.g., "sadovye-kacheli")

    Example:
        >>> slugify("Садовые качели")
        'sadovye-kacheli'
        >>> slugify("Чайные сервизы")
        'chaynye-servizy'
    """
    text = text.lower().strip()

    # Transliterate Cyrillic
    result = []
    for char in text:
        if char in CYRILLIC_TO_LATIN:
            result.append(CYRILLIC_TO_LATIN[char])
        elif char.isalnum() or char == " " or char == "-":
            result.append(char)
        else:
            result.append(" ")

    slug = "".join(result)

    # Replace spaces and multiple hyphens
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    slug = slug.strip("-")

    return slug


# ============================================================================
# YAML Front Matter Parsing
# ============================================================================


def parse_front_matter(content: str) -> tuple[dict[str, Any] | None, str, str]:
    """
    Парсинг Markdown с YAML front matter

    Args:
        content: полный MD файл

    Returns:
        (metadata_dict, yaml_text, body_text)
        - metadata_dict: распарсенный YAML (или None)
        - yaml_text: исходный YAML текст с разделителями "---"
        - body_text: MD контент без front matter
    """
    # Regex с поддержкой \r\n и пробелов после ---
    yaml_pattern = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n(.*)", re.DOTALL | re.MULTILINE)

    match = yaml_pattern.match(content)

    if match:
        yaml_str = match.group(1)
        body_text = match.group(2)

        try:
            metadata = yaml.safe_load(yaml_str)
        except yaml.YAMLError:
            metadata = None

        # Сохраняем исходный YAML блок для обратной сборки
        yaml_text = f"---\n{yaml_str}\n---\n"

        return metadata, yaml_text, body_text
    else:
        # Нет front matter
        return None, "", content


# ============================================================================
# Version
# ============================================================================

__version__ = "4.0.0"
__author__ = "llm-keywords-pipeline contributors"
__updated__ = "2025-12-13"
__seo_standard__ = "v8.0 (Google 2025 — Adaptive Approach, Depth over Length)"
