"""llm-keywords published: one page of a local server against the files of the shop."""

import os
import subprocess
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from llm_keywords_pipeline.validate import published
from llm_keywords_pipeline.validate.published import find_blocks, main, request_url

FIXTURES = Path(__file__).parents[2] / "fixtures" / "published"
SAME = (FIXTURES / "same.html").read_text(encoding="utf-8")
PATH = "/tsukerky"
TITLE = "Шоколадні цукерки оптом &mdash; «подарункові» | SweetBox"
LAST = "Перевізник забирає ящики щодня, а рахунок приходить на пошту."
BRIEF = """# SweetBox

## Categories
Source: https://shop.example, 2026-11-17.

| Category | Slug | Parent | URL | Products | Status |
| --- | --- | --- | --- | --- | --- |
| Цукерки | tsukerky | - | {url} | 42 | on the site |
| Набори | nabory | - | - | 18 | not on the site yet |
"""


@pytest.fixture
def site():
    """A server on 127.0.0.1: set status, headers and body; it records each request."""

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            server.requests.append((self.command, self.path, dict(self.headers)))
            time.sleep(server.delay)
            self.send_response(server.status)
            for name, value in server.headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(server.body)

        do_GET = do_HEAD = do_POST = do_PUT = _answer

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.status, server.headers, server.delay = [], 200, [], 0
    server.body = SAME.encode()
    server.url = f"http://127.0.0.1:{server.server_port}{PATH}"
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


@pytest.fixture
def shop(data_root, site):
    folder = data_root / "uk" / "categories" / "tsukerky"
    for kind, name in (("content", "tsukerky_uk.md"), ("meta", "tsukerky_meta.json")):
        (folder / kind).mkdir(parents=True)
        (folder / kind / name).write_bytes((FIXTURES / name).read_bytes())
    (data_root / "brief.md").write_text(BRIEF.format(url=site.url), encoding="utf-8")
    return data_root


@pytest.fixture
def check(shop, site, capsys):
    """Exit code and output for a page whose HTML has some parts replaced."""

    def run(*replaced, args=()):
        html = SAME
        for old, new in replaced:
            assert old in html
            html = html.replace(old, new)
        site.body = html.encode()
        code = main(["tsukerky", "--lang", "uk", *args])
        out, err = capsys.readouterr()
        assert err == ""
        return code, out

    return run


def _one_line(result):
    code, out = result
    assert (code, out.count("\n")) == (2, 1), out
    assert out.startswith("❌ Not checked: ")
    return out


def test_markup_and_typography_of_the_site_are_no_difference(check, site):
    assert check() == (0, f"Page: {site.url}\n\nRESULT: PASS (tsukerky, uk)\n")


def test_line_break_dropped_by_the_site_is_no_difference(check):
    assert check(("<br />", ""))[0] == 0


def test_empty_heading_above_all_text_of_the_site(check):
    assert check(("<nav>", "<h2></h2><nav>"))[0] == 0


def test_foreign_title_and_noindex_are_both_named(check):
    code, out = check((TITLE, "Іграшки"), ("index, follow", "noindex, follow"))

    assert code == 1
    assert "❌ Closed from indexing: meta robots: noindex, follow" in out
    assert (
        '❌ Title\n   file: Шоколадні цукерки оптом — "подарункові" | SweetBox\n   page: Іграшки\n'
        in out
    )
    assert out.count("❌") == 2


