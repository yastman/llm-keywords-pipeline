# tests/unit/test_sync_semantics.py
"""Tests for sync.semantics"""

import json
import sys

import pytest

from llm_keywords_pipeline.core.clean_json import write_json_atomic
from llm_keywords_pipeline.sync.semantics import (
    build_keywords_list,
    build_synonyms_list,
    find_clean_json_path,
    group_by_category,
    load_master_csv,
    main,
    sync_category,
)


class TestGroupByCategory:
    """Test grouping rows by category."""

    def test_groups_correctly(self):
        """Should group rows by category."""
        rows = [
            {"category": "cat1", "keyword": "a"},
            {"category": "cat2", "keyword": "b"},
            {"category": "cat1", "keyword": "c"},
        ]
        grouped = group_by_category(rows)

        assert len(grouped) == 2
        assert len(grouped["cat1"]) == 2
        assert len(grouped["cat2"]) == 1


class TestFindCleanJsonPath:
    """Test finding _clean.json path for category."""

    def test_finds_direct_path(self, tmp_path):
        """Should find _clean.json in direct category folder."""
        cat_dir = tmp_path / "categories" / "test-cat" / "data"
        cat_dir.mkdir(parents=True)
        clean_file = cat_dir / "test-cat_clean.json"
        clean_file.write_text("{}", encoding="utf-8")

        result = find_clean_json_path("test-cat", tmp_path / "categories")
        assert result == clean_file

    def test_finds_nested_path(self, tmp_path):
        """Should find _clean.json in nested category folder."""
        cat_dir = tmp_path / "categories" / "parent" / "child" / "data"
        cat_dir.mkdir(parents=True)
        clean_file = cat_dir / "child_clean.json"
        clean_file.write_text("{}", encoding="utf-8")

        result = find_clean_json_path("child", tmp_path / "categories")
        assert result == clean_file


class TestBuildKeywordsList:
    """Test building keywords list from rows."""

    def test_builds_sorted_list(self):
        """Should build list sorted by volume DESC."""
        rows = [
            {"keyword": "low", "volume": 10, "type": "keyword", "use_in": ""},
            {"keyword": "high", "volume": 100, "type": "keyword", "use_in": ""},
        ]
        result = build_keywords_list(rows)

        assert len(result) == 2
        assert result[0]["keyword"] == "high"
        assert result[0]["volume"] == 100

    def test_excludes_synonyms(self):
        """Should exclude synonym type."""
        rows = [
            {"keyword": "kw", "volume": 100, "type": "keyword", "use_in": ""},
            {"keyword": "syn", "volume": 50, "type": "synonym", "use_in": ""},
        ]
        result = build_keywords_list(rows)

        assert len(result) == 1
        assert result[0]["keyword"] == "kw"


class TestBuildSynonymsList:
    """Test building synonyms list from rows."""

    def test_builds_sorted_list(self):
        """Should build list sorted by volume DESC."""
        rows = [
            {"keyword": "syn1", "volume": 10, "type": "synonym", "use_in": ""},
            {"keyword": "syn2", "volume": 50, "type": "synonym", "use_in": "meta_only"},
        ]
        result = build_synonyms_list(rows)

        assert len(result) == 2
        assert result[0]["keyword"] == "syn2"
        assert result[0]["use_in"] == "meta_only"


