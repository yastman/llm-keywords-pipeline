# tests/unit/test_merge_to_master.py
"""Tests for sync.merge_master"""

import json
import sys

import pytest
from openpyxl import Workbook

from llm_keywords_pipeline.sync import merge_master, semantics
from llm_keywords_pipeline.sync.merge_master import (
    collect_from_clean_json,
    find_clean_json_files,
    load_excel_keywords,
    merge_keywords,
    save_master_csv,
)


def save_excel(path, *rows):
    """An .xlsx with these rows on its first sheet, the header row included."""
    book = Workbook()
    for row in rows:
        book.worksheets[0].append(row)
    book.save(path)
    return path


class TestFindCleanJsonFiles:
    """Test finding _clean.json files."""

    def test_finds_nested_files(self, tmp_path):
        """Should find _clean.json in nested structure."""
        # Create nested structure
        cat1 = tmp_path / "cat1" / "data"
        cat1.mkdir(parents=True)
        (cat1 / "cat1_clean.json").write_text("{}", encoding="utf-8")

        cat2 = tmp_path / "cat1" / "sub" / "data"
        cat2.mkdir(parents=True)
        (cat2 / "sub_clean.json").write_text("{}", encoding="utf-8")

        files = find_clean_json_files(tmp_path)
        assert len(files) == 2


class TestCollectFromCleanJson:
    """Test collecting keywords from _clean.json."""

    def test_collects_keywords_list_format(self, tmp_path):
        """Should collect keywords from the flat list (legacy form)."""
        data = {
            "id": "test-cat",
            "keywords": [
                {"keyword": "ключ1", "volume": 100},
                {"keyword": "ключ2", "volume": 50},
            ],
            "synonyms": [
                {"keyword": "синоним", "volume": 30},
                {"keyword": "meta", "volume": 20, "use_in": "meta_only"},
            ],
        }
        clean_file = tmp_path / "test-cat" / "data" / "test-cat_clean.json"
        clean_file.parent.mkdir(parents=True)
        clean_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        rows = collect_from_clean_json(clean_file)

        assert len(rows) == 4
        assert rows[0] == {
            "keyword": "ключ1",
            "volume": 100,
            "category": "test-cat",
            "type": "keyword",
            "use_in": "",
        }
        assert rows[3] == {
            "keyword": "meta",
            "volume": 20,
            "category": "test-cat",
            "type": "synonym",
            "use_in": "meta_only",
        }

    def test_collects_keywords_dict_format(self, tmp_path):
        """Should collect keywords from the dict of groups (canonical form)."""
        data = {
            "id": "test-cat",
            "keywords": {
                "primary": [{"keyword": "primary", "volume": 100}],
                "secondary": [{"keyword": "secondary", "volume": 50}],
            },
        }
        clean_file = tmp_path / "test-cat" / "data" / "test-cat_clean.json"
        clean_file.parent.mkdir(parents=True)
        clean_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        rows = collect_from_clean_json(clean_file)

        assert len(rows) == 2