@pytest.mark.parametrize(
    ("old", "new", "name", "in_file", "on_page"),
    [
        ("<META NAME", "<META ID", "Description", "Шоколадні цукерки гуртом у SweetBox", "(none)"),
        ("  оптом</h1>", " </h1>", "H1", "Шоколадні цукерки оптом", "Шоколадні цукерки"),
        ("<h2>Доставка</h2>", "", "Text", "Доставка", "(nothing in its place)\n"),
        ("<p>Молочний шоколад</p>", "", "Text", "Молочний шоколад", "(nothing in its place)\n"),
        ("500&nbsp;г", "550 г", "Text", "500 г", "550 г\n"),
        ("<td>Мала</td>", "<td>мала</td>", "Text", "Мала", "мала"),
        (
            ", а рахунок приходить на пошту.",
            "…",
            "Text",
            LAST,
            "(not found; next to the text: Перевізник забирає ящики щодня... | ",
        ),
        (LAST, f"<!-- {LAST} -->", "Text", LAST, "(not found; next to the text: Згорнути | "),
        (
            LAST,
            f"<script>{LAST}</script>",
            "Text",
            LAST,
            "(not found; next to the text: Згорнути | ",
        ),
    ],
    ids=["description", "h1", "heading", "item", "cell", "case", "cut", "comment", "script"],
)
def test_each_difference_is_named(check, old, new, name, in_file, on_page):
    code, out = check((old, new))

    assert (code, out.count("❌")) == (1, 1), out
    assert f"❌ {name}\n   file: {in_file}" in out
    assert f"\n   page: {on_page}" in out


GRID = ('<a href="/1">Набір</a>', '<a href="/1">Набір</a><div>150 г</div>')
INTRO = SAME[SAME.index("<span>SweetBox продає") : SAME.index("</span></p>")]
END = SAME[SAME.index(f"<div>{LAST}") : SAME.index("</body>")]


@pytest.mark.parametrize(
    ("replaced", "report"),
    [
        ([GRID, ("500&nbsp;г", "20 г")], "   file: 500 г\n   page: 20 г\n"),
        ([GRID, ("<td>500&nbsp;г</td>", "")], "   file: 500 г\n   page: (nothing in its place)\n"),
        (
            [("Мала", "Міні"), ("500&nbsp;г", "20 г")],
            "   file: Мала\n   file: 500 г\n   page: Міні\n   page: 20 г\n",
        ),
        ([(END, "")], f"   file: {LAST}\n   page: (nothing in its place)\n"),
        (
            [(INTRO, "SweetBox продає зефір.<br>Ціни нові.")],
            " | SweetBox продає зефір. | Ціни нові.)\n",
        ),
        (
            [(LAST, "Нове."), ("© SweetBox", "Телефон<br>Пошта<br>© SweetBox")],
            "next to the text: Нове. | Згорнути | Телефон)\n",
        ),
        # The menu has the first heading too: the text starts at the later one
        (
            [(INTRO, "SweetBox продає шоколадні…"), ('/">SweetBox', '/">Як обрати')],
            " | SweetBox продає шоколадні...)\n",
        ),
    ],
    ids=["cell", "no cell", "two cells", "no end", "new start", "new end", "menu"],
)
def test_what_stands_in_the_place_of_a_block(check, replaced, report):
    code, out = check(*replaced)

    assert (code, out.count("❌")) == (1, 1), out
    assert report in out


@pytest.mark.parametrize("card", ["", "<div>Льодяники X 15 г</div>"], ids=["no card", "card"])
def test_rewritten_start_is_shown_with_and_without_a_like_product(check, shop, card):
    path = shop / "uk" / "categories" / "tsukerky" / "content" / "tsukerky_uk.md"
    text = path.read_text(encoding="utf-8")
    old = text[text.index("SweetBox продає") : text.index("## Як")]
    block = "Льодяники X 15 г продаємо блоками по 48 шт."
    path.write_text(text.replace(old, f"{block}\n\n"), encoding="utf-8")
    new = "У блоці 48 льодяників X по 15 г."

    code, out = check((INTRO, new), ('<div class="products">', f'<div class="products">{card}'))

    assert (code, out.count("❌")) == (1, 1), out
    assert f"   file: {block}\n   page: (not found; next to the text: " in out
    assert f" | {new})\n" in out
    assert "Льодяники X 15 г |" not in out


