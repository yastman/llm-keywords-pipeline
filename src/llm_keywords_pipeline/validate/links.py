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

# An image, which is no link; [label](address), [label][ref] or [label], where the label may
# hold an image; <a href="address">; <address>
_LINK_RE = re.compile(
    r"!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])?"
    r"|\[(?P<label>(?:!\[[^\]]*\]\([^)]*\)|[^\]])+)\]"
    r"(?:\(\s*<?(?P<address>[^)\s>]*)|(?:\[(?P<ref>[^\]]*)\])?(?!\())"
    r"|<a\s(?:[^>]*\s)?href\s*=\s*[\"']?(?P<href>[^\"'\s>]*)[^>]*>(?P<html>.*?)</a>"
    r"|<(?P<auto>https?://[^\s>]+)>",
    re.IGNORECASE | re.DOTALL,
)
# [ref]: address "title"; the address may stand on the next line
_REF_RE = re.compile(
    r"^ {0,3}\[([^\]]+)\]:[ \t]*\n?[ \t]*(?=\S)<?([^\s>]*)>?[ \t]*(?:[\"'(].*)?$", re.MULTILINE
)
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
    host = parts.netloc.lower().removeprefix("www.")
    if host not in hosts or (parts.scheme and not host):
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
    categories = _read(brief_file, lambda _: read_categories())
    if not categories:
        print(f"❌ {brief_file}: no Categories table with the columns Category, Slug, URL, Status")
        return 2

    site = get_project().site
    urls = [site if "//" in site else f"//{site}", *(row.url for row in categories if row.url)]
    hosts = {"", *(urlsplit(url).netloc.lower().removeprefix("www.") for url in urls)}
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
        refs = {name.lower(): address for name, address in _REF_RE.findall(body)}
        # The line breaks stay: the line of a link is counted from the end
        body = _REF_RE.sub(lambda m: "\n" * m[0].count("\n"), body)
        for m in _LINK_RE.finditer(body):
            label = m["label"] or m["html"] or ""
            targets = (m["address"], m["href"], m["auto"], refs.get((m["ref"] or label).lower()))
            address = next((target for target in targets if target is not None), None)
            if address is None:
                continue  # an image or plain brackets
            address = address.replace("&amp;", "&")
            line = text.count("\n") - body.count("\n", m.start()) + 1
            where = f"{file.relative_to(config.PROJECT_ROOT).as_posix()}:{line}"
            if " ".join(split_words(re.sub(r"<[^>]*>", " ", label.lower()))) in _GENERIC:
                findings.append(f"{where}: generic link text «{label}»")
            if not address:
                findings.append(f"{where}: link «{label}» has no address")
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
