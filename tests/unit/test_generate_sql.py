"""Tests for generate_sql.py"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from llm_keywords_pipeline.generate.sql import (
    escape_sql,
    md_to_html,
)

OPENCART = '[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { ru = 3 }\n'
FIXTURES = Path(__file__).parents[1] / "fixtures"


class TestEscapeSql:
    """Test SQL escaping."""

    def test_escapes_single_quotes(self):
        """Single quotes should be escaped."""
        assert escape_sql("it's") == "it\\'s"

    def test_escapes_double_quotes(self):
        """Double quotes should be escaped."""
        assert escape_sql('say "hello"') == 'say \\"hello\\"'

    def test_escapes_backslashes(self):
        """Backslashes should be escaped."""
        assert escape_sql("path\\to") == "path\\\\to"

    def test_handles_empty_string(self):
        """Empty string should return empty."""
        assert escape_sql("") == ""

    def test_handles_cyrillic(self):
        """Cyrillic should be preserved."""
        assert escape_sql("Привет") == "Привет"

    def test_complex_escaping(self):
        """Multiple special chars in one string."""
        result = escape_sql('It\'s a "test" with \\ backslash')
        assert "\\'" in result
        assert '\\"' in result
        assert "\\\\" in result


class TestMdToHtmlGenerateSql:
    """Test md_to_html from generate_sql module."""

    def test_extracts_h1(self):
        """H1 should be extracted separately."""
        md = "# Заголовок\n\nТекст"
        h1, html = md_to_html(md)
        assert h1 == "Заголовок"
        assert "<h1>" not in html

    def test_returns_empty_h1_if_missing(self):
        """No H1 should return empty string."""
        md = "## H2 Only\n\nТекст"
        h1, html = md_to_html(md)
        assert h1 == ""

    def test_converts_body_to_html(self):
        """Body should be converted to HTML."""
        md = "# H1\n\n## H2\n\nПараграф"
        h1, html = md_to_html(md)
        assert "<h2>" in html or "H2" in html

    @pytest.mark.parametrize(
        "prefix",
        ["\n", "---\nslug: a\n---\n", "---\nslug: a\n---\n\n", "\n---\nslug: a\n---\n\n"],
    )
    def test_h1_after_front_matter_or_blank_line(self, prefix):
        assert md_to_html(f"{prefix}# Заголовок\n\nТекст") == ("Заголовок", "<p>Текст</p>")


class TestGenerateUpdateSqlMeta:
    """generate_update_sql must not blank store meta when meta is missing/empty."""

    def _setup(self, tmp_path, monkeypatch, meta_json=None, md="# H1\n\nText"):
        import llm_keywords_pipeline.generate.sql as sql_mod

        monkeypatch.setattr(sql_mod, "PROJECT_DIR", tmp_path)
        (tmp_path / "project.toml").write_text(OPENCART, encoding="utf-8")
        cat = tmp_path / "categories" / "slug"
        (cat / "content").mkdir(parents=True)
        (cat / "content" / "slug_ru.md").write_text(md, encoding="utf-8")
        if meta_json is not None:
            (cat / "meta").mkdir()
            (cat / "meta" / "slug_meta.json").write_text(meta_json, encoding="utf-8")
        return sql_mod.generate_update_sql("slug", 7)

    def test_no_meta_file_omits_meta_fields(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch)
        assert "meta_title" not in out
        assert "meta_description" not in out
        assert "`description` = " in out
        assert "`meta_h1` = 'H1'" in out

    def test_text_without_h1_omits_meta_h1(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, md="Text")
        assert "SET\n    `description` = '<p>Text</p>'\nWHERE" in out

    def test_h1_without_text_omits_description(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, md="# H1\n")
        assert "SET\n    `meta_h1` = 'H1'\nWHERE" in out

    def test_front_matter_only_gives_no_update(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, '{"title": "T"}', md="---\nslug: a\n---\n")
        assert "UPDATE" not in out

    def test_empty_meta_values_omit_meta_fields(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, '{"meta": {"title": "", "description": ""}}')
        assert "meta_title" not in out
        assert "meta_description" not in out

    def test_non_object_meta_omits_meta_fields(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, "[]")
        assert "meta_title" not in out
        assert "meta_description" not in out

    def test_only_title_present(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, '{"meta": {"title": "T"}}')
        assert "`meta_title` = 'T'," in out
        assert "meta_description" not in out

    def test_nested_meta_shape(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, '{"meta": {"title": "T", "description": "D"}}')
        assert "`meta_title` = 'T'," in out
        assert "`meta_description` = 'D'," in out

    def test_top_level_meta_shape(self, tmp_path, monkeypatch):
        out = self._setup(tmp_path, monkeypatch, '{"title": "T", "description": "D", "h1": "H"}')
        assert "`meta_title` = 'T'," in out
        assert "`meta_description` = 'D'," in out


class TestGenerateUpdateSqlOpencart:
    """Table and language id come from [opencart] of project.toml, no default."""

    def _sql(self, tmp_path, monkeypatch, project_toml):
        import llm_keywords_pipeline.generate.sql as sql_mod

        monkeypatch.setattr(sql_mod, "PROJECT_DIR", tmp_path)
        content = tmp_path / "categories" / "slug" / "content"
        content.mkdir(parents=True)
        (content / "slug_ru.md").write_text("# H1\n\nText", encoding="utf-8")
        (tmp_path / "project.toml").write_text(project_toml, encoding="utf-8")
        return sql_mod.generate_update_sql("slug", 7)

    def test_prefix_and_ru_language_id_from_config(self, tmp_path, monkeypatch):
        out = self._sql(
            tmp_path,
            monkeypatch,
            '[opencart]\ntable_prefix = "shop_"\nlanguage_ids = { uk = 1, ru = 4 }\n',
        )
        assert "UPDATE `shop_category_description`" in out
        assert "WHERE `category_id` = 7 AND `language_id` = 4;" in out

    @pytest.mark.parametrize(
        ("project_toml", "key"),
        [
            ("", "[opencart] table_prefix"),
            ("[opencart]\nlanguage_ids = { ru = 3 }\n", "[opencart] table_prefix"),
            ('[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { uk = 1 }\n', "language_ids.ru"),
        ],
    )
    def test_missing_key_stops_naming_it(self, tmp_path, monkeypatch, project_toml, key):
        with pytest.raises(SystemExit) as exc:
            self._sql(tmp_path, monkeypatch, project_toml)
        assert key in str(exc.value)
        assert "project.toml" in str(exc.value)


def _run_cli(root, *args):
    env = {**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.generate.sql", *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _data_root(tmp_path, mapping):
    """Data root with an earlier export and RU content for the slug `with-text` only."""
    (tmp_path / "project.toml").write_text(OPENCART, encoding="utf-8")
    content = tmp_path / "categories" / "with-text" / "content"
    content.mkdir(parents=True)
    text = (FIXTURES / "valid_content.md").read_text(encoding="utf-8")
    (content / "with-text_ru.md").write_text(text, encoding="utf-8")
    if mapping is not None:
        (tmp_path / "data").mkdir()
        (tmp_path / "data" / "opencart_mapping.json").write_text(mapping, encoding="utf-8")
    (tmp_path / "content_updates.sql").write_text("previous export", encoding="utf-8")
    return tmp_path


def test_cli_exports_the_mapped_categories(tmp_path):
    slug_to_id = {"with-text": "7", "no-text": 8, "no-id": None}
    root = _data_root(tmp_path, json.dumps({"slug_to_id": slug_to_id}))

    result = _run_cli(root)

    assert result.returncode == 0, result.stderr
    sql = (root / "content_updates.sql").read_text(encoding="utf-8")
    assert sql.count("UPDATE `") == 1
    assert "-- Категорий: 1\n" in sql
    assert "WHERE `category_id` = 7 AND `language_id` = 3;" in sql
    assert "`meta_h1` = 'Активная пена для мойки автомобиля'" in sql
    assert "<h1>" not in sql
    assert "template: category" not in sql


def _add_uk(root, language_ids="{ ru = 3, uk = 1 }"):
    """UK text and meta for `with-text`, and an earlier UK export."""
    (root / "project.toml").write_text(
        f'[opencart]\ntable_prefix = "oc_"\nlanguage_ids = {language_ids}\n', encoding="utf-8"
    )
    category = root / "uk" / "categories" / "with-text"
    (category / "content").mkdir(parents=True)
    (category / "content" / "with-text_uk.md").write_text("# Піна\n\nТекст", encoding="utf-8")
    (category / "meta").mkdir()
    (category / "meta" / "with-text_meta.json").write_text(
        '{"meta": {"title": "Купити піну", "description": ""}}', encoding="utf-8"
    )
    (root / "content_updates_uk.sql").write_text("previous uk export", encoding="utf-8")


def test_cli_lang_uk_exports_uk_texts_and_keeps_the_ru_export(tmp_path):
    root = _data_root(tmp_path, '{"slug_to_id": {"with-text": 7, "no-text": 8}}')
    _add_uk(root)

    result = _run_cli(root, "--lang", "uk")

    assert result.returncode == 0, result.stderr
    sql = (root / "content_updates_uk.sql").read_text(encoding="utf-8")
    assert sql.count("UPDATE `") == 1
    assert (
        "SET\n"
        "    `description` = '<p>Текст</p>',\n"
        "    `meta_title` = 'Купити піну',\n"
        "    `meta_h1` = 'Піна'\n"
        "WHERE `category_id` = 7 AND `language_id` = 1;"
    ) in sql
    assert (root / "content_updates.sql").read_text(encoding="utf-8") == "previous export"


@pytest.mark.parametrize("args", [[], ["--lang", "ru"]])
def test_cli_ru_export_keeps_the_uk_export(tmp_path, args):
    root = _data_root(tmp_path, '{"slug_to_id": {"with-text": 7}}')
    _add_uk(root)

    result = _run_cli(root, *args)

    assert result.returncode == 0, result.stderr
    sql = (root / "content_updates.sql").read_text(encoding="utf-8")
    assert "WHERE `category_id` = 7 AND `language_id` = 3;" in sql
    assert "Піна" not in sql
    uk_export = root / "content_updates_uk.sql"
    assert uk_export.read_text(encoding="utf-8") == "previous uk export"


def _add_text(root, lang, slug, text="# H1\n\nText"):
    base = root / "uk" if lang == "uk" else root
    content = base / "categories" / slug / "content"
    content.mkdir(parents=True)
    (content / f"{slug}_{lang}.md").write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("lang", "other", "export"),
    [("ru", "uk", "content_updates.sql"), ("uk", "ru", "content_updates_uk.sql")],
)
def test_cli_names_finished_categories_without_id_and_exports_the_rest(
    tmp_path, lang, other, export
):
    slug_to_id = {"with-text": 7, "null-id": None, "empty-id": ""}
    root = _data_root(tmp_path, json.dumps({"slug_to_id": slug_to_id}))
    _add_uk(root)
    complete = _run_cli(root, "--lang", lang)
    assert complete.returncode == 0, complete.stderr
    expected = (root / export).read_text(encoding="utf-8").splitlines()
    (root / export).write_text("previous", encoding="utf-8")
    for slug in ("not-listed", "null-id", "empty-id"):
        _add_text(root, lang, slug)
    _add_text(root, lang, "front-matter-only", "---\nslug: a\n---\n")
    _add_text(root, other, "other-language")

    result = _run_cli(root, "--lang", lang)

    assert result.returncode == 1
    listed = [line.strip() for line in result.stderr.splitlines() if line.startswith("  ")]
    assert listed == ["empty-id", "not-listed", "null-id"]
    sql = (root / export).read_text(encoding="utf-8").splitlines()
    # Line 2 is the generation time
    assert sql[:1] + sql[2:] == expected[:1] + expected[2:]


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_cli_names_finished_categories_when_nothing_is_exported(tmp_path, lang):
    root = _data_root(tmp_path, '{"slug_to_id": {"no-text": 8}}')
    _add_uk(root)

    result = _run_cli(root, "--lang", lang)

    assert result.returncode == 1
    assert "is not written" in result.stderr
    assert "\n  with-text\n" in result.stderr


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_cli_without_any_content_lists_no_category(tmp_path, lang):
    root = _data_root(tmp_path, '{"slug_to_id": {"no-text": 8}}')
    _add_uk(root)
    for path in root.rglob("with-text_*.md"):
        path.unlink()

    result = _run_cli(root, "--lang", lang)

    assert result.returncode == 1
    assert "is not written" in result.stderr
    assert "Not exported" not in result.stderr


@pytest.mark.parametrize(
    ("language_ids", "slug", "message"),
    [
        ("{ ru = 3 }", "with-text", "[opencart] language_ids.uk is not set"),
        ("{ ru = 3, uk = 1 }", "no-text", "<slug>_uk.md"),
    ],
)
def test_cli_lang_uk_failure_keeps_both_exports(tmp_path, language_ids, slug, message):
    root = _data_root(tmp_path, json.dumps({"slug_to_id": {slug: 7}}))
    _add_uk(root, language_ids)

    result = _run_cli(root, "--lang", "uk")

    uk_export = root / "content_updates_uk.sql"
    assert uk_export.read_text(encoding="utf-8") == "previous uk export"
    assert (root / "content_updates.sql").read_text(encoding="utf-8") == "previous export"
    assert result.returncode == 1
    assert message in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        (None, "FileNotFoundError"),
        ("{", "JSONDecodeError"),
        ("[]", "TypeError"),
        ("{}", "KeyError"),
        ('{"slug_to_id": []}', "AttributeError"),
        ('{"slug_to_id": {"with-text": "x"}}', "ValueError"),
        ('{"slug_to_id": {}}', "is not written"),
        ('{"slug_to_id": {"no-text": 8}}', "is not written"),
    ],
)
def test_cli_with_nothing_to_export_keeps_the_previous_file(tmp_path, mapping, message):
    root = _data_root(tmp_path, mapping)

    result = _run_cli(root)

    assert (root / "content_updates.sql").read_text(encoding="utf-8") == "previous export"
    assert result.returncode == 1
    assert "opencart_mapping.json" in result.stderr
    assert message in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    ("project_toml", "key"),
    [
        (None, "[opencart] table_prefix"),
        ("[opencart]\nlanguage_ids = { ru = 3 }\n", "[opencart] table_prefix"),
        ('[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { uk = 1 }\n', "language_ids.ru"),
    ],
)
def test_cli_without_opencart_key_stops_before_writing(tmp_path, project_toml, key):
    """[opencart] is checked before the category mapping is read; no file is written."""
    if project_toml is not None:
        (tmp_path / "project.toml").write_text(project_toml, encoding="utf-8")

    result = _run_cli(tmp_path)

    assert result.returncode != 0
    assert key in result.stderr
    assert not (tmp_path / "content_updates.sql").exists()
