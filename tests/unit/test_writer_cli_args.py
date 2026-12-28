"""Writing commands parse their arguments before any write (generate.all_meta, generate.sql,
batch.generate, sync.update_volume)."""

import json
import os
import subprocess
import sys

import pytest

SLUG = "test-cat"
ALL_META = "llm_keywords_pipeline.generate.all_meta"
SQL = "llm_keywords_pipeline.generate.sql"
BATCH = "llm_keywords_pipeline.batch.generate"
VOLUME = "llm_keywords_pipeline.sync.update_volume"


def _add_category(categories_dir, clean=True):
    data_dir = categories_dir / SLUG / "data"
    data_dir.mkdir(parents=True)
    if clean:
        data = {"name": "тест", "keywords": {"primary": [{"keyword": "тест ключ", "volume": 10}]}}
        (data_dir / f"{SLUG}_clean.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )


@pytest.fixture
def root(tmp_path):
    """Data root where each of the commands has something to write."""
    (tmp_path / "project.toml").write_text(
        '[paths]\nsemantics_csv = "structure.csv"\n\n'
        '[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { ru = 3 }\n',
        encoding="utf-8",
    )
    (tmp_path / "structure.csv").write_text("", encoding="utf-8")
    (tmp_path / "key_all.csv").write_text(
        "Ключевое слово,Показов в месяц\nтест ключ,99\n", encoding="utf-8"
    )
    _add_category(tmp_path / "categories")
    _add_category(tmp_path / "uk" / "categories")
    content = tmp_path / "categories" / SLUG / "content" / f"{SLUG}_ru.md"
    content.parent.mkdir()
    content.write_text("# H1\n\nText", encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "opencart_mapping.json").write_text(
        json.dumps({"slug_to_id": {SLUG: 7}}), encoding="utf-8"
    )
    return tmp_path


def _run(root, module, *args):
    env = {**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, "-m", module, *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _meta(root, lang):
    base = root if lang == "ru" else root / "uk"
    return base / "categories" / SLUG / "meta" / f"{SLUG}_meta.json"


@pytest.mark.parametrize("module", [ALL_META, SQL, BATCH, VOLUME])
def test_help_prints_usage_and_writes_nothing(root, module):
    before = _files(root)

    result = _run(root, module, "--help")

    assert _files(root) == before
    assert result.returncode == 0
    assert result.stdout.startswith("usage:")


@pytest.mark.parametrize(
    ("module", "args"),
    [
        (ALL_META, ["--dryrun"]),
        (ALL_META, ["--dry"]),
        (ALL_META, ["--lang=xx"]),
        (SQL, ["--dry-run"]),
        (SQL, ["--lang=xx"]),
        (SQL, ["--hel"]),
        (BATCH, ["--unknown"]),
        (BATCH, ["--analyze"]),
        (BATCH, ["--lang", "uk"]),
        (BATCH, [SLUG, "--lang", "uk"]),
        (BATCH, [SLUG, "--all"]),
        (VOLUME, ["--dry-run"]),
        (VOLUME, ["--hel"]),
        (VOLUME, [SLUG]),
    ],
)
def test_bad_arguments_fail_before_any_write(root, module, args):
    before = _files(root)

    result = _run(root, module, *args)

    assert _files(root) == before
    assert result.returncode == 2
    assert "error:" in result.stderr


@pytest.mark.parametrize(
    ("args", "lang"),
    [
        ([], "ru"),
        (["--lang=uk"], "uk"),
        (["--lang", "uk"], "uk"),
        (["uk"], "uk"),
        (["ru"], "ru"),
        (["--force", "uk"], "uk"),
    ],
)
def test_all_meta_writes_only_the_asked_language(root, args, lang):
    result = _run(root, ALL_META, *args)

    assert result.returncode == 0, result.stderr
    assert json.loads(_meta(root, lang).read_text(encoding="utf-8"))["language"] == lang
    assert not _meta(root, "uk" if lang == "ru" else "ru").exists()


def test_all_meta_dry_run_writes_nothing(root):
    before = _files(root)

    result = _run(root, ALL_META, "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Would generate" in result.stdout
    assert _files(root) == before


def test_all_meta_force_replaces_and_default_preserves(root):
    meta = _meta(root, "ru")
    meta.parent.mkdir()
    meta.write_text('{"meta": {"title": "manual"}}', encoding="utf-8")

    preserved = _run(root, ALL_META)
    assert preserved.returncode == 0, preserved.stderr
    assert "manual" in meta.read_text(encoding="utf-8")

    forced = _run(root, ALL_META, "--force")
    assert forced.returncode == 0, forced.stderr
    assert "manual" not in meta.read_text(encoding="utf-8")


@pytest.mark.parametrize("args", [[], ["--dry-run"]])
def test_all_meta_without_categories_directory_fails(tmp_path, args):
    result = _run(tmp_path, ALL_META, *args)

    assert result.returncode == 1
    assert "Directory not found" in result.stderr


@pytest.mark.parametrize("args", [[], ["--dry-run"]])
def test_all_meta_without_any_clean_json_fails(tmp_path, args):
    _add_category(tmp_path / "categories", clean=False)

    result = _run(tmp_path, ALL_META, *args)

    assert result.returncode == 1
    assert "No meta generated or preserved" in result.stderr


def test_all_meta_fails_when_every_save_fails(root):
    meta = _meta(root, "ru")
    meta.parent.mkdir(mode=0o555)

    result = _run(root, ALL_META)

    assert "Error saving" in result.stdout
    assert not meta.exists()
    assert result.returncode == 1
    assert "No meta generated or preserved" in result.stderr


def test_sql_without_arguments_writes_the_file(root):
    result = _run(root, SQL)

    assert result.returncode == 0, result.stderr
    assert (root / "content_updates.sql").exists()


def test_update_volume_without_arguments_rewrites_the_volume(root):
    result = _run(root, VOLUME)

    assert result.returncode == 0, result.stderr
    clean = root / "categories" / SLUG / "data" / f"{SLUG}_clean.json"
    data = json.loads(clean.read_text(encoding="utf-8"))
    assert data["keywords"]["primary"] == [{"keyword": "тест ключ", "volume": 99}]


def test_batch_without_arguments_prints_the_docstring(root):
    before = _files(root)

    result = _run(root, BATCH)

    assert result.returncode == 0, result.stderr
    assert "batch.generate --resume" in result.stdout
    assert _files(root) == before


GOOD, BAD, EMPTY, BROKEN = "horoshaya", "plohaya", "pustaya", "slomannaya"


@pytest.fixture
def batch_root(tmp_path):
    """One category per outcome: valid text, text with blockers, no text, broken JSON."""
    names = {GOOD: "Хорошая", BAD: "Плохая", EMPTY: "Пустая", BROKEN: "Сломанная"}
    slugs = "\n".join(f'"{name}" = "{slug}"' for slug, name in names.items())
    (tmp_path / "project.toml").write_text(
        f'[paths]\nsemantics_csv = "structure.csv"\n\n[slugs.ru]\n{slugs}\n', encoding="utf-8"
    )
    (tmp_path / "structure.csv").write_text(
        "".join(f"L3: {name},,\nактивная пена,,100\n" for name in names.values()),
        encoding="utf-8",
    )
    keywords = {
        "primary": [{"keyword": "активная пена", "volume": 100}],
        "secondary": [{"keyword": "полироль кузова", "volume": 50}],
    }
    for slug in names:
        data = tmp_path / "categories" / slug / "data" / f"{slug}_clean.json"
        data.parent.mkdir(parents=True)
        text = "{" if slug == BROKEN else json.dumps({"keywords": keywords}, ensure_ascii=False)
        data.write_text(text, encoding="utf-8")
    intro = "Активная пена нужна для мойки автомобиля. " + "Она снимает грязь с кузова. " * 8
    texts = {
        GOOD: f"# Активная пена\n\n{intro}\n\n## Как выбрать пену\n\nСмотрите на состав.\n",
        BAD: "# Шампунь\n\nКороткий текст.\n",
    }
    for slug, text in texts.items():
        category = tmp_path / "categories" / slug
        (category / "content").mkdir()
        (category / "content" / f"{slug}_ru.md").write_text(text, encoding="utf-8")
        (category / "meta").mkdir()
        (category / "meta" / f"{slug}_meta.json").write_text("{}", encoding="utf-8")
    return tmp_path


def _log(root):
    return json.loads((root / "data" / "tasks" / "batch_log.json").read_text(encoding="utf-8"))


def _totals(root):
    log = _log(root)
    return [log.get(f"total_{name}") for name in ("processed", "success", "failed", "pending")]


def test_batch_all_reports_what_happened(batch_root):
    result = _run(batch_root, BATCH, "--all")

    assert result.returncode == 1, result.stderr
    assert _totals(batch_root) == [4, 1, 2, 1]
    assert "Success: 1\nFailed: 2\nPending (no text): 1\n" in result.stdout
    categories = _log(batch_root)["categories"]
    coverage = categories[GOOD]["runs"][-1]["details"]["data"]["checks"]["coverage"]
    assert coverage["core"]["total"] == 2
    error = categories[BROKEN]["runs"][-1]["details"]["error"]
    assert "JSONDecodeError" in error
    prompt = batch_root / "categories" / BAD / "content" / f"{BAD}_fix_prompt.md"
    text = prompt.read_text(encoding="utf-8")
    for line in ("primary keyword в H1", "подзаголовок H2", "Удлинить вступление"):
        assert line in text


def test_batch_failed_category_stays_in_the_queue(batch_root):
    _run(batch_root, BATCH, "--all")

    analyze = _run(batch_root, BATCH, "--analyze-all")
    assert analyze.returncode == 1
    assert _totals(batch_root) == [4, 3, 1, 0]
    assert _log(batch_root)["categories"][BAD]["last_status"] == "FAIL"

    pending = _run(batch_root, BATCH, "--pending")
    assert pending.returncode == 1
    assert f"Skipping {GOOD} " in pending.stdout
    assert f"Processing: {BAD}\n" in pending.stdout
    assert _totals(batch_root) == [3, 0, 2, 1]

    resume = _run(batch_root, BATCH, "--resume")
    assert resume.returncode == 1
    assert _totals(batch_root) == [2, 0, 2, 0]


@pytest.mark.parametrize(
    ("slug", "code", "totals"),
    [(GOOD, 0, [1, 1, 0, 0]), (BAD, 1, [1, 0, 1, 0]), (EMPTY, 0, [1, 0, 0, 1])],
)
def test_batch_single_slug_totals_and_exit_code(batch_root, slug, code, totals):
    result = _run(batch_root, BATCH, slug)

    assert result.returncode == code, result.stderr
    assert _totals(batch_root) == totals


def test_batch_unknown_slug_logs_the_analysis_error(batch_root):
    result = _run(batch_root, BATCH, "net-takoy")

    assert result.returncode == 1
    error = _log(batch_root)["categories"]["net-takoy"]["runs"][-1]["details"]["error"]
    assert "No keywords found for slug: net-takoy" in error
    assert "RuntimeWarning" not in error


@pytest.mark.parametrize("mode", ["--all", "--analyze-all", "--pending"])
@pytest.mark.parametrize(
    "structure",
    ["", "L1: Каталог,,\nL2: Мойка,,\nактивная пена,,100\n", "L3: Хорошая,,\nактивная пена,,\n"],
    ids=["empty", "no-l3", "no-volume"],
)
def test_batch_without_categories_fails_and_names_the_csv(batch_root, mode, structure):
    csv_path = batch_root / "structure.csv"
    csv_path.write_text(structure, encoding="utf-8")
    before = _files(batch_root)

    result = _run(batch_root, BATCH, mode)

    assert result.returncode == 1
    assert str(csv_path) in result.stderr
    assert "BATCH PROCESSING COMPLETE" not in result.stdout
    assert _files(batch_root) == before


def test_batch_pending_with_everything_completed_exits_zero(batch_root):
    (batch_root / "structure.csv").write_text(
        "L3: Хорошая,,\nактивная пена,,100\n", encoding="utf-8"
    )
    assert _run(batch_root, BATCH, "--all").returncode == 0

    result = _run(batch_root, BATCH, "--pending")

    assert result.returncode == 0, result.stderr
    assert f"Skipping {GOOD} " in result.stdout
    assert _totals(batch_root) == [0, 0, 0, 0]


def test_batch_list_names_the_keyword_source(batch_root):
    data = batch_root / "categories" / GOOD / "data"
    (data / f"{GOOD}_clean.json").rename(data / f"{GOOD}.json")
    (batch_root / "categories" / EMPTY / "data" / f"{EMPTY}_clean.json").unlink()

    result = _run(batch_root, BATCH, "--list")

    assert result.returncode == 0, result.stderr
    rows = {line.split()[0]: line.split()[-1] for line in result.stdout.splitlines() if line}
    assert [rows[slug] for slug in (BAD, GOOD, EMPTY)] == ["clean", "raw", "csv"]
