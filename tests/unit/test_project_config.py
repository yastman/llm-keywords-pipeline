"""Per-project config <data root>/project.toml (core.project) and the structure CSV path from it."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from llm_keywords_pipeline.core.project import (
    ProjectConfig,
    ProjectConfigError,
    load_project,
    required,
)

EXAMPLE = Path(__file__).parents[2] / "project.toml.example"


def test_missing_file_is_empty_config(tmp_path):
    assert load_project(tmp_path) == ProjectConfig()
    assert load_project(tmp_path).semantics_csv is None


def test_partial_file_fills_only_given_keys(tmp_path):
    (tmp_path / "project.toml").write_text(
        '[project]\nbrand = "SweetCo"\n\n[paths]\nsemantics_csv = "data/s.csv"\n',
        encoding="utf-8",
    )

    project = load_project(tmp_path)

    assert project.brand == "SweetCo"
    assert project.semantics_csv == "data/s.csv"
    assert project.site == ""
    assert project.languages == ()


def test_broken_file_names_the_file(tmp_path):
    path = tmp_path / "project.toml"
    path.write_text("[paths\nsemantics_csv = 1\n", encoding="utf-8")

    with pytest.raises(ProjectConfigError, match=str(path)):
        load_project(tmp_path)


def test_meta_required_phrases_per_language(tmp_path):
    (tmp_path / "project.toml").write_text(
        '[meta]\nrequired_phrases = { uk = ["опт\\\\b", "дистриб"], ru = [] }\n',
        encoding="utf-8",
    )

    project = load_project(tmp_path)

    assert project.required_phrases == {"uk": ("опт\\b", "дистриб"), "ru": ()}


def test_opencart_section(tmp_path):
    (tmp_path / "project.toml").write_text(
        '[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { uk = 1, ru = 3 }\n', encoding="utf-8"
    )

    project = load_project(tmp_path)

    assert (project.opencart_table_prefix, project.opencart_language_ids) == (
        "oc_",
        {"uk": 1, "ru": 3},
    )
    assert load_project(tmp_path / "none").opencart_table_prefix is None


def test_no_meta_section_requires_no_phrase(tmp_path):
    (tmp_path / "project.toml").write_text('[project]\nbrand = "X"\n', encoding="utf-8")

    assert load_project(tmp_path).required_phrases == {}


@pytest.mark.parametrize(
    "body",
    [
        "[project]\nbrand = 1\n",
        "[project]\nsite = []\n",
        '[project]\nlanguages = "uk"\n',
        "[project]\nlanguages = [1]\n",
        "[paths]\nsemantics_csv = 5\n",
        "[volumes]\nkeyword_column = 5\n",
        "[volumes]\nvolume_column = []\n",
        "project = 1\n",
        'meta = "x"\n',
        '[meta]\nrequired_phrases = ["опт"]\n',
        '[meta]\nrequired_phrases = { uk = "опт" }\n',
        "[meta]\nrequired_phrases = { uk = [1] }\n",
        '[meta]\nrequired_phrases = { uk = ["(опт"] }\n',
        'opencart = "oc_"\n',
        "[opencart]\ntable_prefix = 5\n",
        "[opencart]\nlanguage_ids = [1, 3]\n",
        '[opencart]\nlanguage_ids = { uk = "1" }\n',
        "[opencart]\nlanguage_ids = { uk = true }\n",
    ],
)
def test_wrong_type_names_the_file(tmp_path, body):
    path = tmp_path / "project.toml"
    path.write_text(body, encoding="utf-8")

    with pytest.raises(ProjectConfigError, match=str(path)):
        load_project(tmp_path)


def test_non_utf8_file_names_the_file(tmp_path):
    path = tmp_path / "project.toml"
    path.write_bytes('[project]\nbrand = "Бренд"\n'.encode("cp1251"))

    with pytest.raises(ProjectConfigError, match=str(path)):
        load_project(tmp_path)


def test_bom_is_skipped(tmp_path):
    (tmp_path / "project.toml").write_bytes(b"\xef\xbb\xbf" + b'[project]\nbrand = "SweetCo"\n')

    assert load_project(tmp_path).brand == "SweetCo"


@pytest.mark.parametrize(
    ("body", "name"),
    [
        ('[black_list]\nbrands = ["x"]\n', "black_list"),
        ('brand = "x"\n', "brand"),
        ('[blacklist]\nbrand = ["x"]\n', "blacklist.brand"),
        ('[project]\nlanguage = ["uk"]\n', "project.language"),
        ('[paths]\nsemantic_csv = "x"\n', "paths.semantic_csv"),
        ('[volumes]\nkeywords_column = "x"\n', "volumes.keywords_column"),
        ('[meta]\nrequired_phrase = { uk = ["x"] }\n', "meta.required_phrase"),
        ('[meta]\nrequired_phrases = { ua = ["x"] }\n', "meta.required_phrases.ua"),
        ('[meta]\nrecommended_phrases = { ua = ["x"] }\n', "meta.recommended_phrases.ua"),
        ('[meta]\ntitle_tail = { ua = "x" }\n', "meta.title_tail.ua"),
        ('[meta]\ndescription_template = { ua = "x" }\n', "meta.description_template.ua"),
        ('[slugs.ua]\n"x" = "y"\n', "slugs.ua"),
        ('[markers]\ncommercials = { uk = ["x"] }\n', "markers.commercials"),
        ('[markers]\ncommercial = { ua = ["x"] }\n', "markers.commercial.ua"),
        ("[density]\nsubstrings = {}\n", "density.substrings"),
        ("[density.category_substrings.ua]\nx = {}\n", "density.category_substrings.ua"),
        (
            '[density.category_substrings.ru]\nx = { primery = ["a"] }\n',
            "density.category_substrings.ru.x.primery",
        ),
        ("[structure]\nl2_forbiden = {}\n", "structure.l2_forbiden"),
        ("[content_standards]\nsafety = true\n", "safety"),
        ('[niche]\ntones = "x"\n', "niche.tones"),
        ('[opencart]\nprefix = "oc_"\n', "opencart.prefix"),
    ],
)
def test_unknown_key_is_named(tmp_path, body, name):
    (tmp_path / "project.toml").write_text(body, encoding="utf-8")

    with pytest.raises(ProjectConfigError) as exc:
        load_project(tmp_path)

    message = str(exc.value).removeprefix(str(tmp_path / "project.toml"))
    assert "unknown key" in message
    assert name in message


@pytest.mark.parametrize("languages", ['["ua"]', '["ru", "en"]', '["UK"]'])
def test_unknown_language_is_named(tmp_path, languages):
    (tmp_path / "project.toml").write_text(
        f"[project]\nlanguages = {languages}\n", encoding="utf-8"
    )

    with pytest.raises(ProjectConfigError, match="project.languages: unknown language"):
        load_project(tmp_path)


def test_every_key_of_the_example_is_known(tmp_path):
    (tmp_path / "project.toml").write_bytes(EXAMPLE.read_bytes())

    assert load_project(tmp_path).languages == ("uk", "ru")


def test_load_is_cached_per_root(tmp_path):
    assert load_project(tmp_path) is load_project(tmp_path)


def _python(root: Path, *args: str) -> str:
    """Stdout of a fresh process: core.config fixes the data root at import."""
    return subprocess.run(
        [sys.executable, *args],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout


PRINT_SEMANTICS_CSV = "from llm_keywords_pipeline.core import config; print(config.SEMANTICS_CSV)"


def test_unset_semantics_csv_is_none(tmp_path):
    assert _python(tmp_path, "-c", PRINT_SEMANTICS_CSV) == "None\n"


def test_required_unset_key_stops_naming_the_file_and_the_key(tmp_path):
    with pytest.raises(SystemExit) as exc:
        required(None, tmp_path, "[opencart] table_prefix")

    assert exc.value.code == (
        f"{tmp_path / 'project.toml'}: [opencart] table_prefix is not set; this command needs it"
    )


def test_brief_reads_semantics_csv_from_project_toml(tmp_path):
    csv_path = tmp_path.resolve() / "data" / "Структура.csv"
    csv_path.parent.mkdir()
    csv_path.write_text("L3: Карамель,,\nкарамель,,10\n", encoding="utf-8")
    (tmp_path / "project.toml").write_text(
        '[paths]\nsemantics_csv = "data/Структура.csv"\n', encoding="utf-8"
    )

    assert _python(tmp_path, "-c", PRINT_SEMANTICS_CSV) == f"{csv_path}\n"
    listed = _python(tmp_path, "-m", "llm_keywords_pipeline.analyze.category", "--list")
    assert "karamel" in listed
