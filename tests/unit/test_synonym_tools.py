import json
import os
import subprocess
import sys

import pytest

from llm_keywords_pipeline.core import synonyms
from llm_keywords_pipeline.core.synonyms import analyze_category, apply_cleanup
from llm_keywords_pipeline.sync import merge_master, semantics


class TestAnalyzeCategory:
    def test_find_duplicates(self, tmp_path):
        # Setup fake category structure
        cat_dir = tmp_path / "test-category"
        data_dir = cat_dir / "data"
        data_dir.mkdir(parents=True)

        # Create _clean.json
        clean_json = data_dir / "test-category_clean.json"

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
        result = analyze_category(cat_dir, "ru")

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


def _after_cleanup(path, lang="ru"):
    apply_cleanup(analyze_category(path.parent.parent, lang))
    return json.loads(path.read_text(encoding="utf-8"))


def _keywords_after_cleanup(path):
    return _after_cleanup(path)["keywords"]


def _after_merge_and_sync(root, path):
    csv, categories = str(root / "master.csv"), str(root / "categories")
    merge_master.main(["--output", csv, "--categories", categories])
    semantics.main(["--csv", csv, "--categories-dir", categories, "--apply"])
    return json.loads(path.read_text(encoding="utf-8"))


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

    def test_winner_after_the_main_keyword_survives_in_order(self, tmp_path):
        main = {"keyword": "вафли", "volume": 10}
        winner = {"keyword": "конфеты оптом", "volume": 900}
        path = _category(
            tmp_path,
            {
                "primary": [main, winner],
                "supporting": [{"keyword": "оптом конфеты", "volume": 3000}],
            },
        )

        assert _keywords_after_cleanup(path) == {"primary": [main, winner], "supporting": []}

    @pytest.mark.parametrize("empty", [{"volume": None}, {}], ids=["null", "missing"])
    def test_empty_volume_loses_to_a_real_one(self, tmp_path, empty):
        winner = {"keyword": "оптом конфеты", "volume": 1}
        other = {"keyword": "вафли", **empty}
        path = _category(
            tmp_path, {"secondary": [{"keyword": "конфеты оптом", **empty}, winner, other]}
        )

        assert _keywords_after_cleanup(path) == {"secondary": [winner, other]}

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

    def test_prints_each_moved_keyword(self, tmp_path, capsys):
        path = _category(
            tmp_path,
            {
                "primary": [{"keyword": "конфеты оптом", "volume": 900}],
                "secondary": [{"keyword": "оптом конфеты", "volume": 3000}],
                "supporting": [{"keyword": "конфеты оптом", "volume": 900}],
            },
        )

        apply_cleanup(analyze_category(path.parent.parent, "ru"))

        out = capsys.readouterr().out
        assert (
            "cat: moved 'оптом конфеты' (secondary) to synonyms, kept 'конфеты оптом' (primary)"
            in out
        )
        assert (
            "cat: moved 'конфеты оптом' (supporting) to synonyms, kept 'конфеты оптом' (primary)"
            in out
        )

    def test_prints_changed_stats(self, tmp_path, capsys):
        entries = [{"keyword": "конфеты оптом", "volume": 9}, {"keyword": "оптом конфеты"}]
        path = _category(tmp_path, {"primary": entries})
        data = {"keywords": {"primary": entries}, "stats": {"after": 2, "total_volume": 9}}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        apply_cleanup(analyze_category(path.parent.parent, "ru"))

        out = capsys.readouterr().out
        assert "stats {'after': 2, 'total_volume': 9} → {'after': 1, 'total_volume': 9}" in out

    def test_unsaved_file_prints_no_move(self, tmp_path, capsys):
        path = _category(
            tmp_path,
            {
                "primary": [{"keyword": "конфеты оптом", "volume": 900}],
                "supporting": [{"keyword": "оптом конфеты", "volume": 3000}],
            },
        )
        # a lone surrogate reads from its JSON escape but cannot be encoded back
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("{", '{"name": "\\ud800", ', 1), encoding="utf-8")
        before = path.read_bytes()

        with pytest.raises(UnicodeEncodeError):
            apply_cleanup(analyze_category(path.parent.parent, "ru"))

        assert path.read_bytes() == before
        assert "moved" not in capsys.readouterr().out


