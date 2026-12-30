"""Writing commands parse their arguments before any write (generate.all_meta, generate.sql,
sync.update_volume)."""

import json
import os
import subprocess
import sys

import pytest

SLUG = "test-cat"
PACKAGE = "llm_keywords_pipeline"
ALL_META = "llm_keywords_pipeline.generate.all_meta"
SQL = "llm_keywords_pipeline.generate.sql"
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
        '[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { ru = 3 }\n',
        encoding="utf-8",
    )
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


@pytest.mark.parametrize("module", [ALL_META, SQL, VOLUME])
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


@pytest.mark.parametrize(
    "module", [SQL, ALL_META, f"{PACKAGE}.extract.export_uk_texts", f"{PACKAGE}.analyze.category"]
)
def test_python_m_prints_no_warning(root, module):
    result = _run(root, module, "--help")

    assert (result.returncode, result.stderr) == (0, "")


def test_sql_without_arguments_writes_the_file(root):
    result = _run(root, SQL)

    assert result.returncode == 1  # the root has no meta file, and the command names it
    assert f"{SLUG}: meta_title, meta_description" in result.stderr
    assert (root / "content_updates.sql").exists()


def test_update_volume_without_arguments_rewrites_the_volume(root):
    result = _run(root, VOLUME)

    assert result.returncode == 0, result.stderr
    clean = root / "categories" / SLUG / "data" / f"{SLUG}_clean.json"
    data = json.loads(clean.read_text(encoding="utf-8"))
    assert data["keywords"]["primary"] == [{"keyword": "тест ключ", "volume": 99}]
