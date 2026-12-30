"""A broken project.toml stops every validator with exit 2 and one line naming the reason."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from llm_keywords_pipeline.core import config

PACKAGE = "llm_keywords_pipeline"
BROKEN = {
    "wrong type": (b'[content_standards]\nhowto_steps = "true"\n', "content_standards.howto_steps"),
    "invalid TOML": (b"[content_standards]\nhowto_steps = yes\n", "invalid TOML"),
    "not UTF-8": ('[project]\nbrand = "Бренд"\n'.encode("cp1251"), "not UTF-8"),
}
# module -> (console script, language of the text, arguments after the file)
VALIDATORS = {
    "validate.seo": ("llm-keywords-check-seo", "uk", ["шоколадні цукерки"]),
    "validate.density": ("llm-keywords-density", "ru", []),
    "audit.ner_brands": ("llm-keywords-audit-brands", "uk", []),
    "audit.water": ("llm-keywords-audit-water", "ru", []),
    "validate.content": (None, "ru", ["шоколадные конфеты"]),
    "validate.meta": (None, "uk", []),
    "validate.sources": (None, "uk", []),
    "validate.uniqueness": (None, "uk", []),
    "cli": ("llm-keywords", "uk", ["check", "tsukerky"]),
}
STARTS = [
    pytest.param(module, start, id=f"{module}-{start}")
    for module, (script, _, _) in VALIDATORS.items()
    for start in ("python -m", "script")
    if start == "python -m" or script
]
TEXTS = {
    "ru": "# Шоколадные конфеты\n\nШоколадные конфеты продаём коробками.\n",
    "uk": "# Шоколадні цукерки\n\nШоколадні цукерки продаємо коробками.\n",
}


def _run(root: Path, module: str, start: str, *extra: str) -> subprocess.CompletedProcess[str]:
    script, lang, args = VALIDATORS[module]
    if module == "validate.meta":
        path = root / "meta.json"
        meta = {"h1": "Цукерки", "meta": {"title": "Цукерки", "description": "Цукерки"}}
        path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    else:
        path = root / f"text_{lang}.md"
        path.write_text(TEXTS[lang], encoding="utf-8")
    if start == "script":
        command = [str(Path(sys.executable).parent / str(script))]
    else:
        command = [sys.executable, "-m", f"{PACKAGE}.{module}"]
    # These read the data root and take no file
    files = [] if module in ("validate.uniqueness", "cli") else [str(path)]
    return subprocess.run(
        [*command, *files, *args, *extra],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
    )


@pytest.mark.parametrize("case", BROKEN)
@pytest.mark.parametrize(("module", "start"), STARTS)
def test_validator_exits_2_with_one_line(tmp_path, module, start, case):
    body, reason = BROKEN[case]
    (tmp_path / "project.toml").write_bytes(body)

    result = _run(tmp_path, module, start)

    assert (result.returncode, "Traceback" in result.stderr) == (2, False)
    lines = result.stdout.splitlines()
    assert len(lines) == 1
    assert str(tmp_path / "project.toml") in lines[0]
    assert reason in lines[0]


def test_check_with_lang_exits_2_with_one_line(tmp_path):
    body, reason = BROKEN["wrong type"]
    (tmp_path / "project.toml").write_bytes(body)

    result = _run(tmp_path, "cli", "python -m", "--lang", "uk")

    assert (result.returncode, len(result.stdout.splitlines())) == (2, 1)
    assert reason in result.stdout


@pytest.mark.parametrize("case", BROKEN)
def test_check_help_works(tmp_path, case):
    (tmp_path / "project.toml").write_bytes(BROKEN[case][0])

    result = _run(tmp_path, "cli", "python -m", "--help")

    assert (result.returncode, result.stderr) == (0, "")
    assert "Run every check of one page" in result.stdout


@pytest.mark.parametrize("case", BROKEN)
def test_content_json_holds_the_reason(tmp_path, case):
    body, reason = BROKEN[case]
    (tmp_path / "project.toml").write_bytes(body)

    result = _run(tmp_path, "validate.content", "python -m", "--json")

    assert (result.returncode, "Traceback" in result.stderr) == (2, False)
    output = json.loads(result.stdout)
    assert output["summary"]["overall"] == "FAIL"
    assert str(tmp_path / "project.toml") in output["error"]
    assert reason in output["error"]


def test_library_get_project_raises_the_config_error(tmp_path):
    (tmp_path / "project.toml").write_bytes(BROKEN["wrong type"][0])
    code = (
        f"from {PACKAGE}.core.project import ProjectConfigError, get_project\n"
        f"from {PACKAGE}.core import config\n"
        "for read in (get_project, lambda: config.SEMANTICS_CSV):\n"
        "    try:\n"
        "        read()\n"
        "    except ProjectConfigError as exc:\n"
        "        print(exc)\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(tmp_path)},
        capture_output=True,
        encoding="utf-8",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.count(str(tmp_path / "project.toml")) == 2


def test_config_has_no_other_lazy_name():
    assert not hasattr(config, "SEMANTICS_CSVS")