@pytest.mark.parametrize(
    ("replaced", "where"),
    [
        (
            [("1&nbsp;000 г", "500 г")],
            "   page: 500 г\n"
            "   where: after the heading «Як обрати», table row «Велика | 1 000 г»\n\n",
        ),
        (
            [("<h2>Доставка</h2>", "")],
            "in its place)\n   where: after the heading «Як обрати»\n\n",
        ),
        ([(INTRO, "Нове.")], "Нове.)\n   where: before the first heading\n\n"),
        (
            [(LAST, "")],
            ")\n   where: after the heading «Доставка», the last block of the text\n\n",
        ),
        (
            [("Чорний шоколад", "Білий шоколад")],
            "подарунків\n   where: after the heading «Як обрати»\n"
            "   link in the file: [Чорний шоколад](/chornyi-shokolad)\n\n",
        ),
    ],
    ids=["cell", "heading", "start", "last", "link"],
)
def test_place_of_a_difference_in_the_file(check, replaced, where):
    code, out = check(*replaced)

    assert (code, out.count("❌"), out.count("where: ")) == (1, 1, 1), out
    assert where in out


def test_links_of_a_missing_last_paragraph(check, shop):
    _write_text(shop, LAST, "Додайте [прибори](/prybory) та **[стакани](/stakany)**.")

    code, out = check()

    assert code == 1
    assert (
        "   where: before the first heading, the last block of the text\n"
        "   link in the file: [прибори](/prybory)\n   link in the file: [стакани](/stakany)\n"
    ) in out


def test_heading_repeated_in_the_menu_is_the_missing_one(check):
    code, out = check(("<h2>Доставка</h2>", ""), ('<h2 id="how"><b>Як обрати</b></h2>', ""), MENU)

    assert (code, out.count("❌")) == (1, 2), out
    assert "   file: Як обрати\n   page: (nothing in its place)\n" in out
    assert "   file: SweetBox продає" not in out


@pytest.mark.parametrize("intro", ["Оптом.", "Цукерки."], ids=["shorter", "equal"])
@pytest.mark.parametrize("tag", ["nav", "div"])
def test_missing_heading_of_the_menu_after_a_short_intro(check, shop, intro, tag):
    _write_text(shop, intro, "## Доставка", LAST)

    code, out = check((INTRO, intro), ("<h2>Доставка</h2>", ""), ("nav>", f"{tag}>"))

    assert (code, out.count("❌"), out.count("file: ")) == (1, 1, 1), out
    assert "   file: Доставка\n" in out


@pytest.mark.parametrize("home", ["SweetBox", "<nav>SweetBox</nav>"], ids=["menu", "nested menu"])
def test_two_missing_headings_of_the_menu_on_a_page_with_another_h1(check, shop, home):
    _write_text(shop, "Оптом.", "## Доставка", "## Оплата", LAST)

    code, out = check(
        (INTRO, "Оптом."),
        ("<h2>Доставка</h2>", ""),
        ("Доставка</a>", "Доставка</a><p>Оплата</p>"),
        ('<a href="/">SweetBox</a>', home),
        ("  оптом</h1>", " </h1>"),
    )

    assert (code, out.count("❌"), out.count("file: ")) == (1, 2, 3), out
    assert "   file: Доставка\n   file: Оплата\n" in out


@pytest.mark.parametrize("tag", ["nav", "div"])
def test_heading_of_the_menu_when_the_text_is_cut_after_the_intro(check, shop, tag):
    _write_text(shop, "Продаємо оптом.", "## Доставка", LAST)

    code, out = check((TEXT, "<p>Продаємо оптом.</p>"), ("nav>", f"{tag}>"))

    assert (code, out.count("❌")) == (1, 1), out
    assert f"   file: Доставка\n   file: {LAST}\n" in out
    assert "file: Продаємо оптом." not in out


def test_text_starts_after_the_first_h1_of_the_file(check):
    assert check(("<footer>", "<h1>Шоколадні цукерки оптом</h1><footer>"))[0] == 0


def test_text_above_another_h1_is_compared(check):
    code, out = check(("  оптом</h1>", " </h1>"), ("<footer>", "<h1>Іграшки</h1><footer>"))

    assert (code, out.count("❌")) == (1, 1), out
    assert "❌ H1\n" in out


def test_end_tag_of_no_h1(check):
    assert check(("<nav>", "</h1><nav>"))[0] == 0


