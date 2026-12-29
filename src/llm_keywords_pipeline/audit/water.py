#!/usr/bin/env python3
"""
Stage 8.1: Water and Nausea Calculator using NATASHA

SEO 2025 v7.3 (Shop Mode - Buying Guides)

Рассчитывает метрики качества текста:
- Вода (%) = (стоп-слова / всего слов) × 100 × 2.4 | Target: 40-75%
  2.4 — калибровка под Адвего; с порогами сравнивается уже умноженное значение
- Классическая тошнота = √(частота самой частой леммы, кроме служебных слов) | Target: ≤3.5
  (BLOCKER >4.0)
- Академическая тошнота (доля топ-леммы) = (max_freq / total_significant) × 100,
  где total_significant — сумма частот значимых лемм (не стоп-слова, freq>1) | Target: 7-9.5%
  (выше — только WARNING: в коротком тексте доля высока и без переспама)
Пороги берутся из QUALITY_THRESHOLDS (core/config.py).

Usage:
    uv run llm-keywords-audit-water <file.md> [target_min] [target_max]

Exit code: 0 = PASS или WARNING; 1 = BLOCKER, файл не найден или пустые метрики.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from llm_keywords_pipeline.core.config import QUALITY_THRESHOLDS
from llm_keywords_pipeline.core.keywords import MorphAnalyzer
from llm_keywords_pipeline.core.project import exit_on_broken_project
from llm_keywords_pipeline.core.text import clean_markdown, get_stopwords, split_words

try:
    from natasha import Doc, MorphVocab, NewsEmbedding, NewsMorphTagger, Segmenter

    NATASHA_FULL = True
except ImportError:
    try:
        from natasha import Doc, MorphVocab, Segmenter

        NATASHA_FULL = False
    except ImportError as e:
        print(f"❌ Ошибка импорта: {e}")
        print("\nУстановите зависимости: uv sync")
        NATASHA_FULL = False

# Кэш для тяжёлых объектов Natasha
_NLP_CACHE: dict = {}


def _make_morph_vocab():
    """MorphVocab с явным путём к словарю.

    MorphVocab() ищет словарь pymorphy2 через pkg_resources, которого нет в setuptools>=81.
    """
    import pymorphy2_dicts_ru
    from natasha.morph.vocab import MorphForm, PymorphyAnalyzer

    vocab = MorphVocab.__new__(MorphVocab)
    PymorphyAnalyzer.__init__(vocab, path=pymorphy2_dicts_ru.get_path(), result_type=MorphForm)
    return vocab


def get_nlp_pipeline():
    """Singleton для NLP объектов Natasha."""
    if "initialized" not in _NLP_CACHE:
        _NLP_CACHE["segmenter"] = Segmenter()
        _NLP_CACHE["morph_vocab"] = _make_morph_vocab()
        if NATASHA_FULL:
            emb = NewsEmbedding()
            _NLP_CACHE["morph_tagger"] = NewsMorphTagger(emb)
        else:
            _NLP_CACHE["morph_tagger"] = None
        _NLP_CACHE["initialized"] = True
    return _NLP_CACHE


# Дополнительные стоп-слова (вода) из анализа Адвего
ADDITIONAL_STOP_WORDS = {
    "особенно",
    "актуально",
    "важно",
    "помнить",
    "подход",
    "снижает",
    "риск",
    "позволяет",
    "является",
    "данный",
    "следует",
    "необходимо",
    "можно",
    "нужно",
    "различный",
    "который",
    "такой",
    "этот",
    "свой",
    "весь",
    "один",
    "другой",
    "наш",
    "ваш",
    "тот",
    "сам",
    "мочь",
    "быть",
    "бути",
    "могти",
    "кожний",
    "сказать",
}


def calculate_metrics_from_text(text: str, lang: str = "ru") -> dict | None:
    """
    Рассчитывает метрики качества текста (вода, тошнота).

    Args:
        text: Markdown текст для анализа
        lang: 'ru' or 'uk' - язык для стоп-слов и лемматизации

    Returns:
        Dict с метриками или None, если в тексте нет кириллических слов
    """
    # Загрузить стоп-слова для нужного языка
    stopwords = set(get_stopwords(lang))
    stopwords.update(ADDITIONAL_STOP_WORDS)

    # Получаем кэшированные объекты NLP
    nlp = get_nlp_pipeline()
    segmenter = nlp["segmenter"]
    morph_vocab = nlp["morph_vocab"]
    morph_tagger = nlp["morph_tagger"]

    # Очистить от markdown
    clean_text = clean_markdown(text)

    if lang == "uk":
        # razdel (natasha Segmenter) рвёт слова с апострофом (п'ять → п ' ять),
        # а natasha-морфология — только русская: для uk свой split_words + pymorphy3 uk
        words = [w for w in split_words(clean_text) if re.match(r"[а-яёіїєґ]+", w.lower())]
        if not words:
            return None
        uk_morph = MorphAnalyzer("uk")
        lemmas = [uk_morph.get_lemma(w) for w in words]
    else:
        doc = Doc(clean_text)
        doc.segment(segmenter)

        # Применяем морфологический анализ (если доступен полный Natasha)
        if morph_tagger:
            doc.tag_morph(morph_tagger)

        if not doc.tokens:
            return None

        # Извлечь только кириллические слова
        cyrillic_tokens = [
            token
            for token in doc.tokens
            if re.match(r"[а-яёіїєґ]+", token.text.lower(), re.UNICODE)
        ]

        if not cyrillic_tokens:
            return None

        words = [token.text for token in cyrillic_tokens]

        # ЛЕММАТИЗАЦИЯ (natasha — русская морфология)
        lemmas = []
        for token in cyrillic_tokens:
            if morph_tagger and hasattr(token, "pos"):
                token.lemmatize(morph_vocab)
                if token.lemma:
                    lemmas.append(token.lemma)
                else:
                    lemmas.append(token.text.lower())
            else:
                parsed = morph_vocab(token.text.lower())
                if parsed:
                    lemmas.append(parsed[0].normal)
                else:
                    lemmas.append(token.text.lower())

    total_words = len(words)
    words_lower = [word.lower() for word in words]

    # 1. ВОДА: стоп-слова
    # Калибровочный коэффициент для соответствия Адвего (Natasha ~22% → Адвего ~52%)
    ADVEGO_MULTIPLIER = 2.4

    water_count = sum(1 for word in words_lower if word in stopwords)
    water_percent_raw = (water_count / total_words) * 100
    # Одно деление: raw * 2.4 даёт 39.99999999999999 вместо 40
    water_percent = water_count * (100 * ADVEGO_MULTIPLIER) / total_words

    # 3. КЛАССИЧЕСКАЯ ТОШНОТА
    lemma_counts = Counter(lemmas)
    # Форма проверяется отдельно: «є» → «бути», «його» → «йога»
    significant_lemma_counts = Counter(
        lemma
        for word, lemma in zip(words_lower, lemmas, strict=True)
        if word not in stopwords and lemma not in stopwords
    )

    if significant_lemma_counts:
        most_common_lemma, max_frequency = max(significant_lemma_counts.items(), key=lambda x: x[1])
    else:
        most_common_lemma, max_frequency = lemma_counts.most_common(1)[0]

    classic_nausea = math.sqrt(max_frequency)

    # 4. АКАДЕМИЧЕСКАЯ ТОШНОТА (доля топ-леммы среди повторяющихся значимых лемм)
    significant_lemmas = {
        lemma: count for lemma, count in significant_lemma_counts.items() if count > 1
    }

    if significant_lemmas:
        total_significant = sum(significant_lemmas.values())
        max_freq_significant = max(significant_lemmas.values())
        most_common_significant = max(
            significant_lemmas, key=lambda lemma: significant_lemmas[lemma]
        )
        academic_nausea = max_freq_significant / total_significant * 100
    else:
        total_significant = 0
        max_freq_significant = 0
        most_common_significant = None
        academic_nausea = 0.0

    # 5. ИНДЕКС ПОВТОРОВ ЛЕММ
    repeated_words_count = sum(count for count in lemma_counts.values() if count > 1)
    lemma_repetition_index = (repeated_words_count / total_words) * 100 if total_words > 0 else 0.0

    return {
        "total_words": total_words,
        "water_count": water_count,
        "water_percent_raw": water_percent_raw,
        "water_percent": water_percent,
        "classic_nausea": classic_nausea,
        "most_common_lemma": most_common_lemma,
        "max_frequency": max_frequency,
        "academic_nausea": academic_nausea,
        "most_common_significant": most_common_significant,
        "max_freq_significant": max_freq_significant,
        "total_significant": total_significant,
        "lemma_repetition_index": lemma_repetition_index,
        "repeated_words_count": repeated_words_count,
        "unique_lemmas": len(lemma_counts),
    }


def calculate_metrics(file_path: str | Path, lang: str = "ru") -> dict | None:
    """Calculate metrics from file."""
    with open(file_path, encoding="utf-8") as f:
        text = f.read()
    return calculate_metrics_from_text(text, lang)


def check_water(
    file_path: str | Path,
    target_min: float = QUALITY_THRESHOLDS["water_target_min"],
    target_max: float = QUALITY_THRESHOLDS["water_target_max"],
    lang: str = "ru",
) -> int:
    """Код выхода команды: 0 = PASS или WARNING, 1 = BLOCKER или пустые метрики."""
    return int(water_verdict(file_path, target_min, target_max, lang) == "FAIL")


def water_verdict(
    file_path: str | Path,
    target_min: float = QUALITY_THRESHOLDS["water_target_min"],
    target_max: float = QUALITY_THRESHOLDS["water_target_max"],
    lang: str = "ru",
) -> str:
    """
    Проверяет воду и тошноту по стандартам SEO 2025 v7.3.

    Returns:
        PASS, WARNING или FAIL (BLOCKER или пустые метрики)
    """
    print(f"📊 Анализ качества текста (NATASHA): {Path(file_path).name}\n")

    metrics = calculate_metrics(file_path, lang)

    if not metrics:
        print("❌ Текст не содержит кириллических слов")
        return "FAIL"

    # Вывод результатов
    print(f"Всего слов: {metrics['total_words']}")
    print(f"Уникальных лемм: {metrics['unique_lemmas']}")
    print()

    # 1. ВОДА
    print(f"💧 ВОДА (Адвего): {metrics['water_percent']:.1f}%")
    print(
        f"   Raw (Natasha): {metrics['water_percent_raw']:.1f}% × 2.4 = {metrics['water_percent']:.1f}%"
    )
    print(f"   Стоп-слова: {metrics['water_count']} из {metrics['total_words']}")
    print(f"   Цель: {target_min:g}-{target_max:g}%")

    verdict = "PASS"
    if target_min <= metrics["water_percent"] <= target_max:
        print("   ✅ PASS")
    elif metrics["water_percent"] > target_max:
        verdict = "WARNING"
        excess = metrics["water_percent"] - target_max
        print(f"   ⚠️ WARNING: Превышение на {excess:.1f}%")
    else:
        verdict = "WARNING"
        deficit = target_min - metrics["water_percent"]
        print(f"   ⚠️ WARNING: Ниже минимума на {deficit:.1f}%")

    print()

    # 2. КЛАССИЧЕСКАЯ ТОШНОТА
    print(f"🤢 КЛАССИЧЕСКАЯ ТОШНОТА: {metrics['classic_nausea']:.2f}")
    print(
        f"   Самое частое слово: '{metrics['most_common_lemma']}' ({metrics['max_frequency']} раз)"
    )
    classic_target = QUALITY_THRESHOLDS["nausea_classic_target"]
    classic_blocker = QUALITY_THRESHOLDS["nausea_classic_blocker"]
    print(f"   Цель: ≤{classic_target:g} (BLOCKER >{classic_blocker:g})")

    if metrics["classic_nausea"] <= classic_target:
        print("   ✅ PASS")
    elif metrics["classic_nausea"] <= classic_blocker:
        verdict = "WARNING"
        print(f"   ⚠️ WARNING: Превышение ({metrics['classic_nausea']:.2f} > {classic_target:g})")
    else:
        print(
            f"   ❌ BLOCKER: Критическое превышение ({metrics['classic_nausea']:.2f} > {classic_blocker:g})"
        )
        verdict = "FAIL"

    print()

    # 3. АКАДЕМИЧЕСКАЯ ТОШНОТА
    ACADEMIC_MIN = QUALITY_THRESHOLDS["nausea_academic_min"]
    ACADEMIC_MAX = QUALITY_THRESHOLDS["nausea_academic_max"]

    print(f"📚 АКАДЕМИЧЕСКАЯ ТОШНОТА (доля топ-леммы): {metrics['academic_nausea']:.1f}%")
    if metrics["most_common_significant"]:
        print(
            f"   Самое частое значимое слово: '{metrics['most_common_significant']}' ({metrics['max_freq_significant']} раз)"
        )
        print(f"   Значимых слов (без стоп-слов, freq>1): {metrics['total_significant']}")
    else:
        print("   Нет повторяющихся значимых слов")

    print(f"   Цель: {ACADEMIC_MIN:g}-{ACADEMIC_MAX:g}%")

    if ACADEMIC_MIN <= metrics["academic_nausea"] <= ACADEMIC_MAX:
        print("   ✅ PASS")
    elif metrics["academic_nausea"] < ACADEMIC_MIN:
        print(f'   🟦 INFO: Текст "сухой" ({metrics["academic_nausea"]:.1f}% < {ACADEMIC_MIN}%)')
    else:
        if verdict == "PASS":
            verdict = "WARNING"
        print(
            f"   ⚠️ WARNING: Начинается переспам ({metrics['academic_nausea']:.1f}% > {ACADEMIC_MAX}%)"
        )

    print()

    # 4. ИНДЕКС ПОВТОРОВ ЛЕММ
    print(f"🔁 ИНДЕКС ПОВТОРОВ ЛЕММ: {metrics['lemma_repetition_index']:.1f}%")
    print(f"   Повторяющиеся леммы: {metrics['repeated_words_count']} из {metrics['total_words']}")
    print("   (вспомогательная метрика)")

    print()
    print("ℹ️ Морфология: Natasha (ru), pymorphy3 (uk)")

    return verdict


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords-audit-water",
        description="Аудит водности и тошноты текста.",
    )
    parser.add_argument("file_path", help="Путь к .md файлу")
    water_min = QUALITY_THRESHOLDS["water_target_min"]
    water_max = QUALITY_THRESHOLDS["water_target_max"]
    parser.add_argument(
        "target_min",
        nargs="?",
        type=float,
        default=water_min,
        help=f"Мин. %% воды (default: {water_min:g})",
    )
    parser.add_argument(
        "target_max",
        nargs="?",
        type=float,
        default=water_max,
        help=f"Макс. %% воды (default: {water_max:g})",
    )
    parser.add_argument("--lang", choices=["ru", "uk"], default="ru", help="Язык (default: ru)")

    args = parser.parse_args(argv)
    exit_on_broken_project()

    if not Path(args.file_path).exists():
        print(f"❌ Файл не найден: {args.file_path}")
        return 1

    return check_water(args.file_path, args.target_min, args.target_max, args.lang)


if __name__ == "__main__":
    raise SystemExit(main())
