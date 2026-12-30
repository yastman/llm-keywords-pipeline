"""read_categories: the Categories table of brief.md."""

from pathlib import Path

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


def test_no_brief_or_no_table_is_an_empty_list(data_root):
    assert read_categories() == []

    (data_root / "brief.md").write_text("# Brief: SweetBox\n\n## Categories\n", encoding="utf-8")
    assert read_categories() == []
