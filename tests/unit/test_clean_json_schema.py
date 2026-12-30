"""_clean.json keywords: dict of groups is canonical, flat list still reads (lkp-ftg).

Also lkp-euc: master/volume sources combine by keyword_key.
"""

import copy
import json
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

from llm_keywords_pipeline.core import synonyms
from llm_keywords_pipeline.core.clean_json import (
    keyword_entries,
    keyword_groups,
    read_clean_json,
    read_json,
    write_json_atomic,
)
from llm_keywords_pipeline.generate.all_meta import get_primary_keyword
from llm_keywords_pipeline.sync import merge_master, semantics, update_volume
from llm_keywords_pipeline.sync.semantics import group_by_category, load_master_csv, sync_category

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_clean.json"

DICT_DATA = {
    "id": "cat",
    "keywords": {
        "primary": [{"keyword": "главный", "volume": 100, "intent": "commercial"}],
        "secondary": [{"keyword": "второй", "volume": 50}],
    },
}
FLAT_DATA = {
    "id": "cat",
    "keywords": [{"keyword": "главный", "volume": 100}, {"keyword": "второй", "volume": 50}],
}


def write_clean(root: Path, data: dict, slug: str = "cat") -> Path:
    path = root / "categories" / slug / "data" / f"{slug}_clean.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TestHelper:
    def test_dict_of_groups(self):
        assert list(keyword_groups(DICT_DATA)) == ["primary", "secondary"]
        assert keyword_entries(DICT_DATA) == [
            {"keyword": "главный", "volume": 100, "intent": "commercial"},
            {"keyword": "второй", "volume": 50},
        ]

    def test_flat_list(self):
        assert keyword_entries(FLAT_DATA) == FLAT_DATA["keywords"]

    def test_primary_first_then_file_order(self):
        data = {
            "keywords": {
                "secondary": [{"keyword": "s"}],
                "commercial": [{"keyword": "c"}],
                "primary": [{"keyword": "p"}],
                "supporting": [{"keyword": "u"}],
            }
        }
        assert [kw["keyword"] for kw in keyword_entries(data)] == ["p", "s", "c", "u"]

    def test_missing_and_non_list_group(self):
        assert keyword_entries({}) == []
        assert keyword_entries({"keywords": {"primary": [{"keyword": "a"}], "x": "y"}}) == [
            {"keyword": "a"}
        ]


class TestMasterRoundTrip:
    """merge_master -> master CSV -> semantics keeps groups, intent and meta."""

    def _round_trip(self, tmp_path: Path, data: dict) -> dict:
        clean = write_clean(tmp_path, data, slug=data["id"])
        rows = merge_master.merge_keywords(merge_master.collect_from_clean_json(clean), {})
        csv_path = tmp_path / "master.csv"
        merge_master.save_master_csv(rows, csv_path)
        for category, cat_rows in group_by_category(load_master_csv(csv_path)).items():
            stats = sync_category(category, cat_rows, tmp_path / "categories")
            write_json_atomic(stats["path"], stats["data"])
        return read(clean)

    def test_dict_in_same_dict_out(self, tmp_path):
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        assert self._round_trip(tmp_path, copy.deepcopy(data)) == data

    def test_flat_in_same_flat_out(self, tmp_path):
        data = {**FLAT_DATA, "synonyms": [{"keyword": "син", "volume": 5, "use_in": "content"}]}
        assert self._round_trip(tmp_path, copy.deepcopy(data)) == data


