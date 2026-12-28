"""extract.export_uk_texts: slug order from the structure CSV, else the uk category folders."""

import os
import subprocess
import sys

from llm_keywords_pipeline.extract import export_uk_texts


def _uk_dirs(root, *slugs):
    uk_dir = root / "uk" / "categories"
    for slug in slugs:
        (uk_dir / slug).mkdir(parents=True)
    return uk_dir


def test_unset_semantics_csv_falls_back_to_uk_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(export_uk_texts, "SEMANTICS_CSV", None)
    monkeypatch.setattr(
        export_uk_texts, "UK_CATEGORIES_DIR", _uk_dirs(tmp_path, "b-slug", "a-slug")
    )

    assert export_uk_texts.get_slugs_in_order() == ["a-slug", "b-slug"]


def test_semantics_csv_sets_slug_order(tmp_path, monkeypatch):
    csv_path = tmp_path / "structure.csv"
    csv_path.write_text("L3: b-slug,,\nkw,,1\nL3: a-slug,,\n", encoding="utf-8")
    monkeypatch.setattr(export_uk_texts, "SEMANTICS_CSV", csv_path)
    monkeypatch.setattr(
        export_uk_texts, "UK_CATEGORIES_DIR", _uk_dirs(tmp_path, "a-slug", "b-slug")
    )

    assert export_uk_texts.get_slugs_in_order() == ["b-slug", "a-slug"]


def test_export_succeeds_with_cp1251_stdout(tmp_path):
    cat = tmp_path / "uk" / "categories" / "cat"
    (cat / "data").mkdir(parents=True)
    (cat / "content").mkdir()
    (cat / "data" / "cat_clean.json").write_text(
        '{"category_name_uk": "Цукерки", "seo_titles": {"h1": "Цукерки"}}', encoding="utf-8"
    )
    (cat / "content" / "cat_uk.md").write_text("# Цукерки ✅\n", encoding="utf-8")

    written = {}
    for encoding in ("utf-8", "cp1251"):
        out = tmp_path / f"{encoding}.csv"
        env = {
            **os.environ,
            "LLM_KEYWORDS_PROJECT_ROOT": str(tmp_path),
            "PYTHONIOENCODING": encoding,
        }
        module = "llm_keywords_pipeline.extract.export_uk_texts"
        result = subprocess.run(
            [sys.executable, "-m", module, "--output", str(out)], env=env, capture_output=True
        )
        assert result.returncode == 0, result.stderr.decode(encoding)
        written[encoding] = out.read_bytes()

    assert "Цукерки ✅".encode() in written["utf-8"]
    assert written["cp1251"] == written["utf-8"]
