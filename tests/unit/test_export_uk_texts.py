"""extract.export_uk_texts: exported fields, slug order and categories left out."""

import csv
import json
import os
import shutil
import subprocess
import sys

import pytest

from llm_keywords_pipeline.extract import export_uk_texts
from tests.fixtures.real_data import (
    UK_FIXTURE_CLEAN,
    UK_FIXTURE_CONTENT,
    UK_FIXTURE_META,
    UK_FIXTURE_SLUG,
)

BOM = b"\xef\xbb\xbf"


def _uk_dirs(root, *slugs):
    uk_dir = root / "uk" / "categories"
    for slug in slugs:
        (uk_dir / slug).mkdir(parents=True)
    return uk_dir


def test_unset_semantics_csv_falls_back_to_uk_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(export_uk_texts.config, "SEMANTICS_CSV", None)
    monkeypatch.setattr(
        export_uk_texts, "UK_CATEGORIES_DIR", _uk_dirs(tmp_path, "b-slug", "a-slug")
    )

    assert export_uk_texts.get_slugs_in_order() == ["a-slug", "b-slug"]


def test_semantics_csv_sets_slug_order(tmp_path, monkeypatch):
    csv_path = tmp_path / "structure.csv"
    csv_path.write_text("L3: b-slug,,\nkw,,1\nL3: a-slug,,\n", encoding="utf-8")
    monkeypatch.setattr(export_uk_texts.config, "SEMANTICS_CSV", csv_path)
    monkeypatch.setattr(
        export_uk_texts, "UK_CATEGORIES_DIR", _uk_dirs(tmp_path, "a-slug", "b-slug")
    )

    assert export_uk_texts.get_slugs_in_order() == ["b-slug", "a-slug"]


def _add_category(root, slug):
    """Put the UK fixture into the documented layout under slug; return its three files."""
    cat = root / "uk" / "categories" / slug
    files = {
        "clean": (UK_FIXTURE_CLEAN, cat / "data" / f"{slug}_clean.json"),
        "meta": (UK_FIXTURE_META, cat / "meta" / f"{slug}_meta.json"),
        "content": (UK_FIXTURE_CONTENT, cat / "content" / f"{slug}_uk.md"),
    }
    for source, target in files.values():
        target.parent.mkdir(parents=True)
        shutil.copyfile(source, target)
    return {name: target for name, (_, target) in files.items()}


def _structure_csv(root, text, project=""):
    (root / "project.toml").write_text(
        f'[paths]\nsemantics_csv = "structure.csv"\n{project}', encoding="utf-8"
    )
    (root / "structure.csv").write_text(text, encoding="utf-8")
    return root / "structure.csv"


