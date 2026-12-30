"""Without --lang a command takes the only language of [project] languages; --lang wins."""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from llm_keywords_pipeline.core.project import only_language
from tests.fixtures.real_data import SLUG, place_category

TEXT = f"uk/categories/{SLUG}/content/{SLUG}_uk.md"
OPENCART = '[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { ru = 3, uk = 1 }\n'
COMMANDS = {
    "check": ["cli", "check", SLUG],
    "sync": ["cli", "sync", "--apply"],
    "merge": ["cli", "merge"],
    "volumes": ["cli", "volumes"],
    "synonyms report": ["cli", "synonyms", "report"],
    "synonyms cleanup": ["cli", "synonyms", "cleanup"],
    "synonyms analyze": ["cli", "synonyms", "analyze"],
    "brief": ["cli", "brief", SLUG],
    "meta": ["cli", "meta", "--force"],
    "density": ["validate.density", TEXT, "--with-keywords", SLUG],
    "audit-water": ["audit.water", TEXT],
    "validate.content": ["validate.content", TEXT, "--with-analysis", SLUG],
    "generate.sql": ["generate.sql"],
}


def _data_root(root, languages, extra=""):
    shutil.rmtree(root, ignore_errors=True)
    for lang, keyword in {"ru": "активная пена", "uk": "активна піна"}.items():
        place_category(root, lang, SLUG)
        clean = root / ("uk" if lang == "uk" else "") / f"categories/{SLUG}/data/{SLUG}_clean.json"
        content = json.loads(clean.read_text(encoding="utf-8"))
        # Work for `synonyms`: letter case and word order
        content["keywords"]["primary"] += [
            {"keyword": word, "volume": 1}
            for word in (keyword.title(), " ".join(reversed(keyword.split())))
        ]
        clean.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
        data = root / "data"
        data.mkdir(exist_ok=True)
        (data / f"{lang}_semantics_master.csv").write_text(
            f"keyword,volume,category,type,use_in\n{keyword},7,{SLUG},keyword,\n", encoding="utf-8"
        )
        export = root / ("uk_key_all.csv" if lang == "uk" else "key_all.csv")
        export.write_text(f"Ключевое слово,Показов в месяц\n{keyword},999\n", encoding="utf-8")
    (data / "opencart_mapping.json").write_text(f'{{"slug_to_id": {{"{SLUG}": 7}}}}')
    (root / "project.toml").write_text(f"[project]\nlanguages = {languages}\n{OPENCART}{extra}")


def _files(root):
    return {
        path.relative_to(root).as_posix(): re.sub(
            r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?", "", path.read_text(encoding="utf-8")
        )
        for path in root.rglob("*")
        if path.is_file() and path.name != "project.toml"
    }


def _run(root, languages, command, *lang, extra=""):
    """Exit code, output and files of one run on a fresh data root at the same path."""
    _data_root(root, languages, extra)
    module, *args = command
    result = subprocess.run(
        [sys.executable, "-m", f"llm_keywords_pipeline.{module}", *args, *lang],
        cwd=root,
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        input="yes\n",
        capture_output=True,
        encoding="utf-8",
    )
    assert "Traceback" not in result.stderr, result.stderr
    return result.returncode, result.stdout, result.stderr, _files(root)


@pytest.mark.parametrize("name", COMMANDS)
def test_only_language_is_the_default_and_lang_wins(tmp_path, name):
    root, command = tmp_path / "root", COMMANDS[name]
    russian = _run(root, ["uk"], command, "--lang", "ru")
    ukrainian = _run(root, ["uk"], command, "--lang", "uk")

    assert russian != ukrainian
    assert _run(root, ["uk"], command) == ukrainian
    two = _run(root, ["ru", "uk"], command)
    if name == "check":
        assert (two[0], "required: --lang" in two[2]) == (2, True)
    else:
        assert two == russian


@pytest.mark.parametrize("name", ["synonyms report", "synonyms analyze", "synonyms cleanup"])
def test_synonyms_stops_on_a_broken_setting(tmp_path, name):
    """The default language of a broken project.toml is unknown."""
    root, broken = tmp_path / "root", '[blacklist]\ncities = "false"\n'
    _data_root(root, ["uk"])
    before = _files(root)

    code, out, _, files = _run(root, ["uk"], COMMANDS[name], extra=broken)

    assert files == before
    assert (code, "blacklist.cities must be true or false" in out) == (2, True)


@pytest.mark.parametrize(
    ("project", "lang"),
    [
        (None, None),
        ('[project]\nbrand = "SweetBox"\n', None),
        ('[project]\nlanguages = ["uk", "ru"]\n', None),
        ('[project]\nlanguages = ["ua"]\n', None),
        ('[project]\nlanguages = "uk"\n', None),
        ('[project]\nlanguages = ["ru"]\n', "ru"),
        ('[project]\nlanguages = ["uk"]\n', "uk"),
    ],
    ids=["no file", "no key", "two", "unknown", "broken", "ru", "uk"],
)
def test_only_language(data_root, project, lang):
    if project:
        (data_root / "project.toml").write_text(project, encoding="utf-8")

    assert only_language() == lang
