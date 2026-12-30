"""The Categories table of <data root>/brief.md; its form: prompts/intake.md, section Output."""

import re
from typing import NamedTuple

from llm_keywords_pipeline.core import config

_NO_URL = {"-", "–", "—"}


class Category(NamedTuple):
    category: str
    slug: str
    url: str | None  # None: the page is not on the site yet
    status: str


def _cells(line: str) -> list[str]:
    """Cells without bold and code marks."""
    cells = line.strip().removeprefix("|").removesuffix("|").split("|")
    return [cell.strip(" \t*`") for cell in cells]


def read_categories() -> list[Category]:
    """Rows of the table in its order; [] without brief.md or the table.

    ValueError names the line of a row that has no cell for a needed column.
    """
    path = config.PROJECT_ROOT / "brief.md"
    if not path.is_file():
        return []
    lines = enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1)
    for _, line in lines:
        header = [name.lower() for name in _cells(line)]
        if set(Category._fields) <= set(header):
            break
    else:
        return []
    next(lines, None)  # the delimiter row
    categories = []
    for number, line in lines:
        if "|" not in line:
            break
        row = dict(zip(header, _cells(line), strict=False))
        if missing := [name for name in Category._fields if name not in row]:
            raise ValueError(
                f"line {number}: the row of the Categories table has fewer cells than its header, "
                f"no {', '.join(missing)}"
            )
        # <address> and [text](address) are the address
        link = re.search(r"\]\(\s*<?([^\s>)]+)", row["url"])
        url = link[1] if link else row["url"].strip("<>")
        categories.append(
            Category(row["category"], row["slug"], None if url in _NO_URL else url, row["status"])
        )
    return categories
