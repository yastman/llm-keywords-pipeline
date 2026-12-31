"""`llm-keywords links`: links between all texts of one language, on the invented SweetBox."""

import pytest

from llm_keywords_pipeline.cli import main

SITE = "https://shop.example"
BRIEF = f"""# Brief: SweetBox
Site: {SITE}

## Facts
- Доставка: Київ. Source: {SITE}/dostavka.
- Драже й ірис: Україна. Source: {SITE}/drazhe, {SITE}/iris, {SITE}/nabory

## Categories
| Category | Slug | Parent | URL | Products | Status |
| --- | --- | --- | --- | --- | --- |
| Головна | home | - | {SITE}/ | - | on the site |
| Цукерки | tsukerky | - | {SITE}/tsukerky | 42 | on the site |
| Шоколад | shokolad | - | {SITE}/shokolad | 9 | on the site |
| Набори | nabory | - | - | 18 | not on the site yet |
| Драже | drazhe | - | {SITE}/drazhe | 3 | waits for the redirect to {SITE}/drazhe-nove |
| Ірис | iris | - | {SITE}/iris | 3 | Waits for the redirect to {SITE}/tsukerky |

## Bans
- Never link to {SITE}/arkhiv
"""
BOTH = "[Цукерки](/tsukerky) і [шоколад](/shokolad)."


@pytest.fixture
def shop(data_root, capsys):
    """run(**texts) writes the UK texts and returns (exit code, WARNING lines)."""
    (data_root / "brief.md").write_text(BRIEF, encoding="utf-8")

    def run(*args, **texts):
        for slug, text in texts.items():
            path = data_root / "uk" / "categories" / slug / "content" / f"{slug}_uk.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        code = main(["links", *(args or ("--lang", "uk"))])
        lines = capsys.readouterr().out.splitlines()
        return code, [line for line in lines if line.startswith("WARNING")]

    return run


def test_category_without_incoming_link_is_found_until_a_text_links_to_it(shop):
    code, warnings = shop(
        tsukerky="# Цукерки\n", shokolad="[Цукерки](/tsukerky), [шоколад](/shokolad)\n"
    )
    assert (code, warnings) == (1, ["WARNING shokolad: no other text links to it"])

    assert shop(tsukerky="# Цукерки\n\nЄ й [шоколад](/shokolad).\n") == (0, [])


def test_home_is_a_source_of_links(shop):
    assert shop(home=BOTH) == (0, [])


@pytest.mark.parametrize(
    "address",
    [
        f"{SITE}/shokolad",
        "https://SHOP.example/shokolad",
        "https://www.shop.example/shokolad",
        "shokolad",
        "/shokolad",
        "/shokolad/",
        "/ua/shokolad",
        f"{SITE}/ua/solodoshchi/shokolad/",
        "/shokolad?sort=price#faq",
    ],
)
def test_each_form_of_an_address_reaches_the_category(shop, address):
    assert shop(home=f"[Цукерки](/tsukerky), [шоколад]({address})") == (0, [])


def test_www_in_the_brief_and_none_in_the_text(shop, data_root):
    brief = BRIEF.replace("//shop.example", "//www.shop.example")
    (data_root / "brief.md").write_text(brief, encoding="utf-8")

    assert shop(home=f"[Цукерки]({SITE}/tsukerky), [шоколад](/shokolad)") == (0, [])


@pytest.mark.parametrize(
    "address",
    [
        *("/nabory", "/ua/nabory/", "/drazhe", f"{SITE}/drazhe-nove", "/iris", "/nemaye"),
        *("/arkhiv", "https://www.shop.example/nabory", "nabory", "../nabory/"),
    ],
)
def test_link_outside_the_list_is_named_with_file_and_line(shop, address):
    code, warnings = shop(home=f"---\nlang: uk\n---\n# SweetBox\n\n{BOTH}\n[Набори]({address})\n")

    assert (code, warnings) == (
        1,
        [
            f"WARNING uk/categories/home/content/home_uk.md:7: {address} "
            "is not in the category list of brief.md"
        ],
    )


@pytest.mark.parametrize(
    "address",
    [
        *("/dostavka", "/ua/dostavka/", "/", SITE, "/ua/"),
        *("https://other.example/nabory", "#faq", "mailto:info@shop.example"),
    ],
)
def test_info_page_home_and_external_link_are_not_reported(shop, address):
    assert shop(home=f"{BOTH} [Умови доставки]({address})") == (0, [])