def _export(root, encoding="utf-8"):
    """Run the command on root; return the process and the output CSV path."""
    out = root / f"{encoding}.csv"
    env = {**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": encoding}
    module = "llm_keywords_pipeline.extract.export_uk_texts"
    result = subprocess.run(
        [sys.executable, "-m", module, "--output", str(out)],
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    return result, out


def _rows(out):
    with out.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_export_takes_h1_meta_and_main_keyword_from_category_files(tmp_path):
    _add_category(tmp_path, UK_FIXTURE_SLUG)

    result, out = _export(tmp_path)

    assert result.returncode == 0, result.stderr
    clean = json.loads(UK_FIXTURE_CLEAN.read_text(encoding="utf-8"))
    meta = json.loads(UK_FIXTURE_META.read_text(encoding="utf-8"))
    [row] = _rows(out)
    text = row.pop("text_md")
    assert row == {
        "slug": UK_FIXTURE_SLUG,
        "language": "uk",
        "category_name_uk": clean["name"],
        "h1": meta["h1"],
        "main_keyword": clean["keywords"]["primary"][0]["keyword"],
        "meta_title": meta["meta"]["title"],
        "meta_description": meta["meta"]["description"],
    }
    assert text.strip() == UK_FIXTURE_CONTENT.read_text(encoding="utf-8").strip()


def test_category_without_keywords_exports_an_empty_main_keyword(tmp_path):
    files = _add_category(tmp_path, "cat")
    files["clean"].write_text('{"name": "Цукерки", "keywords": {"primary": []}}', encoding="utf-8")

    result, out = _export(tmp_path)

    assert result.returncode == 0, result.stderr
    assert [row["main_keyword"] for row in _rows(out)] == [""]


def test_category_name_uk_key_wins_over_name(tmp_path):
    files = _add_category(tmp_path, "cat")
    files["clean"].write_text(
        '{"name": "Конфеты", "category_name_uk": "Цукерки"}', encoding="utf-8"
    )

    result, out = _export(tmp_path)

    assert result.returncode == 0, result.stderr
    assert [row["category_name_uk"] for row in _rows(out)] == ["Цукерки"]


def test_structure_csv_names_map_through_ru_then_uk_slugs_then_slugify(tmp_path):
    for slug in ("ru-slug", "uk-slug", "shampun"):
        _add_category(tmp_path, slug)
    _structure_csv(
        tmp_path,
        "L3: Шампунь,,\nL3: Шоколадні цукерки,,\nL3: Мягкие конфеты,,\n",
        '[slugs.ru]\n"Мягкие конфеты" = "ru-slug"\n[slugs.uk]\n"Шоколадні цукерки" = "uk-slug"\n',
    )

    result, out = _export(tmp_path)

    assert result.returncode == 0, result.stderr
    assert [row["slug"] for row in _rows(out)] == ["shampun", "uk-slug", "ru-slug"]
    assert "Not in the structure CSV" not in result.stdout


def test_categories_skipped_by_folder_or_structure_csv_are_named_and_fail(tmp_path):
    for slug in ("listed", "extra"):
        _add_category(tmp_path, slug)
    _structure_csv(tmp_path, "L3: listed,,\nL3: no-folder,,\n")

    result, out = _export(tmp_path)

    assert result.returncode == 1
    folder = tmp_path / "uk" / "categories"
    assert f"Not in the structure CSV, not exported: {folder / 'extra'}\n" in result.stdout
    assert f"without a folder, not exported: {folder / 'no-folder'}\n" in result.stdout
    assert "[slugs.uk]" in result.stdout
    assert [row["slug"] for row in _rows(out)] == ["listed"]


def test_structure_csv_that_lists_no_uk_folder_fails_and_prints_them(tmp_path):
    _add_category(tmp_path, "extra")
    _structure_csv(tmp_path, "L3: other,,\n")

    result, out = _export(tmp_path)

    assert result.returncode == 1
    folder = tmp_path / "uk" / "categories" / "extra"
    assert f"Not in the structure CSV, not exported: {folder}\n" in result.stdout
    assert not out.exists()


def test_missing_structure_csv_file_is_named_and_every_uk_folder_exported(tmp_path):
    for slug in ("b-slug", "a-slug"):
        _add_category(tmp_path, slug)
    structure = _structure_csv(tmp_path, "")
    structure.unlink()

    result, out = _export(tmp_path)

    assert result.returncode == 1
    assert f"No structure CSV, folders go by name: {structure}\n" in result.stdout
    assert [row["slug"] for row in _rows(out)] == ["a-slug", "b-slug"]


@pytest.mark.parametrize("with_bom", ["clean", "meta", "content", "structure"])
def test_file_with_bom_exports_the_same_rows(tmp_path, with_bom):
    files = _add_category(tmp_path, "first")
    _add_category(tmp_path, "second")
    files["structure"] = _structure_csv(tmp_path, "L3: first,,\nL3: second,,\n")
    result, out = _export(tmp_path)
    assert result.returncode == 0, result.stderr
    expected = _rows(out)
    assert [row["slug"] for row in expected] == ["first", "second"]

    files[with_bom].write_bytes(BOM + files[with_bom].read_bytes())
    result, out = _export(tmp_path)

    assert result.returncode == 0, result.stderr
    assert _rows(out) == expected


def test_every_missing_file_is_named_and_nothing_exported(tmp_path):
    first, second = _add_category(tmp_path, "a-slug"), _add_category(tmp_path, "b-slug")
    _add_category(tmp_path, "c-slug")
    for path in (first["meta"], second["clean"], second["content"]):
        path.unlink()

    result, out = _export(tmp_path)

    assert result.returncode == 1
    assert result.stderr.splitlines() == [
        f"Missing meta: {first['meta']}",
        f"Missing JSON: {second['clean']}",
        f"Missing content: {second['content']}",
        "Nothing is exported",
    ]
    assert not out.exists()


@pytest.mark.parametrize("name", ["clean", "meta", "content"])
def test_missing_files_are_named_when_another_file_is_broken(tmp_path, name):
    broken = _add_category(tmp_path, "a-slug")
    broken[name].write_bytes(b"\xff")
    missing = _add_category(tmp_path, "b-slug")
    for path in missing.values():
        path.unlink()

    result, out = _export(tmp_path)

    assert result.returncode == 1
    assert result.stderr.splitlines() == [
        f"Missing JSON: {missing['clean']}",
        f"Missing meta: {missing['meta']}",
        f"Missing content: {missing['content']}",
        "Nothing is exported",
    ]
    assert not out.exists()


def test_top_level_meta_is_exported(tmp_path):
    files = _add_category(tmp_path, "cat")
    files["meta"].write_text('{"h1": "H", "title": "T", "description": "D"}', encoding="utf-8")

    result, out = _export(tmp_path)

    assert result.returncode == 0, result.stderr
    [row] = _rows(out)
    assert (row["h1"], row["meta_title"], row["meta_description"]) == ("H", "T", "D")


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("clean", b"{"),
        ("meta", b""),
        ("meta", b"[]"),
        ("content", "# Піна".encode("cp1251")),
        ("structure", "L3: Піна,,".encode("cp1251")),
    ],
)
def test_broken_file_is_named_in_one_line(tmp_path, name, body):
    files = _add_category(tmp_path, "cat")
    files["structure"] = _structure_csv(tmp_path, "L3: cat,,\n")
    files[name].write_bytes(body)

    result, out = _export(tmp_path)

    assert result.returncode == 1
    [line] = result.stderr.splitlines()
    assert line.startswith(f"{files[name]}: ")
    assert not out.exists()


def test_output_that_is_a_folder_is_named_in_one_line(tmp_path):
    _add_category(tmp_path, "cat")
    folder = tmp_path / "utf-8.csv"
    folder.mkdir()

    result, _ = _export(tmp_path)

    assert result.returncode == 1
    [line] = result.stderr.splitlines()
    assert line.startswith(f"{folder}: cannot write")


def test_export_succeeds_with_cp1251_stdout(tmp_path):
    files = _add_category(tmp_path, "cat")
    files["content"].write_text("# Цукерки ✅\n", encoding="utf-8")

    written = {}
    for encoding in ("utf-8", "cp1251"):
        result, out = _export(tmp_path, encoding)
        assert result.returncode == 0, result.stderr
        written[encoding] = out.read_bytes()

    assert "Цукерки ✅".encode() in written["utf-8"]
    assert written["cp1251"] == written["utf-8"]
