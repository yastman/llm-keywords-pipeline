"""hooks/pre-push: one line when the checks pass, their whole output when they fail."""

import os
import subprocess
from pathlib import Path

HOOK = Path(__file__).parents[2] / "hooks" / "pre-push"


def _run_hook(tmp_path, exit_code):
    """Run the real hook with a `uv` that prints a check's output and exits with exit_code."""
    uv = tmp_path / "uv"
    uv.write_text(
        "#!/usr/bin/env bash\n"
        "echo 'Poe => pytest' >&2\n"
        "echo 'FAILED tests/test_a.py::test_b'\n"
        "echo '=== summary ==='\n"
        f"exit {exit_code}\n"
    )
    uv.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run([str(HOOK)], env=env, capture_output=True, text=True)


def test_passing_checks_print_one_summary_line(tmp_path):
    result = _run_hook(tmp_path, 0)
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        "pre-push: === summary ===\n",
        "",
    )


def test_failing_checks_print_their_output_and_keep_the_exit_code(tmp_path):
    result = _run_hook(tmp_path, 3)
    assert result.returncode == 3
    assert result.stdout + result.stderr == (
        "Poe => pytest\nFAILED tests/test_a.py::test_b\n=== summary ===\n"
    )