class TestSyncCategory:
    """Test syncing single category."""

    def test_preserves_existing_fields(self, tmp_path):
        """Should preserve id, name, parent_id, entities, micro_intents."""
        cat_dir = tmp_path / "categories" / "test-cat" / "data"
        cat_dir.mkdir(parents=True)

        existing = {
            "id": "test-cat",
            "name": "Test Category",
            "parent_id": "parent",
            "entities": ["entity1"],
            "micro_intents": ["intent1"],
            "keywords": [{"keyword": "old", "volume": 1}],
            "synonyms": [],
        }
        clean_file = cat_dir / "test-cat_clean.json"
        clean_file.write_text(json.dumps(existing, ensure_ascii=False), encoding="utf-8")

        rows = [
            {"keyword": "new", "volume": 100, "type": "keyword", "use_in": ""},
        ]

        stats = sync_category("test-cat", rows, tmp_path / "categories")
        write_json_atomic(stats["path"], stats["data"])

        result = json.loads(clean_file.read_text(encoding="utf-8"))
        assert result["name"] == "Test Category"
        assert result["parent_id"] == "parent"
        assert result["entities"] == ["entity1"]
        assert result["micro_intents"] == ["intent1"]
        assert result["keywords"][0]["keyword"] == "new"

    def test_planning_does_not_write(self, tmp_path):
        """sync_category only prepares the change."""
        cat_dir = tmp_path / "categories" / "test-cat" / "data"
        cat_dir.mkdir(parents=True)

        existing = {"id": "test-cat", "keywords": [{"keyword": "old", "volume": 1}]}
        clean_file = cat_dir / "test-cat_clean.json"
        clean_file.write_text(json.dumps(existing), encoding="utf-8")
        original_content = clean_file.read_text()

        rows = [{"keyword": "new", "volume": 100, "type": "keyword", "use_in": ""}]

        sync_category("test-cat", rows, tmp_path / "categories")

        assert clean_file.read_text() == original_content


class TestSyncStatsTotals:
    """stats totals follow the synced keyword entries."""

    def _sync(self, tmp_path, data, rows):
        cat_dir = tmp_path / "categories" / "test-cat" / "data"
        cat_dir.mkdir(parents=True)
        clean_file = cat_dir / "test-cat_clean.json"
        clean_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        stats = sync_category("test-cat", rows, tmp_path / "categories")
        write_json_atomic(stats["path"], stats["data"])
        return json.loads(clean_file.read_text(encoding="utf-8"))

    def test_grouped_keywords_recompute_total_volume(self, tmp_path):
        data = {
            "id": "test-cat",
            "keywords": {
                "primary": [{"keyword": "a", "volume": 10}],
                "secondary": [{"keyword": "b", "volume": 5}, {"keyword": "gone", "volume": 7}],
            },
            "stats": {"before": 3, "after": 3, "total_volume": 22},
        }
        rows = [
            {"keyword": "a", "volume": 100, "type": "keyword", "use_in": ""},
            {"keyword": "b", "volume": 5, "type": "keyword", "use_in": ""},
            {"keyword": "new", "volume": 30, "type": "keyword", "use_in": ""},
            {"keyword": "syn", "volume": 1000, "type": "synonym", "use_in": ""},
        ]
        result = self._sync(tmp_path, data, rows)
        assert result["stats"] == {"before": 3, "after": 3, "total_volume": 135}

    def test_after_follows_changed_keyword_count(self, tmp_path):
        data = {
            "id": "test-cat",
            "keywords": {"primary": [{"keyword": "a", "volume": 10}]},
            "stats": {"before": 1, "after": 1, "total_volume": 10},
        }
        rows = [
            {"keyword": "a", "volume": 10, "type": "keyword", "use_in": ""},
            {"keyword": "b", "volume": 5, "type": "keyword", "use_in": ""},
        ]
        result = self._sync(tmp_path, data, rows)
        assert result["stats"] == {"before": 1, "after": 2, "total_volume": 15}

    def test_stats_without_after_gets_none(self, tmp_path):
        data = {
            "id": "test-cat",
            "keywords": {"primary": [{"keyword": "a", "volume": 10}]},
            "stats": {"total_volume": 10},
        }
        rows = [{"keyword": "a", "volume": 20, "type": "keyword", "use_in": ""}]
        assert self._sync(tmp_path, data, rows)["stats"] == {"total_volume": 20}

    def test_no_stats_not_added(self, tmp_path):
        data = {"id": "test-cat", "keywords": {"primary": [{"keyword": "a", "volume": 10}]}}
        rows = [{"keyword": "a", "volume": 100, "type": "keyword", "use_in": ""}]
        assert "stats" not in self._sync(tmp_path, data, rows)


HEADER = "keyword,volume,category,type,use_in"


