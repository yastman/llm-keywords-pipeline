"""`llm-keywords clean`: a raw export in, a report and a result file out."""

import codecs
import csv
import os
import subprocess
import sys

import pytest
from openpyxl import Workbook, load_workbook

HEADER = ("Keyword", "Volume")
ROWS = [
    ("оптом цукерки", 90),
    ("цукерки оптом", 1900),
    ("цукерки оптом!", None),
    ("", 5),
    ("цукерка оптом", 40),
    ("конфеты оптом", 30),
    ("торт", 10),
    ("Торт", 20),
    ("цукерки 1,5 кг", 7),
    ("халва", "—"),
]
RESULT = [
    ["keyword", "volume", "status", "merged_into", "marks"],
    ["оптом цукерки", "90", "merged", "цукерки оптом", ""],
    ["цукерки оптом", "1900", "kept", "", ""],
    ["цукерки оптом!", "", "merged", "цукерки оптом", ""],
    ["цукерка оптом", "40", "merged", "цукерки оптом", ""],
    ["конфеты оптом", "30", "kept", "", "other_language"],
    ["торт", "10", "merged", "Торт", "different_volumes"],
    ["Торт", "20", "kept", "", "different_volumes"],
    ["цукерки 1,5 кг", "7", "kept", "", ""],
    ["халва", "", "kept", "", ""],
]
REPORT = """\
Merged:
  «цукерки оптом» (1900)
    ← «оптом цукерки» (90)
    ← «цукерки оптом!» (no volume)
    ← «цукерка оптом» (40)
  «Торт» (20)
    ← «торт» (10)
Marked other_language: 1
  «конфеты оптом» (30)
Marked different_volumes: 2
  «торт» (10)
  «Торт» (20)
Rows with a keyword: 9 = 5 kept + 4 merged
Rows without a keyword: 1
"""


@pytest.fixture
def root(tmp_path):
    (tmp_path / "project.toml").write_text(
        '[volumes]\nkeyword_column = "Keyword"\nvolume_column = "Volume"\n', encoding="utf-8"
    )
    return tmp_path


def _export(root, kind, rows=ROWS, header=HEADER, separator=",", encoding="utf-8-sig"):
    path = root / f"export.{kind}"
    if kind == "csv":
        with open(path, "w", encoding=encoding, newline="") as f:
            csv.writer(f, delimiter=separator).writerows([header, *rows])
    else:
        book = Workbook()
        for row in [header, (), *rows]:
            book.active.append(row)
        book.save(path)
    return path


def _clean(root, *args):
    return subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.cli", "clean", *map(str, args)],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
    )


def _read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_report_and_result(root, kind):
    export = _export(root, kind)
    before = export.read_bytes()
    files = sorted(root.iterdir())

    printed = _clean(root, export, "--lang", "uk")

    assert (printed.returncode, printed.stderr) == (0, "")
    assert printed.stdout.startswith(REPORT)
    assert sorted(root.iterdir()) == files
    assert export.read_bytes() == before

    output = root / "result.csv"
    written = _clean(root, export, "--lang", "uk", "--output", output)

    assert (written.returncode, written.stderr) == (0, "")
    assert written.stdout.startswith(REPORT)
    assert _read(output) == RESULT
    assert export.read_bytes() == before


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
@pytest.mark.parametrize("separator", [",", ";"])
def test_separator_and_bom(root, separator, encoding):
    rows = [*ROWS, ("набір; 2 кг", 3)]
    output = root / "result.csv"

    result = _clean(
        root,
        _export(root, "csv", rows, separator=separator, encoding=encoding),
        *("--lang", "uk", "--output", output),
    )

    assert (result.returncode, result.stderr) == (0, "")
    assert (
        "Rows with a keyword: 10 = 6 kept + 4 merged\nRows without a keyword: 1\n" in result.stdout
    )
    assert _read(output) == [*RESULT, ["набір; 2 кг", "3", "kept", "", ""]]


@pytest.mark.parametrize("bom", [codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE], ids=["le", "be"])
def test_google_ads_file_as_it_is(root, bom):
    """UTF-16 with tabs, two lines of the report above the column names."""
    (root / "project.toml").write_text(
        '[volumes]\nkeyword_column = "Keyword"\nvolume_column = "Avg. monthly searches"\n',
        encoding="utf-8",
    )
    text = (
        "Keyword Stats 2026-12-01 at 10_00_00\r\nDecember 1, 2025 - November 30, 2026\r\n"
        "Keyword\tCurrency\tAvg. monthly searches\tTop of page bid (low range)\r\n"
        "торт\tUAH\t170\t6,69\r\nхалва\tUAH\t30\t1,56\r\nзефір\tUAH\t\t\r\n"
    )
    export = root / "export.csv"
    codec = "utf-16-le" if bom == codecs.BOM_UTF16_LE else "utf-16-be"
    export.write_bytes(bom + text.encode(codec))
    output = root / "result.csv"

    result = _clean(root, export, "--lang", "uk", "--output", output)

    assert (result.returncode, result.stderr) == (0, "")
    assert [row[:3] for row in _read(output)[1:]] == [
        ["торт", "170", "kept"],
        ["халва", "30", "kept"],
        ["зефір", "", "kept"],
    ]