class TestLoadExcelKeywords:
    """Test loading keywords from Excel."""

    def test_loads_excel_with_standard_columns(self, tmp_path):
        """Should load Excel with 'Ключевое слово' and 'Точное вхождение'."""
        header = ("Ключевое слово", "Точное вхождение")
        excel = save_excel(tmp_path / "test.xlsx", header, ("тест1", 100), ("тест2", 200))

        keywords = load_excel_keywords(excel)

        assert keywords == {"тест1": 100, "тест2": 200}

    def test_keeps_original_keyword_form(self, tmp_path):
        """Excel keywords keep case, ё and ’ (only surrounding spaces stripped)."""
        header = ("Ключевое слово", "Точное вхождение")
        excel = save_excel(tmp_path / "test.xlsx", header, (" Пам’ять Ёлки ", 7))

        assert load_excel_keywords(excel) == {"Пам’ять Ёлки": 7}

    def test_volume_cells(self, tmp_path):
        cells = [5, 12.0, "1 900", "1\u00a0900", "1\u202f900", None, "н/д"]
        rows = [(f"к{i}", cell) for i, cell in enumerate(cells)]
        excel = save_excel(tmp_path / "test.xlsx", ("Ключевое слово", "Частота"), *rows)

        volumes = list(load_excel_keywords(excel).values())

        assert volumes == [5, 12, 1900, 1900, 1900, None, None]

    @pytest.mark.parametrize("cell", [90.5, "90.5", "90,5", "1 900,5"])
    def test_fraction_is_an_error_with_the_keyword(self, tmp_path, cell):
        excel = save_excel(tmp_path / "test.xlsx", ("Ключевое слово", "Частота"), ("ключ", cell))

        with pytest.raises(ValueError, match="the volume of «ключ» is not a whole number"):
            load_excel_keywords(excel)

    def test_line_break_in_a_keyword_is_an_error(self, tmp_path):
        excel = save_excel(tmp_path / "test.xlsx", ("Ключевое слово", "Частота"), ("а\nб", 1))

        with pytest.raises(ValueError, match="a line break inside the keyword"):
            load_excel_keywords(excel)

    def test_number_header_left_of_the_columns(self, tmp_path):
        header = (2026, "Ключевое слово", "Показов в месяц")
        excel = save_excel(tmp_path / "test.xlsx", header, (9, "а", 1))

        assert load_excel_keywords(excel) == {"а": 1}

    def test_empty_row_and_empty_keyword_are_skipped(self, tmp_path):
        rows = [("а", 1), (None, None), (None, 7), ("  ", 8), ("б", 2)]
        excel = save_excel(tmp_path / "test.xlsx", ("Ключевое слово", "Частота"), *rows)

        assert load_excel_keywords(excel) == {"а": 1, "б": 2}

    def test_empty_and_number_header_cells(self, tmp_path):
        header = (None, "Ключевое слово", None, "Частота", 2024)
        excel = save_excel(tmp_path / "test.xlsx", header, ("x", "а", "y", 1, 9))

        assert load_excel_keywords(excel) == {"а": 1}

    def test_reads_only_the_first_sheet_and_names_the_other(self, tmp_path, capsys):
        book = Workbook()
        for sheet, row in ((book.worksheets[0], ("а", 1)), (book.create_sheet(), ("б", 2))):
            sheet.append(("Ключевое слово", "Частота"))
            sheet.append(row)
        book.active = 1
        book.save(tmp_path / "test.xlsx")

        assert load_excel_keywords(tmp_path / "test.xlsx") == {"а": 1}
        assert "Sheet «Sheet1» is not read" in capsys.readouterr().out

    def test_first_of_two_columns_with_one_name_is_read(self, tmp_path):
        header = ("Ключевое слово", "Частота", "Ключевое слово", "Частота")
        excel = save_excel(tmp_path / "test.xlsx", header, ("а", 40, "б", 3))

        assert load_excel_keywords(excel) == {"а": 40}

    @pytest.mark.parametrize("header", [("Ключевое слово", "x"), ("x", "Частота")])
    def test_missing_column_is_an_error(self, tmp_path, header):
        excel = save_excel(tmp_path / "test.xlsx", header, ("а", 1))

        with pytest.raises(ValueError, match="Cannot find keyword/volume columns"):
            load_excel_keywords(excel)