class TestLoadMasterCsv:
    """Test loading master CSV."""

    def test_empty_volume_is_not_zero(self, tmp_path):
        """An empty volume cell is unknown (None), a 0 is a volume."""
        csv_path = tmp_path / "master.csv"
        csv_path.write_text(
            "keyword,volume,category,type,use_in\na,,cat1,keyword,\nb,0,cat1,keyword,\n",
            encoding="utf-8",
        )

        rows = load_master_csv(csv_path)

        assert [r["volume"] for r in rows] == [None, 0]

    @pytest.mark.parametrize("space", [" ", "\u00a0", "\u202f"], ids=["space", "nbsp", "narrow"])
    def test_volume_with_a_space(self, tmp_path, space):
        csv_path = tmp_path / "master.csv"
        csv_path.write_text(f"{HEADER}\na,1{space}900,cat,keyword,\n", encoding="utf-8")

        assert [r["volume"] for r in load_master_csv(csv_path)] == [1900]

    def test_semicolons_read_as_commas(self, tmp_path):
        text = f"{HEADER}\na,5,cat,keyword,meta_only\nb,,cat,synonym,\n"
        comma, semicolon = tmp_path / "comma.csv", tmp_path / "semicolon.csv"
        comma.write_text(text, encoding="utf-8")
        semicolon.write_text(text.replace(",", ";"), encoding="utf-8")

        rows = load_master_csv(semicolon)

        assert rows == load_master_csv(comma)
        assert [(r["keyword"], r["volume"]) for r in rows] == [("a", 5), ("b", None)]

    def test_missing_use_in_column_is_read(self, tmp_path):
        csv_path = tmp_path / "master.csv"
        csv_path.write_text("keyword,volume,category,type\na,1,cat,keyword\n", encoding="utf-8")

        assert [r["keyword"] for r in load_master_csv(csv_path)] == ["a"]

    def test_row_without_a_keyword_is_skipped_and_counted(self, tmp_path, capsys):
        csv_path = tmp_path / "master.csv"
        rows = ["a,1,cat,keyword,", ",40,cat,keyword,", " ,-,cat,keyword,", ",,,,"]
        csv_path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")

        assert [r["keyword"] for r in load_master_csv(csv_path)] == ["a"]
        assert "rows without a keyword, skipped: 3" in capsys.readouterr().out


