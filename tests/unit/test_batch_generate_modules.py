"""batch.generate calls the real analyze/validate modules; fix prompt keeps full content."""

import inspect
import json
import subprocess
import sys

import pytest

from llm_keywords_pipeline.batch import generate


def _fake_run(calls, stdout):
    def run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    return run


def test_run_analyze_invokes_analyze_category_module(monkeypatch):
    calls = []
    monkeypatch.setattr(generate.subprocess, "run", _fake_run(calls, json.dumps({"ok": 1})))

    ok, data = generate.run_analyze("aksessuary")

    assert calls == [
        [sys.executable, "-m", "llm_keywords_pipeline.analyze.category", "aksessuary", "--json"]
    ]
    assert ok is True
    assert data == {"ok": 1}


def test_run_analyze_error_is_the_stdout_message_not_the_runpy_warning(monkeypatch):
    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(
            cmd, 1, stdout="Category not found: x\n", stderr="<frozen runpy>:128: RuntimeWarning: x"
        )

    monkeypatch.setattr(generate.subprocess, "run", run)

    assert generate.run_analyze("x") == (False, {"error": "Category not found: x\n"})


def test_run_analyze_crash_reports_stderr(monkeypatch):
    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Traceback")

    monkeypatch.setattr(generate.subprocess, "run", run)

    assert generate.run_analyze("x") == (False, {"error": "Traceback"})


def test_run_validate_invokes_validate_content_module(monkeypatch, tmp_path):
    content_file = tmp_path / "aksessuary" / "content" / "aksessuary_ru.md"
    content_file.parent.mkdir(parents=True)
    content_file.write_text("# H1\n", encoding="utf-8")
    monkeypatch.setattr(generate, "CATEGORIES_DIR", tmp_path)
    calls = []
    stdout = json.dumps({"summary": {"overall": "PASS"}})
    monkeypatch.setattr(generate.subprocess, "run", _fake_run(calls, stdout))

    ok, data = generate.run_validate("aksessuary", "аксессуары")

    assert calls == [
        [
            sys.executable,
            "-m",
            "llm_keywords_pipeline.validate.content",
            str(content_file),
            "аксессуары",
            "--with-analysis",
            "aksessuary",
            "--json",
        ]
    ]
    assert ok is True
    assert data["status"] == "PASS"


def test_run_validate_unreadable_output_is_a_failure(monkeypatch, tmp_path):
    content_file = tmp_path / "s" / "content" / "s_ru.md"
    content_file.parent.mkdir(parents=True)
    content_file.write_text("# H1\n", encoding="utf-8")
    monkeypatch.setattr(generate, "CATEGORIES_DIR", tmp_path)
    stdout = 'Warning: Could not load analysis\n{"overall": "PASS"}'
    monkeypatch.setattr(generate.subprocess, "run", _fake_run([], stdout))

    assert generate.run_validate("s", "k") == (False, {"status": "FAIL", "error": stdout})


def test_fix_prompt_embeds_full_content():
    content = "A" * 4999 + "Z"

    prompt = generate.generate_fix_prompt("slug", ["h1_missing"], content)

    assert content in prompt


def test_resume_reruns_every_failed_slug(monkeypatch):
    log = {
        "categories": {
            "a": {"last_status": "FAIL"},
            "b": {"last_status": "PASS"},
            "c": {"last_status": "FAIL"},
        }
    }
    calls = []
    monkeypatch.setattr(generate, "load_batch_log", lambda: log)
    monkeypatch.setattr(generate, "run_batch", lambda slugs, lg: calls.extend(slugs))
    monkeypatch.setattr(sys, "argv", ["generate", "--resume"])

    generate.main()

    assert calls == ["a", "c"]


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--list"], ("list",)),
        (["--analyze-all"], ("all", {"only_pending": False, "analyze_only": True})),
        (["--all"], ("all", {"only_pending": False})),
        (["--pending"], ("all", {"only_pending": True})),
        (["some-slug"], ("one", "some-slug")),
    ],
)
def test_each_argument_runs_its_own_mode(monkeypatch, argv, expected):
    calls = []
    monkeypatch.setattr(generate, "load_batch_log", lambda: {})
    monkeypatch.setattr(generate, "list_all_categories", lambda: calls.append(("list",)))
    monkeypatch.setattr(generate, "process_all", lambda **kw: calls.append(("all", kw)))
    monkeypatch.setattr(generate, "run_batch", lambda slugs, lg: calls.append(("one", *slugs)))
    monkeypatch.setattr(sys, "argv", ["generate", *argv])

    generate.main()

    assert calls == [expected]