class TestMergeKeywords:
    """Test merging keywords."""

    def test_updates_volume_from_excel(self):
        """Should update volume from Excel data."""
        existing = [
            {"keyword": "ключ", "volume": 50, "category": "cat1", "type": "keyword", "use_in": ""},
        ]
        excel = {"ключ": 100}

        result = merge_keywords(existing, excel)

        assert result[0]["volume"] == 100

    def test_adds_new_keywords_as_uncategorized(self):
        """Should add new keywords from Excel as uncategorized."""
        existing = []
        excel = {"новый": 200}

        result = merge_keywords(existing, excel)

        assert len(result) == 1
        assert result[0]["category"] == "uncategorized"
        assert result[0]["type"] == "keyword"

    def test_case_yo_apostrophe_variants_match(self):
        """Excel 'пам'ять елки' updates the existing 'Пам’ять Ёлки' row, no new row."""
        existing = [
            {
                "keyword": "Пам’ять Ёлки",
                "volume": 5,
                "category": "cat1",
                "type": "keyword",
                "use_in": "",
            },
        ]

        result = merge_keywords(existing, {"пам'ять елки": 40})

        assert len(result) == 1
        assert result[0]["volume"] == 40
        assert result[0]["keyword"] == "Пам’ять Ёлки"

    def test_dedups_case_yo_variants_in_category(self):
        """Two spellings of one keyword in one category and type collapse to one row."""
        existing = [
            {"keyword": "Ёлка", "volume": 5, "category": "c", "type": "keyword", "use_in": ""},
            {"keyword": "елка", "volume": 9, "category": "c", "type": "keyword", "use_in": ""},
        ]

        result = merge_keywords(existing, {})

        assert len(result) == 1
        assert result[0]["volume"] == 9

    def test_new_keyword_written_in_original_form(self, tmp_path):
        """A new Excel keyword reaches the master CSV unchanged."""
        result = merge_keywords([], {"Пам’ять Ёлки": 3})
        csv_path = tmp_path / "master.csv"

        save_master_csv(result, csv_path)

        lines = csv_path.read_text(encoding="utf-8").strip().split("\n")
        assert lines[1].startswith("Пам’ять Ёлки,3,")

    def test_updates_volume_for_every_row_of_keyword(self):
        """Excel volume should apply to the keyword in every category and type."""
        existing = [
            {"keyword": "ключ", "volume": 50, "category": "cat1", "type": "keyword", "use_in": ""},
            {"keyword": "Ключ", "volume": 60, "category": "cat2", "type": "keyword", "use_in": ""},
            {"keyword": "ключ", "volume": 70, "category": "cat1", "type": "synonym", "use_in": ""},
        ]

        result = merge_keywords(existing, {"ключ": 100})

        assert len(result) == 3
        assert [r["volume"] for r in result] == [100, 100, 100]

    def test_deduplicates_within_category_and_type(self):
        """Should keep keyword with higher volume on duplicate in the same category and type."""
        existing = [
            {"keyword": "ключ", "volume": 50, "category": "cat1", "type": "keyword", "use_in": ""},
            {"keyword": "Ключ", "volume": 100, "category": "cat1", "type": "keyword", "use_in": ""},
        ]

        result = merge_keywords(existing, {})

        assert len(result) == 1
        assert result[0]["volume"] == 100

    def test_dedup_treats_null_volume_as_zero(self):
        """A null volume on a duplicate should lose to a real volume, no crash."""
        existing = [
            {
                "keyword": "ключ",
                "volume": None,
                "category": "cat1",
                "type": "keyword",
                "use_in": "",
            },
            {"keyword": "ключ", "volume": 10, "category": "cat1", "type": "keyword", "use_in": ""},
            {
                "keyword": "ключ",
                "volume": None,
                "category": "cat1",
                "type": "keyword",
                "use_in": "",
            },
        ]

        result = merge_keywords(existing, {})

        assert len(result) == 1
        assert result[0]["volume"] == 10

    def test_dedup_prefers_a_known_zero_to_null(self):
        row = {"keyword": "ключ", "category": "c", "type": "keyword", "use_in": ""}
        for volumes in ((None, 0), (0, None)):
            result = merge_keywords([{**row, "volume": volume} for volume in volumes], {})
            assert [r["volume"] for r in result] == [0]

    def test_keeps_same_phrase_in_two_categories(self):
        """The same phrase in two categories should yield one row each."""
        existing = [
            {"keyword": "ключ", "volume": 50, "category": "cat1", "type": "keyword", "use_in": ""},
            {"keyword": "ключ", "volume": 100, "category": "cat2", "type": "keyword", "use_in": ""},
        ]

        result = merge_keywords(existing, {})

        assert sorted((r["category"], r["volume"]) for r in result) == [("cat1", 50), ("cat2", 100)]

    def test_keeps_phrase_as_keyword_and_synonym(self):
        """The same phrase as keyword and synonym in one category should yield both rows."""
        existing = [
            {"keyword": "ключ", "volume": 100, "category": "cat1", "type": "keyword", "use_in": ""},
            {"keyword": "ключ", "volume": 50, "category": "cat1", "type": "synonym", "use_in": ""},
        ]

        result = merge_keywords(existing, {})

        assert sorted(r["type"] for r in result) == ["keyword", "synonym"]


