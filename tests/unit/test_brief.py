"""read_categories: the Categories table of brief.md."""

from pathlib import Path

import pytest

from llm_keywords_pipeline.core.brief import read_categories

INTAKE = Path(__file__).parents[2] / "prompts" / "intake.md"


def test_reads_the_table_of_the_intake_example(data_root):
    example = INTAKE.read_text(encoding="utf-8").split("```markdown\n")[1].split("```")[0]
    (data_root / "brief.md").write_text(example, encoding="utf-8")

    home, first, second = read_categories()

    assert (home.slug, home.url) == ("home", "https://shop.example/")
    assert first._asdict() == {
        "category": "Шоколадні цукерки",
        "slug": "shokoladni-tsukerky",
        "url": "https://shop.example/shokoladni-tsukerky",
        "status": "on the site",
    }
    assert (second.slug, second.url) == ("podarunkovi-nabory", None)
    assert second.status == "not on the site yet"


def test_finds_columns_by_name_and_stops_at_the_end_of_the_table(data_root):
    (data_root / "brief.md").write_text(
        "| Page | Address |\n| --- | --- |\n| Оплата | /oplata |\n\n"
        "| Status | URL | Slug | Category |\n| --- | --- | --- | --- |\n"
        "| on the site | /b | b | Б |\n| | - | a | А |\n\n"
        "## Assortment\n| Brand | Country | Type | Note |\n| --- | --- | --- | --- |\n| X | Y | Z | - |\n",
        encoding="utf-8",
    )

    assert read_categories() == [("Б", "b", "/b", "on the site"), ("А", "a", None, "")]


TABLE = (
    "| Category | Slug | URL | Status |\n| --- | --- | --- | --- |\n"
    "| Б | b | https://shop.example/b | on the site |\n| А | a | - | planned |\n"
)


@pytest.mark.parametrize(
    "replaced",
    [
        [("https://shop.example/b", "<https://shop.example/b>")],
        [("https://shop.example/b", "[Б](https://shop.example/b)")],
        [("https://shop.example/b", "[Б](<https://shop.example/b>)")],
        [("| b |", "| `b` |")],
        [(name, f"**{name}**") for name in ("Category", "Slug", "URL", "Status")],
        [("| - |", "| — |")],
        [("| - |", "| – |")],
        [("\n| ", "\n"), ("| Category", "Category"), (" |\n", "\n")],
    ],
    ids=["angle", "link", "link angle", "code", "bold", "em dash", "en dash", "no outer bars"],
)
def test_usual_markdown_forms_of_the_table_read_the_same(data_root, replaced):
    table = TABLE
    for old, new in replaced:
        table = table.replace(old, new)
    assert table != TABLE
    (data_root / "brief.md").write_text(f"## Categories\n{table}\n## Bans\n", encoding="utf-8")

    assert read_categories() == [
        ("Б", "b", "https://shop.example/b", "on the site"),
        ("А", "a", None, "planned"),
    ]


def test_short_row_is_named_by_its_line(data_root):
    table = TABLE.replace(" on the site |", "")
    (data_root / "brief.md").write_text(f"## Categories\n\n{table}", encoding="utf-8")

    with pytest.raises(ValueError, match=r"^line 5: .* fewer cells than its header, no status$"):
        read_categories()


def test_no_brief_or_no_table_is_an_empty_list(data_root):
    assert read_categories() == []

    (data_root / "brief.md").write_text("# Brief: SweetBox\n\n## Categories\n", encoding="utf-8")
    assert read_categories() == []
