"""Compare one published page with the files of the shop: one GET, nothing is written."""

import argparse
import re
import unicodedata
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
PHRASE = 3  # words; a line this long is hardly an item of a menu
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
        self.robots: list[str] = []
        self.h1: list[str] = []
        # A password form with no link between it and the H1 stands in place of the content;
        # one in the header comes before the H1, one in a pop-up after the links of the products
        self.password_form = False
        self._link_after_h1 = False
        self._text = ""
        self._hidden = ""
        self._in_h1 = False
        self.feed(html)
        self.close()
        self.lines = [line for part in self._text.split("\n") if (line := normalize(part))]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden:
            return
        if tag in HIDDEN_TAGS:
            self._hidden = tag
            if tag == "title":
                self.titles.append("")
        elif tag in BLOCK_TAGS:
            self._add("\n")
        if tag == "h1":
            self._in_h1 = True
            self.h1.append("")
            self.password_form = self._link_after_h1 = False
        elif tag == "a" and self.h1:
            self._link_after_h1 = True
        elif tag == "input" and (dict(attrs).get("type") or "").lower() == "password":
            if not self._link_after_h1:
                self.password_form = True
        elif tag == "meta":
            values = {name: value or "" for name, value in attrs}
            name, content = values.get("name", "").strip().lower(), values.get("content", "")
            if name == "robots":
                self.robots.append(content)
            elif name == "description":
                self.description = content

    def handle_endtag(self, tag: str) -> None:
        if self._hidden:
            if tag == self._hidden:
                self._hidden = ""
            return
        if tag in BLOCK_TAGS:
            self._add("\n")
        if tag == "h1":
            self._in_h1 = False

    def handle_data(self, data: str) -> None:
        if self._hidden == "title":
            self.titles[-1] += data
        elif not self._hidden:
            self._add(re.sub(r"\s+", " ", data))

    def _add(self, text: str) -> None:
        self._text += text
        if self._in_h1:
            self.h1[-1] += text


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
    blocks: list[str], text: str, found: dict[int, tuple[int, int]], h1: list[str]
) -> list[tuple[list[str], list[str]]]:
    """Blocks that the page lacks, each run of them with the lines that stand in its place."""
    differences = []
    for is_found, group in groupby(range(len(blocks)), found.__contains__):
        if is_found:
            continue
        run = list(group)
        before, after = found.get(run[0] - 1), found.get(run[-1] + 1)
        gap = text[before[1] if before else 0 : after[0] if after else None].split("\n")
        lines = [line for line in gap if line]
        missing = [blocks[number] for number in run]
        if before and after:
            differences.append((missing, lines or ["(nothing in its place)"]))
            continue
        # At an edge of the text the lines may belong to the site: only a cut block is certain
        lines = [line for line in lines if line not in h1]
        if not before:
            lines.reverse()
        rest = []
        for block in missing:
            cut = next((line for line in lines if is_cut(line, block)), None)
            if cut:
                differences.append(([block], [cut]))
            else:
                rest.append(block)
        near = lines[: len(rest) + 2] if before or after else []
        if not before:
            near.reverse()
        if rest:
            next_to = f"; next to the text: {' | '.join(near)}" if near else ""
            differences.append((rest, [f"(not found{next_to})"]))
    return differences


def is_cut(line: str, block: str) -> bool:
    """The line is the beginning of the block, longer than a usual name in a menu."""
    start = line.rstrip(" .")
    return len(start.split()) >= PHRASE and block.startswith(start)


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
        declared = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.IGNORECASE)
        charset = headers.get_content_charset() or (declared[1].decode() if declared else "utf-8")
        return status, headers, body.decode(charset, errors="replace")
    except (OSError, HTTPException, LookupError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise NotChecked(f"{url}: cannot read the page: {reason or type(exc).__name__}") from exc


def read_files(slug: str, lang: str) -> tuple[str, str, str, list[str]]:
    """Title, description, H1 and blocks of text from the files of the page."""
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
    blocks = Page(re.sub(r"<br\s*/?>", " ", html)).lines
    return str(meta.get("title") or ""), str(meta.get("description") or ""), h1, blocks


def page_url(slug: str) -> str:
    """Address of the category in the Categories table of brief.md."""
    for row in read_categories():
        if row.slug == slug and row.url:
            return row.url
    brief = config.PROJECT_ROOT / "brief.md"
    raise NotChecked(f"no address of {slug} in the Categories table of {brief}; pass --url")


def compare(slug: str, lang: str, url: str) -> list[str]:
    """Each difference between the page and the files, and each ban on indexing."""
    title, description, h1, blocks = read_files(slug, lang)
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
    text = "\n".join(page.lines)
    places = find_blocks(blocks, text)
    if page.password_form and all(len(blocks[n].split()) < PHRASE for n in places):
        raise NotChecked(f"{url}: a password form stands in place of the text")
    found += [
        f"Closed from indexing: meta robots: {value}"
        for value in page.robots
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
    for in_text, in_place in text_differences(blocks, text, places, page_h1):
        found.append(differ("Text", in_text, in_place))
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