class TestSaveMasterCsv:
    """Test saving master CSV."""

    def test_saves_sorted_csv(self, tmp_path):
        """Should save CSV sorted by category, then volume DESC."""
        rows = [
            {"keyword": "b", "volume": 50, "category": "cat2", "type": "keyword", "use_in": ""},
            {"keyword": "a", "volume": 100, "category": "cat1", "type": "keyword", "use_in": ""},
            {"keyword": "c", "volume": 200, "category": "cat1", "type": "keyword", "use_in": ""},
        ]
        csv_path = tmp_path / "master.csv"

        save_master_csv(rows, csv_path)

        content = csv_path.read_text(encoding="utf-8")
        lines = content.strip().split("\n")
        assert len(lines) == 4  # header + 3 rows
        assert "cat1" in lines[1]  # cat1 first (alphabetically)
        assert "200" in lines[1]  # highest volume first

    def test_null_volume_sorts_as_zero(self, tmp_path):
        """A null volume from _clean.json should sort as 0, no crash."""
        rows = [
            {"keyword": "a", "volume": None, "category": "cat1", "type": "keyword", "use_in": ""},
            {"keyword": "b", "volume": 5, "category": "cat1", "type": "keyword", "use_in": ""},
        ]
        csv_path = tmp_path / "master.csv"

        save_master_csv(rows, csv_path)

        lines = csv_path.read_text(encoding="utf-8").strip().split("\n")
        assert lines[1].startswith("b,5,")
        assert lines[2].startswith("a,,")

    def test_failed_write_keeps_old_csv(self, tmp_path):
        csv_path = tmp_path / "master.csv"
        csv_path.write_text(OLD_CSV, encoding="utf-8")
        # a lone surrogate cannot be encoded: the write itself fails
        row = {"keyword": "\ud800", "volume": 1, "category": "c", "type": "keyword", "use_in": ""}
        with pytest.raises(UnicodeEncodeError):
            save_master_csv([row], csv_path)
        assert csv_path.read_text(encoding="utf-8") == OLD_CSV


OLD_CSV = (
    "keyword,volume,category,type,use_in\n"
    "ключ а,500,a,keyword,\n"
    "ключ б,1900,b,keyword,\n"
    "без файла,70,c,keyword,\n"
    "ничей,30,uncategorized,keyword,\n"
)