class TestNullVolumeRebuild:
    """A null volume through a volume import and the next master rebuild."""

    @pytest.fixture
    def root(self, tmp_path, monkeypatch):
        null = {"volume": None}
        data = {
            "id": "cat",
            "keywords": {
                "primary": [{"keyword": "главный", "volume": 9}, {"keyword": "ключ", **null}]
            },
            "synonyms": [{"keyword": "син", **null}],
        }
        write_clean(tmp_path, data)
        monkeypatch.setattr(update_volume, "CATEGORIES_DIR", tmp_path / "categories")
        monkeypatch.setattr(update_volume, "CSV_FILE", tmp_path / "key_all.csv")
        return tmp_path

    def _run(self, monkeypatch, command, *args):
        monkeypatch.setattr(sys, "argv", ["cmd", *map(str, args)])
        command.main()

    def _merge(self, monkeypatch, root, *args):
        paths = ("--output", root / "master.csv", "--categories", root / "categories")
        self._run(monkeypatch, merge_master, *paths, *args)

    def _sync(self, monkeypatch, root):
        paths = ("--csv", root / "master.csv", "--categories-dir", root / "categories")
        self._run(monkeypatch, semantics, *paths, "--apply")

    def _assert_volumes(self, root, stored, cell):
        data = read(root / "categories" / "cat" / "data" / "cat_clean.json")
        assert data["keywords"]["primary"][1] == {"keyword": "ключ", "volume": stored}
        assert data["synonyms"] == [{"keyword": "син", "volume": stored}]
        lines = (root / "master.csv").read_text(encoding="utf-8").splitlines()
        assert f"ключ,{cell},cat,keyword," in lines
        assert f"син,{cell},cat,synonym," in lines

    def test_excel_zero_is_stored(self, root, monkeypatch, capsys):
        excel = root / "volumes.xlsx"
        book = Workbook()
        for row in (("Ключевое слово", "Частота"), ("ключ", 0), ("син", 0)):
            book.worksheets[0].append(row)
        book.save(excel)
        self._merge(monkeypatch, root, "--excel", excel)
        self._sync(monkeypatch, root)
        out = capsys.readouterr().out
        self._merge(monkeypatch, root)
        assert "~ keyword 'ключ' [primary]: volume None → 0" in out
        assert "~ synonym 'син': volume None → 0" in out
        self._assert_volumes(root, 0, "0")

    def test_key_all_zero_is_stored(self, root, monkeypatch, capsys):
        text = "Ключевое слово,Показов в месяц\nключ,0\nсин,0\n"
        (root / "key_all.csv").write_text(text, encoding="utf-8")
        update_volume.main()
        out = capsys.readouterr().out
        self._merge(monkeypatch, root)
        assert "~ keyword 'ключ' [primary]: volume None → 0" in out
        assert "~ synonym 'син': volume None → 0" in out
        self._assert_volumes(root, 0, "0")

    def test_empty_cell_keeps_null(self, root, monkeypatch):
        self._merge(monkeypatch, root)
        self._sync(monkeypatch, root)
        self._merge(monkeypatch, root)
        self._assert_volumes(root, None, "")


class TestSemanticsSync:
    def _sync(self, tmp_path: Path, data: dict, rows: list[dict]) -> dict:
        clean = write_clean(tmp_path, data)
        stats = sync_category("cat", rows, tmp_path / "categories")
        write_json_atomic(stats["path"], stats["data"])
        return read(clean)

    def test_csv_volume_and_membership_applied_in_groups(self, tmp_path):
        rows = [
            {"keyword": "Главный", "volume": 300, "type": "keyword", "use_in": ""},
            {"keyword": "новый", "volume": 7, "type": "keyword", "use_in": ""},
        ]
        result = self._sync(tmp_path, copy.deepcopy(DICT_DATA), rows)
        assert result["keywords"] == {
            "primary": [{"keyword": "Главный", "volume": 300, "intent": "commercial"}],
            "secondary": [],
            "supporting": [{"keyword": "новый", "volume": 7}],
        }

    def test_new_keyword_in_flat_file_stays_flat(self, tmp_path):
        rows = [
            {"keyword": "главный", "volume": 100, "type": "keyword", "use_in": ""},
            {"keyword": "новый", "volume": 200, "type": "keyword", "use_in": ""},
        ]
        result = self._sync(tmp_path, copy.deepcopy(FLAT_DATA), rows)
        assert result["keywords"] == [
            {"keyword": "новый", "volume": 200},
            {"keyword": "главный", "volume": 100},
        ]
        assert get_primary_keyword(result) == "новый"

    def test_reordered_flat_list_is_a_reported_change(self, tmp_path):
        data = {"id": "cat", "keywords": FLAT_DATA["keywords"][::-1]}
        write_clean(tmp_path, data)
        rows = [{**kw, "type": "keyword", "use_in": ""} for kw in data["keywords"]]
        stats = sync_category("cat", rows, tmp_path / "categories")
        assert [(sign, kind) for sign, kind, _ in stats["changes"]] == [("~", "order")]

    def test_new_file_is_dict_of_groups(self, tmp_path):
        (tmp_path / "categories").mkdir()
        rows = [{"keyword": "a", "volume": 1, "type": "keyword", "use_in": ""}]
        stats = sync_category("cat", rows, tmp_path / "categories")
        write_json_atomic(stats["path"], stats["data"])
        result = read(tmp_path / "categories" / "cat" / "data" / "cat_clean.json")
        assert result["keywords"] == {"supporting": [{"keyword": "a", "volume": 1}]}

    @pytest.mark.parametrize(("cell", "expected"), [("", "meta_only"), ("content", "content")])
    def test_only_filled_csv_use_in_wins_over_file(self, tmp_path, cell, expected):
        data = {
            "id": "cat",
            "keywords": {"commercial": [{"keyword": "a", "volume": 1, "use_in": "meta_only"}]},
        }
        rows = [{"keyword": "a", "volume": 1, "type": "keyword", "use_in": cell}]
        result = self._sync(tmp_path, data, rows)
        assert result["keywords"]["commercial"] == [
            {"keyword": "a", "volume": 1, "use_in": expected}
        ]


