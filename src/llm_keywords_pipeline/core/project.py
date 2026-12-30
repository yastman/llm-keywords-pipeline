"""Per-project config: <data root>/project.toml.

Client-specific rules live in this file, not in code. No file means an empty
config: no client rule applies; generic defaults stay in code.

Every key, the module that reads it and an example: project.toml.example.
"""

import re
import sys
import tomllib
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

PROJECT_FILE = "project.toml"
CONTENT_STANDARD_KEYS = ("safety_block", "howto_steps", "evergreen_math", "warnings")
DESCRIPTION_FIELDS = {"keyword": "", "name": "", "types": "", "brand": ""}
LANGUAGES = ("ru", "uk")
# Table ("" = the whole file) -> its keys. Tables not listed have free keys or their own check.
KNOWN_KEYS = {
    "": (
        *("project", "paths", "volumes", "meta", "slugs", "markers", "blacklist", "density"),
        *("structure", "content_standards", "niche", "opencart"),
        "synonyms",  # removed: load_project says so and goes on
    ),
    "project": ("brand", "site", "languages"),
    "paths": ("semantics_csv",),
    "volumes": ("keyword_column", "volume_column"),
    "meta": (
        *("required_phrases", "recommended_phrases", "title_tail", "description_template"),
        "type_skip_brands",
    ),
    "meta.required_phrases": LANGUAGES,
    "meta.recommended_phrases": LANGUAGES,
    "meta.title_tail": LANGUAGES,
    "meta.description_template": LANGUAGES,
    "slugs": LANGUAGES,
    "markers": ("commercial",),
    "markers.commercial": LANGUAGES,
    "blacklist": ("brands", "cities", "phrases_allow"),
    "density": ("category_substrings",),
    "density.category_substrings": LANGUAGES,
    "structure": ("l2_forbidden",),
    "niche": ("tone",),
    "opencart": ("table_prefix", "language_ids"),
}


class ProjectConfigError(ValueError):
    """project.toml exists but is broken."""


def required[T](value: T | None, root: Path, key: str) -> T:
    """Value of a key a command cannot run without; unset stops with a message naming it."""
    if value is None:
        raise SystemExit(f"{root / PROJECT_FILE}: {key} is not set; this command needs it")
    return value


@dataclass(frozen=True)
class ProjectConfig:
    brand: str = ""
    site: str = ""
    languages: tuple[str, ...] = ()
    # Structure CSV, relative to the data root; None = not set.
    semantics_csv: str | None = None
    # Columns of the volume export, RU and UK.
    keyword_column: str = "Ключевое слово"
    volume_column: str = "Показов в месяц"
    # Meta description regexes per language; a language not listed requires none.
    required_phrases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    recommended_phrases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    title_tail: dict[str, str] = field(default_factory=dict)
    description_template: dict[str, str] = field(default_factory=dict)
    slugs: dict[str, dict[str, str]] = field(default_factory=dict)
    commercial_markers: dict[str, tuple[str, ...]] = field(default_factory=dict)
    meta_type_skip_brands: tuple[str, ...] = ()
    blacklist_brands: tuple[str, ...] = ()
    blacklist_cities: bool = True
    phrases_allow: tuple[str, ...] = ()
    # lang -> slug -> (primary substrings, anti substrings)
    category_substrings: dict[str, dict[str, tuple[tuple[str, ...], tuple[str, ...]]]] = field(
        default_factory=dict
    )
    l2_forbidden: dict[str, tuple[str, ...]] = field(default_factory=dict)
    content_standards: dict[str, bool] = field(
        default_factory=lambda: dict.fromkeys(CONTENT_STANDARD_KEYS, False)
    )
    tone: str = ""
    # OpenCart: None / no entry = not set (generate.sql stops on it).
    opencart_table_prefix: str | None = None
    opencart_language_ids: dict[str, int] = field(default_factory=dict)


def _table(data: dict[str, Any], key: str, path: Path, where: str | None = None) -> dict[str, Any]:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ProjectConfigError(f"{path}: [{where or key}] must be a table")
    return value


def _str(table: dict[str, Any], key: str, where: str, path: Path) -> str | None:
    value = table.get(key)
    if value is not None and not isinstance(value, str):
        raise ProjectConfigError(f"{path}: {where}.{key} must be a string")
    return value


def _str_list(value: Any, where: str, path: Path) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ProjectConfigError(f"{path}: {where} must be a list of strings")
    return tuple(value)