class TestMain:
    """The command on a temporary data root with real _clean.json and Excel files."""

    @pytest.fixture
    def root(self, tmp_path):
        self.write_clean(tmp_path, "a", "ключ а", 500)
        self.write_clean(tmp_path, "b", "ключ б", 1900)
        (tmp_path / "master.csv").write_text(OLD_CSV, encoding="utf-8")
        return tmp_path

    def write_clean(self, root, slug, keyword, volume):
        path = root / "categories" / slug / "data" / f"{slug}_clean.json"
        path.parent.mkdir(parents=True)
        data = {"id": slug, "keywords": {"primary": [{"keyword": keyword, "volume": volume}]}}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def write_excel(self, root, rows, volume_column="Точное вхождение"):
        return save_excel(root / "volumes.xlsx", ("Ключевое слово", volume_column), *rows)

    def run(self, monkeypatch, root, *excel):
        argv = ["merge", "--categories", str(root / "categories")]
        argv += ["--output", str(root / "master.csv")]
        if excel:
            argv += ["--excel", *map(str, excel)]
        monkeypatch.setattr(sys, "argv", argv)
        merge_master.main()

    def volumes(self, root):
        lines = (root / "master.csv").read_text(encoding="utf-8").splitlines()[1:]
        return dict(line.split(",")[:2] for line in lines)

    def assert_refused(self, monkeypatch, root, *excel):
        with pytest.raises(SystemExit) as exc:
            self.run(monkeypatch, root, *excel)
        assert exc.value.code not in (0, None)
        assert (root / "master.csv").read_text(encoding="utf-8") == OLD_CSV
        return str(exc.value.code)

    def test_broken_clean_json_keeps_old_csv(self, root, monkeypatch):
        broken = root / "categories" / "b" / "data" / "b_clean.json"
        broken.write_text('{"id": "b", "keywords": {},}', encoding="utf-8")
        lines = self.assert_refused(monkeypatch, root).splitlines()
        assert [line.count(str(broken)) for line in lines] == [0, 1]

    def test_bom_in_json_and_old_csv(self, root, monkeypatch, capsys):
        for path in (root / "master.csv", *root.rglob("b_clean.json")):
            path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        self.run(monkeypatch, root)
        assert "Rows of the old CSV that disappear: 2" in capsys.readouterr().out
        assert self.volumes(root) == {"ключ а": "500", "ключ б": "1900"}

    def test_no_clean_json_keeps_old_csv(self, root, monkeypatch):
        for path in (root / "categories").rglob("*_clean.json"):
            path.unlink()
        excel = self.write_excel(root, [("ключ а", 5)])
        self.assert_refused(monkeypatch, root, excel)

    def test_clean_json_without_keywords_keeps_old_csv(self, root, monkeypatch):
        for path in (root / "categories").rglob("*_clean.json"):
            path.write_text("{}", encoding="utf-8")
        self.assert_refused(monkeypatch, root)

    def test_missing_excel_keeps_old_csv(self, root, monkeypatch):
        assert "none.xlsx" in self.assert_refused(monkeypatch, root, root / "none.xlsx")

    def test_excel_without_volume_column_keeps_old_csv(self, root, monkeypatch):
        excel = self.write_excel(root, [("ключ а", 5)], volume_column="Конкуренция")
        self.assert_refused(monkeypatch, root, excel)

    def test_excel_without_rows_keeps_old_csv(self, root, monkeypatch):
        error = self.assert_refused(monkeypatch, root, self.write_excel(root, []))
        assert "volumes.xlsx: the sheet is empty" in error

    def test_every_bad_excel_is_named(self, root, monkeypatch):
        empty = save_excel(root / "empty.xlsx")
        fraction = self.write_excel(root, [("ключ а", 90.5)])
        error = self.assert_refused(monkeypatch, root, empty, fraction)
        assert "empty.xlsx: the file is empty" in error
        assert "volumes.xlsx: the volume of «ключ а» is not a whole number: 90.5" in error

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (OLD_CSV.replace("500", "много"), "the volume of «ключ а» is not a number: 'много'"),
            (
                OLD_CSV.replace("ключ а,500,a,keyword,", "ключ 1,5,500,a,keyword"),
                "the type of «ключ 1» is not keyword or synonym: 'a'",
            ),
            (OLD_CSV.replace("type", "kind"), "no column 'type'"),
            (OLD_CSV.replace("ключ а", "ключ, а"), "line 2: more cells than columns: ['ключ'"),
            (OLD_CSV.encode("cp1251"), "not UTF-8"),
            (OLD_CSV.encode("utf-16"), "not UTF-8"),
        ],
        ids=["volume", "unknown type", "no type", "comma", "cp1251", "utf16"],
    )
    def test_unreadable_old_csv_is_one_line_and_stays(
        self, root, monkeypatch, capsys, content, message
    ):
        content = content if isinstance(content, bytes) else content.encode()
        (root / "master.csv").write_bytes(content)
        with pytest.raises(SystemExit) as exc:
            self.run(monkeypatch, root)
        code = exc.value.code
        error = code if isinstance(code, str) else capsys.readouterr().err.strip()
        assert code != 0
        assert error.startswith(f"❌ {root / 'master.csv'}")
        assert message in error
        assert "\n" not in error
        assert (root / "master.csv").read_bytes() == content

    def test_volume_emptied_in_the_csv_stays_empty_after_sync(self, root, monkeypatch):
        path = root / "categories" / "a" / "data" / "a_clean.json"
        entries = [{"keyword": "ключ а", "volume": 500}, {"keyword": "Ключ А", "volume": 40}]
        path.write_text(json.dumps({"keywords": {"primary": entries}}), encoding="utf-8")
        master = root / "master.csv"
        master.write_text(OLD_CSV.replace("500", ""), encoding="utf-8")

        semantics.main(
            ["--csv", str(master), "--categories-dir", str(root / "categories")]
            + ["--apply", "--categories", "a"]
        )
        self.run(monkeypatch, root)

        assert self.volumes(root) == {"ключ а": "", "ключ б": "1900"}

    def test_old_csv_with_semicolons_is_read(self, root, monkeypatch, capsys):
        (root / "master.csv").write_text(OLD_CSV.replace(",", ";"), encoding="utf-8")
        self.run(monkeypatch, root)
        assert self.reported(capsys.readouterr().out) == [
            "- keyword 'без файла' [c] (70)",
            "- keyword 'ничей' [uncategorized] (30)",
        ]
        assert self.volumes(root) == {"ключ а": "500", "ключ б": "1900"}

    def test_empty_old_csv_is_written_anew(self, root, monkeypatch):
        (root / "master.csv").write_text("", encoding="utf-8")
        self.run(monkeypatch, root)
        assert self.volumes(root) == {"ключ а": "500", "ключ б": "1900"}

    def test_foreign_id_is_named_and_the_file_name_is_the_category(self, root, monkeypatch, capsys):
        path = root / "categories" / "b" / "data" / "b_clean.json"
        path.write_text(path.read_text(encoding="utf-8").replace('"b"', '"a"'), encoding="utf-8")
        self.run(monkeypatch, root)
        out = capsys.readouterr().out
        assert out.count("is not the file name") == 1
        assert f"{path}: id 'a' is not the file name, category: b" in out
        assert "ключ б,1900,b,keyword," in (root / "master.csv").read_text(encoding="utf-8")

    def test_missing_volume_is_an_empty_cell(self, root, monkeypatch):
        path = root / "categories" / "b" / "data" / "b_clean.json"
        data = {"keywords": {"primary": [{"keyword": "ключ б"}]}, "synonyms": [{"keyword": "син"}]}
        path.write_text(json.dumps(data), encoding="utf-8")
        self.run(monkeypatch, root)
        assert self.volumes(root) == {"ключ а": "500", "ключ б": "", "син": ""}

    def test_dropped_rows_printed_before_write(self, root, monkeypatch, capsys):
        def stop(rows, path):
            raise RuntimeError("write")

        monkeypatch.setattr(merge_master, "save_master_csv", stop)
        with pytest.raises(RuntimeError, match="write"):
            self.run(monkeypatch, root)
        out = capsys.readouterr().out
        assert "old CSV that disappear: 2\n" in out
        assert self.reported(out) == []

    def reported(self, out):
        return [line.strip() for line in out.splitlines() if line.startswith(("    - ", "    ~ "))]

    def rerun(self, monkeypatch, capsys, root, old_rows, *excel):
        """Lines about old rows that a run over a master CSV with old_rows prints."""
        text = "\n".join(["keyword,volume,category,type,use_in", *old_rows, ""])
        (root / "master.csv").write_text(text, encoding="utf-8")
        capsys.readouterr()
        self.run(monkeypatch, root, *excel)
        return self.reported(capsys.readouterr().out)

    def test_every_dropped_row_is_named(self, root, monkeypatch, capsys):
        self.run(monkeypatch, root)
        assert self.reported(capsys.readouterr().out) == [
            "- keyword 'без файла' [c] (70)",
            "- keyword 'ничей' [uncategorized] (30)",
        ]

    def test_repeated_old_rows_are_dropped_rows(self, root, monkeypatch, capsys):
        old = ["Ключ А,20,a,keyword,", "ключ а,500,a,keyword,", "ключ а,500,a,keyword,"]
        old += ["ключ б,1900,b,keyword,", "ключ б,,b,synonym,"]
        assert self.rerun(monkeypatch, capsys, root, old) == [
            "- keyword 'Ключ А' [a] (20)",
            "- keyword 'ключ а' [a] (500)",
            "- synonym 'ключ б' [b] (None)",
        ]

    def test_keyword_that_became_a_synonym_is_not_lost(self, root, monkeypatch, capsys):
        path = root / "categories" / "a" / "data" / "a_clean.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["synonyms"] = [{"keyword": "а ключ", "volume": 40}]
        path.write_text(json.dumps(data), encoding="utf-8")
        old = ["ключ а,500,a,keyword,", "а ключ,40,a,keyword,", "ключ б,1900,b,keyword,"]
        # the same phrase in another category is a loss: no synonym stands there
        old += ["а ключ,40,b,keyword,"]
        text = "\n".join(["keyword,volume,category,type,use_in", *old, ""])
        (root / "master.csv").write_text(text, encoding="utf-8")
        self.run(monkeypatch, root)
        out = capsys.readouterr().out
        assert "old CSV that disappear: 1\n" in out
        assert self.reported(out) == [
            "- keyword 'а ключ' [b] (40)",
            "~ keyword 'а ключ' [a]: type keyword → synonym",
        ]

    def test_excel_volume_change_is_named(self, root, monkeypatch, capsys):
        old = ["ключ а,500,a,keyword,", "ключ б,1900,b,keyword,"]
        excel = self.write_excel(root, [("ключ а", 7), ("ключ б", 1900)])
        assert self.rerun(monkeypatch, capsys, root, old, excel) == [
            "~ keyword 'ключ а' [a]: volume 500 → 7"
        ]

    def test_clean_json_changes_are_named(self, root, monkeypatch, capsys):
        old = ["Ключ А,400,a,keyword,meta_only", "ключ б,1900,b,keyword,"]
        assert self.rerun(monkeypatch, capsys, root, old) == [
            "~ keyword 'Ключ А' [a]: keyword 'Ключ А' → 'ключ а', volume 400 → 500, "
            "use_in 'meta_only' → ''"
        ]

    def test_blank_volume_is_not_zero(self, root, monkeypatch, capsys):
        self.write_clean(root, "z", "ноль", 0)
        self.write_clean(root, "n", "пусто", None)
        old = ["ключ а,500,a,keyword,", "ключ б,1900,b,keyword,"]
        old += ["ноль,,z,keyword,", "пусто,0,n,keyword,"]
        assert self.rerun(monkeypatch, capsys, root, old) == [
            "~ keyword 'ноль' [z]: volume None → 0",
            "~ keyword 'пусто' [n]: volume 0 → None",
        ]

    def test_missing_use_in_cell_is_an_empty_one(self, root, monkeypatch, capsys):
        old = ["ключ а,500,a,keyword", "ключ б,1900,b,keyword"]
        assert self.rerun(monkeypatch, capsys, root, old) == []

    def test_repeated_run_reports_no_row(self, root, monkeypatch, capsys):
        self.write_clean(root, "z", "ноль", 0)
        self.write_clean(root, "n", "пусто", None)
        excel = self.write_excel(root, [("ключ а", 7), ("новый", None)])
        self.run(monkeypatch, root, excel)
        assert self.reported(capsys.readouterr().out)
        saved = (root / "master.csv").read_bytes()
        self.run(monkeypatch, root, excel)
        out = capsys.readouterr().out
        assert "old CSV that disappear: 0\n" in out
        assert self.reported(out) == []
        assert (root / "master.csv").read_bytes() == saved

    def test_first_run_without_old_csv(self, root, monkeypatch, capsys):
        (root / "master.csv").unlink()
        self.run(monkeypatch, root)
        assert "old CSV that disappear: 0\n" in capsys.readouterr().out
        assert self.volumes(root) == {"ключ а": "500", "ключ б": "1900"}

    def test_documented_export_columns(self, root, monkeypatch):
        rows = [("ключ а", 7), ("новый", 8)]
        excel = self.write_excel(root, rows, volume_column="Показов в месяц")
        self.run(monkeypatch, root, excel)
        assert self.volumes(root) == {"ключ а": "7", "ключ б": "1900", "новый": "8"}

    def test_exact_match_column_wins_over_impressions(self, root):
        header = ("Ключевое слово", "Показов в месяц", "Точное вхождение")
        excel = save_excel(root / "both.xlsx", header, ("к", 900, 10))
        assert load_excel_keywords(excel) == {"к": 10}

    @pytest.mark.parametrize("cell", [None, "н/д"])
    def test_unreadable_volume_keeps_real_one(self, root, monkeypatch, capsys, cell):
        excel = self.write_excel(root, [("ключ а", cell), ("ключ б", 5), ("новый", cell)])
        self.run(monkeypatch, root, excel)
        assert self.volumes(root) == {"ключ а": "500", "ключ б": "5", "новый": ""}
        assert "no volume read for 2: ключ а, новый" in capsys.readouterr().out

    @pytest.mark.parametrize("cell", ["2 900", "2\u00a0900", "2\u202f900"])
    def test_volume_with_thousands_space(self, root, monkeypatch, cell):
        self.run(monkeypatch, root, self.write_excel(root, [("ключ б", cell)]))
        assert self.volumes(root)["ключ б"] == "2900"

    def test_last_excel_row_wins_whatever_case(self, root):
        excel = self.write_excel(root, [("ключ", 10), ("Ключ", 20), ("ключ", 30), ("КЛЮЧ", None)])
        assert load_excel_keywords(excel) == {"ключ": 30}