class TestLoserBecomesSynonym:
    MAIN = {"keyword": "конфеты оптом", "volume": 900}
    LOSER = {
        "keyword": "оптом конфеты",
        "volume": 3000,
        "intent": "commercial",
        "use_in": "meta_only",
    }

    def test_it_keeps_its_fields(self, tmp_path):
        path = _category(tmp_path, {"primary": [self.MAIN], "commercial": [self.LOSER]})

        data = _after_cleanup(path)

        assert data["keywords"] == {"primary": [self.MAIN], "commercial": []}
        assert data["synonyms"] == [self.LOSER]

    def test_same_loser_from_two_groups_is_one_synonym(self, tmp_path):
        small = {"keyword": "оптом конфеты", "volume": 5}
        path = _category(
            tmp_path, {"primary": [self.MAIN], "secondary": [self.LOSER], "supporting": [small]}
        )

        assert _after_cleanup(path)["synonyms"] == [self.LOSER]

    @pytest.mark.parametrize("place", ["synonyms", "supporting"])
    def test_another_spelling_is_a_synonym_of_its_own(self, tmp_path, place):
        """One of the two spellings is a synonym already, or both lose in one cleanup."""
        main = {"keyword": "щётка", "volume": 900}
        moved = {"keyword": "щётки", "volume": 300, "intent": "commercial"}
        other = {"keyword": "щетки", "volume": 100, "use_in": "content"}
        path = _category(tmp_path, {"primary": [main], "secondary": [moved], "supporting": []})
        data = json.loads(path.read_text(encoding="utf-8"))
        (data["keywords"] if place == "supporting" else data)[place] = [other]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        cleaned = _after_cleanup(path)

        assert cleaned["keywords"] == {"primary": [main], "secondary": [], "supporting": []}
        assert sorted(cleaned["synonyms"], key=lambda s: s["volume"]) == [other, moved]
        assert _after_merge_and_sync(tmp_path, path) == cleaned

    @pytest.mark.parametrize(
        ("volume", "loser_volume", "highest"),
        [(None, 3000, 3000), (10, 3000, 3000), (5000, 3000, 5000)]
        + [(None, 0, 0), (0, None, 0), (None, None, None)],
    )
    def test_a_synonym_the_file_has_is_not_repeated(self, tmp_path, volume, loser_volume, highest):
        loser = {**self.LOSER, "volume": loser_volume}
        path = _category(tmp_path, {"primary": [self.MAIN], "secondary": [loser]})
        data = json.loads(path.read_text(encoding="utf-8"))
        data["synonyms"] = [{"keyword": "оптом конфеты", "volume": volume, "use_in": "content"}]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        assert _after_cleanup(path)["synonyms"] == [
            {**self.LOSER, "volume": highest, "use_in": "content"}
        ]

    def test_flat_list_of_an_old_file(self, tmp_path, capsys):
        """Its main keyword is the first one with the highest volume, a shorter one or not."""
        main = {"keyword": "конфеты для оптом", "volume": 900}
        other = {"keyword": "вафли", "volume": 10}
        path = _category(tmp_path, [other, main, self.MAIN])

        data = _after_cleanup(path)

        assert (data["keywords"], data["synonyms"]) == ([other, main], [self.MAIN])
        out = capsys.readouterr().out
        assert "moved 'конфеты оптом' to synonyms, kept 'конфеты для оптом'\n" in out

    def test_merge_and_sync_leave_it_a_synonym(self, tmp_path):
        exact = {"keyword": "конфеты оптом", "volume": 7}
        groups = {"primary": [self.MAIN], "secondary": [self.LOSER], "supporting": [exact]}
        path = _category(tmp_path, groups)
        cleaned = _after_cleanup(path)
        assert cleaned["synonyms"] == [self.LOSER, exact]

        assert _after_merge_and_sync(tmp_path, path) == cleaned


@pytest.mark.parametrize(
    ("lang", "first", "second", "same"),
    [
        ("ru", "конфеты ёлка", "Конфеты  елка", True),
        ("ru", "конфеты оптом", "конфеты оптом!", True),
        ("ru", "шоколадная конфета", "шоколадные конфеты", True),
        ("ru", "конфеты от кашля", "конфеты для кашля", True),
        ("uk", "цукерки від кашлю", "цукерки для кашлю", True),
        ("uk", "цукерки з печивом", "цукерки печивом", True),
        ("uk", "цукерки без цукру", "цукерки цукру", False),
        ("ru", "конфеты 5 кг 2 шт", "конфеты 2 кг 5 шт", False),
    ],
)
def test_which_keywords_are_duplicates(tmp_path, lang, first, second, same):
    path = _category(tmp_path, {"primary": [{"keyword": first}, {"keyword": second}]})

    changes = analyze_category(path.parent.parent, lang)["changes"]

    assert bool(changes) is same