class TestCommand:
    """The command on a CSV and _clean.json files: printed changes and written files."""

    @pytest.fixture
    def run(self, tmp_path, monkeypatch, capsys):
        def _run(files: dict[str, dict], csv_rows: list[str], *args: str) -> tuple[str, dict]:
            root = tmp_path / "categories"
            root.mkdir(exist_ok=True)
            for slug, data in files.items():
                path = root / slug / "data" / f"{slug}_clean.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            csv_path = tmp_path / "master.csv"
            lines = ["keyword,volume,category,type,use_in", *csv_rows]
            csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            argv = ["sync", "--csv", str(csv_path), "--categories-dir", str(root), *args]
            monkeypatch.setattr(sys, "argv", argv)
            main()
            return capsys.readouterr().out, self.read_all(tmp_path)

        return _run

    @staticmethod
    def read_all(tmp_path) -> dict:
        return {
            p.name.removesuffix("_clean.json"): json.loads(p.read_text(encoding="utf-8-sig"))
            for p in (tmp_path / "categories").rglob("*_clean.json")
        }

    @staticmethod
    def names(data: dict) -> dict:
        return {g: [k["keyword"] for k in items] for g, items in data["keywords"].items()}

    @pytest.mark.parametrize("args", [(), ("--apply",)], ids=["dry-run", "apply"])
    def test_prints_every_added_dropped_and_changed_key(self, run, args):
        data = {
            "keywords": {
                "primary": [{"keyword": "главный", "volume": 10}],
                "secondary": [{"keyword": "старый", "volume": 5}],
            },
            "synonyms": [{"keyword": "син", "volume": 1}],
        }
        rows = ["главный,20,cat,keyword,", "новый,5,cat,keyword,", "син,1,cat,synonym,content"]
        out, files = run({"cat": data}, rows, *args)

        assert "~ keyword 'главный' [primary]: volume 10 → 20" in out
        assert "- keyword 'старый' [secondary] (5)" in out
        assert "+ keyword 'новый' [supporting] (5)" in out
        assert "~ synonym 'син': use_in None → 'content'" in out
        assert f"{'Updated' if args else 'Would update'}: 1 categories" in out
        assert "Keywords: +1 / -1 / ~1" in out
        assert (files["cat"] == data) is (not args)

    @pytest.mark.parametrize(
        "keywords",
        [{"primary": [{"keyword": "a", "volume": 1}]}, [{"keyword": "a", "volume": 1}]],
        ids=["groups", "flat"],
    )
    def test_unchanged_file_is_not_reported_or_rewritten(self, run, tmp_path, keywords):
        data = {"keywords": keywords}
        out, _ = run({"cat": data}, ["a,1,cat,keyword,"], "--apply")
        path = tmp_path / "categories" / "cat" / "data" / "cat_clean.json"
        assert "Updated: 0 categories" in out
        assert "cat: kw" not in out
        assert path.read_text(encoding="utf-8") == json.dumps(data)

    def test_stale_stats_are_reported(self, run):
        data = {
            "keywords": {"primary": [{"keyword": "a", "volume": 1}]},
            "stats": {"total_volume": 9},
        }
        out, files = run({"cat": data}, ["a,1,cat,keyword,"], "--apply")
        assert "~ stats {'total_volume': 9} → {'total_volume': 1}" in out
        assert files["cat"]["stats"] == {"total_volume": 1}

    def test_file_order_and_main_keyword_stay(self, run):
        data = {
            "keywords": {
                "primary": [{"keyword": "main", "volume": 2}, {"keyword": "big", "volume": 9}]
            }
        }
        rows = ["big,90,cat,keyword,", "main,2,cat,keyword,"]
        _, files = run({"cat": data}, rows, "--apply")
        assert self.names(files["cat"]) == {"primary": ["main", "big"]}

    def test_full_sync_reports_category_without_rows(self, run):
        gone = {"keywords": {"primary": [{"keyword": "b", "volume": 1}]}}
        out, files = run({"gone": gone}, ["a,1,cat,keyword,"], "--apply")
        assert "gone: no CSV rows" in out
        assert "Updated: 1 categories" in out
        assert files["gone"] == gone

    @pytest.mark.parametrize("args", [(), ("--categories", "gone")], ids=["full", "selected"])
    def test_cleared_category_is_still_reported(self, run, args):
        data = {"keywords": {"primary": [{"keyword": "b", "volume": 1}]}}
        cat = {"keywords": {"primary": [{"keyword": "a", "volume": 1}]}}
        rows = ["a,1,cat,keyword,"]
        run({"gone": data, "cat": cat}, rows, "--apply", "--categories", "gone")
        out, _ = run({}, rows, *args)
        assert [line for line in out.splitlines() if "gone" in line and "no CSV rows" in line]
        assert "Would update: 0 categories" in out

    def test_full_sync_does_not_read_files_it_only_reports(self, run, tmp_path):
        path = tmp_path / "categories" / "gone" / "data" / "gone_clean.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"keywords": {}}', encoding="utf-8-sig")
        rows = ["a,1,cat,keyword,"]
        out, files = run({}, rows, "--apply")
        assert "gone: no CSV rows" in out
        assert set(files) == {"cat", "gone"}

    def test_file_without_category_in_its_name_is_reported_by_path(self, run, tmp_path):
        stray = tmp_path / "categories" / "data" / "_clean.json"
        stray.parent.mkdir(parents=True)
        stray.write_text("{}", encoding="utf-8")
        out, files = run({}, ["a,1,cat,keyword,"], "--apply")
        assert f"{stray}: bad file name, category is empty" in out
        assert "--categories" not in out
        assert files[""] == {}
        assert "cat" in files

    def test_selected_category_without_rows_is_cleared(self, run):
        data = {
            "keywords": {"primary": [{"keyword": "b", "volume": 1}]},
            "synonyms": [{"keyword": "s", "volume": 1}],
            "excluded": [{"keyword": "c", "volume": 1, "reason": "brief"}],
        }
        out, files = run({"gone": data}, ["a,1,cat,keyword,"], "--apply", "--categories", "gone")
        assert "- keyword 'b' [primary] (1)" in out
        assert files == {
            "gone": {"keywords": {"primary": []}, "synonyms": [], "excluded": data["excluded"]}
        }

    def test_selected_unknown_category_stops_before_any_write(self, run, tmp_path):
        other = {"keywords": {"primary": [{"keyword": "b", "volume": 1}]}}
        rows = ["a,1,cat,keyword,"]
        with pytest.raises(SystemExit, match="typo: no CSV rows and no _clean.json"):
            run({"other": other}, rows, "--apply", "--categories", "typo,cat")
        assert self.read_all(tmp_path) == {"other": other}

    def test_spaces_in_categories_are_trimmed(self, run):
        rows = ["a,1,one,keyword,", "b,1,two,keyword,", "c,1,three,keyword,"]
        _, files = run({}, rows, "--apply", "--categories", "one, two ")
        assert set(files) == {"one", "two"}

    def test_repeated_row_adds_no_key_and_keeps_highest_volume(self, run):
        data = {
            "keywords": {"primary": [{"keyword": "ключ", "volume": 10}]},
            "stats": {"after": 1, "total_volume": 10},
        }
        rows = [
            "ключ,10,cat,keyword,",
            "ключ,10,cat,keyword,",
            "Ключ,30,cat,keyword,",
            "новый,1,cat,keyword,",
            "новый,2,cat,keyword,",
            "син,1,cat,synonym,",
            "син,1,cat,synonym,",
        ]
        out, files = run({"cat": data}, rows, "--apply")
        assert files["cat"] == {
            "keywords": {
                "primary": [{"keyword": "ключ", "volume": 30}],
                "supporting": [{"keyword": "новый", "volume": 2}],
            },
            "synonyms": [{"keyword": "син", "volume": 1}],
            "stats": {"after": 2, "total_volume": 32},
        }
        assert out.count("repeated CSV row") == 4

    SPELLINGS = {
        "keywords": {
            "secondary": [{"keyword": "щётка для авто", "volume": 50, "intent": "info"}],
            "primary": [{"keyword": "щетка для авто", "volume": 10, "intent": "commercial"}],
        }
    }

    @pytest.mark.parametrize(
        "rows",
        [
            ["щётка для авто,50,cat,keyword,", "щетка для авто,10,cat,keyword,"],
            # what merge_master writes for the two spellings
            ["щётка для авто,50,cat,keyword,"],
            ["щётка для авто,50,cat,keyword,", "щётка для авто,50,cat,keyword,"],
        ],
        ids=["both", "merged", "repeated"],
    )
    def test_two_spellings_keep_group_and_intent(self, run, rows):
        _, files = run({"cat": self.SPELLINGS}, rows, "--apply")
        assert files["cat"] == self.SPELLINGS

    def test_exact_copy_in_another_group_is_dropped_not_primary(self, run):
        data = {
            "keywords": {
                "supporting": [{"keyword": "a", "volume": 1}],
                "primary": [{"keyword": "a", "volume": 1}],
            }
        }
        out, files = run({"cat": data}, ["a,1,cat,keyword,"], "--apply")
        assert self.names(files["cat"]) == {"supporting": [], "primary": ["a"]}
        assert "- keyword 'a' [supporting] (1)" in out

    @pytest.mark.parametrize(
        "bad_row",
        [
            "b,1,,keyword,",
            "b,1, ,keyword,",
            "b,1,../x,keyword,",
            "b,1,..,keyword,",
            "b,1,x\\y,keyword,",
            "b,1,*,keyword,",
            "b,1,ca?,keyword,",
            "b,1,ca[t],keyword,",
            "b,1,cat,Keyword,",
            "b,1,cat,,",
        ],
    )
    def test_bad_row_stops_before_any_write(self, run, tmp_path, bad_row):
        data = {"keywords": {"primary": [{"keyword": "b", "volume": 1}]}}
        with pytest.raises(SystemExit, match="'b': |«b»"):
            run({"cat": data}, ["a,1,cat,keyword,", bad_row], "--apply")
        assert self.read_all(tmp_path) == {"cat": data}

    @pytest.mark.parametrize("value", ["", "cat,", "../cat", "c*"])
    def test_bad_categories_value_stops_before_any_write(self, run, tmp_path, value):
        data = {"keywords": {"primary": [{"keyword": "b", "volume": 1}]}}
        with pytest.raises(SystemExit, match="--categories: "):
            run({"cat": data}, ["a,1,cat,keyword,"], "--apply", "--categories", value)
        assert self.read_all(tmp_path) == {"cat": data}

    @pytest.mark.parametrize("stored", [{"volume": None}, {}], ids=["null", "missing"])
    @pytest.mark.parametrize("shape", ["groups", "flat"])
    def test_empty_csv_volume_keeps_stored_null(self, run, stored, shape):
        entries = [{"keyword": "a", "volume": 5}, {"keyword": "b", **stored}]
        data = {"keywords": {"primary": entries} if shape == "groups" else entries}
        out, files = run({"cat": data}, ["a,5,cat,keyword,", "b,,cat,keyword,"], "--apply")
        assert "Updated: 0 categories" in out
        assert files["cat"] == data

    def test_real_csv_volume_replaces_null(self, run):
        data = {"keywords": {"primary": [{"keyword": "b", "volume": None}]}}
        out, files = run({"cat": data}, ["b,7,cat,keyword,"], "--apply")
        assert "~ keyword 'b' [primary]: volume None → 7" in out
        assert files["cat"]["keywords"]["primary"] == [{"keyword": "b", "volume": 7}]

    @pytest.mark.parametrize(
        ("cells", "expected"), [(["", ""], None), (["", "0"], 0), (["0", ""], 0), (["", "4"], 4)]
    )
    def test_repeated_rows_with_an_empty_volume(self, run, cells, expected):
        data = {"keywords": {"primary": [{"keyword": "b", "volume": None}]}}
        _, files = run({"cat": data}, [f"b,{cell},cat,keyword," for cell in cells], "--apply")
        assert files["cat"]["keywords"]["primary"] == [{"keyword": "b", "volume": expected}]

    def test_empty_csv_volume_is_null_for_a_new_key_and_a_stored_number(self, run):
        data = {"keywords": {"supporting": [{"keyword": "a", "volume": 5}]}}
        rows = ["a,,cat,keyword,", "new,,cat,keyword,"]
        out, files = run({"cat": data}, rows, "--apply")
        assert files["cat"]["keywords"]["supporting"] == [
            {"keyword": "a", "volume": None},
            {"keyword": "new", "volume": None},
        ]
        assert "~ keyword 'a' [supporting]: volume 5 → None" in out
        assert "+ keyword 'new' [supporting] (None)" in out

    @pytest.mark.parametrize("args", [(), ("--apply",)], ids=["dry-run", "apply"])
    @pytest.mark.parametrize("kind", ["keyword", "synonym"])
    def test_empty_csv_volume_empties_every_spelling(self, run, args, kind):
        def data(first, second):
            entries = [
                {"keyword": "щетка", "volume": first, "intent": "info"},
                {"keyword": "Щётка", "volume": second, "use_in": "meta_only"},
            ]
            return {"keywords": entries} if kind == "keyword" else {"synonyms": entries}

        before = {"keywords": [], **data(40, 30)}
        out, files = run({"cat": before}, [f"щетка,,cat,{kind},"], *args)
        assert f"~ {kind} 'щетка': volume 40 → None" in out
        assert f"~ {kind} 'Щётка': volume 30 → None" in out
        assert files["cat"] == ({"keywords": [], **data(None, None)} if args else before)

    @pytest.mark.parametrize("stored", [{"volume": None}, {}], ids=["null", "missing"])
    def test_other_spelling_without_a_volume_is_no_change(self, run, stored):
        entries = [{"keyword": k, **stored} for k in ("щетка", "Щётка")]
        data = {"keywords": {"primary": entries}}
        out, files = run({"cat": data}, ["щетка,,cat,keyword,"], "--apply")
        assert "Updated: 0 categories" in out
        assert "~ keyword" not in out
        assert files["cat"] == data

    def test_known_volume_of_one_csv_row_keeps_the_other_spellings(self, run):
        entries = [{"keyword": k, "volume": 40} for k in ("щетка", "щётка", "Щетка")]
        rows = ["щетка,,cat,keyword,", "щётка,40,cat,keyword,"]
        _, files = run({"cat": {"keywords": {"primary": entries}}}, rows, "--apply")
        volumes = {e["keyword"]: e["volume"] for e in files["cat"]["keywords"]["primary"]}
        assert volumes == {"щетка": None, "щётка": 40, "Щетка": 40}

    def test_null_volumes_count_as_nothing_in_stats(self, run):
        data = {
            "keywords": {"primary": [{"keyword": "a", "volume": 5}]},
            "stats": {"after": 1, "total_volume": 5},
        }
        rows = ["a,7,cat,keyword,", "new,,cat,keyword,"]
        _, files = run({"cat": data}, rows, "--apply")
        assert files["cat"]["stats"] == {"after": 2, "total_volume": 7}

    KEPT = {"keywords": {"primary": [{"keyword": "ключ", "volume": 1}]}}

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            ("", "the file is empty"),
            ("a,1,cat,keyword,\n", "no column 'volume', 'category', 'type', the file has"),
            ("keyword,volume,category\nключ,1,cat\n", "no column 'type', the file has"),
            (f"{HEADER}\nключ,—,cat,keyword,\n", "the volume of «ключ» is not a number: '—'"),
            (f"{HEADER}\nключ,90.5,cat,keyword,\n", "the volume of «ключ» is not a number: '90.5'"),
            (f"{HEADER}\nключ, вафли,4,cat,keyword\n", "the volume of «ключ» is not a number"),
            (
                f"{HEADER}\nключ 1,5,40,cat,keyword\n",
                "the type of «ключ 1» is not keyword or synonym: 'cat'",
            ),
            (f"{HEADER}\nключ, вафли,4,cat,keyword,\n", "line 2: more cells than columns: ['ключ'"),
            (f"{HEADER}\nключ,1,cat,keyword,\n".encode("cp1251"), "not UTF-8; save it as CSV"),
            (f"{HEADER}\nключ,1,cat,keyword,\n".encode("utf-16"), "not UTF-8; save it as CSV"),
        ],
        ids=[
            "empty",
            "no header",
            "no type",
            "dash",
            "fraction",
            "comma",
            "comma in a number",
            "comma 6",
            "cp1251",
            "utf16",
        ],
    )
    @pytest.mark.parametrize("select", [(), ("--categories", "cat")], ids=["full", "selected"])
    def test_unreadable_csv_is_one_line_and_no_write(
        self, run, tmp_path, monkeypatch, capsys, content, message, select
    ):
        run({"cat": self.KEPT}, ["ключ,1,cat,keyword,"])
        csv_path = tmp_path / "master.csv"
        csv_path.write_bytes(content if isinstance(content, bytes) else content.encode())
        monkeypatch.setattr(sys, "argv", [*sys.argv, "--apply", *select])

        with pytest.raises(SystemExit) as exc:
            main()

        # A text code goes to stderr with exit code 1
        code = exc.value.code
        error = code if isinstance(code, str) else capsys.readouterr().err.strip()
        assert code != 0
        assert error.startswith(f"❌ {csv_path}")
        assert message in error
        assert "\n" not in error
        assert "[volumes]" not in error
        assert self.read_all(tmp_path) == {"cat": self.KEPT}

    def test_every_bad_volume_has_its_line(self, run, tmp_path):
        with pytest.raises(SystemExit) as exc:
            run({}, ["a,x,cat,keyword,", "b,1,cat,keyword,", "c,y,cat,keyword,"], "--apply")
        assert [line.split("«")[1][0] for line in exc.value.code.splitlines()] == ["a", "c"]

    def test_bad_row_names_the_csv(self, run, tmp_path):
        with pytest.raises(SystemExit) as exc:
            run({}, ["a,1,c*t,keyword,"], "--apply")
        assert f"  {tmp_path / 'master.csv'}: 'a': category 'c*t'" in exc.value.code

    def test_header_alone_still_clears_a_selected_category(self, run):
        out, files = run({"cat": self.KEPT}, [], "--apply", "--categories", "cat")
        assert "- keyword 'ключ' [primary] (1)" in out
        assert self.names(files["cat"]) == {"primary": []}

    def test_only_a_category_without_a_file_is_new(self, run):
        rows = ["ключ,2,cat,keyword,", "b,1,cаt,keyword,"]  # the second «а» is Cyrillic
        out, _ = run({"cat": self.KEPT}, rows, "--apply")
        assert "  cat: kw 1→1, syn 0→0\n" in out
        assert "  cаt: kw 0→1, syn 0→0 (new category)\n" in out

    def test_spaces_around_a_slug_are_trimmed(self, run, tmp_path):
        _, files = run({}, ["a,2,cat,keyword,", "b,1, cat ,keyword,"], "--apply")
        assert self.names(files["cat"]) == {"supporting": ["a", "b"]}
        assert [p.name for p in (tmp_path / "categories").iterdir()] == ["cat"]

    def test_null_volume_of_a_kept_spelling_sorts_last_in_flat_list(self, run):
        entries = [
            {"keyword": "щётка", "volume": None},
            {"keyword": "щетка", "volume": 5},
        ]
        _, files = run({"cat": {"keywords": entries}}, ["щетка,5,cat,keyword,"], "--apply")
        assert files["cat"]["keywords"] == entries[::-1]

    SHARED = (
        "шоколадные конфеты,9,one,keyword,",
        "конфеты шоколадные,5,two,keyword,",
        "вафли,1,three,keyword,",
    )
    SHARED_LINE = (
        "same keyword in 2 categories: 'шоколадные конфеты' [one], 'конфеты шоколадные' [two]"
    )

    @pytest.mark.parametrize("apply", [(), ("--apply",)], ids=["dry-run", "apply"])
    @pytest.mark.parametrize("chosen", [None, "one", "two"])
    def test_keyword_in_two_categories_is_one_line(self, run, apply, chosen):
        select = ("--categories", chosen) if chosen else ()
        out, files = run({}, list(self.SHARED), *apply, *select)
        assert out.count("same keyword in") == 1
        assert self.SHARED_LINE in out
        written = {chosen} if chosen else {"one", "two", "three"}
        assert set(files) == (written if apply else set())

    def test_shared_keyword_of_other_categories_is_not_shown(self, run):
        out, _ = run({}, list(self.SHARED), "--categories", "three")
        assert "same keyword in" not in out

    @pytest.mark.parametrize(
        "row",
        [
            "конфеты шоколадные,5,uncategorized,keyword,",
            "конфеты шоколадные,5,two,synonym,",
            "конфеты шоколадные,5,one,keyword,",
        ],
        ids=["uncategorized", "synonym", "same category"],
    )
    def test_not_a_keyword_in_two_categories(self, run, row):
        out, _ = run({}, [self.SHARED[0], row])
        assert "same keyword in" not in out

    def test_shared_keywords_are_compared_in_the_language(self, run):
        rows = ["цукерки з печивом,5,one,keyword,", "цукерки печивом,3,two,keyword,"]
        assert "same keyword in 2 categories" in run({}, rows, "--lang", "uk")[0]

    def test_bom_in_csv_and_json_reads_the_same(self, run, tmp_path, monkeypatch, capsys):
        data = {"keywords": {"primary": [{"keyword": "a", "volume": 1, "intent": "info"}]}}
        run({"cat": data}, ["a,2,cat,keyword,"])
        for path in (tmp_path / "master.csv", *tmp_path.rglob("cat_clean.json")):
            path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        monkeypatch.setattr(sys, "argv", [*sys.argv, "--apply"])
        main()
        assert "volume 1 → 2" in capsys.readouterr().out
        assert self.read_all(tmp_path)["cat"]["keywords"]["primary"] == [
            {"keyword": "a", "volume": 2, "intent": "info"}
        ]

    def test_broken_file_stops_before_any_write(self, run, tmp_path):
        data = {"keywords": {"primary": [{"keyword": "a", "volume": 1}]}}
        broken = tmp_path / "categories" / "zzz" / "data" / "zzz_clean.json"
        broken.parent.mkdir(parents=True)
        broken.write_text("{", encoding="utf-8")
        with pytest.raises(SystemExit) as exc:
            run({"cat": data}, ["a,2,cat,keyword,", "b,1,zzz,keyword,"], "--apply")
        assert exc.value.code == (
            f"❌ {broken}: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"
        )
        path = tmp_path / "categories" / "cat" / "data" / "cat_clean.json"
        assert json.loads(path.read_text(encoding="utf-8")) == data
