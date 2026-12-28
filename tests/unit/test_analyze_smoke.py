"""Smoke tests for analyze package — issue #14 coverage."""

import json
import os
import subprocess
import sys


class TestAnalyzePackageImports:
    """All analyze submodules must be importable."""

    def test_analyze_importable(self):
        import llm_keywords_pipeline.analyze  # noqa: F401

    def test_duplicates_importable(self):
        from llm_keywords_pipeline.analyze import duplicates  # noqa: F401


class TestNormalizeKeyword:
    """analyze.duplicates.normalize_keyword must handle basic cases."""

    def test_lowercase(self):
        from llm_keywords_pipeline.analyze.duplicates import normalize_keyword

        assert normalize_keyword("Привет Мир") == "привет мир"

    def test_case_yo_apostrophe_variants_are_duplicates(self):
        from llm_keywords_pipeline.analyze.duplicates import find_duplicates_in_keywords

        groups = find_duplicates_in_keywords(
            [{"keyword": "Пам’ять Ёлки"}, {"keyword": "пам'ять елки"}]
        )

        assert len(groups) == 1

    def test_empty_string(self):
        from llm_keywords_pipeline.analyze.duplicates import normalize_keyword

        assert normalize_keyword("") == ""

    def test_returns_string(self):
        from llm_keywords_pipeline.analyze.duplicates import normalize_keyword

        result = normalize_keyword("  купить авто  ")
        assert isinstance(result, str)


class TestFindDuplicatesInKeywords:
    """find_duplicates_in_keywords must return a list."""

    def test_returns_list(self):
        from llm_keywords_pipeline.analyze.duplicates import find_duplicates_in_keywords

        kws = [{"keyword": "авто", "volume": 100}, {"keyword": "машина", "volume": 50}]
        result = find_duplicates_in_keywords(kws)
        assert isinstance(result, list)

    def test_empty_input(self):
        from llm_keywords_pipeline.analyze.duplicates import find_duplicates_in_keywords

        result = find_duplicates_in_keywords([])
        assert result == []


class TestDuplicatesCommand:
    """The command reads the data root, whatever the current directory is."""

    @staticmethod
    def _add_category(root, slug, *keywords):
        data_dir = root / "categories" / slug / "data"
        data_dir.mkdir(parents=True)
        entries = [{"keyword": kw, "volume": 10} for kw in keywords]
        (data_dir / f"{slug}_clean.json").write_text(
            json.dumps({"id": slug, "name": slug, "keywords": {"primary": entries}}),
            encoding="utf-8",
        )

    @staticmethod
    def _run(root, cwd):
        env = {**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"}
        return subprocess.run(
            [sys.executable, "-m", "llm_keywords_pipeline.analyze.duplicates"],
            cwd=cwd,
            env=env,
            capture_output=True,
            encoding="utf-8",
        )

    def test_reads_data_root_not_current_directory(self, tmp_path):
        root, cwd = tmp_path / "root", tmp_path / "cwd"
        self._add_category(root, "in-root", "Главный", "главный")
        self._add_category(cwd, "in-cwd", "Другой", "другой")

        result = self._run(root, cwd)

        assert "(`in-root`)" in result.stdout
        assert "in-cwd" not in result.stdout
        assert result.returncode == 0, result.stderr

    def test_no_categories_fails(self, tmp_path):
        result = self._run(tmp_path, tmp_path)

        assert result.returncode == 1
        assert str(tmp_path / "categories") in result.stderr
        assert "Дублей не найдено" not in result.stdout

    def test_categories_without_duplicates_pass(self, tmp_path):
        self._add_category(tmp_path, "sample", "главный", "другой")

        result = self._run(tmp_path, tmp_path)

        assert result.returncode == 0, result.stderr
        assert "Дублей не найдено" in result.stdout