class TestFiles:
    def test_bom_is_ignored(self, tmp_path):
        path = tmp_path / "x.json"
        path.write_text('{"keywords": []}', encoding="utf-8-sig")
        assert read_json(path) == {"keywords": []}

    def test_failed_write_leaves_old_file_whole(self, tmp_path):
        path = write_clean(tmp_path, DICT_DATA)
        # a lone surrogate cannot be encoded: the write itself fails
        with pytest.raises(UnicodeEncodeError):
            write_json_atomic(path, {"keywords": [{"keyword": "\ud800"}]})
        assert read(path) == DICT_DATA


class TestReadCleanJson:
    @pytest.mark.parametrize("place", ["primary", "synonyms", "flat"])
    @pytest.mark.parametrize("volume", ["1 900", "1\u00a0900", "1900"])
    def test_a_volume_written_as_text_is_a_number(self, tmp_path, place, volume):
        entries = [{"keyword": "ключ", "volume": volume}]
        data = {"keywords": entries if place == "flat" else {"primary": []}}
        if place != "flat":
            (data["keywords"] if place == "primary" else data)[place] = entries
        read_data = read_clean_json(write_clean(tmp_path, data))
        found = read_data["synonyms"] if place == "synonyms" else keyword_entries(read_data)
        assert found == [{"keyword": "ключ", "volume": 1900}]

    @pytest.mark.parametrize("volume", [None, 0, 7, 7.0])
    def test_other_volumes_stay_as_they_are(self, tmp_path, volume):
        data = {"keywords": [{"keyword": "ключ", "volume": volume}, {"keyword": "без"}]}
        assert read_clean_json(write_clean(tmp_path, data)) == data

    @pytest.mark.parametrize(
        ("data", "reason"),
        [
            (["x"], "must hold a JSON object"),
            ({"keywords": "x"}, "keywords must be a list, not 'x'"),
            ({"keywords": {"primary": {"keyword": "a"}}}, "primary must be a list, not {"),
            ({"synonyms": None}, "synonyms must be a list, not None"),
            ({"keywords": {"primary": ["a"]}}, 'primary: must be {"keyword": "..."}, not \'a\''),
            ({"keywords": [{"keyword": 5}]}, 'keywords: must be {"keyword": "..."}, not {'),
            ({"keywords": [{"keyword": " "}]}, 'keywords: must be {"keyword": "..."}, not {'),
            ({"synonyms": [{"volume": 1}]}, 'synonyms: must be {"keyword": "..."}, not {'),
            (
                {"keywords": [{"keyword": "ключ", "volume": "1K – 10K"}]},
                "the volume of «ключ» is not a number: '1K – 10K'",
            ),
            (
                {"keywords": [{"keyword": "ключ", "volume": [1]}]},
                "the volume of «ключ» is not a number: [1]",
            ),
        ],
    )
    def test_a_file_that_would_lose_an_entry_is_named(self, tmp_path, data, reason):
        path = write_clean(tmp_path, data)
        with pytest.raises(ValueError, match="_clean") as exc:
            read_clean_json(path)
        assert str(exc.value).startswith(f"{path}: {reason}")

    def test_every_keyword_command_reads_a_text_volume(self, tmp_path):
        data = {"id": "cat", "keywords": {"primary": [{"keyword": "ключ", "volume": "1 900"}]}}
        path = write_clean(tmp_path, data)
        assert merge_master.collect_from_clean_json(path)[0]["volume"] == 1900
        assert update_volume.update_category(path, {"ключ": 1900})[1] == []
        rows = [{"keyword": "ключ", "volume": 1900, "type": "keyword", "use_in": ""}]
        assert sync_category("cat", rows, tmp_path / "categories")["changes"] == []
        found = synonyms.analyze_category(path.parents[1], "ru")
        assert found["original_data"]["keywords"]["primary"][0]["volume"] == 1900