class TestAllCategories:
    DUPLICATES = {
        "primary": [{"keyword": "конфеты оптом", "volume": 900}],
        "supporting": [{"keyword": "оптом конфеты", "volume": None}, {"keyword": "оптом конфеты"}],
    }

    @pytest.fixture
    def root(self, tmp_path, monkeypatch):
        monkeypatch.setattr(synonyms, "CATEGORIES_DIR", tmp_path / "categories")
        monkeypatch.setattr(synonyms, "REPORT_FILE", tmp_path / "report.md")
        return tmp_path

    def _broken(self, root):
        broken = root / "categories" / "zzz" / "data" / "zzz_clean.json"
        broken.parent.mkdir(parents=True)
        broken.write_text("{", encoding="utf-8")
        return broken

    def test_cleanup_reads_a_bom(self, root):
        path = _category(root, self.DUPLICATES)
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        synonyms.run_cleanup()
        assert json.loads(path.read_text(encoding="utf-8"))["keywords"]["supporting"] == []

    def test_cleanup_with_a_broken_file_writes_nothing(self, root, capsys):
        path = _category(root, self.DUPLICATES)
        broken = self._broken(root)
        before = path.read_bytes()
        with pytest.raises(SystemExit) as exc:
            synonyms.run_cleanup()
        assert str(exc.value.code).startswith(f"❌ Nothing written: {broken}: ")
        assert path.read_bytes() == before
        assert "moved" not in capsys.readouterr().out

    def test_report_shows_an_unknown_volume_as_a_dash_and_stops_on_a_broken_file(self, root):
        _category(root, self.DUPLICATES)
        broken = self._broken(root)
        with pytest.raises(SystemExit) as exc:
            synonyms.generate_report()
        assert str(exc.value.code).startswith(f"❌ Not in the report: {broken}: ")
        assert "\n" not in str(exc.value.code)
        report = (root / "report.md").read_text(encoding="utf-8")
        assert "**Move to synonyms**: `оптом конфеты` (-), `оптом конфеты` (-)" in report

    def test_report_keeps_a_known_zero(self, root):
        _category(root, {"primary": [{"keyword": "вафли", "volume": 0}, {"keyword": "вафля"}]})
        synonyms.generate_report()
        report = (root / "report.md").read_text(encoding="utf-8")
        assert "**Keep**: `вафли` (0) vs **Move to synonyms**: `вафля` (-)" in report

    @pytest.mark.parametrize("command", ["generate_report", "run_cleanup"])
    def test_a_category_without_its_file_is_named(self, root, capsys, command):
        _category(root, self.DUPLICATES)
        (root / "categories" / "typo").mkdir()
        getattr(synonyms, command)()
        path = root / "categories" / "typo" / "data" / "typo_clean.json"
        assert f"⚠️  typo: skipped, no {path}\n" in capsys.readouterr().out


def _run_process(root, *command, stdin=""):
    return subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.core.synonyms", *command],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        input=stdin,
        capture_output=True,
        encoding="utf-8",
    )


@pytest.mark.parametrize("command", ["report", "analyze"])
def test_report_on_new_data_root(tmp_path, command):
    _category(tmp_path, TestAllCategories.DUPLICATES)

    result = _run_process(tmp_path, command)

    assert result.returncode == 0, result.stderr
    report = (tmp_path / "data" / "tasks" / "synonym_cleanup_report.md").read_text(encoding="utf-8")
    assert "**Keep**: `конфеты оптом` (900)" in report


@pytest.mark.parametrize("command", ["report", "analyze", "cleanup"])
def test_no_categories_folder_is_one_line_and_writes_nothing(tmp_path, command):
    result = _run_process(tmp_path, command, stdin="yes\n")

    assert result.returncode == 1
    assert result.stderr == f"❌ Directory not found: {tmp_path / 'categories'}\n"
    assert list(tmp_path.iterdir()) == []


def test_no_command_prints_the_help_without_a_categories_folder(tmp_path):
    result = _run_process(tmp_path)

    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.startswith("usage: ")


def test_cleanup_without_a_terminal_says_how_to_answer(tmp_path):
    path = _category(tmp_path, TestAllCategories.DUPLICATES)
    before = path.read_bytes()

    result = _run_process(tmp_path, "cleanup")

    assert result.returncode == 1
    assert result.stderr == (
        "❌ Nothing written, no answer. Check the report, then without a terminal: "
        "echo yes | uv run llm-keywords synonyms cleanup --lang ru\n"
    )
    assert path.read_bytes() == before


def test_report_file_lives_under_config_tasks_dir():
    from llm_keywords_pipeline.core import config, synonyms

    assert synonyms.REPORT_FILE == config.TASKS_DIR / "synonym_cleanup_report.md"
