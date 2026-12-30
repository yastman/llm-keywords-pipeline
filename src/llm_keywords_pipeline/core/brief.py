"""The Categories table of <data root>/brief.md; its form: prompts/intake.md, section Output."""

from typing import NamedTuple

from llm_keywords_pipeline.core import config


class Category(NamedTuple):
    category: str
    slug: str
    url: str | None  # None: the page is not on the site yet
    status: str


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().removeprefix("|").removesuffix("|").split("|")]


def read_categories() -> list[Category]:
    """Rows of the table in its order; [] without brief.md or the table."""
    path = config.PROJECT_ROOT / "brief.md"
    if not path.is_file():
        return []
    lines = iter(path.read_text(encoding="utf-8-sig").splitlines())
    for line in lines:
        header = [name.lower() for name in _cells(line)]
        if set(Category._fields) <= set(header):
            break
    else:
        return []
    next(lines, None)  # the delimiter row
    categories = []
    for line in lines:
        if not line.lstrip().startswith("|"):
            break
        row = dict(zip(header, _cells(line), strict=False))
        url = row["url"]
        categories.append(
            Category(row["category"], row["slug"], None if url == "-" else url, row["status"])
        )
    return categories
