"""The set of bad inputs: input, command and expected verdict, for each check and keyword command.

The expectation comes from the documents (RULES), never from what the command prints today. A command
that passes a bad input without a word keeps the case, with the difference in `gap`: an expected
failure, until the code is corrected. Every command meets every kind of input of KINDS: by a case
here, by a test of another file named in HELD, or not at all for the reason in NOT_APPLICABLE.
"""

import codecs
import csv
import io
import json
import re
from dataclasses import dataclass
from email.message import Message
from importlib import import_module
from pathlib import Path

import markdown
import pytest
from openpyxl import Workbook

from llm_keywords_pipeline.core.text import strip_front_matter
from tests.fixtures.real_data import SLUG, fixture_file, place_category

REPO = Path(__file__).parents[2]
KEYWORD = "активна піна"
OTHER = "visk"  # the second category of the shop
OTHER_KEYWORD = "віск для кузова"

# name -> (document, words of the one line that states the rule)
RULES = {
    "absent": ("docs/validators.md", "the absence of a file the check needs is"),
    "absent water": ("docs/validators.md", "Only audit-water exits 1 without its file"),
    "unusable": (
        "docs/validators.md",
        "A file a check cannot use is exit 2 with one line naming it",
    ),
    "no phrase": ("docs/validators.md", "with no keywords or with an entry that has no phrase"),
    "empty text": ("docs/validators.md", "An empty text is never a PASS"),
    "structure": ("docs/validators.md", "| H1/H2 structure, keyword in H1 and intro"),
    "meta": ("docs/validators.md", "H1 not empty and with the main keyword; title and description"),
    "links": ("docs/validators.md", "outside the list a category with URL `-`"),
    "published": ("docs/validators.md", "Exit codes: 0 the same, 1 a difference"),
    "failed run": ("prompts/deliver.md", "0 PASS, 1 WARNING, 2 FAIL or a run that failed"),
    "merge": ("prompts/prepare.md", "`merge` rebuilds the master CSV from the `_clean.json` files"),
    "clear": ("prompts/prepare.md", "name it in `--categories` to clear it, before"),
    "export": ("prompts/clean.md", "Pass the export as the service gave it"),
    "sheets": ("prompts/clean.md", "Of an Excel file only the first sheet is read"),
    # No document covers these: the file is read correctly or the command names the reason
    "read or named": ("docs/testing.md", "reads the file correctly or names the reason"),
}

# command -> (module, arguments); {name} is a file of FILES
COMMANDS = {
    "check-seo": ("validate.seo", ["{text}", KEYWORD]),
    "density": (
        "validate.density",
        ["{text}", "--slug", SLUG, "--with-keywords", SLUG, "--lang", "uk"],
    ),
    "audit-brands": ("audit.ner_brands", ["{text}"]),
    "audit-water": ("audit.water", ["{text}", "--lang", "uk"]),
    "validate.content": (
        "validate.content",
        ["{text}", KEYWORD, "--with-analysis", SLUG, "--lang", "uk"],
    ),
    "validate.meta": ("validate.meta", ["{meta}", "--keywords", "{clean}"]),
    "validate.uniqueness": ("validate.uniqueness", ["--lang", "uk"]),
    "validate.sources": ("validate.sources", ["{text}", "--meta", "{meta}"]),
    "links": ("cli", ["links", "--lang", "uk"]),
    "published": ("cli", ["published", SLUG, "--lang", "uk"]),
    "validate.structural": ("validate.structural", []),
    "check": ("cli", ["check", SLUG, "--lang", "uk"]),
    "merge": ("cli", ["merge", "--lang", "uk"]),
    "sync": ("cli", ["sync", "--lang", "uk", "--apply"]),
    "clean": ("cli", ["clean", "{export}", "--lang", "uk", "--output", "{result}"]),
}
PAGE = f"uk/categories/{SLUG}"
FILES = {
    "text": f"{PAGE}/content/{SLUG}_uk.md",
    "meta": f"{PAGE}/meta/{SLUG}_meta.json",
    "clean": f"{PAGE}/data/{SLUG}_clean.json",
    "other text": f"uk/categories/{OTHER}/content/{OTHER}_uk.md",
    "other clean": f"uk/categories/{OTHER}/data/{OTHER}_clean.json",
    "home text": "uk/categories/home/content/home_uk.md",  # not in the good shop
    "brief": "brief.md",
    "project": "project.toml",
    "master": "data/uk_semantics_master.csv",
    "export": "sources/keywords.csv",
    "workbook": "sources/keywords.xlsx",
    "result": "clean_keywords_uk.csv",  # clean writes it
}
KINDS = ("missing", "empty", "encoding", "broken", "empty value", "cleared")
FOLDER = object()  # a folder in place of the file
STOP = object()  # any exit code but 0: no document gives the number


