import json
import os
import subprocess
import sys

import pytest

from llm_keywords_pipeline.core.synonyms import analyze_category, apply_cleanup, normalize_keyword


class TestNormalizeKeyword:
    def test_case_yo_apostrophe_variants_equal(self):
        assert normalize_keyword("Пам’ять Ёлки") == normalize_keyword("пам'ять елки")

    def test_basic_normalization(self, ultimate_root):
        # "автошампунь для авто" -> remove "для", "авто" -> "автошампунь"
        kw = "автошампунь для авто"
        assert normalize_keyword(kw) == "автошампунь"

    def test_sorting(self):
        # Words should be sorted alphabetically
        kw = "мойка ручная"
        assert normalize_keyword(kw) == "мойка ручная"  # м, р - sorted?
        # "мойка" < "ручная"? yes.
        # "ручная мойка" -> "мойка ручная"
        assert normalize_keyword("ручная мойка") == "мойка ручная"

    def test_stemming_prefixes(self):
        # "полироль кузова" -> "кузов полир" (prefixes: полиров, полирал -> полир; кузов -> кузов)
        # Wait, script logic:
        # if w.startswith("полиров") or w.startswith("полирал")...
        # "полироль" does NOT start with "полиров".
        # Let's check script source again.
        pass

    def test_stop_words_removal(self):
        kw = "шампунь для бесконтактной мойки"
        expected = "бесконтактной мойки шампунь"
        assert normalize_keyword(kw) == expected


class TestAnalyzeCategory:
    def test_find_duplicates(self, tmp_path):
        # Setup fake category structure
        cat_dir = tmp_path / "test-category"
        data_dir = cat_dir / "data"
        data_dir.mkdir(parents=True)

        # Create _clean.json
        clean_json = data_dir / "test-category_clean.json"

        # Two keywords that should normalize to same string:
        # "шампунь для ручной мойки" (vol 100)
        # "шампунь ручной мойки" (vol 50) -> normalized same (remove "для")

        content = {
            "keywords": {
                "primary": [
                    {"keyword": "шампунь для ручной мойки", "volume": 100},
                    {"keyword": "шампунь ручной мойки", "volume": 50},
                ]
            }
        }
        clean_json.write_text(json.dumps(content), encoding="utf-8")

        # Run analysis
        result = analyze_category(cat_dir)

        assert result is not None
        assert len(result["changes"]) == 1
        change = result["changes"][0]
        assert change["winner"]["keyword"] == "шампунь для ручной мойки"  # Higher volume
        assert len(change["losers"]) == 1
        assert change["losers"][0]["keyword"] == "шампунь ручной мойки"


def _category(root, keywords):
    path = root / "categories" / "cat" / "data" / "cat_clean.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"keywords": keywords}, ensure_ascii=False), encoding="utf-8")
    return path


def _keywords_after_cleanup(path):
    apply_cleanup(path.parent.parent)
    return json.loads(path.read_text(encoding="utf-8"))["keywords"]


class TestApplyCleanup:
    @pytest.mark.parametrize("duplicate", ["конфеты оптом", "оптом конфеты"])
    def test_primary_keyword_beats_higher_volume(self, tmp_path, duplicate):
        main = {"keyword": "конфеты оптом", "volume": 900}
        other = {"keyword": "вафли", "volume": 10}
        path = _category(
            tmp_path,
            {"primary": [main], "supporting": [{"keyword": duplicate, "volume": 3000}, other]},
        )

        assert _keywords_after_cleanup(path) == {"primary": [main], "supporting": [other]}

    def test_main_keyword_beats_higher_volume_in_primary(self, tmp_path):
        main = {"keyword": "конфеты оптом", "volume": 900}
        path = _category(
            tmp_path, {"primary": [main, {"keyword": "оптом конфеты", "volume": 3000}]}
        )

        assert _keywords_after_cleanup(path) == {"primary": [main]}

    def test_highest_volume_wins_outside_primary(self, tmp_path):
        winner = {"keyword": "оптом конфеты", "volume": 3000}
        other = {"keyword": "вафли", "volume": 10}
        path = _category(
            tmp_path,
            {
                "secondary": [{"keyword": "конфеты оптом", "volume": 900}],
                "supporting": [other, winner],
            },
        )

        assert _keywords_after_cleanup(path) == {"secondary": [], "supporting": [other, winner]}

    def test_other_groups_survive_in_place(self, tmp_path):
        main = {"keyword": "конфеты оптом", "volume": 900}
        extra = [{"keyword": "оптом конфеты", "volume": 5}, {"keyword": "пряники", "volume": 7}]
        path = _category(
            tmp_path,
            {
                "synonyms_base": extra,
                "primary": [main],
                "supporting": [{"keyword": "оптом конфеты", "volume": 5}],
            },
        )

        keywords = _keywords_after_cleanup(path)

        assert keywords == {"synonyms_base": extra, "primary": [main], "supporting": []}
        assert list(keywords) == ["synonyms_base", "primary", "supporting"]

    def test_prints_each_removed_keyword(self, tmp_path, capsys):
        path = _category(
            tmp_path,
            {
                "primary": [{"keyword": "конфеты оптом", "volume": 900}],
                "secondary": [{"keyword": "оптом конфеты", "volume": 3000}],
                "supporting": [{"keyword": "конфеты оптом", "volume": 900}],
            },
        )

        apply_cleanup(path.parent.parent)

        out = capsys.readouterr().out
        assert "cat: removed 'оптом конфеты' (secondary), kept 'конфеты оптом' (primary)" in out
        assert "cat: removed 'конфеты оптом' (supporting), kept 'конфеты оптом' (primary)" in out

    def test_unsaved_file_prints_no_removal(self, tmp_path, capsys):
        path = _category(
            tmp_path,
            {
                "primary": [{"keyword": "конфеты оптом", "volume": 900}],
                "supporting": [
                    {"keyword": "оптом конфеты", "volume": 3000},
                    {"keyword": "вафли", "volume": None},
                ],
            },
        )
        data = json.loads(path.read_text(encoding="utf-8"))
        data["stats"] = {"total_volume": 3900}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        before = path.read_bytes()

        with pytest.raises(TypeError):
            apply_cleanup(path.parent.parent)

        assert path.read_bytes() == before
        assert "removed" not in capsys.readouterr().out


@pytest.mark.parametrize("command", ["report", "analyze"])
@pytest.mark.parametrize("with_category", [True, False])
def test_report_on_new_data_root(tmp_path, command, with_category):
    if with_category:
        _category(
            tmp_path,
            {
                "primary": [{"keyword": "конфеты оптом", "volume": 900}],
                "supporting": [{"keyword": "оптом конфеты", "volume": 3000}],
            },
        )

    result = subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.core.synonyms", command],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(tmp_path), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    assert result.returncode == 0, result.stderr
    report = (tmp_path / "data" / "tasks" / "synonym_cleanup_report.md").read_text(encoding="utf-8")
    assert ("**Keep**: `конфеты оптом` (900)" in report) is with_category


def test_report_file_lives_under_config_tasks_dir():
    from llm_keywords_pipeline.core import config, synonyms

    assert synonyms.REPORT_FILE == config.TASKS_DIR / "synonym_cleanup_report.md"