def test_missing_row_with_the_same_weight_as_the_row_above(check, shop):
    table = "| Вид | Вага |\n| --- | --- |\n| Шоколадні | 500 г |\n| Желейні | 500 г |"
    _write_text(shop, table, LAST)

    code, out = check(
        ("<td>Коробка</td>", "<td>Вид</td>"),
        ("Мала", "Шоколадні"),
        ("<tr><td>Велика</td><td>1&nbsp;000 г</td></tr>", ""),
    )

    assert (code, out.count("❌"), out.count("where: ")) == (1, 1, 1), out
    assert "   file: Желейні\n   file: 500 г\n" in out
    assert "table row «Желейні | 500 г»\n" in out


def test_extra_end_tag_of_a_menu_does_not_hide_the_text(check):
    assert check(("</nav>", "</nav></nav>"))[0] == 0


MENU = ('<a href="/dostavka">Доставка</a>', "<p>Як обрати</p>")


def _write_text(shop, *blocks):
    path = shop / "uk" / "categories" / "tsukerky" / "content" / "tsukerky_uk.md"
    path.write_text("\n\n".join(["# Шоколадні цукерки оптом", *blocks]), encoding="utf-8")


def test_half_of_the_only_paragraph_is_not_called_absent(check, shop):
    _write_text(shop, f"{LAST} Відділення працює щодня.")

    code, out = check()

    assert code == 1
    assert out.count("page: ") == 1
    assert "   page: (no text block matched whole)\n" in out


def test_page_with_none_of_the_text(check, site):
    code, out = check((SAME[SAME.index("<nav>") : SAME.index("</body>")], "<p>Іграшки</p>"))

    assert code == 1
    assert f"   file: {LAST}\n   page: (no text block matched whole)\n" in out
    assert "table row «Велика | 1 000 г»\n" in out
    assert "   link in the file: [Чорний шоколад](/chornyi-shokolad)\n" in out
    assert "after the heading «Доставка», the last block of the text\n" in out


@pytest.mark.parametrize("value", ["noindex", "NONE", "googlebot: noindex, nofollow"])
def test_header_closes_from_indexing(check, site, value):
    site.headers = [("X-Robots-Tag", "nofollow"), ("X-Robots-Tag", value)]

    code, out = check()

    assert (code, out.count("❌")) == (1, 1), out
    assert f"❌ Closed from indexing: X-Robots-Tag: {value}\n" in out


def test_ban_for_googlebot_in_a_meta_tag(check):
    code, out = check(("</head>", '<meta name="googlebot" content="noindex"></head>'))

    assert (code, out.count("❌")) == (1, 1), out
    assert "❌ Closed from indexing: meta googlebot: noindex\n" in out


def test_gzip_nobody_asked_for_is_read(shop, site):
    site.headers = [("Content-Encoding", "gzip")]
    site.body = zlib.compress(SAME.encode(), wbits=31)

    assert main(["tsukerky", "--lang", "uk"]) == 0


@pytest.mark.parametrize("encoding", ["gzip", "br"], ids=["broken gzip", "other"])
def test_compressed_answer_that_cannot_be_read(check, site, encoding):
    site.headers = [("Content-Encoding", encoding)]

    assert f"{site.url}: cannot read the page" in _one_line(check())


@pytest.mark.parametrize("status", [404, 503])
def test_response_other_than_200_is_named(check, site, status):
    site.status = status

    code, out = check()

    assert code == 1
    assert f"❌ Response {status}, not 200; the content is not compared\n" in out


def test_redirect_is_named_and_not_followed(check, site):
    site.status, site.headers = 301, [("Location", "/new")]

    code, out = check()

    assert code == 1
    assert f"Response 301, not 200, redirect to {site.url.replace(PATH, '/new')};" in out
    assert [path for _, path, _ in site.requests] == [PATH]


def test_one_get_without_personal_data(check, site):
    check()

    [(method, path, headers)] = site.requests
    assert (method, path) == ("GET", PATH)
    assert headers == {
        "Accept-Encoding": "identity",
        "Host": f"127.0.0.1:{site.server_port}",
        "User-Agent": "Mozilla/5.0 (compatible; llm-keywords)",
        "Accept": "text/html",
        "Connection": "close",
    }