def test_failed_validation_writes_fix_prompt_without_self_heal_claim(monkeypatch, tmp_path, capsys):
    content_dir = tmp_path / "s" / "content"
    content_dir.mkdir(parents=True)
    (content_dir / "s_ru.md").write_text("# H1\n", encoding="utf-8")
    monkeypatch.setattr(generate, "CATEGORIES_DIR", tmp_path)
    monkeypatch.setattr(generate, "save_batch_log", lambda log: None)
    monkeypatch.setattr(generate, "run_analyze", lambda slug: (True, {"keywords": {}}))
    validation = {"status": "FAIL"}
    monkeypatch.setattr(generate, "run_validate", lambda slug, kw: (True, validation))
    monkeypatch.setattr(generate, "extract_issues_from_validation", lambda v: ["h1_missing"])
    log = {"categories": {}}

    assert generate.process_category("s", log) == "FAIL"

    assert (content_dir / "s_fix_prompt.md").exists()
    assert log["categories"]["s"]["last_status"] == "FAIL"
    assert "heal" not in capsys.readouterr().out.lower()


def test_process_category_has_no_fix_prompt_switch():
    assert "fix_prompt" not in inspect.signature(generate.process_category).parameters


def _issues(**checks):
    return generate.extract_issues_from_validation({"data": {"checks": checks}})


@pytest.mark.parametrize(
    ("checks", "issue", "line"),
    [
        ({"structure": {"h2_count": {"passed": False}}}, "h2_missing", "подзаголовок H2"),
        ({"structure": {"intro": {"passed": False}}}, "intro_short", "Удлинить вступление"),
        (
            {
                "structure": {"h1": {"passed": True}},
                "primary_keyword": {"in_h1": {"passed": False}},
            },
            "h1_keyword_missing",
            "primary keyword в H1",
        ),
    ],
)
def test_blocker_is_named_in_the_fix_prompt(checks, issue, line):
    assert _issues(**checks) == [issue]
    assert line in generate.generate_fix_prompt("s", [issue], "text")


def test_missing_h1_is_one_issue():
    checks = {
        "structure": {"h1": {"passed": False}},
        "primary_keyword": {"in_h1": {"passed": False}},
    }

    assert _issues(**checks) == ["h1_missing"]


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        ([("validate", "FAIL"), ("analyze", "PASS")], ("validate", "FAIL")),
        ([("validate", "FAIL"), ("analyze", "FAIL"), ("analyze", "PASS")], ("validate", "FAIL")),
        ([("validate", "PASS"), ("analyze", "FAIL")], ("analyze", "FAIL")),
        ([("analyze", "PASS")], ("analyze", "PASS")),
    ],
)
def test_passed_analysis_keeps_the_last_result_of_the_text(monkeypatch, runs, expected):
    monkeypatch.setattr(generate, "save_batch_log", lambda log: None)
    log = {"categories": {}}

    for stage, status in runs:
        generate.update_category_status(log, "s", stage, status)

    entry = log["categories"]["s"]
    assert (entry["last_stage"], entry["last_status"]) == expected
    assert len(entry["runs"]) == len(runs)


@pytest.mark.parametrize(
    ("last", "stage"),
    [
        ({"last_stage": "validate", "last_status": "PASS"}, "completed"),
        ({"last_stage": "validate", "last_status": "WARNING"}, "completed"),
        ({"last_stage": "validate", "last_status": "FAIL"}, "content_generated"),
        ({"last_stage": "analyze", "last_status": "PASS"}, "content_generated"),
        ({}, "content_generated"),
    ],
)
def test_completed_needs_a_validated_text(monkeypatch, tmp_path, last, stage):
    for name in ("content/s_ru.md", "meta/s_meta.json"):
        path = tmp_path / "s" / name
        path.parent.mkdir(parents=True)
        path.write_text("x", encoding="utf-8")
    monkeypatch.setattr(generate, "CATEGORIES_DIR", tmp_path)

    assert generate.get_category_status("s", {"categories": {"s": last}})["stage"] == stage


def test_validation_error_is_shown_instead_of_no_issues():
    assert generate.write_fix_prompt("s", {"status": "FAIL", "error": "Traceback"}) == "Traceback"
    assert generate.write_fix_prompt("s", {"status": "FAIL"}) == "No fixable issues detected"


def test_resume_without_failures_exits_zero_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(generate, "BATCH_LOG", tmp_path / "batch_log.json")
    monkeypatch.setattr(generate, "TASKS_DIR", tmp_path)

    assert generate.main(["--resume"]) == 0
    assert list(tmp_path.iterdir()) == []