@dataclass(frozen=True)
class Case:
    kind: str
    name: str
    command: str
    file: str
    body: bytes | object | None  # None: no such file
    rule: str
    code: object
    says: tuple[str, ...] | None = None  # in the output, {path} is the file; None: see `named`
    one_line: bool = False
    args: tuple[str, ...] | None = None  # instead of the arguments of COMMANDS
    master: set[str] | None = None  # keywords of the master CSV after the command
    gap: str = ""  # the command exits 0 instead: how

    @property
    def named(self) -> tuple[str, ...]:
        """The path; with a reason after it where a command also prints «Loading <path>...»."""
        if self.says is not None:
            return self.says
        return ("{path}: ",) if self.code is STOP else ("{path}",)


BRIEF = """# Brief
pH

## Categories
| Category | Slug | Parent | URL | Products | Status |
| --- | --- | --- | --- | --- | --- |
| Піна | aktivnaya-pena | - | https://shop.example/pena | 4 | on the site |
| Віск | visk | - | https://shop.example/visk | 2 | on the site |
"""
MASTER = f"""keyword,volume,category,type,use_in
{KEYWORD},100,{SLUG},keyword,
{OTHER_KEYWORD},70,{OTHER},keyword,
"""
EXPORT = "Keyword,Volume\nцукерки оптом,90\nторт,10\n"
GOOGLE_ADS = (
    "Keyword Stats 2026-12-01 at 10_00_00\r\nDecember 1, 2025 - November 30, 2026\r\n"
    "Keyword\tCurrency\tAvg. monthly searches\r\nторт\tUAH\t170\r\nхалва\tUAH\t30\r\n"
)


def _workbook(*sheets):
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets:
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


SECOND_SHEET = _workbook(("Звіт", []), ("Ключі", [("Keyword", "Volume"), ("торт", 10)]))

# Bodies of a _clean.json by the kind of the input
BAD_CLEAN = {
    "empty": {"empty": b""},
    "encoding": {
        "cp1251": '{"keywords": {"primary": [{"keyword": "піна"}]}}'.encode("cp1251"),
    },
    "broken": {
        "broken JSON": b'{"keywords": {',
        "list": b"[]",
        "strings": b'{"keywords": {"primary": ["a"]}}',
        "null group": b'{"keywords": {"primary": [{"keyword": "a"}], "supporting": null}}',
    },
    "empty value": {
        "no keyword field": b'{"keywords": {"primary": [{"volume": 5}]}}',
        "number": b'{"keywords": {"primary": [{"keyword": 123}]}}',
        "empty keyword": b'{"keywords": {"primary": [{"keyword": ""}]}}',
        "blank keyword": b'{"keywords": {"primary": [{"keyword": " "}]}}',
    },
    "cleared": {
        "no keys": b"{}",
        "cleared": b'{"keywords": {"primary": [], "supporting": []}}',
        "only synonyms": b'{"keywords": [], "synonyms": [{"keyword": "a"}]}',
    },
}
CLEARED = BAD_CLEAN["cleared"]["cleared"]
TEXT_CHECKS = ("check-seo", "density", "audit-brands", "audit-water", "validate.content")
TEXT_CHECKS += ("validate.sources", "validate.uniqueness", "validate.structural")
CLEAN_CHECKS = ("density", "validate.content", "validate.meta")
CLEAN_CHECKS += ("validate.uniqueness", "validate.structural")
META_CHECKS = ("validate.meta", "validate.uniqueness", "validate.sources")
TEXT = f"# {KEYWORD.capitalize()}\n\n{KEYWORD.capitalize()} у каністрах.\n"
# The text of the good shop
GOOD_TEXT = fixture_file("uk", SLUG, "content").read_text(encoding="utf-8")
GOOD_TEXT += "\nДивіться також [віск](/visk).\n"


