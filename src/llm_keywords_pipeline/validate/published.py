"""Compare one published page with the files of the shop: one GET, nothing is written."""

import argparse
import re
import unicodedata
import zlib
from bisect import bisect_right
from email.message import Message
from html.parser import HTMLParser
from http.client import HTTPException
from itertools import groupby
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.brief import read_categories
from llm_keywords_pipeline.core.clean_json import read_json
from llm_keywords_pipeline.core.project import exit_on_broken_project, only_language
from llm_keywords_pipeline.generate.sql import md_to_html

TIMEOUT = 20
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; llm-keywords)", "Accept": "text/html"}
# Their content is not text of the page
HIDDEN_TAGS = {"script", "style", "template", "noscript", "title"}
# Tags that end a line of text; any other tag is a part of the line
BLOCK_TAGS = set(
    "address article aside blockquote body br button caption dd details dialog div dl dt fieldset "
    "figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr legend li main nav ol option p pre "
    "section select summary table tbody td tfoot th thead tr ul".split()
)
# What a site rewrites on output: quotes, apostrophes, dashes, invisible characters
TYPOGRAPHY = str.maketrans(
    {
        **dict.fromkeys("«»„“”‟″", '"'),
        **dict.fromkeys("ʼ’‘‛′ʹ`´", "'"),
        **dict.fromkeys("‐‑‒–—−", "-"),
        **dict.fromkeys("\u00ad\u200b\u200c\u200d\u2060\ufeff", ""),
    }
)


class NotChecked(Exception):
    """The page or a file could not be read, so nothing is compared."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs) -> None:
        """A redirect ends as HTTPError with its own code."""


class Page(HTMLParser):
    """Title, description, robots, H1, lines of text and password form of an HTML page."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.titles: list[str] = []  # the first is of the page, others are of svg icons
        self.description = ""
        self.robots: list[tuple[str, str]] = []  # name of the meta tag and its content
        self.h1: list[str] = []
        self.h1_ends: dict[str, int] = {}  # number of lines up to the end of the first such H1
        self.password_form = False  # after the last H1: one above it is a login of the header
        self.lines: list[str] = []  # without those of <nav>: a menu repeats headings of the text
        # Of each line: the heading above it, the cells of its table row, its links
        self.places: list[tuple[str, list[str] | None, list[str]]] = []
        self._text = ""  # of the line being read
        self._heading = ""
        self._row: list[str] | None = None
        self._links: list[str] = []
        self._link = ("", 0)  # address and where its text starts in the line
        self._hidden = ""
        self._in_h1 = False
        self._navs = 0  # open <nav> tags
        self.feed(html)
        self.close()
        self._end_line()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden:
            return
        if tag in HIDDEN_TAGS:
            self._hidden = tag
            if tag == "title":
                self.titles.append("")
        elif tag in BLOCK_TAGS:
            self._end_line()
        if tag == "nav":
            self._navs += 1
        elif tag == "tr":
            self._row = []
        elif tag == "a":
            self._link = (dict(attrs).get("href") or "", len(self._text))
        if tag == "h1":
            self._in_h1 = True
            self.h1.append("")
            self.password_form = False
        elif tag == "input" and (dict(attrs).get("type") or "").lower() == "password":
            self.password_form = True
        elif tag == "meta":
            values = {name: value or "" for name, value in attrs}
            name, content = values.get("name", "").strip().lower(), values.get("content", "")
            if name in ("robots", "googlebot"):
                self.robots.append((name, content))
            elif name == "description":
                self.description = content

    def handle_endtag(self, tag: str) -> None:
        if self._hidden:
            if tag == self._hidden:
                self._hidden = ""
            return
        if tag in BLOCK_TAGS:
            self._end_line()
        if tag == "nav":
            self._navs -= 1
        elif tag == "h1" and self._in_h1:
            self._in_h1 = False
            self.h1_ends.setdefault(normalize(self.h1[-1]), len(self.lines))
        elif tag in ("h2", "h3", "h4", "h5", "h6") and self.lines:
            self._heading = self.lines[-1]
        elif tag == "tr":
            self._row = None
        elif tag == "a":
            address, start = self._link
            self._links.append(f"[{normalize(self._text[start:])}]({address})")

    def handle_data(self, data: str) -> None:
        if self._hidden == "title":
            self.titles[-1] += data
        elif not self._hidden:
            self._add(re.sub(r"\s+", " ", data))

    def _add(self, text: str) -> None:
        self._text += text
        if self._in_h1:
            self.h1[-1] += text

    def _end_line(self) -> None:
        self._add("\n")
        if self._navs <= 0 and (line := normalize(self._text)):
            self.lines.append(line)
            self.places.append((self._heading, self._row, self._links))
            if self._row is not None:
                self._row.append(line)
        self._text, self._links = "", []