@pytest.mark.parametrize(
    "link",
    [
        '<a href="{}">Набори</a>',
        "<A class='x' href='{}' target=_blank><b>Набори</b></A>",
        "[Набори][l]\n\n[l]: {}",
        "[Набори][L]\n\n[l]: <{}> 'Набори'",
        "[Набори][l]\n\n[l]:\n  {}",
        "[Набори][]\n\n[набори]: {}",
        "[Набори]\n\n[набори]: {}",
        "[![Набори](/foto.jpg)]({})",
    ],
    ids=[
        *("html", "html attributes", "reference", "title", "next line", "collapsed"),
        *("shortcut", "image"),
    ],
)
def test_each_form_of_a_link_is_seen(shop, link):
    where = "WARNING uk/categories/home/content/home_uk.md:3:"

    assert shop(home=f"{BOTH}\n\n{link.format('/nabory')}\n") == (
        1,
        [f"{where} /nabory is not in the category list of brief.md"],
    )
    assert shop(home=f"[Цукерки](/tsukerky)\n\n{link.format('/shokolad')}\n") == (0, [])


def test_address_in_angle_brackets_is_a_link(shop):
    code, warnings = shop(home=f"{BOTH} <{SITE}/nabory>")

    assert (code, len(warnings)) == (1, 1)
    assert f"{SITE}/nabory is not in the category list" in warnings[0]


@pytest.mark.parametrize(
    "link", ["[тут][l]\n\n[l]: /shokolad", '<a href="/shokolad"><b>тут</b></a>']
)
def test_generic_text_of_a_reference_and_of_an_html_link(shop, link):
    code, warnings = shop(home=f"{BOTH}\n\n{link}\n")

    assert (code, len(warnings)) == (1, 1)
    assert "home_uk.md:3: generic link text" in warnings[0]


@pytest.mark.parametrize(
    "link",
    ["[Набори]()", "[Набори](<>)", '<a href="">Набори</a>', "[Набори][l]\n\n[l]: <>"],
)
def test_link_with_no_address_is_named(shop, link):
    assert shop(home=f"{BOTH}\n\n{link}\n") == (
        1,
        ["WARNING uk/categories/home/content/home_uk.md:3: link «Набори» has no address"],
    )


@pytest.mark.parametrize(
    "text",
    [
        "![тут][l]\n\n[l]: /foto",
        "Набір [тут] і [там][x].",
        "Вага[^1].\n\n[^1]: Вага без коробки.",
        "Набір [там][l].\n\n[l]:\n\nВага без коробки.",
        '<a name="tut">тут</a>',
    ],
    ids=["image", "brackets", "footnote", "no definition", "anchor"],
)
def test_what_only_looks_like_a_link_is_not_reported(shop, text):
    assert shop(home=f"{BOTH}\n\n{text}\n") == (0, [])


@pytest.mark.parametrize("address", ["/", SITE, "/ua/", "https://other.example/x", "#faq"])
def test_category_text_may_link_to_home_and_outside_the_site(shop, data_root, address):
    brief = BRIEF.replace(f"| Головна | home | - | {SITE}/ | - | on the site |\n", "")
    (data_root / "brief.md").write_text(brief, encoding="utf-8")

    assert shop(home=BOTH, tsukerky=f"[SweetBox]({address})") == (0, [])


@pytest.mark.parametrize(
    ("page", "address"),
    [
        ("home", "/karamel-na-palychtsi"),
        ("tsukerky", "/karamel-na-palychtsi"),
        ("tsukerky", "/dostavka"),
    ],
)
def test_address_cited_as_a_source_is_no_link_target(shop, data_root, page, address):
    """After a rename a fact keeps the old address of the category as its source."""
    brief = BRIEF + f"\n## Assortment\n- Льодяники: 15 г. Source: {SITE}/karamel-na-palychtsi\n"
    (data_root / "brief.md").write_text(brief, encoding="utf-8")

    assert shop(**{"home": BOTH, page: f"{BOTH}\n\n[Льодяники]({address})\n"}) == (
        1,
        [
            f"WARNING uk/categories/{page}/content/{page}_uk.md:3: {address} "
            "is not in the category list of brief.md"
        ],
    )