def _cases():
    line = {"one_line": True}

    # --- the text of a page
    for command in ("check-seo", "density", "validate.sources"):
        yield Case("missing", "no text", command, "text", None, "absent", 2, **line)
    yield Case("missing", "no text", "audit-water", "text", None, "absent water", 1, **line)
    for command in TEXT_CHECKS:
        yield Case("missing", "folder", command, "text", FOLDER, "unusable", 2, **line)
        for encoding in ("cp1251", "utf-16"):
            if (command, encoding) != ("validate.content", "cp1251"):  # HELD
                body = TEXT.encode(encoding)
                yield Case(
                    "encoding", f"text {encoding}", command, "text", body, "unusable", 2, **line
                )
    for name, body in (
        ("no bytes", b""),
        ("blank lines", b"\n \n"),
        ("front matter only", b"---\nslug: aktivnaya-pena\n---\n"),
    ):
        for command in ("check-seo", "density", "audit-brands", "validate.sources"):
            yield Case("empty", name, command, "text", body, "empty text", 2, **line)
        yield Case("empty", name, "validate.structural", "text", body, "empty text", 2, **line)
        no_words, no_h1 = ("не содержит",), ("H1: ✗ missing",)
        yield Case("empty", name, "audit-water", "text", body, "empty text", 1, no_words)
        yield Case("empty", name, "validate.content", "text", body, "empty text", 2, no_h1)
        yield Case("empty", name, "check", "text", body, "empty text", 2)
        yield Case("empty", name, "validate.uniqueness", "text", body, "empty text", 2, **line)
        yield Case("empty", f"{name} of a neighbour", "check", "other text", body, "empty text", 2)
        yield Case("empty", f"{name} of home", "links", "home text", body, "empty text", 2, **line)
    yield Case("empty", "no text", "published", "text", b"", "published", 1, ("H1",))
    for command, rule in (("links", "unusable"), ("published", "published")):
        body = TEXT.encode("cp1251")
        yield Case("encoding", "text cp1251", command, "text", body, rule, 2, **line)
    # The good text without its H1: no other condition can stop the command
    empty_h1 = re.sub(r"^# .*", "# ", GOOD_TEXT, count=1, flags=re.MULTILINE).encode()
    for command, rule, code, says in (
        ("validate.content", "structure", 2, "H1: ✗ missing"),
        ("published", "published", 1, "❌ H1"),
        ("check", "structure", 2, "H1: ✗ missing"),
    ):
        yield Case("empty value", "empty H1", command, "text", empty_h1, rule, code, (says,))

    # --- an argument that a shell variable left empty
    page = GOOD_TEXT.encode()
    for command, args, says in (
        ("check-seo", ("{text}", ""), "Keyword '' "),
        ("density", ("{text}", "--with-keywords", "", "--lang", "uk"), "--with-keywords is empty"),
        (
            "validate.content",
            ("{text}", KEYWORD, "--with-analysis", "", "--lang", "uk"),
            "No uk keywords for slug: .",
        ),
    ):
        yield Case(
            *("empty value", "empty argument", command, "text", page, "read or named", STOP),
            says=(says,),
            args=args,
        )

    # --- _clean.json
    held = {(name, "broken JSON") for name in ("validate.meta", "merge", "sync")}
    held |= {("validate.meta", "strings"), ("validate.uniqueness", "cleared")}
    held |= {("validate.structural", name) for name in ("broken JSON", "cleared")}
    for kind, bodies in BAD_CLEAN.items():
        rule = "no phrase" if kind in ("empty value", "cleared") else "unusable"
        for name, body in bodies.items():
            for command in CLEAN_CHECKS:
                if (command, name) not in held:
                    yield Case(
                        kind, f"_clean.json {name}", command, "clean", body, rule, 2, one_line=True
                    )
            for command in ("merge", "sync"):
                if kind != "cleared" and (command, name) not in held:
                    yield Case(
                        *(kind, f"_clean.json {name}", command, "clean", body),
                        *("read or named", STOP),
                    )
            if kind in ("empty", "encoding"):
                yield Case(kind, f"_clean.json {name}", "check", "clean", body, "unusable", 2)
    yield Case(
        *("cleared", "one category", "merge", "clean", CLEARED, "clear", 0),
        says=(f"- keyword '{KEYWORD}' [{SLUG}] (100)",),
        master={OTHER_KEYWORD},
    )

    # --- the meta
    for name, kind, body in (
        ("no meta", "missing", None),
        ("empty meta", "empty", b""),
        ("meta cp1251", "encoding", '{"h1": "Піна", "meta": {}}'.encode("cp1251")),
        ("meta broken JSON", "broken", b"{"),
        ("meta is a list", "broken", b"[]"),
    ):
        rule = "absent" if body is None else "unusable"
        for command in META_CHECKS:
            if (command, body) != ("validate.uniqueness", None):  # compares what exists
                yield Case(kind, name, command, "meta", body, rule, 2, **line)
        if body is not None:
            yield Case(kind, name, "published", "meta", body, "published", 2, **line)
            yield Case(kind, name, "check", "meta", body, "failed run", 2)
    for name, body in (("meta {}", b"{}"), ("meta without meta", b'{"h1": "H", "title": "T"}')):
        yield Case("broken", name, "validate.sources", "meta", body, "unusable", 2, **line)
    good = json.loads(fixture_file("uk", SLUG, "meta").read_text(encoding="utf-8"))
    no_title = json.dumps({**good, "meta": {**good["meta"], "title": ""}}).encode()
    no_h1 = json.dumps({**good, "h1": ""}).encode()
    text_as_meta = json.dumps({**good, "meta": ""}).encode()
    title = ("TITLE: FAIL",)
    yield Case("empty value", "empty title", "validate.meta", "meta", no_title, "meta", 2, title)
    yield Case("empty value", "empty title", "check", "meta", no_title, "meta", 2, title)
    yield Case("empty value", "empty H1 of the meta", "check", "meta", no_h1, "meta", 2, ("H1",))
    yield Case(
        "empty value", "empty title", "published", "meta", no_title, "published", 1, ("Title",)
    )
    for command in META_CHECKS:
        name = "meta is a string"
        yield Case("broken", name, command, "meta", text_as_meta, "unusable", 2, **line)

    # --- brief.md
    cp1251 = BRIEF.encode("cp1251")
    yield Case("encoding", "brief.md cp1251", "check", "brief", cp1251, "failed run", 2)
    for command in ("links", "validate.sources"):
        yield Case("encoding", "brief.md cp1251", command, "brief", cp1251, "unusable", 2, **line)
    yield Case("empty", "empty brief.md", "links", "brief", b"", "unusable", 2, **line)
    yield Case("empty", "empty brief.md", "published", "brief", b"", "published", 2, **line)
    no_column = BRIEF.replace("| Slug |", "|  |").encode()
    no_url = BRIEF.replace("https://shop.example/visk", "").encode()
    yield Case(
        "empty value", "no name of a column", "links", "brief", no_column, "unusable", 2, **line
    )
    yield Case(
        "empty value", "empty URL", "links", "brief", no_url, "links", 1, ("/visk is not in the",)
    )
    yield Case(
        *("empty value", "no name of a column", "published", "brief", no_column, "published", 2),
        **line,
    )

    # --- the master CSV
    no_name = MASTER.replace("category", "", 1).encode()
    for command in ("sync", "merge"):
        yield Case(
            *("empty value", "no name of a column", command, "master", no_name),
            *("read or named", STOP),
        )
        yield Case(
            *("export", "Google Ads as the master CSV", command, "master"),
            *(codecs.BOM_UTF16_LE + GOOGLE_ADS.encode("utf-16-le"), "read or named", STOP),
        )
        yield Case(
            *("export", "workbook as the master CSV", command, "master", SECOND_SHEET),
            *("read or named", STOP),
        )

    # --- the export
    yield Case(
        *("missing", "no export in the folder", "clean", "export", FOLDER, "read or named", STOP)
    )
    yield Case(
        *("empty value", "no name of a column", "clean", "export"),
        *(EXPORT.replace("Volume", "").encode(), "read or named", STOP),
    )
    sheet = ("{workbook}", "--lang", "uk", "--output", "{result}")
    yield Case(
        *("export", "data on the second sheet", "clean", "workbook", SECOND_SHEET, "sheets", STOP),
        says=("{path}: ", "«Ключі»"),
        args=("clean", *sheet),
    )
    excel = ("merge", "--lang", "uk", "--excel")
    yield Case(
        *("export", "data on the second sheet", "merge", "workbook", SECOND_SHEET),
        *("read or named", STOP),
        says=("{path}: ", "«Ключі»"),
        args=(*excel, "{workbook}"),
    )
    yield Case(
        *("export", "Google Ads CSV as --excel", "merge", "export"),
        *(codecs.BOM_UTF16_LE + GOOGLE_ADS.encode("utf-16-le"), "read or named", STOP),
        args=(*excel, "{export}"),
    )
    yield Case(
        *("export", "`;` CSV as --excel", "merge", "export"),
        *(EXPORT.replace(",", ";").encode(), "read or named", STOP),
        args=(*excel, "{export}"),
    )