@pytest.mark.parametrize(
    ("untidy", "tidy"),
    [
        ("Палатка", "палатка"),
        ("цукерки оптом!", "цукерки оптом"),
        ("цукерки, оптом", "цукерки оптом"),
        ("цукерки  оптом", "цукерки оптом"),
        ("м’ятні цукерки", "м'ятні цукерки"),
        ('м"ятні цукерки', "м'ятні цукерки"),
    ],
)
@pytest.mark.parametrize("volume", [100, "-"])
def test_of_equal_volumes_the_tidy_spelling_stays(root, untidy, tidy, volume):
    output = root / "result.csv"
    export = _export(root, "csv", [(untidy, volume), (tidy, volume)])

    _clean(root, export, "--lang", "uk", "--output", output)

    assert [row[2:4] for row in _read(output)[1:]] == [["merged", tidy], ["kept", ""]]


def test_a_sign_inside_a_word_is_tidy(root):
    output = root / "result.csv"
    export = _export(root, "csv", [("чай-латте 1,5 кг", 10), ("чай латте 1,5 кг", 10)])

    _clean(root, export, "--lang", "uk", "--output", output)

    assert [row[2] for row in _read(output)[1:]] == ["kept", "merged"]


def test_other_sheets_with_data_are_named(root):
    export = _export(root, "xlsx")
    book = load_workbook(export)
    book.create_sheet("Порожній")
    other = book.create_sheet("Опт")
    for row in [HEADER, ("вафлі", 5)]:
        other.append(row)
    book.save(export)

    result = _clean(root, export, "--lang", "uk")

    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.startswith(f"⚠️  Sheet «Опт» is not read, rows in it: 2\n{REPORT}")


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
@pytest.mark.parametrize("header", [HEADER, ()], ids=["header only", "nothing"])
def test_empty_export_is_named_empty(root, kind, header):
    output = root / "result.csv"

    result = _clean(
        root, _export(root, kind, [], header=header), "--lang", "uk", "--output", output
    )

    assert (result.returncode, output.exists()) == (1, False)
    assert "is empty" in result.stderr


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("вафлі,5,400", "line 3: more cells than columns: ['вафлі', '5', '400']"),
        ("вафлі,5,", "line 3: more cells than columns: ['вафлі', '5', '']"),
        ('"вафлі\nоптом",5', "line 3: a line break inside the cell 'Keyword'"),
        ('"вафлі,5', "line 3: cannot read the file, is a quote not closed"),
    ],
)
def test_csv_row_that_would_lose_data_is_named(root, row, message):
    export = root / "export.csv"
    export.write_text(f"Keyword,Volume\nторт,1\n{row}\nхалва,2\n", encoding="utf-8")
    output = root / "result.csv"

    result = _clean(root, export, "--lang", "uk", "--output", output)

    assert (result.returncode, output.exists()) == (1, False)
    assert message in result.stderr


@pytest.mark.parametrize(
    ("row", "column"), [(("вафлі\nоптом", 720), "Keyword"), (("вафлі", "5\n400"), "Volume")]
)
def test_line_break_in_a_sheet_names_its_row(root, row, column):
    output = root / "result.csv"
    export = _export(root, "xlsx", [("торт", 1), row])  # row 2 of the sheet is blank

    result = _clean(root, export, "--lang", "uk", "--output", output)

    assert (result.returncode, output.exists()) == (1, False)
    assert result.stderr == f"❌ {export}, row 4: a line break inside the cell '{column}'\n"


@pytest.mark.parametrize("header", [HEADER, (*HEADER, None, " ")], ids=["short", "blank names"])
@pytest.mark.parametrize("cell", [400, 0, "опт"])
def test_cell_right_of_the_sheet_header_names_its_row(root, header, cell):
    output = root / "result.csv"
    export = _export(root, "xlsx", [("торт", 1), ("вафлі", 5, None, cell)], header=header)

    result = _clean(root, export, "--lang", "uk", "--output", output)

    assert (result.returncode, output.exists()) == (1, False)
    assert result.stderr == (
        f"❌ {export}, row 4: cells to the right of the last column name: ['{cell}']\n"
    )


def test_blank_cells_right_of_the_sheet_header_are_no_loss(root):
    rows = [("торт", 1, None, " "), ("халва", 2)]

    result = _clean(root, _export(root, "xlsx", rows), "--lang", "uk")

    assert (result.returncode, result.stderr) == (0, "")
    assert "Rows with a keyword: 2 = 2 kept" in result.stdout


def test_column_without_a_name_inside_the_sheet_header_is_not_read(root):
    export = _export(root, "xlsx", [("торт", "опт", 1)], header=("Keyword", None, "Volume"))

    result = _clean(root, export, "--lang", "uk")

    assert (result.returncode, result.stderr) == (0, "")
    assert "Rows with a keyword: 1 = 1 kept" in result.stdout