def test_site_without_a_single_category_url(shop, data_root):
    (data_root / "project.toml").write_text(f'[project]\nsite = "{SITE}"\n', encoding="utf-8")
    (data_root / "brief.md").write_text(
        "| Category | Slug | URL | Status |\n| --- | --- | --- | --- |\n"
        "| Набори | nabory | - | not on the site yet |\n",
        encoding="utf-8",
    )

    code, warnings = shop(home=f"[Набори]({SITE}/nabory)")

    assert (code, len(warnings)) == (1, 1)
    assert f"{SITE}/nabory is not in the category list" in warnings[0]


def test_pages_told_apart_by_the_query(shop, data_root):
    """A shop without readable URLs."""
    page = f"{SITE}/index.php?route=product/category&path="
    brief = BRIEF.replace(f"{SITE}/tsukerky |", f"{page}1 |").replace(
        f"{SITE}/shokolad", f"{page}2"
    )
    (data_root / "brief.md").write_text(brief, encoding="utf-8")

    code, warnings = shop(home=f"[Цукерки]({page}1), [набори]({page}3)")

    assert code == 1
    assert [line.split(": ", 1)[1] for line in warnings] == [
        f"{page}3 is not in the category list of brief.md",
        "no other text links to it",
    ]


def test_listed_address_with_a_query_on_the_root_is_not_the_home_page(shop, data_root):
    address = f"{SITE}/?route=product/category&path=1"
    brief = BRIEF.replace(f"{SITE}/tsukerky |", f"{address} |")
    (data_root / "brief.md").write_text(brief, encoding="utf-8")

    assert shop(home=f"[Цукерки]({address}), [шоколад](/shokolad)") == (0, [])
    link = f'<a href="{address.replace("&", "&amp;")}">Цукерки</a>'
    assert shop(home=f"{link}, [шоколад](/shokolad)") == (0, [])


@pytest.mark.parametrize("label", ["тут", "здесь", "Детальніше", "**Подробнее** →", "читати\nдалі"])
def test_generic_link_text_is_named_with_file_and_line(shop, label):
    code, warnings = shop(home=f"{BOTH}\n\n[{label}](/shokolad)\n")

    assert (code, len(warnings)) == (1, 1)
    assert warnings[0].startswith("WARNING uk/categories/home/content/home_uk.md:3: generic")


def test_image_is_not_a_link(shop):
    assert shop(home=f"{BOTH} ![тут](/foto)") == (0, [])


def test_languages_are_read_apart(shop, data_root):
    ru = data_root / "categories" / "home" / "content" / "home_ru.md"
    ru.parent.mkdir(parents=True)
    ru.write_text("[Конфеты](/tsukerky)", encoding="utf-8")

    assert shop("--lang", "uk", home=BOTH) == (0, [])
    assert shop("--lang", "ru") == (1, ["WARNING shokolad: no other text links to it"])


@pytest.mark.parametrize(
    ("brief", "message"),
    [
        (BRIEF, "No texts in"),
        ("# Brief: SweetBox\n", "no Categories table"),
        (None, "❌ File not found: {root}/brief.md\n"),
        (BRIEF.replace(" 42 | on the site |", " 42 |"), "brief.md: ValueError: line 12: "),
    ],
    ids=["no texts", "no table", "no brief", "short row"],
)
def test_failed_run_is_one_line_and_exit_2(data_root, capsys, brief, message):
    if brief:
        (data_root / "brief.md").write_text(brief, encoding="utf-8")
    if message != "No texts in":
        text = data_root / "categories" / "home" / "content" / "home_ru.md"
        text.parent.mkdir(parents=True)
        text.write_text(BOTH, encoding="utf-8")

    try:
        code = main(["links", "--lang", "ru"])
    except SystemExit as exc:
        code = exc.code

    out = capsys.readouterr().out
    message = message.format(root=data_root)
    assert (code, len(out.splitlines()), message in out) == (2, 1, True), out


def test_changes_no_file(shop, data_root):
    shop(home=BOTH)
    before = {path: path.read_bytes() for path in data_root.rglob("*") if path.is_file()}

    shop()

    assert {path: path.read_bytes() for path in data_root.rglob("*") if path.is_file()} == before
