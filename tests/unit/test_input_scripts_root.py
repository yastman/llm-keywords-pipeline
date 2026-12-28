"""Input scripts: project root from core.config (audit A11)."""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT_MODULES = [
    "llm_keywords_pipeline.generate.all_meta:PROJECT_ROOT",
]
PROBE = (
    "import importlib, sys\n"
    "from llm_keywords_pipeline.core import config\n"
    "print(config.PROJECT_ROOT)\n"
    "for spec in sys.argv[1:]:\n"
    "    name, attr = spec.split(':')\n"
    "    print(getattr(importlib.import_module(name), attr))\n"
)


def _run(
    code: str, args: list[str], cwd: Path, env_root: str | None, check: bool = True
) -> list[str]:
    env = {k: v for k, v in os.environ.items() if k != "LLM_KEYWORDS_PROJECT_ROOT"}
    if env_root is not None:
        env["LLM_KEYWORDS_PROJECT_ROOT"] = env_root
    result = subprocess.run(
        [sys.executable, "-c", code, *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=check,
    )
    return result.stdout.splitlines()


def _roots(cwd: Path, env_root: str | None) -> list[str]:
    return _run(PROBE, ROOT_MODULES, cwd, env_root)


def test_scripts_default_root_is_config_root_not_cwd(tmp_path):
    roots = _roots(tmp_path, None)
    assert roots == [str(REPO_ROOT)] * (1 + len(ROOT_MODULES))


def test_config_and_scripts_honour_env_root(tmp_path):
    env_root = tmp_path / "data-root"
    env_root.mkdir()
    roots = _roots(REPO_ROOT, str(env_root))
    assert roots == [str(env_root)] * (1 + len(ROOT_MODULES))


def test_suite_ignores_callers_env_root(tmp_path):
    code = "import sys, pytest; sys.exit(pytest.main(sys.argv[1:]))"
    args = ["-q", "--no-cov", "--color=no", "tests/unit/test_text_cli_project_root.py"]
    summary = _run(code, args, REPO_ROOT, str(tmp_path), check=False)[-1]
    assert "passed" in summary
    assert "failed" not in summary