CASES = list(_cases())

# (command, kind) -> tests of other files that hold the input, each in the shop it needs
_TOML = "tests/unit/test_broken_project_toml.py::"
_TOML_CHECK = _TOML + "test_validator_exits_2_with_one_line"
_TOML_COMMAND = _TOML + "test_command_exits_2_with_one_line_and_writes_nothing"
_PAGE = "tests/integration/validate/test_page.py::"
_META = "tests/integration/validate/test_meta.py::"
_UNIQUE = "tests/integration/validate/test_uniqueness.py::"
_STRUCTURAL = "tests/integration/validate/test_structural.py::"
_LINKS = "tests/integration/validate/test_links.py::"
_PUBLISHED = "tests/integration/validate/test_published.py::"
_CONTENT = "tests/unit/test_content_cli.py::"
_CLEAN = "tests/integration/test_clean_export.py::"
_MERGE = "tests/unit/test_merge_to_master.py::"
_SYNC = "tests/unit/test_sync_semantics.py::"
_STEPS = "tests/integration/test_cli_steps.py::"
HELD = {
    **{(command, "broken"): [_TOML_CHECK] for command in COMMANDS},
    ("validate.meta", "broken"): [
        _TOML_CHECK,
        _META + "test_keyword_source_without_main_keyword_fails",
    ],
    ("validate.structural", "cleared"): [
        _STRUCTURAL + "test_bad_clean_json_is_named_and_the_list_goes_on",
    ],
    ("links", "broken"): [_TOML_COMMAND],
    ("validate.structural", "broken"): [
        _TOML_COMMAND,
        _STRUCTURAL + "test_bad_clean_json_is_named_and_the_list_goes_on",
    ],
    ("published", "broken"): [_TOML_COMMAND, _PUBLISHED + "test_broken_project_toml_is_one_line"],
    ("merge", "broken"): [_TOML_COMMAND, _MERGE + "test_broken_clean_json_keeps_old_csv"],
    ("sync", "broken"): [_TOML_COMMAND, _SYNC + "test_broken_file_stops_before_any_write"],
    ("clean", "broken"): [
        _TOML_COMMAND,
        _CLEAN + "test_broken_project_file_is_one_line",
        _CLEAN + "test_csv_row_that_would_lose_data_is_named",
    ],
    ("check", "broken"): [
        _TOML_CHECK,
        _PAGE + "test_no_main_keyword_exits_2_with_the_path",
        _PAGE + "test_broken_neighbour_still_fails_the_page",
    ],
    ("audit-brands", "missing"): [
        "tests/unit/test_audit_brands_cli.py::test_missing_file_exits_2",
    ],
    ("density", "missing"): [
        "tests/unit/test_density_cli_smoke.py::test_missing_keywords_file_is_exit_2",
    ],
    ("validate.content", "missing"): [
        _CONTENT + "test_wrong_file_exits_2_with_json",
        _CONTENT + "test_failed_analysis_is_named_in_text_output",
    ],
    ("validate.content", "encoding"): [_CONTENT + "test_unreadable_file_exits_2_and_is_named"],
    ("validate.meta", "missing"): [
        _META + "test_missing_keywords_file_fails",
        _META + "test_all_fails_a_meta_without_clean_json",
    ],
    ("validate.meta", "empty value"): [_META + "test_empty_h1_fails_with_the_reason"],
    ("validate.uniqueness", "missing"): [
        _UNIQUE + "test_category_is_compared_by_what_it_has",
        _UNIQUE + "test_no_category_exits_2",
    ],
    ("validate.uniqueness", "empty value"): [
        _UNIQUE + "test_blank_meta_fields_are_not_the_same",
    ],
    ("validate.uniqueness", "cleared"): [
        _UNIQUE + "test_cleared_categories_are_named_and_exit_2",
    ],
    ("validate.sources", "missing"): [
        "tests/integration/validate/test_sources.py::test_no_brief_is_a_file_not_found",
    ],
    ("validate.sources", "empty value"): [
        "tests/integration/validate/test_sources.py::test_sourced_number_passes",
    ],
    ("validate.structural", "missing"): [
        _STRUCTURAL + "test_category_without_text_and_json_passes",
    ],
    ("links", "missing"): [_LINKS + "test_failed_run_is_one_line_and_exit_2"],
    ("published", "missing"): [
        _PUBLISHED + "test_missing_file_is_named_before_any_request",
        _PUBLISHED + "test_no_brief",
    ],
    ("published", "encoding"): [_PUBLISHED + "test_brief_that_cannot_be_read"],
    ("check", "missing"): [
        _PAGE + "test_missing_file_exits_2_with_its_path",
        _PAGE + "test_check_that_stops_is_a_fail",
    ],
    ("check", "encoding"): [_PAGE + "test_unreadable_text_names_the_reason"],
    ("check", "empty value"): [_PAGE + "test_no_main_keyword_exits_2_with_the_path"],
    ("check", "cleared"): [
        _PAGE + "test_cleared_page_itself_exits_2",
        _PAGE + "test_cleared_neighbour_is_named_and_the_page_passes",
    ],
    ("merge", "missing"): [
        _MERGE + "test_no_clean_json_keeps_old_csv",
        _MERGE + "test_missing_excel_keeps_old_csv",
        _MERGE + "test_first_run_without_old_csv",
    ],
    ("merge", "empty"): [
        _MERGE + "test_every_bad_excel_is_named",
        _MERGE + "test_empty_old_csv_is_written_anew",
    ],
    ("merge", "encoding"): [_MERGE + "test_unreadable_old_csv_is_one_line_and_stays"],
    ("merge", "cleared"): [_MERGE + "test_clean_json_without_keywords_keeps_old_csv"],
    ("merge", "export"): [
        _MERGE + "test_old_csv_with_semicolons_is_read",
        _MERGE + "test_reads_only_the_first_sheet_and_names_the_other",
    ],
    ("sync", "missing"): [
        _STEPS + "test_sync_without_master_csv_is_one_line",
        _SYNC + "test_only_a_category_without_a_file_is_new",
    ],
    ("sync", "empty"): [_SYNC + "test_unreadable_csv_is_one_line_and_no_write"],
    ("sync", "encoding"): [_SYNC + "test_unreadable_csv_is_one_line_and_no_write"],
    ("sync", "empty value"): [
        _SYNC + "test_row_without_a_keyword_is_skipped_and_counted",
        _SYNC + "test_bad_row_stops_before_any_write",
    ],
    ("sync", "cleared"): [
        _SYNC + "test_selected_category_without_rows_is_cleared",
        _SYNC + "test_cleared_category_is_still_reported",
    ],
    ("sync", "export"): [_SYNC + "test_semicolons_read_as_commas"],
    ("clean", "missing"): [_CLEAN + "test_unreadable_file_is_one_message"],
    ("clean", "empty"): [
        _CLEAN + "test_empty_export_is_named_empty",
        _CLEAN + "test_unreadable_file_is_one_message",
    ],
    ("clean", "encoding"): [_CLEAN + "test_unreadable_file_is_one_message"],
    ("clean", "empty value"): [
        _CLEAN + "test_report_and_result",
        _CLEAN + "test_missing_column",
    ],
    ("clean", "export"): [
        _CLEAN + "test_separator_and_bom",
        _CLEAN + "test_google_ads_file_as_it_is",
        _CLEAN + "test_other_sheets_with_data_are_named",
    ],
}
_NO_CLEAN = "it reads no _clean.json"
NOT_APPLICABLE = {
    ("check-seo", "cleared"): _NO_CLEAN + ": the main keyword is an argument",
    ("audit-brands", "cleared"): _NO_CLEAN,
    ("audit-water", "cleared"): _NO_CLEAN,
    ("validate.sources", "cleared"): _NO_CLEAN,
    ("links", "cleared"): _NO_CLEAN,
    ("published", "cleared"): _NO_CLEAN,
    ("clean", "cleared"): "it runs before the first category exists",
    ("audit-brands", "empty value"): "it searches the whole text and needs no header or key",
    ("audit-water", "empty value"): "it counts the words of the text and needs no header or key",
}


