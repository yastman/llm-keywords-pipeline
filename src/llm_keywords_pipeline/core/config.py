#!/usr/bin/env python3
"""
config.py — Unified Configuration (SSOT)

Единый источник конфигурации для модулей проекта.
Заменяет разбросанные "магические числа" и дублирующиеся константы.

Version: v8.5 (Google 2025 Approach)
Updated: 2025-12-15
"""

import os
from pathlib import Path

from llm_keywords_pipeline.core.project import load_project, required

# =============================================================================
# Project Paths
# =============================================================================

# LLM_KEYWORDS_PROJECT_ROOT wins; otherwise walk up from this file.
_FILE_DIR = Path(__file__).parent.resolve()
_ENV_ROOT = os.environ.get("LLM_KEYWORDS_PROJECT_ROOT")
if _ENV_ROOT:
    PROJECT_ROOT = Path(_ENV_ROOT).resolve()
elif _FILE_DIR.name == "core" and _FILE_DIR.parent.name == "llm_keywords_pipeline":
    # src/llm_keywords_pipeline/core/ → go up 3 levels to project root
    # core → llm_keywords_pipeline → src → llm-keywords-pipeline (project root)
    PROJECT_ROOT = _FILE_DIR.parent.parent.parent
else:
    # Fallback for legacy direct execution.
    PROJECT_ROOT = _FILE_DIR.parent

CATEGORIES_DIR = PROJECT_ROOT / "categories"
UK_CATEGORIES_DIR = PROJECT_ROOT / "uk" / "categories"
DATA_DIR = PROJECT_ROOT / "data"
TASKS_DIR = DATA_DIR / "tasks"
# Structure CSV from [paths] semantics_csv of project.toml; None = not set.
SEMANTICS_CSV: Path | None


def __getattr__(name: str) -> Path | None:
    """SEMANTICS_CSV on first use: a broken project.toml must not fail the import of this module."""
    if name != "SEMANTICS_CSV":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    key = load_project(PROJECT_ROOT).semantics_csv
    return PROJECT_ROOT / key if key else None


def require_semantics_csv(path: Path | None) -> Path:
    """The structure CSV of a command that needs it; unset key stops naming it."""
    return required(path, PROJECT_ROOT, "[paths] semantics_csv")


# =============================================================================
# Quality Thresholds (SEO 2025 v8.5)
# =============================================================================

QUALITY_THRESHOLDS = {
    # Water (%): https://advego.com/text/seo/ gives 55-75% as normal
    "water_target_min": 40.0,
    "water_target_max": 75.0,
    # Classic Nausea (√freq)
    "nausea_classic_target": 3.5,
    "nausea_classic_blocker": 4.0,
    # Academic Nausea (%): top significant lemma frequency / sum of repeated
    # significant lemma frequencies x 100 (audit/water.py)
    "nausea_academic_min": 7.0,
    "nausea_academic_max": 9.5,
    # Meta tags (chars) - soft limits; the title counts with its " | {brand}" suffix
    "title_min": 30,
    "title_max": 60,
    "description_min": 100,
    "description_max": 160,
    # Main keyword frequency (occurrences in text): upper limits only
    "keyword_freq_max": 7,
    "keyword_freq_spam": 10,
    # Coverage (%) - adaptive by core keywords count
    "coverage_shallow": 70,  # ≤5 keywords
    "coverage_medium": 60,  # 6-15 keywords
    "coverage_deep": 50,  # 16+ keywords
    # Texts of two categories (%): shared three-word sequences, of the shorter text.
    # Measured: independent pages up to 3%, a page with only the name replaced from 86%
    "text_overlap_max": 50,
}

# =============================================================================
# Commercial Keywords (for coverage split)
# =============================================================================

COMMERCIAL_MODIFIERS: list[str] = [
    "купить",
    "цена",
    "заказать",
    "стоимость",
    "в наличии",
    "доставка",
    "недорого",
    "оптом",
    "магазин",
    "интернет-магазин",
]

# =============================================================================
# Blacklist Configuration
# =============================================================================

