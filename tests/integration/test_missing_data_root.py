"""A wrong LLM_KEYWORDS_PROJECT_ROOT stops every command with one line and creates nothing."""

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from llm_keywords_pipeline.cli import STEPS

REPO = Path(__file__).parents[2]
SCRIPTS = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
MODULES = re.findall(
    r"python -m (llm_keywords_pipeline\.\w+\.\w+)",
    (REPO / "docs" / "validators.md").read_text(encoding="utf-8"),
)
# Arguments a command does its work with; the others need none
ARGS = {
    "sync": ["--apply"],
    "synonyms": ["report"],
    "brief": ["--list"],
    "check": ["cukerky", "--lang", "uk"],
    "published": ["cukerky", "--lang", "uk"],
    "llm-keywords-check-seo": ["{text}", "цукерки"],
    "llm-keywords-density": ["{text}"],
    "llm-keywords-audit-brands": ["{text}"],
    "llm-keywords-audit-water": ["{text}"],
    "llm_keywords_pipeline.validate.content": ["{text}", "цукерки"],
    "llm_keywords_pipeline.validate.meta": ["--all"],
    "llm_keywords_pipeline.validate.sources": ["{text}"],
}
COMMANDS = {
    **{name: ["llm-keywords", name] for name in (*STEPS, "check")},
    **{name: [name] for name in SCRIPTS if name != "llm-keywords"},
    **{name: [sys.executable, "-m", name] for name in dict.fromkeys(MODULES)},
}


def _run(name: str, root: Path, text: Path) -> subprocess.CompletedProcess[str]:
    program, *rest = COMMANDS[name]
    args = [arg.format(text=text) for arg in ARGS.get(name, [])]
    return subprocess.run(
        [str(Path(sys.executable).parent / program), *rest, *args],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
    )


def test_the_list_holds_every_kind_of_command():
    assert ARGS.keys() <= COMMANDS.keys()
    assert "llm_keywords_pipeline.validate.structural" in COMMANDS


@pytest.mark.parametrize("name", COMMANDS)
def test_missing_folder_is_one_line_and_exit_2(tmp_path, name):
    text = tmp_path / "text.md"
    text.write_text("# Цукерки\n\nЦукерки оптом.\n", encoding="utf-8")
    root = tmp_path / "shops" / "no-shop"

    result = _run(name, root, text)

    lines = (result.stdout + result.stderr).splitlines()
    assert (result.returncode, len(lines)) == (2, 1), lines
    assert str(root) in lines[0]
    assert list(tmp_path.iterdir()) == [text]


def test_a_file_is_not_a_shop_folder(tmp_path):
    text = tmp_path / "text.md"
    text.write_text("# Цукерки\n", encoding="utf-8")

    result = _run("synonyms", text, text)

    assert (result.returncode, len(result.stderr.splitlines())) == (2, 1), result.stderr
    assert str(text) in result.stderr


def test_meta_all_reads_the_shop_folder_from_any_directory(tmp_path):
    root, elsewhere = tmp_path / "shop", tmp_path / "elsewhere"
    elsewhere.mkdir()
    for categories in ("categories", "uk/categories"):
        meta = root / categories / "x" / "meta" / "x_meta.json"
        meta.parent.mkdir(parents=True)
        meta.write_text('{"h1": "x", "meta": {}}', encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.validate.meta", "--all"],
        cwd=elsewhere,
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
    )

    assert "Total files: 2" in result.stdout, result.stdout + result.stderr
    assert "❌ categories/x/meta/x_meta.json" in result.stdout
    assert "❌ uk/categories/x/meta/x_meta.json" in result.stdout