def normalize(text: str) -> str:
    """Text without the differences that a site's markup and typography make."""
    return " ".join(unicodedata.normalize("NFKC", text.translate(TYPOGRAPHY)).split())


def find_blocks(blocks: list[str], text: str) -> dict[int, tuple[int, int]]:
    """Places of the blocks that stand in the lines of the page whole and in the same order.

    The order keeps a word of the menu from passing for a heading of the text.
    """
    # ends[n] is the earliest end of n blocks found in order, chains[n] their numbers
    ends: list[int] = [0]
    chains: list[tuple] = [()]
    places = []
    for number, block in enumerate(blocks):
        # A site may break a line inside a block, so any space may be a line end
        pattern = r"\s".join(map(re.escape, block.split()))
        places.append([m.span() for m in re.finditer(rf"^{pattern}$", text, re.MULTILINE)])
        for start, end in reversed(places[-1]):
            n = bisect_right(ends, start)
            chain = (number, chains[n - 1])
            if n == len(ends):
                ends.append(end)
                chains.append(chain)
            elif end < ends[n]:
                ends[n], chains[n] = end, chain
    found = {}
    chain, limit = chains[-1], ends[-1]
    while chain:
        number, chain = chain
        # The latest place, next to the rest of the text and not in the menu above it
        found[number] = max(place for place in places[number] if place[1] <= limit)
        limit = found[number][0]
    return found


def text_differences(
    blocks: list[str], text: str, found: dict[int, tuple[int, int]]
) -> list[tuple[list[int], list[str]]]:
    """Numbers of the blocks that the page lacks, each run with the lines that stand in its place."""
    differences = []
    for is_found, group in groupby(range(len(blocks)), found.__contains__):
        if is_found:
            continue
        run = list(group)
        before, after = found.get(run[0] - 1), found.get(run[-1] + 1)
        gap = text[before[1] if before else 0 : after[0] if after else None].split("\n")
        lines = [line for line in gap if line]
        if not found:
            lines = ["(no text block matched whole)"]
        elif not lines:
            lines = ["(nothing in its place)"]
        elif not (before and after):
            # At an edge of the text these may be lines of the site
            count = len(run) + 2
            near = lines[:count] if before else lines[-count:]
            lines = [f"(not found; next to the text: {' | '.join(near)})"]
        differences.append((run, lines))
    return differences


def forbids_index(directives: str) -> bool:
    """noindex or none, also for one bot (`googlebot: noindex`); not `max-image-preview: none`."""
    return any(
        re.fullmatch(r"(?:(?!max-)[\w-]+\s*:\s*)?(?:noindex|none)", part.strip(), re.IGNORECASE)
        for part in directives.split(",")
    )


def request_url(url: str) -> str:
    """The address in ASCII; refuses one that is not plain http(s), without printing it."""
    try:
        parts = urlsplit(url)
        if "@" in parts.netloc:
            raise NotChecked("the address has a login in it; give it without the login")
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise NotChecked("the address must be a full one, with http:// or https://")
        host = parts.netloc.encode("idna").decode()
    except ValueError as exc:
        raise NotChecked("the address is not valid") from exc
    path, query = (quote(part, safe="/%:@!$&'()*+,;=~?") for part in (parts.path, parts.query))
    return urlunsplit((parts.scheme, host, path, query, ""))


def fetch(url: str) -> tuple[int | None, Message, str]:
    """Status, headers and HTML of one GET; a redirect is not followed."""
    request = Request(request_url(url), headers=HEADERS)
    try:
        try:
            response = build_opener(_NoRedirect).open(request, timeout=TIMEOUT)
        except HTTPError as exc:
            response = exc
        with response:
            status, headers = response.status, response.headers
            body = response.read() if status == 200 else b""
        # Some servers compress an answer that was asked for plain
        encoding = headers.get("Content-Encoding", "identity").strip().lower()
        if body and encoding == "gzip":
            body = zlib.decompress(body, wbits=31)
        elif body and encoding != "identity":
            raise NotChecked(f"{url}: cannot read the page: it is compressed with {encoding}")
        declared = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.IGNORECASE)
        charset = headers.get_content_charset() or (declared[1].decode() if declared else "utf-8")
        return status, headers, body.decode(charset, errors="replace")
    except (OSError, HTTPException, LookupError, zlib.error) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise NotChecked(f"{url}: cannot read the page: {reason or type(exc).__name__}") from exc