# AI-fluff phrases (regex, lowercase) that should trigger WARNING, by text language.
# UK is a direct translation of RU, except the phrases under a source name, taken from (both MIT):
# - avoid-ai-writing-russian: https://github.com/ormeilu/avoid-ai-writing-russian
#   commit a56fbfa462c7df71efa03abd1e0fabf390163d27
#   Copyright (c) 2026 Conor Bronsdon, Copyright (c) 2026 Ilya Lubenets
# - humanizer-ua: https://github.com/MADEVAL/humanizer-ua
#   commit 2daab95e3ee6d7a6cb8f42835af300ed84459d2e
#   Copyright (c) 2026 Yevhen Leonidov
# Only phrases with no fair use in a category text: "широкий спектр" (действия) or
# "на протязі" (a draught) stay out.
AI_FLUFF_PATTERNS: dict[str, list[str]] = {
    "ru": [
        r"в этой статье",
        r"давайте разберёмся",
        r"давайте разберемся",
        r"в данной статье",
        r"мы рассмотрим",
        r"вы узнаете",
        r"в заключение",
        r"подводя итоги",
        r"как было сказано выше",
        r"как мы уже говорили",
        r"не секрет, что",
        r"ни для кого не секрет",
        r"стоит отметить",
        r"важно отметить",
        r"следует отметить",
        r"необходимо отметить",
        r"нельзя не отметить",
        r"безусловно",
        r"несомненно",
        r"очевидно, что",
        # avoid-ai-writing-russian
        r"(?:трудно|сложно|невозможно) переоценить",
        r"подводя (?:итог\b|черту)",
        r"резюмируя",
        r"исходя из вышеизложенного",
        r"из всего вышесказанного",
        r"нельзя не (?:упомянуть|сказать)",
        r"(?:стоит|важно|необходимо|следует) подчеркнуть,? что",
        r"(?:хочется|хотелось бы) (?:отметить|подчеркнуть),? что",
        r"реальность такова,? что",
        r"примечательно,? что",
        r"давайте (?:рассмотрим|разбер[её]м\b|посмотрим|погрузимся|поговорим|обсудим)",
        r"в эпоху (?:цифровизации|цифровых технологий|информационных технологий|глобализации)",
        r"в (?:быстро|динамично|стремительно) (?:меняющемся|развивающемся) мире",
        r"игра(?:ет|ют) (?:важную|ключевую|решающую|значительную|огромную|большую) роль",
        r"открыва(?:ет|ют) новые (?:возможности|горизонты|перспективы)",
        r"на качественно новый уровень",
        r"на сегодняшний день",
        r"(?:в связи с тем|ввиду того|в силу того|вследствие того|по причине того),? что",
        r"на (?:ежедневной|регулярной|еженедельной|ежемесячной) основе",
        r"представляем вашему вниманию",
        r"таким образом,? можно (?:сделать вывод|заключить|утверждать)",
        r"в целом,? можно сказать",
        r"вне всякого сомнения",
        r"бесспорно\b",
        r"(?:откровенно|честно) говоря",
        r"одно можно сказать (?:точно|наверняка)",
        r"краеугольн(?:ый камень|ым камнем)",
        r"настоящ(?:ий|им) прорыв(?:ом)?",
        r"но и это (?:ещ[её] )?не вс[её]\b",
        r"не проходите мимо",
        r"как известно,",
    ],
    "uk": [
        r"[ву] цій статті",
        r"давайте розберемося",
        r"давайте розберемось",
        r"[ву] даній статті",
        r"ми розглянемо",
        r"ви дізнаєте(?:ся|сь)",
        r"на завершення",
        r"підбиваючи підсумки",
        r"як було сказано вище",
        r"як ми вже говорили",
        r"не секрет, що",
        r"ні для кого не секрет",
        r"варто зазначити",
        r"важливо зазначити",
        r"слід зазначити",
        r"необхідно зазначити",
        r"не можна не зазначити",
        r"безумовно",
        r"безсумнівно",
        r"очевидно, що",
        # humanizer-ua
        r"сьогодні як ніколи",
        r"[ву] сучасному суспільстві",
        r"[ву] цифрову (?:епоху|еру|добу)",
        r"[ву] світі,? що (?:стрімко|швидко) (?:розвивається|змінюється)",
        r"(?:варто|слід|необхідно|важливо) (?:зауважити|відзначити|підкреслити|наголосити),? що",
        r"як відомо,",
        r"відігра(?:є|ють) (?:важливу|ключову|значну|провідну|центральну|велику) роль",
        r"відкрива(?:є|ють) нові (?:горизонти|можливості|перспективи)",
        r"підводячи підсумки",
        r"підсумовуючи",
        r"давайте (?:подивимо(?:ся|сь)|зануримо(?:ся|сь)|почнемо|розглянемо)",
        r"почнемо з того,? що\b",
        r"ось що (?:вам )?потрібно знати",
        r"на сьогоднішній день",
        r"на даний момент",
        r"[ву] кінці кінців",
        r"говор(?:ить|ять) сам[аеі]? за себе",
        r"справжн(?:ій|ім) прорив(?:ом)?",
        r"характеризується наявністю",
        r"нос(?:ить|ять) характер\b",
        r"з метою забезпечення",
        r"шляхом проведення",
    ],
}

# Strict phrases (plain substrings, lowercase) that should trigger FAIL, by text language.
# [blacklist] phrases_allow of <data root>/project.toml drops a phrase from the check.
# UK is a direct translation of RU (both в/у forms and both apostrophes).
STRICT_BLACKLIST_PHRASES: dict[str, list[str]] = {
    "ru": [
        "в современном мире",
        "широкий ассортимент",
        "высокое качество по доступной цене",
        "является неотъемлемой частью",
    ],
    "uk": [
        "у сучасному світі",
        "в сучасному світі",
        "широкий асортимент",
        "висока якість за доступною ціною",
        "є невід'ємною частиною",
        "є невід’ємною частиною",
    ],
}

# Words that look like cities but are often false positives
FALSE_POSITIVE_CITIES: list[str] = [
    "ровно",  # наречие: "ровно столько"
    "суми",  # может быть опечатка "суммы"
    "сумах",  # UK "у сумах до 1000 грн" (суми/сума)
]

# =============================================================================
# Version Info
# =============================================================================

__version__ = "8.5.0"
__updated__ = "2025-12-15"


def get_adaptive_coverage_target(keywords_count: int) -> int:
    """Coverage target (%) for a number of core keywords; 0 when there are none."""
    if keywords_count == 0:
        return 0
    elif keywords_count <= 5:
        return int(QUALITY_THRESHOLDS["coverage_shallow"])
    elif keywords_count <= 15:
        return int(QUALITY_THRESHOLDS["coverage_medium"])
    else:
        return int(QUALITY_THRESHOLDS["coverage_deep"])


def get_data_path(slug: str, clean: bool = True, lang: str = "ru") -> Path:
    """Get path to keywords data file of the language."""
    categories = PROJECT_ROOT / "uk" / "categories" if lang == "uk" else CATEGORIES_DIR
    if clean:
        return categories / slug / "data" / f"{slug}_clean.json"
    return categories / slug / "data" / f"{slug}.json"