def test_first_of_two_sheet_columns_with_one_name_is_read(root):
    header = ("Keyword", "Volume", "Keyword", "Volume")
    export = _export(root, "xlsx", [("торт", 40, "халва", 3)], header=header)

    result = _clean(root, export, "--lang", "uk", "--output", root / "result.csv")

    assert (result.returncode, result.stderr) == (0, "")
    assert _read(root / "result.csv")[1:] == [["торт", "40", "kept", "", ""]]


def test_line_break_in_another_column_stays(root):
    rows = [("торт", 1, "one\ntwo"), ("халва", 2, None)]
    for kind in ("csv", "xlsx"):
        result = _clean(root, _export(root, kind, rows, header=(*HEADER, "Note")), "--lang", "uk")

        assert (result.returncode, result.stderr) == (0, "")
        assert "Rows with a keyword: 2 = 2 kept" in result.stdout


def test_ukrainian_letters_are_marked_in_a_russian_list(root):
    export = _export(root, "csv", [("цукерки оптові", 1), ("ёлка", 2)])

    result = _clean(root, export, "--lang", "ru")

    assert "Marked other_language: 1\n  «цукерки оптові» (1)\n" in result.stdout


def test_different_volumes_are_marked_across_apostrophes(root):
    rows = [("дистриб’ютор", 150), ("дистриб´ютор", 45), ("об’єм", 90), ('об"єм', 80)]
    output = root / "result.csv"

    _clean(root, _export(root, "csv", rows), "--lang", "uk", "--output", output)

    assert [row[2:] for row in _read(output)[1:]] == [
        ["kept", "", "different_volumes"],
        ["merged", "дистриб’ютор", "different_volumes"],
        ["kept", "", "different_volumes"],
        ["merged", "об’єм", "different_volumes"],
    ]


def test_output_never_replaces_a_file(root):
    export = _export(root, "csv")
    before = export.read_bytes()

    result = _clean(root, export, "--lang", "uk", "--output", export)

    assert (result.returncode, export.read_bytes()) == (1, before)
    assert f"{export} exists" in result.stderr


def test_output_in_a_missing_folder_is_one_line(root):
    result = _clean(root, _export(root, "csv"), "--lang", "uk", "--output", root / "no" / "r.csv")

    assert (result.returncode, len(result.stderr.splitlines())) == (1, 1)
    assert "cannot write the file" in result.stderr


@pytest.mark.parametrize(("kind", "separator"), [("csv", ","), ("csv", ";"), ("xlsx", None)])
def test_missing_column(root, kind, separator):
    export = _export(root, kind, header=("Keyword", "Count"), separator=separator)

    result = _clean(root, export, "--lang", "uk")

    assert result.returncode == 1
    assert "no column 'Volume', the file has 'Keyword', 'Count'" in result.stderr


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
@pytest.mark.parametrize("volume", ["багато", 90.5])
def test_volume_that_is_not_a_number(root, kind, volume):
    result = _clean(root, _export(root, kind, [("торт", volume)]), "--lang", "uk")

    assert result.returncode == 1
    assert f"the volume of «торт» is not a number: '{volume}'" in result.stderr


def test_whole_float_of_excel_is_a_volume(root):
    result = _clean(root, _export(root, "xlsx", [("торт", 90.0), ("торт!", 5)]), "--lang", "uk")

    assert "  «торт» (90)\n" in result.stdout


@pytest.mark.parametrize(
    ("name", "content", "code", "message"),
    [
        ("no.csv", None, 1, "File not found"),
        ("no.xlsx", None, 1, "File not found"),
        ("bad.csv", "Keyword,Volume\nторт,1\n".encode("cp1251"), 2, "not UTF-8"),
        ("bad.xlsx", b"not a workbook", 1, "not a readable .xlsx file"),
        ("empty.xlsx", b"", 1, "empty.xlsx: the file is empty"),
        ("old.xls", b"\xd0\xcf\x11\xe0", 1, "not a readable .xlsx file"),
        ("long.csv", b'Keyword,Volume\n"' + b"a" * 200_000, 1, "cannot read the file"),
    ],
)
def test_unreadable_file_is_one_message(root, name, content, code, message):
    if content is not None:
        (root / name).write_bytes(content)

    result = _clean(root, root / name, "--lang", "uk")

    assert result.returncode == code
    assert message in result.stderr
    assert "Traceback" not in result.stderr


def test_language_is_required_unless_the_shop_has_one(root):
    export = _export(root, "csv")

    assert "required: --lang" in _clean(root, export).stderr

    (root / "project.toml").write_text(
        (root / "project.toml").read_text(encoding="utf-8") + '[project]\nlanguages = ["uk"]\n',
        encoding="utf-8",
    )
    assert _clean(root, export).stdout.startswith(REPORT)


def test_broken_project_file_is_one_line(root):
    export = _export(root, "csv")
    (root / "project.toml").write_text("[volumes\n", encoding="utf-8")

    result = _clean(root, export)

    assert (result.returncode, result.stderr) == (2, "")
    assert "invalid TOML" in result.stdout