def _html(text):
    meta = json.loads(fixture_file("uk", SLUG, "meta").read_text(encoding="utf-8"))["meta"]
    return (
        f"<html><head><title>{meta['title']}</title>"
        f'<meta name="description" content="{meta["description"]}"></head>'
        f"<body>{markdown.markdown(strip_front_matter(text))}</body></html>"
    )


@pytest.fixture
def shop(data_root, monkeypatch):
    """A shop of two UK categories that every command takes with exit 0."""
    uk = data_root / "uk" / "categories"
    for module, names in {
        "core.config": {"CATEGORIES_DIR": data_root / "categories"},
        "validate.structural": {
            "PROJECT_ROOT": data_root,
            "CATEGORIES_DIR": data_root / "categories",
        },
        "analyze.category": {"PROJECT_ROOT": data_root},
        "sync.merge_master": {
            "UK_CATEGORIES_DIR": uk,
            "UK_OUTPUT": data_root / FILES["master"],
        },
        "sync.semantics": {"UK_CATEGORIES_DIR": uk, "UK_CSV": data_root / FILES["master"]},
    }.items():
        for name, value in names.items():
            monkeypatch.setattr(import_module(f"llm_keywords_pipeline.{module}"), name, value)

    place_category(data_root, "uk", SLUG)
    clean = {"id": OTHER, "keywords": {"primary": [{"keyword": OTHER_KEYWORD, "volume": 70}]}}
    for name, body in {
        "text": GOOD_TEXT,
        "other text": "# Віск\n\nВіск захищає фарбу, а бруд знімає [активна піна](/pena).\n",
        "other clean": json.dumps(clean, ensure_ascii=False),
        "brief": BRIEF,
        "project": '[volumes]\nkeyword_column = "Keyword"\nvolume_column = "Volume"\n'
        f'[structure.l2_forbidden]\n{SLUG} = ["вафл"]\n',
        "master": MASTER,
        "export": EXPORT,
    }.items():
        _write(data_root / FILES[name], body.encode())
    # published: the site shows the good page, with no network
    html = _html(GOOD_TEXT)
    monkeypatch.setattr(
        "llm_keywords_pipeline.validate.published.fetch", lambda url: (200, Message(), html)
    )
    return data_root