def _str_map(value: Any, where: str, path: Path) -> dict[str, str]:
    if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
        raise ProjectConfigError(f"{path}: {where} must be a table of strings")
    return dict(value)


def _regexes(patterns: tuple[str, ...], where: str, path: Path) -> tuple[str, ...]:
    for pattern in patterns:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ProjectConfigError(f"{path}: {where}: bad regex {pattern!r}: {exc}") from exc
    return patterns


def _lang_lists(
    table: dict[str, Any], key: str, where: str, path: Path, regex: bool = False
) -> dict[str, tuple[str, ...]]:
    value = table.get(key, {})
    if not isinstance(value, dict):
        raise ProjectConfigError(f"{path}: {where}.{key} must be a table of languages")
    result = {}
    for lang, items in value.items():
        lang_where = f"{where}.{key}.{lang}"
        result[lang] = _str_list(items, lang_where, path)
        if regex:
            _regexes(result[lang], lang_where, path)
    return result


def _description_template(meta: dict[str, Any], path: Path) -> dict[str, str]:
    templates = _str_map(meta.get("description_template", {}), "meta.description_template", path)
    for lang, template in templates.items():
        try:
            template.format(**DESCRIPTION_FIELDS)
        except (KeyError, IndexError, ValueError) as exc:
            raise ProjectConfigError(
                f"{path}: meta.description_template.{lang}: bad template {template!r}: "
                f"placeholders are {{{'}, {'.join(DESCRIPTION_FIELDS)}}} ({exc!r})"
            ) from exc
    return templates


def _slugs(data: dict[str, Any], path: Path) -> dict[str, dict[str, str]]:
    slugs = _table(data, "slugs", path)
    return {lang: _str_map(names, f"slugs.{lang}", path) for lang, names in slugs.items()}


def _category_substrings(
    density: dict[str, Any], path: Path
) -> dict[str, dict[str, tuple[tuple[str, ...], tuple[str, ...]]]]:
    by_lang = _table(density, "category_substrings", path, "density.category_substrings")
    result = {}
    for lang, slugs in by_lang.items():
        where = f"density.category_substrings.{lang}"
        if not isinstance(slugs, dict):
            raise ProjectConfigError(f"{path}: [{where}] must be a table of slugs")
        result[lang] = {}
        for slug, entry in slugs.items():
            if not isinstance(entry, dict):
                raise ProjectConfigError(f"{path}: {where}.{slug} must be {{primary, anti}}")
            if unknown := sorted(entry.keys() - {"primary", "anti"}):
                raise ProjectConfigError(
                    f"{path}: unknown key {where}.{slug}.{unknown[0]}; known: primary, anti"
                )
            result[lang][slug] = (
                _str_list(entry.get("primary", []), f"{where}.{slug}.primary", path),
                _str_list(entry.get("anti", []), f"{where}.{slug}.anti", path),
            )
    return result


def _l2_forbidden(structure: dict[str, Any], path: Path) -> dict[str, tuple[str, ...]]:
    table = _table(structure, "l2_forbidden", path, "structure.l2_forbidden")
    return {
        slug: _regexes(
            _str_list(patterns, f"structure.l2_forbidden.{slug}", path),
            f"structure.l2_forbidden.{slug}",
            path,
        )
        for slug, patterns in table.items()
    }


def _content_standards(data: dict[str, Any], path: Path) -> dict[str, bool]:
    table = _table(data, "content_standards", path)
    unknown = set(table) - set(CONTENT_STANDARD_KEYS)
    if unknown:
        raise ProjectConfigError(
            f"{path}: [content_standards] unknown keys {sorted(unknown)}; "
            f"known: {', '.join(CONTENT_STANDARD_KEYS)}"
        )
    for key, value in table.items():
        if not isinstance(value, bool):
            raise ProjectConfigError(f"{path}: content_standards.{key} must be true or false")
    return {key: table.get(key, False) for key in CONTENT_STANDARD_KEYS}


def _language_ids(opencart: dict[str, Any], path: Path) -> dict[str, int]:
    value = opencart.get("language_ids", {})
    if not isinstance(value, dict) or not all(
        isinstance(v, int) and not isinstance(v, bool) for v in value.values()
    ):
        raise ProjectConfigError(f"{path}: opencart.language_ids must be a table of integers")
    return dict(value)