def test_the_run_writes_nothing(check, shop):
    before = {path: path.read_bytes() for path in shop.rglob("*") if path.is_file()}

    check((TITLE, "Іграшки"))

    assert {path: path.read_bytes() for path in shop.rglob("*") if path.is_file()} == before


def test_url_argument_wins_and_is_sent_in_ascii(check, site):
    url = site.url.replace(PATH, "/цукерки?мова=uk#top")

    code, out = check(args=["--url", url])

    assert (code, out.splitlines()[0]) == (0, f"Page: {url}")
    [(_, path, _)] = site.requests
    assert path == "/%D1%86%D1%83%D0%BA%D0%B5%D1%80%D0%BA%D0%B8?%D0%BC%D0%BE%D0%B2%D0%B0=uk"


@pytest.mark.parametrize("header", [True, False], ids=["header", "meta tag"])
def test_page_in_another_charset(shop, site, header):
    html = SAME.replace("utf-8", "windows-1251")
    if header:
        html = html.replace('<meta charset="windows-1251">', "")
        site.headers = [("Content-Type", "text/html; charset=windows-1251")]
    site.body = html.encode("cp1251")

    code = main(["tsukerky", "--lang", "uk"])

    assert code == 0


@pytest.mark.parametrize("row", ["- |", None], ids=["dash", "no row"])
def test_no_address(check, shop, row):
    brief = BRIEF.replace("{url} |", row) if row else BRIEF.replace("| tsukerky |", "| other |")
    (shop / "brief.md").write_text(brief, encoding="utf-8")

    assert "pass --url" in _one_line(check())


def test_no_brief(check, shop):
    (shop / "brief.md").unlink()

    assert "brief.md" in _one_line(check())


@pytest.mark.parametrize(
    ("old", "new", "encoding", "reason"),
    [
        (" 42 | on the site |", " 42 |", "utf-8", "brief.md: line 8: "),
        ("", "", "cp1251", "brief.md: 'utf-8' codec"),
    ],
    ids=["short row", "cp1251"],
)
def test_brief_that_cannot_be_read(check, shop, old, new, encoding, reason):
    (shop / "brief.md").write_bytes(BRIEF.replace(old, new).encode(encoding))

    assert reason in _one_line(check())


def test_password(check, site):
    site.status = 401

    assert f"{site.url}: the page is behind a password" in _one_line(check())


@pytest.mark.parametrize("tag", ["h1", "h2"])
def test_password_form_in_place_of_the_category(check, site, tag):
    html = (FIXTURES / "password.html").read_text(encoding="utf-8").replace("h1>", f"{tag}>")

    out = _one_line(check((SAME, html)))

    reason = "found a password field, and no text block of three or more words matched"
    assert out == f"❌ Not checked: {site.url}: {reason}\n"


FORM = '<form><input type="password"></form>'
TEXT = SAME[SAME.index('<div class="category-description">') : SAME.index("<footer>")]


@pytest.mark.parametrize(
    "form",
    [
        ("<nav>", f"<header>{FORM}</header><nav>"),
        ("</h1>", f"</h1>{FORM}"),
        ("<footer>", f"{FORM}<footer>"),
    ],
    ids=["header", "below the h1", "pop-up"],
)
def test_login_form_does_not_stop_the_check_of_a_text(check, form):
    assert check(form)[0] == 0


def test_cut_text_with_its_table_and_a_pop_up_is_not_called_absent(check, shop):
    table = "| Коробка | Вага |\n| --- | --- |\n| Мала | 500 г |"
    _write_text(shop, f"{LAST} Відділення працює щодня.", "## Як обрати", table)

    out = _one_line(check(("<footer>", f"{FORM}<footer>")))

    assert "found a password field, and no text block of three or more words matched" in out


def test_login_form_of_the_header_does_not_hide_a_missing_text(check):
    code, out = check((TEXT, ""), ("<nav>", f"<header>{FORM}</header><nav>"))

    assert code == 1
    assert f"   file: {LAST}\n" in out


def test_no_network(check, site):
    # Port 1 of the loopback has no server
    out = _one_line(check(args=["--url", "http://127.0.0.1:1/x"]))

    assert "http://127.0.0.1:1/x: cannot read the page" in out


