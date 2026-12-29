"""A _clean.json and a _meta.json saved with a BOM read the same as without it."""

import os
import subprocess
import sys

import pytest

from tests.fixtures.real_data import SLUG, place_category

COMMANDS = {
    "density": ["validate.density", "{content}", "--with-keywords", SLUG, "--lang", "{lang}"],
    "meta": ["validate.meta", "{meta}", "--keywords", "{clean}"],
    "structural": ["validate.structural"],
    "all_meta": ["generate.all_meta", "--dry-run", "--force", "--lang", "{lang}"],
    "duplicates": ["analyze.duplicates", "--lang", "{lang}"],
}


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize("command", COMMANDS)
def test_bom_changes_neither_output_nor_exit_code(tmp_path, command, lang):
    files = place_category(tmp_path, lang, SLUG)
    module, *args = (arg.format(lang=lang, **files) for arg in COMMANDS[command])

    def run():
        result = subprocess.run(
            [sys.executable, "-m", f"llm_keywords_pipeline.{module}", *args],
            env={
                **os.environ,
                "LLM_KEYWORDS_PROJECT_ROOT": str(tmp_path),
                "PYTHONIOENCODING": "utf-8",
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.returncode, result.stdout, result.stderr

    plain = run()
    for kind in ("clean", "meta"):
        files[kind].write_bytes(b"\xef\xbb\xbf" + files[kind].read_bytes())

    assert plain[1]
    assert run() == plain