@cache
def load_project(root: Path) -> ProjectConfig:
    """Read <root>/project.toml once per root."""
    path = root / PROJECT_FILE
    if not path.is_file():
        return ProjectConfig()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as exc:
        raise ProjectConfigError(f"{path}: not UTF-8: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ProjectConfigError(f"{path}: invalid TOML: {exc}") from exc
    project = _table(data, "project", path)
    paths = _table(data, "paths", path)
    volumes = _table(data, "volumes", path)
    meta = _table(data, "meta", path)
    markers = _table(data, "markers", path)
    blacklist = _table(data, "blacklist", path)
    niche = _table(data, "niche", path)
    opencart = _table(data, "opencart", path)
    cities = blacklist.get("cities", True)
    if not isinstance(cities, bool):
        raise ProjectConfigError(f"{path}: blacklist.cities must be true or false")
    config = ProjectConfig(
        brand=_str(project, "brand", "project", path) or "",
        site=_str(project, "site", "project", path) or "",
        languages=_str_list(project.get("languages", []), "project.languages", path),
        semantics_csv=_str(paths, "semantics_csv", "paths", path),
        keyword_column=_str(volumes, "keyword_column", "volumes", path)
        or ProjectConfig.keyword_column,
        volume_column=_str(volumes, "volume_column", "volumes", path)
        or ProjectConfig.volume_column,
        required_phrases=_lang_lists(meta, "required_phrases", "meta", path, regex=True),
        recommended_phrases=_lang_lists(meta, "recommended_phrases", "meta", path, regex=True),
        title_tail=_str_map(meta.get("title_tail", {}), "meta.title_tail", path),
        description_template=_description_template(meta, path),
        slugs=_slugs(data, path),
        commercial_markers=_lang_lists(markers, "commercial", "markers", path),
        meta_type_skip_brands=tuple(
            b.lower()
            for b in _str_list(meta.get("type_skip_brands", []), "meta.type_skip_brands", path)
        ),
        blacklist_brands=tuple(
            b.lower() for b in _str_list(blacklist.get("brands", []), "blacklist.brands", path)
        ),
        blacklist_cities=cities,
        phrases_allow=tuple(
            p.lower()
            for p in _str_list(blacklist.get("phrases_allow", []), "blacklist.phrases_allow", path)
        ),
        category_substrings=_category_substrings(_table(data, "density", path), path),
        l2_forbidden=_l2_forbidden(_table(data, "structure", path), path),
        content_standards=_content_standards(data, path),
        tone=_str(niche, "tone", "niche", path) or "",
        opencart_table_prefix=_str(opencart, "table_prefix", "opencart", path),
        opencart_language_ids=_language_ids(opencart, path),
    )
    # After the types: every table on the way to a listed one is a table
    for where, known in KNOWN_KEYS.items():
        table = data
        for part in where.split(".") if where else ():
            table = table.get(part, {})
        if unknown := sorted(table.keys() - set(known)):
            name = f"{where}.{unknown[0]}" if where else unknown[0]
            raise ProjectConfigError(f"{path}: unknown key {name}; known: {', '.join(known)}")
    if unknown := sorted(set(config.languages) - set(LANGUAGES)):
        raise ProjectConfigError(
            f"{path}: project.languages: unknown language {unknown[0]!r}; "
            f"known: {', '.join(LANGUAGES)}"
        )
    if "synonyms" in data:
        print(
            f"⚠️  {path}: [synonyms] is not read any more, delete it: duplicate keywords are found "
            "by word forms, word order and prepositions; put any other variant into the "
            "synonyms list of _clean.json",
            file=sys.stderr,
        )
    return config


def get_project() -> ProjectConfig:
    """Config of the current data root (core.config.PROJECT_ROOT)."""
    from llm_keywords_pipeline.core.config import PROJECT_ROOT

    return load_project(PROJECT_ROOT)


def only_language() -> str | None:
    """The language of a one-language shop: the default of --lang; None = no such default.

    A broken project.toml gives None: the parser is built before a command reports that file.
    """
    try:
        languages = get_project().languages
    except ProjectConfigError:
        return None
    return languages[0] if languages in (("ru",), ("uk",)) else None


def exit_on_broken_project() -> None:
    """For a main(), after its --help: a broken project.toml is one line and exit 2."""
    try:
        get_project()
    except ProjectConfigError as exc:
        print(f"❌ {exc}")
        raise SystemExit(2) from exc
