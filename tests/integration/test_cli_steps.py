"""`llm-keywords <step>` does what `python -m` of its module does."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fixtures.real_data import SLUG, place_category

ROOT = Path(__file__).parents[2]
STEPS = {
    "sync": "sync.semantics",
    "merge": "sync.merge_master",
    "volumes": "sync.update_volume",
    "synonyms": "core.synonyms",
    "duplicates": "analyze.duplicates",
    "brief": "analyze.category",
    "meta": "generate.all_meta",
}
WORK = {
    "sync": ["--apply"],
    "merge": [],
    "volumes": [],
    "synonyms": ["cleanup"],
    "duplicates": [],
    "brief": [SLUG, "--json"],
    "meta": ["--force"],
}
BROKEN = "[content_standards]\nhowto_steps = yes\n"


def _data_root(root):
    keywords = {"ru": "активная пена", "uk": "активна піна"}
    for lang, keyword in keywords.items():
        place_category(root, lang, SLUG)
        master = root / "data" / f"{lang}_semantics_master.csv"
        master.parent.mkdir(exist_ok=True)
        master.write_text(
            f"keyword,volume,category,type,use_in\n{keyword},7,{SLUG},keyword,\n"
            f"{keyword} для авто,3,{SLUG},keyword,\nавто {keyword},2,{SLUG},keyword,\n",
            encoding="utf-8",
        )
        export = root / ("uk_key_all.csv" if lang == "uk" else "key_all.csv")
        export.write_text(f"Ключевое слово,Показов в месяц\n{keyword},999\n", encoding="utf-8")


def _run(root, command, args):
    result = subprocess.run(
        [*command, *args],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        input="yes\n",
        capture_output=True,
        encoding="utf-8",
    )
    stdout = re.sub(r'"analyzed_at": ".*?"', "", result.stdout)  # the time of the run
    stderr = result.stderr
    if "Traceback" in stderr:  # the frames name the start file, the last line is the error
        stderr = stderr.splitlines()[-1]
    files = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    return result.returncode, stdout, stderr, files


def _both(root, step, args, project=None):
    """Result of the module and of the subcommand, each on a fresh copy at the same path."""
    results = []
    module = f"llm_keywords_pipeline.{STEPS[step]}"
    script = str(Path(sys.executable).parent / "llm-keywords")
    for command in (
        # python -m itself warns about a module its package has already imported
        [sys.executable, "-W", "ignore::RuntimeWarning:runpy", "-m", module],
        [script, step],
    ):
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir()
        _data_root(root)
        if project:
            (root / "project.toml").write_text(project, encoding="utf-8")
        results.append(_run(root, command, args))
    return results


@pytest.mark.parametrize("project", [None, BROKEN], ids=["ok", "broken toml"])
@pytest.mark.parametrize("lang", [[], ["--lang", "ru"], ["--lang", "uk"]], ids=["-", "ru", "uk"])
@pytest.mark.parametrize("step", STEPS)
def test_step_works_like_its_module(tmp_path, step, lang, project):
    module, subcommand = _both(tmp_path / "root", step, [*WORK[step], *lang], project)

    assert subcommand == module
    if not project:
        assert module[0] == 0, module[2]


@pytest.mark.parametrize("args", [[], ["--help"], ["--nope"]], ids=["none", "help", "wrong"])
@pytest.mark.parametrize("step", STEPS)
def test_step_reads_arguments_like_its_module(tmp_path, step, args):
    module, subcommand = _both(tmp_path / "root", step, args)

    assert subcommand == module


def _cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.cli", *args],
        env={**os.environ, "COLUMNS": "100"},
        capture_output=True,
        encoding="utf-8",
    )


def test_help_has_one_line_for_each_subcommand():
    lines = _cli("--help").stdout.splitlines()

    for name in (*STEPS, "check"):
        assert len([ln for ln in lines if ln.split()[:1] == [name] and len(ln.split()) > 2]) == 1


def test_unknown_subcommand_exits_2():
    result = _cli("nope")

    assert (result.returncode, "invalid choice: 'nope'" in result.stderr) == (2, True)


@pytest.mark.parametrize("name", ["README.md", "README.ru.md", "README.uk.md"])
def test_readme_command_has_no_pipe_between_languages(name):
    """A shell reads `ru|uk` as a pipe."""
    blocks = (ROOT / name).read_text(encoding="utf-8").split("```bash\n")[1:]

    assert blocks
    assert not [block for block in blocks if "ru|uk" in block.split("```")[0]]