def _write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    if body is None or body is FOLDER:
        path.unlink()
    if body is FOLDER:
        path.mkdir()
    elif body is not None:
        path.write_bytes(body)


def _files(root):
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.fixture
def run(shop, monkeypatch, capsys):
    """run(command, args) -> (exit code, stdout and stderr); a crash is raised."""

    def _run(command, args=None):
        module, own = COMMANDS[command]
        paths = {name: shop / path for name, path in FILES.items()}
        argv = [arg.format(**paths) for arg in args or own]
        monkeypatch.setattr("sys.argv", ["prog", *argv])
        printed = ""
        try:
            code = import_module(f"llm_keywords_pipeline.{module}").main() or 0
        except SystemExit as exc:
            code = exc.code or 0
            if isinstance(code, str):
                code, printed = 1, code
        out, err = capsys.readouterr()
        return code, out + err + printed

    return _run


@pytest.mark.parametrize("command", COMMANDS)
def test_good_shop_passes(run, command):
    code, out = run(command)

    assert code == 0, out


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.command}-{c.kind}-{c.name}")
def test_bad_input(shop, run, case):
    path = shop / FILES[case.file]
    _write(path, case.body)
    before = _files(shop)

    code, out = run(case.command, case.args)

    document, words = RULES[case.rule]
    why = f"{document}: «{words}»\nexit {code}\n{out}"
    if code or case.gap:
        assert _files(shop) == before, why
    if case.gap:
        assert code == 0, f"no silent PASS any more, delete the gap\n{why}"
        pytest.xfail(case.gap)
    assert code != 0 if case.code is STOP else code == case.code, why
    for words in case.named:
        assert words.format(path=path) in out, why
    if case.one_line:
        lines = out.splitlines()
        if case.command == "validate.structural":  # goes on to the end of its table
            lines = [line for line in lines if line.startswith("   (!)")]
        assert len(lines) == 1, why
    if case.master is not None:
        with open(shop / FILES["master"], encoding="utf-8", newline="") as f:
            assert {row["keyword"] for row in csv.DictReader(f)} == case.master, why