class TestReadersAcceptDict:
    def test_merge_master_collects_every_group(self, tmp_path):
        rows = merge_master.collect_from_clean_json(write_clean(tmp_path, DICT_DATA))
        assert [r["keyword"] for r in rows] == ["главный", "второй"]

    def test_all_meta_primary_keyword(self):
        assert get_primary_keyword(DICT_DATA) == "главный"
        assert get_primary_keyword(FLAT_DATA) == "главный"


class TestSourcePrecedence:
    """lkp-euc: Excel/CSV volume sources resolve by keyword_key."""

    def _run_merge(self, tmp_path, monkeypatch, sources: list[dict], clean: dict) -> list:
        categories = tmp_path / "categories"
        categories.mkdir()
        write_clean(tmp_path, clean)
        names = [f"s{i}.xlsx" for i in range(len(sources))]
        by_name = dict(zip(names, sources, strict=True))
        monkeypatch.setattr(merge_master, "load_excel_keywords", lambda p: by_name[p.name])
        out = tmp_path / "master.csv"
        argv = ["merge", "--excel", *names, "--output", str(out), "--categories", str(categories)]
        monkeypatch.setattr(sys, "argv", argv)
        merge_master.main()
        return [(r["keyword"], r["volume"]) for r in load_master_csv(out)]

    def test_last_source_wins_whatever_spelling(self, tmp_path, monkeypatch):
        clean = {"id": "cat", "keywords": {"primary": [{"keyword": "КЛЮЧ", "volume": 1}]}}
        sources = [{"ключ": 10}, {"Ключ": 20}, {"ключ": 30}]
        assert self._run_merge(tmp_path, monkeypatch, sources, clean) == [("КЛЮЧ", 30)]

    def test_new_keyword_keeps_first_spelling(self, tmp_path, monkeypatch):
        clean = {"id": "cat", "keywords": {"primary": [{"keyword": "ключ", "volume": 1}]}}
        sources = [{"Новый": 1}, {"новый": 2}]
        rows = self._run_merge(tmp_path, monkeypatch, sources, clean)
        assert rows == [("ключ", 1), ("Новый", 2)]

    def _load_volumes(self, tmp_path, capsys, lines: list[str]):
        csv_file = tmp_path / "key_all.csv"
        csv_file.write_text("Ключевое слово,Показов в месяц\n" + "\n".join(lines) + "\n", "utf-8")
        volumes = update_volume.load_csv_volumes(csv_file)
        return volumes, capsys.readouterr().out

    def test_update_volume_keys_once_and_warns(self, tmp_path, capsys):
        volumes, out = self._load_volumes(tmp_path, capsys, ["Ёлка,10", "елка,20"])
        assert volumes == {"елка": 20}
        assert "'Ёлка'" in out
        assert "'елка'" in out

    def test_update_volume_same_volume_no_warning(self, tmp_path, capsys):
        volumes, out = self._load_volumes(tmp_path, capsys, ["Ёлка,10", "елка,10"])
        assert volumes == {"елка": 10}
        assert out == ""
