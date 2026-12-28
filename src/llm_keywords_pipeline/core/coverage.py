"""
Keyword normalization: compare and group keywords by one key.
"""

from __future__ import annotations

import unicodedata


def normalize_text(text: str) -> str:
    """
    Normalize text for NORM-matching:
    - casefold (unicode-aware lowercase)
    - NFKC normalization
    - Unify apostrophes: ʼ ' ʹ ′ ` ’ ‘ → '
    - ё → е (for RU)
    - Preserve hyphens and digits (for TOKENIZATION diagnostics)
    """
    text = text.casefold()
    text = unicodedata.normalize("NFKC", text)

    # Unify apostrophes
    for a in "ʼ'ʹ′`’‘":
        text = text.replace(a, "'")

    # ё → е
    text = text.replace("ё", "е")

    return text


def keyword_key(keyword: str) -> str:
    """Comparison key for a keyword: normalize_text plus collapsed whitespace.

    Use it only to compare or group keywords; write the original form out.
    """
    return " ".join(normalize_text(keyword).split())