@pytest.mark.parametrize(
    ("code", "crash", "spoils", "outcome"),
    [
        (0, None, False, pytest.xfail.Exception),
        (0, None, True, AssertionError),
        (0, AssertionError("crash"), False, AssertionError),
        (2, None, False, AssertionError),
    ],
    ids=["silent PASS", "changed file", "crash", "corrected"],
)
def test_only_a_silent_pass_is_a_gap(shop, code, crash, spoils, outcome):
    case = Case("empty", "", "links", "home text", b"", "empty text", STOP, gap="silent PASS")

    def command(*_):
        if crash:
            raise crash
        if spoils:
            (shop / FILES["clean"]).write_bytes(b"")
        return code, "RESULT: PASS"

    # Both are caught: an xfail that leaves the block would not turn this test red
    with pytest.raises((AssertionError, pytest.xfail.Exception)) as caught:
        test_bad_input(shop, command, case)
    assert caught.type is outcome


def test_every_command_meets_every_kind_of_input():
    held = {(case.command, case.kind) for case in CASES} | HELD.keys()
    every = {(command, kind) for command in COMMANDS for kind in KINDS}

    assert every - held == NOT_APPLICABLE.keys()


@pytest.mark.parametrize("test", sorted({test for tests in HELD.values() for test in tests}))
def test_named_test_exists(test):
    file, name = test.split("::")

    assert f"def {name}(" in (REPO / file).read_text(encoding="utf-8")


@pytest.mark.parametrize("rule", RULES)
def test_rule_stands_in_its_document(rule):
    file, words = RULES[rule]
    lines = (REPO / file).read_text(encoding="utf-8").splitlines()

    assert sum(words in line for line in lines) == 1
