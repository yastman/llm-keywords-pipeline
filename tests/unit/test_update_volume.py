"""Tests for update_volume.py"""

import json
import os
import re
import subprocess
import sys

import pytest

from llm_keywords_pipeline.core.coverage import keyword_key
from llm_keywords_pipeline.sync import update_volume
from llm_keywords_pipeline.sync.update_volume import update_category


class TestUpdateCategory:
    """Test category update."""

    def test_updates_keyword_volumes(self, tmp_path):
        """Should update keyword volumes from volumes dict."""
        clean_file = tmp_path / "test_clean.json"
        data = {
            "keywords": [{"keyword": "тест", "volume": 0}, {"keyword": "проверка", "volume": 50}]
        }
        clean_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        volumes = {"тест": 100, "проверка": 50}  # проверка unchanged
        data, changes, total = update_category(clean_file, volumes)

        assert total == 2
        assert len(changes) == 1  # only тест changed

        assert data["keywords"][0]["volume"] == 100

    def test_updates_synonym_volumes(self, tmp_path):
        """Should also update synonym volumes."""
        clean_file = tmp_path / "test_clean.json"
        data = {"keywords": [], "synonyms": [{"keyword": "синоним", "volume": 0}]}
        clean_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        volumes = {"синоним": 200}
        data, changes, total = update_category(clean_file, volumes)

        assert total == 1
        assert len(changes) == 1

    def test_no_update_when_volume_unchanged(self, tmp_path):
        """Should not count as updated when volume is same."""
        clean_file = tmp_path / "test_clean.json"
        data = {"keywords": [{"keyword": "тест", "volume": 100}]}
        clean_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        volumes = {"тест": 100}  # Same value
        data, changes, total = update_category(clean_file, volumes)

        assert len(changes) == 0

    def test_returns_zero_for_missing_keywords(self, tmp_path):
        """Should return 0 updated when keywords not in volumes dict."""
        clean_file = tmp_path / "test_clean.json"
        data = {"keywords": [{"keyword": "нет в словаре", "volume": 0}]}
        clean_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        volumes = {"другой ключ": 100}
        data, changes, total = update_category(clean_file, volumes)

        assert len(changes) == 0
        assert total == 1

    def test_updates_dict_grouped_keywords_and_keeps_shape(self, tmp_path):
        """Should update volumes when keywords is a dict of groups and keep the dict."""
        clean_file = tmp_path / "test_clean.json"
        data = {
            "keywords": {
                "primary": [{"keyword": "a", "volume": 0}],
                "secondary": [{"keyword": "b", "volume": 5}],
                "supporting": [],
                "commercial": [{"keyword": "c", "volume": 0}],
            }
        }
        clean_file.write_text(json.dumps(data), encoding="utf-8")

        result, changes, total = update_category(clean_file, {"a": 10, "b": 5, "c": 30})

        assert (len(changes), total) == (2, 3)
        assert result["keywords"]["primary"] == [{"keyword": "a", "volume": 10}]
        assert result["keywords"]["secondary"] == [{"keyword": "b", "volume": 5}]
        assert result["keywords"]["supporting"] == []
        assert result["keywords"]["commercial"] == [{"keyword": "c", "volume": 30}]


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run the command on {slug: data} and {keyword: volume}; returns the files after it."""

    def _run(files, volumes, encoding="utf-8"):
        root = tmp_path / "categories"
        root.mkdir()
        for slug, data in files.items():
            text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            (root / f"{slug}_clean.json").write_text(text, encoding=encoding)
        lines = ["Ключевое слово,Показов в месяц", *(f"{k},{v}" for k, v in volumes.items())]
        (tmp_path / "key_all.csv").write_text("\n".join(lines) + "\n", encoding=encoding)
        monkeypatch.setattr(update_volume, "CATEGORIES_DIR", root)
        monkeypatch.setattr(update_volume, "CSV_FILE", tmp_path / "key_all.csv")
        update_volume.main()
        return {
            p.stem.removesuffix("_clean"): json.loads(p.read_text(encoding="utf-8-sig"))
            for p in root.iterdir()
        }

    return _run


MASTER = "keyword,volume,category,type,use_in\na,1,cat,keyword,\n"


def run_process(root, data, rows, encoding="utf-8"):
    """Run the command as a process; returns its result, the _clean.json and the master CSV."""
    clean = root / "categories" / "cat" / "data" / "cat_clean.json"
    clean.parent.mkdir(parents=True)
    clean.write_text(json.dumps(data), encoding="utf-8")
    master = root / "data" / "ru_semantics_master.csv"
    master.parent.mkdir()
    master.write_text(MASTER, encoding="utf-8")
    export = f"Ключевое слово,Показов в месяц\n{rows}"
    (root / "key_all.csv").write_text(export, encoding=encoding)
    result = subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.cli", "volumes", "--lang", "ru"],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
    )
    return result, clean.read_text(encoding="utf-8"), master.read_text(encoding="utf-8")


class TestCommand:
    @pytest.mark.parametrize("empty", [{"volume": None}, {}], ids=["null", "missing"])
    def test_only_a_listed_key_replaces_an_empty_volume(self, run, empty):
        """A listed 0 is stored; an unlisted key stays as it is and counts as 0 in stats."""
        entries = [{"keyword": k, **empty} for k in ("zero", "unlisted", "real")]
        data = {
            "keywords": {"primary": [{"keyword": "a", "volume": 1}, *entries]},
            "stats": {"total_volume": 1},
        }
        result = run({"cat": data}, {"a": 10, "zero": 0, "real": 5})["cat"]
        assert result == {
            "keywords": {
                "primary": [
                    {"keyword": "a", "volume": 10},
                    {"keyword": "zero", "volume": 0},
                    entries[1],
                    {"keyword": "real", "volume": 5},
                ]
            },
            "stats": {"total_volume": 15},
        }

    def test_prints_every_changed_key(self, run, capsys):
        data = {
            "keywords": {
                "primary": [{"keyword": "a", "volume": 1}, {"keyword": "same", "volume": 3}],
                "secondary": [{"keyword": "b", "volume": None}],
            },
            "synonyms": [{"keyword": "s", "volume": 7}],
            "stats": {"total_volume": 4},
        }
        run({"cat": data}, {"a": 10, "b": 20, "s": 0, "same": 3})
        out = capsys.readouterr().out
        assert [line.strip() for line in out.splitlines() if line.startswith("    ~")] == [
            "~ keyword 'a' [primary]: volume 1 → 10",
            "~ keyword 'b' [secondary]: volume None → 20",
            "~ synonym 's': volume 7 → 0",
            "~ stats {'total_volume': 4} → {'total_volume': 33}",
        ]

    def test_bom_in_csv_and_json(self, run):
        data = {"keywords": [{"keyword": "a", "volume": 1}]}
        result = run({"cat": data}, {"a": 10}, encoding="utf-8-sig")
        assert result["cat"]["keywords"] == [{"keyword": "a", "volume": 10}]

    @pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
    @pytest.mark.parametrize(
        ("export", "keyword"),
        [
            ("#;Ключевое слово;Показов в месяц\n1;набір 1,5 кг;10\n2;b;20\n", "набір 1,5 кг"),
            ('#,Ключевое слово,Показов в месяц\n1,"набір; кг",10\n2,b,20\n', "набір; кг"),
        ],
        ids=["semicolon", "comma"],
    )
    def test_separator_of_the_header(self, tmp_path, encoding, export, keyword):
        """The other separator inside a keyword does not split it."""
        path = tmp_path / "key_all.csv"
        path.write_text(export, encoding=encoding)
        assert update_volume.load_csv_volumes(path) == {keyword_key(keyword): 10, "b": 20}

    @pytest.mark.parametrize("space", [" ", "\u00a0", "\u202f"], ids=["space", "nbsp", "narrow"])
    def test_volume_with_a_space(self, run, space):
        data = {"keywords": [{"keyword": "a", "volume": 1}]}
        result = run({"cat": data}, {"a": f"1{space}900"})
        assert result["cat"]["keywords"] == [{"keyword": "a", "volume": 1900}]

    @pytest.mark.parametrize("row", ["a,", "a, ", "a,-", "a, - ", "a,–", "a,—", "a"])
    def test_row_without_a_volume_is_skipped_and_counted(self, tmp_path, row):
        """The other rows are applied; the master CSV and the skipped keyword stay as they were."""
        data = {"keywords": [{"keyword": k, "volume": 1} for k in ("a", "b", "zero")]}
        result, clean, master = run_process(tmp_path, data, f"{row}\nb,20\nzero,0\n")
        assert result.returncode == 0, result.stderr
        assert [kw["volume"] for kw in json.loads(clean)["keywords"]] == [1, 20, 0]
        assert master == MASTER
        assert "Пропущено строк без частоты: 1\n" in result.stdout

    def test_no_skipped_rows_line_without_skipped_rows(self, run, capsys):
        run({"cat": {"keywords": []}}, {"a": 0})
        assert "Пропущено" not in capsys.readouterr().out

    @pytest.mark.parametrize("cell", ["нет", "90.5", "1K – 10K"])
    def test_cell_with_other_text_is_one_line(self, tmp_path, cell):
        data = {"keywords": [{"keyword": "b", "volume": 1}]}
        result, clean, _ = run_process(tmp_path, data, f"b,20\na,{cell}\n")
        export = tmp_path / "key_all.csv"
        assert (result.returncode, result.stdout) == (1, "")
        assert result.stderr == f"❌ {export}: the volume of «a» is not a number: {cell!r}\n"
        assert json.loads(clean) == data

    @pytest.mark.parametrize(
        ("rows", "message"),
        [
            ("b,20\na,5,400\n", ", line 3: more cells than columns: ['a', '5', '400']"),
            ("b,20\na,5,\n", ", line 3: more cells than columns: ['a', '5', '']"),
            ('b,20\n"a\nc",30\n', ", line 3: a line break inside the cell 'Ключевое слово'"),
            ('b,20\na,"5\n400"\n', ", line 3: a line break inside the cell 'Показов в месяц'"),
            ('b,20\n"a,10\nc,30\n', ", line 3: cannot read the file, is a quote not closed"),
            ('b,20\n"a,10', ", line 3: cannot read the file, is a quote not closed"),
            ('b,20\n"a,10\n' + "c,30\n" * 30_000, ", line 3: cannot read the file"),
            ("", ": the file is empty"),
        ],
        ids=[
            "extra cell",
            "extra blank cell",
            "line break in the keyword",
            "line break in the volume",
            "open quote",
            "open quote in the last line",
            "open quote in a big file",
            "header only",
        ],
    )
    def test_export_with_a_lost_row_is_one_line(self, tmp_path, rows, message):
        data = {"keywords": [{"keyword": "b", "volume": 1}]}
        result, clean, _ = run_process(tmp_path, data, rows)
        assert (result.returncode, result.stdout) == (1, "")
        assert result.stderr.startswith(f"❌ {tmp_path / 'key_all.csv'}{message}")
        assert len(result.stderr.splitlines()) == 1
        assert json.loads(clean) == data

    def test_line_break_in_another_column_is_no_loss(self, tmp_path):
        path = tmp_path / "key_all.csv"
        path.write_text(
            'Ключевое слово,Показов в месяц,Note\na,10,"one\ntwo"\nb,20,\n', encoding="utf-8"
        )
        assert update_volume.load_csv_volumes(path) == {"a": 10, "b": 20}

    @pytest.mark.parametrize("rest", ["", 'c,30,"x"\n'], ids=["to the end", "to the next quote"])
    def test_open_quote_in_another_column_names_its_line(self, tmp_path, rest):
        path = tmp_path / "key_all.csv"
        path.write_text(
            f'Ключевое слово,Показов в месяц,Note\na,10,"one\nb,20,\n{rest}', encoding="utf-8"
        )
        with pytest.raises(SystemExit, match="line 2: cannot read the file, is a quote not closed"):
            update_volume.load_csv_volumes(path)

    @pytest.mark.parametrize("keyword", ['"сумка"', "сумка"])
    def test_keyword_in_quotes_gets_its_volume(self, run, keyword):
        data = {"keywords": [{"keyword": keyword, "volume": 1}]}
        result = run({"cat": data}, {'"""сумка"""': 10})
        assert result["cat"]["keywords"] == [{"keyword": keyword, "volume": 10}]

    def test_row_without_a_keyword_is_skipped_and_counted(self, tmp_path, capsys):
        path = tmp_path / "key_all.csv"
        path.write_text("Показов в месяц,Ключевое слово\n10,a\n50\n60,\n", encoding="utf-8")
        assert update_volume.load_csv_volumes(path) == {"a": 10}
        assert capsys.readouterr().out == "⚠️  Пропущено строк без ключа: 2\n"

    def test_export_not_in_utf8_is_one_line(self, tmp_path):
        data = {"keywords": [{"keyword": "a", "volume": 1}]}
        result, clean, master = run_process(tmp_path, data, "a,10\n", encoding="cp1251")
        export = tmp_path / "key_all.csv"
        assert result.returncode == 2, result.stderr
        assert result.stderr == f"❌ {export}: not UTF-8; save the export as CSV in UTF-8\n"
        assert result.stdout == ""
        assert (json.loads(clean), master) == (data, MASTER)

    def test_broken_file_stops_before_any_write(self, run, tmp_path, capsys):
        data = {"keywords": [{"keyword": "a", "volume": 1}]}
        with pytest.raises(SystemExit) as exc:
            run({"cat": data, "zzz": "{"}, {"a": 10})
        broken = tmp_path / "categories" / "zzz_clean.json"
        assert str(exc.value.code).startswith(f"❌ {broken}: Expecting property name")
        assert "\n" not in str(exc.value.code)
        path = tmp_path / "categories" / "cat_clean.json"
        assert json.loads(path.read_text(encoding="utf-8")) == data
        assert "→" not in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("missing", "message"),
        [("key_all.csv", "File not found"), ("categories", "Directory not found")],
    )
    def test_missing_input_is_named_in_one_line(self, tmp_path, missing, message):
        if missing != "categories":
            (tmp_path / "categories").mkdir()
        if missing != "key_all.csv":
            (tmp_path / "key_all.csv").write_text(
                "Ключевое слово,Показов в месяц\na,1\n", encoding="utf-8"
            )
        result = subprocess.run(
            [sys.executable, "-m", "llm_keywords_pipeline.sync.update_volume"],
            env={
                **os.environ,
                "LLM_KEYWORDS_PROJECT_ROOT": str(tmp_path),
                "PYTHONIOENCODING": "utf-8",
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert result.returncode == 1
        assert result.stderr == f"❌ {message}: {tmp_path / missing}\n"
        assert result.stdout == ""


@pytest.mark.parametrize("lang", ["ru", "uk"])
class TestExportColumns:
    """[volumes] of project.toml names the columns of both exports."""

    BOTH = '[volumes]\nkeyword_column = "Keyword"\nvolume_column = "Volume"\n'

    def _run(self, root, lang, header, project, encoding="utf-8"):
        """Exit code, output lines and volume of the only keyword after the command."""
        uk = lang == "uk"
        clean = root / ("uk/categories" if uk else "categories") / "x" / "data" / "x_clean.json"
        clean.parent.mkdir(parents=True)
        clean.write_text('{"keywords": [{"keyword": "a", "volume": 1}]}', encoding="utf-8")
        export = root / ("uk_key_all.csv" if uk else "key_all.csv")
        row = "a\tUAH\t10" if "\t" in header else "1;a;10" if ";" in header else "1,a,10"
        export.write_text(f"{header}\n{row}\n" if header else "", encoding=encoding)
        if project:
            (root / "project.toml").write_text(project, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "llm_keywords_pipeline.cli", "volumes", "--lang", lang],
            env={
                **os.environ,
                "LLM_KEYWORDS_PROJECT_ROOT": str(root),
                "PYTHONIOENCODING": "utf-8",
            },
            capture_output=True,
            encoding="utf-8",
        )
        volume = json.loads(clean.read_text(encoding="utf-8"))["keywords"][0]["volume"]
        return result.returncode, (result.stdout + result.stderr).splitlines(), volume

    @pytest.mark.parametrize(
        ("header", "project"),
        [
            ("#,Ключевое слово,Показов в месяц", None),
            ("#,Keyword,Volume", BOTH),
            ("#,Ключевое слово,Volume", '[volumes]\nvolume_column = "Volume"\n'),
            ("#,Keyword,Показов в месяц", '[volumes]\nkeyword_column = "Keyword"\n'),
            ("#;Keyword;Volume", BOTH),
        ],
        ids=["default", "both", "volume only", "keyword only", "semicolon"],
    )
    def test_reads_the_named_columns(self, tmp_path, lang, header, project):
        code, lines, volume = self._run(tmp_path, lang, header, project)

        assert (code, volume) == (0, 10), lines

    @pytest.mark.parametrize(
        ("header", "project", "missing"),
        [
            ("#,Keyword,Volume", None, ["Ключевое слово", "Показов в месяц"]),
            ("#,Ключевое слово,Volume", None, ["Показов в месяц"]),
            ("#,Keyword,Показов в месяц", BOTH, ["Volume"]),
            ("#;Keyword;Count", BOTH, ["Volume"]),
        ],
        ids=["both", "volume", "configured", "semicolon"],
    )
    def test_missing_column_is_named_in_one_line(self, tmp_path, lang, header, project, missing):
        code, lines, volume = self._run(tmp_path, lang, header, project)

        assert (code, len(lines), volume) == (1, 1, 1), lines
        cells = re.findall("[^,;]+", header)
        no, has = (", ".join(map(repr, names)) for names in (missing, cells))
        assert f"no column {no}, the file has {has}; set the names" in lines[0]

    def test_empty_file_is_one_line(self, tmp_path, lang):
        code, lines, volume = self._run(tmp_path, lang, "", None)

        assert (code, len(lines), volume) == (1, 1, 1), lines
        assert lines[0].endswith("key_all.csv: the file is empty")

    GOOGLE_ADS = (
        "Keyword Stats 2026-12-01 at 10_00_00\nDecember 1, 2025 - November 30, 2026\n"
        "Keyword\tCurrency\tAvg. monthly searches"
    )

    @pytest.mark.parametrize("encoding", ["utf-16", "utf-8"])
    def test_google_ads_file_as_it_is(self, tmp_path, lang, encoding):
        project = self.BOTH.replace('"Volume"', '"Avg. monthly searches"')
        code, lines, volume = self._run(tmp_path, lang, self.GOOGLE_ADS, project, encoding)

        assert (code, volume) == (0, 10), lines

    def test_missing_column_names_the_header_under_the_report_lines(self, tmp_path, lang):
        code, lines, volume = self._run(tmp_path, lang, self.GOOGLE_ADS, None, "utf-16")

        assert (code, len(lines), volume) == (1, 1, 1), lines
        assert "the file has 'Keyword', 'Currency', 'Avg. monthly searches';" in lines[0]

    def test_broken_project_toml_is_one_line(self, tmp_path, lang):
        code, lines, volume = self._run(tmp_path, lang, "#,Keyword,Volume", "[volumes\n")

        assert (code, len(lines), volume) == (2, 1, 1), lines
        assert str(tmp_path / "project.toml") in lines[0]


class TestStatsTotalVolume:
    """stats.total_volume follows updated keyword volumes (both keyword shapes)."""

    @pytest.fixture(autouse=True)
    def _command(self, run):
        self._run = lambda tmp_path, data, volumes: run({"x": data}, volumes)["x"]

    def test_flat_keywords_recompute_total_volume(self, tmp_path):
        data = {
            "keywords": [{"keyword": "a", "volume": 10}, {"keyword": "b", "volume": 5}],
            "synonyms": [{"keyword": "s", "volume": 1}],
            "stats": {"before": 2, "after": 2, "total_volume": 15},
        }
        result = self._run(tmp_path, data, {"a": 100, "s": 7})
        assert result["stats"] == {"before": 2, "after": 2, "total_volume": 105}

    def test_grouped_keywords_recompute_total_volume(self, tmp_path):
        data = {
            "keywords": {
                "primary": [{"keyword": "a", "volume": 10}],
                "secondary": [{"keyword": "b", "volume": 5}],
            },
            "stats": {"total_volume": 15},
        }
        result = self._run(tmp_path, data, {"b": 50})
        assert result["stats"]["total_volume"] == 60

    def test_no_stats_not_added(self, tmp_path):
        data = {"keywords": [{"keyword": "a", "volume": 10}]}
        assert "stats" not in self._run(tmp_path, data, {"a": 20})

    def test_case_yo_apostrophe_variants_match(self, tmp_path):
        """CSV 'пам'ять елки' updates 'Пам’ять Ёлки'; the keyword stays as written."""
        data = {"keywords": [{"keyword": "Пам’ять Ёлки", "volume": 1}]}
        result = self._run(tmp_path, data, {"пам'ять елки": 30})
        assert result["keywords"][0] == {"keyword": "Пам’ять Ёлки", "volume": 30}