def read_files(slug: str, lang: str) -> tuple[str, str, str, Page]:
    """Title, description, H1 and text from the files of the page; a line is a block of the text."""
    root = config.PROJECT_ROOT / "uk" if lang == "uk" else config.PROJECT_ROOT
    folder = root / "categories" / slug
    text_file = folder / "content" / f"{slug}_{lang}.md"
    meta_file = folder / "meta" / f"{slug}_meta.json"
    path: Path = text_file
    try:
        h1, html = md_to_html(text_file.read_text(encoding="utf-8-sig"))
        path = meta_file
        data = read_json(meta_file)
        meta = data["meta"] if isinstance(data.get("meta"), dict) else data
    except (OSError, ValueError, AttributeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else exc
        raise NotChecked(f"{path}: {reason}") from exc
    # A line break inside a paragraph does not split it
    text = Page(re.sub(r"<br\s*/?>", " ", html))
    return str(meta.get("title") or ""), str(meta.get("description") or ""), h1, text


def page_url(slug: str) -> str:
    """Address of the category in the Categories table of brief.md."""
    brief = config.PROJECT_ROOT / "brief.md"
    try:
        categories = read_categories()
    except (OSError, ValueError) as exc:
        raise NotChecked(f"{brief}: {exc}") from exc
    for row in categories:
        if row.slug == slug and row.url:
            return row.url
    raise NotChecked(f"no address of {slug} in the Categories table of {brief}; pass --url")


def compare(slug: str, lang: str, url: str) -> list[str]:
    """Each difference between the page and the files, and each ban on indexing."""
    title, description, h1, file_text = read_files(slug, lang)
    blocks = file_text.lines
    status, headers, html = fetch(url)
    if status == 401:
        raise NotChecked(f"{url}: the page is behind a password (response 401)")

    found = [
        f"Closed from indexing: X-Robots-Tag: {value}"
        for value in headers.get_all("X-Robots-Tag", [])
        if forbids_index(value)
    ]
    if status != 200:
        target = headers.get("Location")
        redirect = f", redirect to {urljoin(url, target)}" if target else ""
        return [*found, f"Response {status}, not 200{redirect}; the content is not compared"]

    page = Page(html)
    # A menu above the H1 repeats headings of the text
    text = "\n".join(page.lines[page.h1_ends.get(normalize(h1), 0) :])
    places = find_blocks(blocks, text)
    # A menu may hold a heading of one or two words
    if page.password_form and all(len(blocks[n].split()) < 3 for n in places):
        raise NotChecked(
            f"{url}: found a password field, and no text block of three or more words matched"
        )
    found += [
        f"Closed from indexing: meta {name}: {value}"
        for name, value in page.robots
        if forbids_index(value)
    ]

    def differ(name: str, in_file: list[str], on_page: list[str]) -> str:
        rows = [f"file: {value or '(none)'}" for value in in_file]
        rows += [f"page: {value or '(none)'}" for value in on_page]
        return "\n   ".join([name, *rows])

    for name, in_file, on_page in (
        ("Title", title, "".join(page.titles[:1])),
        ("Description", description, page.description),
    ):
        if normalize(in_file) != normalize(on_page):
            found.append(differ(name, [in_file], [normalize(on_page)]))
    page_h1 = [normalize(value) for value in page.h1]
    if normalize(h1) not in (page_h1 or [""]):
        found.append(differ("H1", [h1], page_h1 or [""]))
    for run, in_place in text_differences(blocks, text, places):
        rows = [differ("Text", [blocks[number] for number in run], in_place)]
        for number in run:
            heading, cells, links = file_text.places[number]
            where = f"after the heading «{heading}»" if heading else "before the first heading"
            if cells:
                where += f", table row «{' | '.join(cells)}»"
            if number == len(blocks) - 1:
                where += ", the last block of the text"
            rows += [f"where: {where}", *(f"link in the file: {link}" for link in links)]
        found.append("\n   ".join(dict.fromkeys(rows)))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords published",
        description="Compare one published page with the files of the shop. "
        "Exit codes: 0 the same, 1 differs or is closed from indexing, 2 not checked.",
    )
    parser.add_argument("slug", help="Category slug")
    lang = only_language()
    parser.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=lang,
        help="Language of the page; optional when [project] languages lists one",
    )
    parser.add_argument("--url", help="Address of the page; default: Categories of brief.md")
    args = parser.parse_args(argv)
    exit_on_broken_project()
    if not args.lang:
        parser.error("the following arguments are required: --lang")
    try:
        url = args.url or page_url(args.slug)
        found = compare(args.slug, args.lang, url)
    except NotChecked as exc:
        print(f"❌ Not checked: {exc}")
        return 2
    print(f"Page: {url}")
    for difference in found:
        print(f"❌ {difference}")
    print(f"\nRESULT: {'FAIL' if found else 'PASS'} ({args.slug}, {args.lang})")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
