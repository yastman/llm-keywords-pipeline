"""Links between the category texts of one language: who gets none, where they lead, their text.

Read-only, and not a part of `check`: a shop with one ready page still hands it over.
"""

import argparse
import re
from urllib.parse import urlsplit

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.brief import read_categories
from llm_keywords_pipeline.core.project import (
    exit_on_broken_project,
    get_project,
    only_language,
)
from llm_keywords_pipeline.core.text import split_words, strip_front_matter
from llm_keywords_pipeline.validate.sources import (
    _BRIEF_ADDRESS_RE,
    _read,
    _read_text,
)

_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(\s*<?([^)\s>]+)")
# Terms and contacts stand here; the other sections cite category pages as sources of goods facts
_FACTS_RE = re.compile(r"^## Facts[ \t]*$.*?(?=^## |\Z)", re.MULTILINE | re.DOTALL)
_GENERIC = {
    *("тут", "здесь", "сюда", "далее", "подробнее", "больше", "ссылка", "перейти", "смотреть"),
    *("по ссылке", "по этой ссылке", "читать далее", "узнать больше", "нажмите здесь"),
    *("сюди", "далі", "детальніше", "докладніше", "більше", "посилання", "дивитися"),
    *("за посиланням", "за цим посиланням", "читати далі", "дізнатися більше", "натисніть тут"),
}


def _key(address: str, hosts: set[str]) -> tuple[str, str] | None:
    """Last path segment and query, without a language prefix; None for an external address."""
    parts = urlsplit(address.rstrip(".,;:!?"))
    if parts.netloc.lower() not in hosts or not (parts.netloc or parts.path.startswith("/")):
        return None
    path = parts.path.rstrip("/")
    return ("" if path in ("/ru", "/ua", "/uk") else path.rsplit("/", 1)[-1], parts.query)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords links",
        description="Find categories no other text links to, links outside the category list "
        "of brief.md and links with a generic text. Exit codes: 0 PASS, 1 WARNING, 2 failed run.",
    )
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=only_language() or "ru",
        help="language (default %(default)s)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    lang = build_parser().parse_args(argv).lang
    exit_on_broken_project()

    root = config.PROJECT_ROOT / "uk" if lang == "uk" else config.PROJECT_ROOT
    texts = [
        text
        for page in sorted(root.glob("categories/*/"))
        if (text := page / "content" / f"{page.name}_{lang}.md").is_file()
    ]
    if not texts:
        print(f"❌ No texts in {root / 'categories'}")
        return 2
    brief_file = config.PROJECT_ROOT / "brief.md"
    brief = _read(brief_file, _read_text)
    categories = read_categories()
    if not categories:
        print(f"❌ {brief_file}: no Categories table with the columns Category, Slug, URL, Status")
        return 2

    site = get_project().site
    urls = [site if "//" in site else f"//{site}", *(row.url for row in categories if row.url)]
    hosts = {"", *(urlsplit(url).netloc.lower() for url in urls)}
    listed, unlisted = {}, set()
    for row in categories:
        if not row.url:
            unlisted.add((row.slug, ""))
        elif "waits for the redirect" in row.status.lower():
            # The new address in the status does not work yet either
            addresses = [row.url, *_BRIEF_ADDRESS_RE.findall(row.status)]
            unlisted.update(_key(address, hosts) for address in addresses)
        else:
            listed[_key(row.url, hosts)] = row.slug
    addresses = _BRIEF_ADDRESS_RE.findall("".join(_FACTS_RE.findall(brief)))
    info_pages = {_key(address, hosts) for address in addresses} - unlisted

    findings = []
    linked = set()
    for file in texts:
        page = file.parents[1].name
        text = _read(file, _read_text)
        body = strip_front_matter(text)
        for m in _LINK_RE.finditer(body):
            line = text.count("\n") - body.count("\n", m.start()) + 1
            where = f"{file.relative_to(config.PROJECT_ROOT).as_posix()}:{line}"
            label, address = m.groups()
            if " ".join(split_words(label.lower())) in _GENERIC:
                findings.append(f"{where}: generic link text «{label}»")
            key = _key(address, hosts)
            if key is None:
                continue
            keys = (key, (key[0], ""))  # a filter or a tag in the query is the same page
            if slug := next((listed[k] for k in keys if k in listed), None):
                if slug != page:
                    linked.add(slug)
            # Any text may link to the home page, only the home text to info pages
            elif key[0] and (page != "home" or info_pages.isdisjoint(keys)):
                findings.append(f"{where}: {address} is not in the category list of brief.md")
    findings += [
        f"{slug}: no other text links to it"
        for slug in listed.values()
        if slug != "home" and slug not in linked
    ]

    print(f"{lang}: {len(texts)} texts, {len(listed)} categories with a working URL")
    for finding in findings:
        print(f"WARNING {finding}")
    print(f"RESULT: {'WARNING' if findings else 'PASS'} (WARNING {len(findings)})")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
