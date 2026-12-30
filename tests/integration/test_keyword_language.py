"""The keyword commands work on the files of one language: --lang ru|uk, default ru with no project.toml."""

import json
import os
import subprocess
import sys

import pytest

SLUG = "tsukerky"
MASTER = "keyword,volume,category,type,use_in\n"
EXPORT = "Ключевое слово,Показов в месяц\n"
SEMANTICS = "sync.semantics"
MERGE = "sync.merge_master"
VOLUME = "sync.update_volume"
SYNONYMS = "core.synonyms"
DUPLICATES = "analyze.duplicates"
WORDS = {"ru": "конфеты", "uk": "цукерки"}
MASTER_VOLUME = {"ru": 70, "uk": 71}


def _run(root, module, *args, stdin=""):
    result = subprocess.run(
        [sys.executable, "-m", f"llm_keywords_pipeline.{module}", *args],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _files(root):
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        for p in root.rglob("*")
        if p.is_file()
    }


def _clean(lang):
    return f"{'uk/' if lang == 'uk' else ''}categories/{SLUG}/data/{SLUG}_clean.json"


@pytest.fixture
def both(tmp_path):
    """Data root with both languages; every command has something to change in each."""
    for lang, word in WORDS.items():
        entries = [
            {"keyword": f"{word} оптом", "volume": 5},
            {"keyword": f"оптом {word}", "volume": 1},
            {"keyword": f"{word} Оптом", "volume": None},
        ]
        data = {"id": SLUG, "name": word, "keywords": {"primary": entries}}
        _write(tmp_path / _clean(lang), json.dumps(data, ensure_ascii=False))
        _write(
            tmp_path / "data" / f"{lang}_semantics_master.csv",
            f"{MASTER}{word} оптом,{MASTER_VOLUME[lang]},{SLUG},keyword,\n",
        )
    _write(tmp_path / "key_all.csv", f"{EXPORT}конфеты оптом,80\nцукерки оптом,81\n")
    _write(tmp_path / "uk_key_all.csv", f"{EXPORT}конфеты оптом,90\nцукерки оптом,91\n")
    return tmp_path


@pytest.mark.parametrize("args", [[], ["--lang", "ru"], ["--lang", "uk"]], ids=["none", "ru", "uk"])
@pytest.mark.parametrize(
    ("command", "stdin", "changed", "text"),
    [
        ([SEMANTICS, "--apply"], "", "{clean}", '"volume": {master_volume}'),
        ([MERGE], "", "data/{lang}_semantics_master.csv", "{word} оптом,5,"),
        ([VOLUME], "", "{clean}", '"volume": {volume}'),
        ([SYNONYMS, "report"], "", "{report}", "**Drop**: `оптом {word}`"),
        ([SYNONYMS, "analyze"], "", "{report}", "**Drop**: `оптом {word}`"),
        ([SYNONYMS, "cleanup"], "yes\n", "{clean}", "{word} оптом"),
    ],
    ids=["semantics", "merge", "volume", "report", "analyze", "cleanup"],
)
def test_command_changes_only_the_file_of_its_language(both, args, command, stdin, changed, text):
    lang = args[-1] if args else "ru"
    names = {
        "lang": lang,
        "word": WORDS[lang],
        "clean": _clean(lang),
        "master_volume": MASTER_VOLUME[lang],
        "volume": {"ru": 80, "uk": 91}[lang],
        "report": f"data/tasks/{'uk_' if lang == 'uk' else ''}synonym_cleanup_report.md",
    }
    before = _files(both)

    _run(both, *command, *args, stdin=stdin)

    after = _files(both)
    path = changed.format(**names)
    assert [name for name in after if after[name] != before.get(name)] == [path]
    assert text.format(**names) in after[path]


@pytest.mark.parametrize("args", [[], ["--lang", "ru"], ["--lang", "uk"]], ids=["none", "ru", "uk"])
def test_duplicates_reads_its_language_and_an_empty_volume(both, args):
    word = WORDS[args[-1] if args else "ru"]

    out = _run(both, DUPLICATES, *args)

    assert f"### {word} (`{SLUG}`)" in out
    assert f"Оставить в keywords: `{word} оптом`" in out
    assert f"Перенести в synonyms: `{word} Оптом`" in out


def test_explicit_paths_win_over_lang(both):
    before = _files(both)
    _write(both / "other.csv", f"{MASTER}халва,3,halva,keyword,\n")

    _run(
        both,
        SEMANTICS,
        *("--lang", "uk", "--apply"),
        *("--csv", str(both / "other.csv"), "--categories-dir", str(both / "other")),
    )
    _run(
        both,
        MERGE,
        *("--lang", "uk", "--output", str(both / "out.csv"), "--categories", str(both / "other")),
    )

    after = _files(both)
    assert {name: after[name] for name in before} == before
    assert after["out.csv"].splitlines() == [MASTER.strip(), "халва,3,halva,keyword,"]


def test_ukrainian_word_order_is_a_duplicate_and_another_product_is_not(tmp_path):
    words = ["шоколадні цукерки", "цукерки шоколадні", "шоколадне печиво"]
    data = {"keywords": {"primary": [{"keyword": word, "volume": None} for word in words]}}
    _write(tmp_path / _clean("uk"), json.dumps(data, ensure_ascii=False))

    _run(tmp_path, SYNONYMS, "cleanup", "--lang", "uk", stdin="yes\n")

    left = json.loads(_files(tmp_path)[_clean("uk")])["keywords"]["primary"]
    assert [entry["keyword"] for entry in left] == ["шоколадні цукерки", "шоколадне печиво"]


def test_ukrainian_only_root_goes_from_the_csv_to_the_brief(tmp_path):
    master = tmp_path / "data" / "uk_semantics_master.csv"
    rows = ["шоколадні цукерки,10", "цукерки шоколадні,5", "шоколадне печиво,7"]
    _write(master, MASTER + "".join(f"{row},{SLUG},keyword,\n" for row in rows))
    _write(tmp_path / "uk_key_all.csv", f"{EXPORT}шоколадні цукерки,900\n")
    uk = ["--lang", "uk"]

    _run(tmp_path, SEMANTICS, "--apply", *uk)
    _run(tmp_path, VOLUME, *uk)
    _run(tmp_path, SYNONYMS, "report", *uk)
    _run(tmp_path, SYNONYMS, "cleanup", *uk, stdin="yes\n")
    _run(tmp_path, MERGE, *uk)
    _run(tmp_path, DUPLICATES, *uk)
    brief = json.loads(_run(tmp_path, "analyze.category", SLUG, "--json", *uk))

    keywords = [(kw["keyword"], kw["volume"]) for kw in brief["keywords"]["all_keywords"]]
    assert keywords == [("шоколадні цукерки", 900), ("шоколадне печиво", 7)]
    assert master.read_text(encoding="utf-8").splitlines()[1:] == [
        f"шоколадні цукерки,900,{SLUG},keyword,",
        f"шоколадне печиво,7,{SLUG},keyword,",
    ]
    assert set(_files(tmp_path)) == {
        "data/uk_semantics_master.csv",
        "data/tasks/uk_synonym_cleanup_report.md",
        "uk_key_all.csv",
        _clean("uk"),
    }