def test_broken_answer(check, site):
    site.headers = [("Content-Length", "999999")]

    assert "cannot read the page" in _one_line(check())


def test_timeout(check, site, monkeypatch):
    monkeypatch.setattr(published, "TIMEOUT", 0.05)
    site.delay = 0.3

    assert "cannot read the page: timed out" in _one_line(check())


def test_unknown_charset(check, site):
    site.headers = [("Content-Type", "text/html; charset=nope")]

    assert "cannot read the page" in _one_line(check())


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/hosts",
        "ftp://127.0.0.1/x",
        "shop.example/x",
        "http://",
        "http://[1/x",
        "http://a..b/x",
    ],
)
def test_only_a_full_http_address(check, site, url):
    assert "address" in _one_line(check(args=["--url", url]))
    assert site.requests == []


def test_address_with_a_login_is_refused_and_not_printed(check, site):
    url = site.url.replace("http://", "http://owner:s3cret@")

    out = _one_line(check(args=["--url", url]))

    assert "login" in out
    assert "s3cret" not in out
    assert "s3cret" not in _one_line(check(args=["--url", "owner:s3cret@shop.example/x"]))
    assert site.requests == []


@pytest.mark.parametrize("name", ["content/tsukerky_uk.md", "meta/tsukerky_meta.json"])
def test_missing_file_is_named_before_any_request(check, shop, site, name):
    path = shop / "uk" / "categories" / "tsukerky" / name
    path.unlink()

    assert str(path) in _one_line(check())
    assert site.requests == []


def test_language_is_required_without_a_default(shop, site, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["tsukerky"])

    assert stop.value.code == 2
    assert "required: --lang" in capsys.readouterr().err
    assert site.requests == []


def test_language_of_a_one_language_shop(shop):
    (shop / "project.toml").write_text('[project]\nlanguages = ["uk"]\n', encoding="utf-8")

    assert main(["tsukerky"]) == 0


def test_broken_project_toml_is_one_line(shop, site, capsys):
    (shop / "project.toml").write_text("[project]\nbrand = yes\n", encoding="utf-8")

    with pytest.raises(SystemExit) as stop:
        main(["tsukerky", "--lang", "uk"])

    out = capsys.readouterr().out
    assert (stop.value.code, out.count("\n"), "project.toml" in out) == (2, 1, True)
    assert site.requests == []


@pytest.mark.parametrize(
    ("blocks", "lines", "missing"),
    [
        (["Да", "Текст", "Да"], ["Текст", "Да"], ["Да"]),
        (["А", "Б", "В"], ["Б", "В", "А"], ["А"]),
        (["Да", "Б", "В"], ["Б", "В", "Да", "Да", "Да"], ["Да"]),
        (["Вага 10"], ["Вага 100"], ["Вага 10"]),
        (["А", "А Б", "Б"], ["А", "Б"], ["А Б"]),
    ],
    ids=["repeated", "moved", "one block used once", "part of a line", "two lines or one block"],
)
def test_missing_blocks(blocks, lines, missing):
    found = find_blocks(blocks, "\n".join(lines))

    assert [block for number, block in enumerate(blocks) if number not in found] == missing


def test_found_blocks_stand_next_to_each_other():
    """An equal line above, as in a menu, or below the text is not taken."""
    found = find_blocks(["А", "Б"], "\n".join(["А", "В", "А", "Б", "А"]))

    assert found == {0: (4, 5), 1: (6, 7)}


def test_the_first_of_two_equal_blocks_is_found_above_the_next_block():
    assert find_blocks(["А", "Б", "А"], "А\nБ") == {0: (0, 1), 1: (2, 3)}


def test_national_domain_in_ascii():
    assert request_url("https://цукерки.укр/a%20b") == "https://xn--e1ageb3apu.xn--j1amh/a%20b"


def test_subcommand(shop, site):
    result = subprocess.run(
        [str(Path(sys.executable).parent / "llm-keywords"), "published", "tsukerky", "--lang=uk"],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(shop), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
    )

    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.startswith(f"Page: {site.url}\n")
