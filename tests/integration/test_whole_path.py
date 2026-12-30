"""The whole path of an invented tent shop: each command reads what the one before it wrote.

The steps of the agent (places, groups, texts) come from SHOPS and tests/fixtures/whole_path.
"""

import csv
import json
import os
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import markdown
import pytest

FIXTURES = Path(__file__).parents[1] / "fixtures" / "whole_path"
CHECKS = ["check-seo", "density", "audit-brands", "audit-water"]
CHECKS += [f"validate.{name}" for name in ("content", "meta", "uniqueness", "sources")]

# clean: {kept keyword: (volume, the rows merged into it)}
# places: {slug: {group: keywords}}, the first keyword of palatki is added by hand, with no volume
# refreshed: volumes that key_all.csv changes
SHOPS = {
    "ru": {
        "clean": {
            "туристическая палатка": ("2400", ["палатка туристическая", "Туристическая  палатка!"]),
            "трёхместная палатка": ("590", ["трехместная палатка"]),
            "двухслойная палатка": ("320", []),
            "палатка с тамбуром": ("", []),
            "купить палатку": ("720", []),
            "палатка напрокат": ("210", []),
            "спальный мешок": ("1300", ["мешок спальный"]),
            "зимний спальник": ("390", []),
            "спальный мешок цена": ("170", []),
        },
        "excluded": "палатка напрокат",
        "names": {"palatki": "Туристические палатки", "spalniki": "Спальный мешок"},
        "places": {
            "palatki": {
                "primary": ["туристические палатки"],
                "secondary": ["туристическая палатка", "трёхместная палатка"],
                "supporting": ["двухслойная палатка", "палатка с тамбуром"],
                "commercial": ["купить палатку"],
            },
            "spalniki": {
                "primary": ["спальный мешок"],
                "supporting": ["зимний спальник"],
                "commercial": ["спальный мешок цена"],
            },
        },
        "refreshed": {
            "туристические палатки": 1950,
            "туристическая палатка": 2500,
            "трёхместная палатка": 610,
        },
        "synonym": "туристическая палатка",
        "total_volume": 1950 + 610 + 320 + 0 + 720,
        "title": "Туристические палатки — купить | TentHill",
        "marker": "[ПОДТВЕРДИТЬ]",
        "url": "/palatki",
    },
    "uk": {
        "clean": {
            "туристичний намет": ("1600", ["намет туристичний", "Туристичний  намет!"]),
            "пʼятимісний намет": ("210", ["п'ятимісний намет"]),
            "двошаровий намет": ("260", []),
            "намет з тамбуром": ("", []),
            "купити намет": ("480", []),
            "намет напрокат": ("90", []),
            "спальний мішок": ("1100", ["мішок спальний"]),
            "зимовий спальник": ("320", []),
            "спальний мішок ціна": ("120", []),
        },
        "excluded": "намет напрокат",
        "names": {"palatki": "Туристичні намети", "spalniki": "Спальний мішок"},
        "places": {
            "palatki": {
                "primary": ["туристичні намети"],
                "secondary": ["туристичний намет", "пʼятимісний намет"],
                "supporting": ["двошаровий намет", "намет з тамбуром"],
                "commercial": ["купити намет"],
            },
            "spalniki": {
                "primary": ["спальний мішок"],
                "supporting": ["зимовий спальник"],
                "commercial": ["спальний мішок ціна"],
            },
        },
        "refreshed": {
            "туристичні намети": 1450,
            "туристичний намет": 1700,
            "пʼятимісний намет": 230,
        },
        "synonym": "туристичний намет",
        "total_volume": 1450 + 230 + 260 + 0 + 480,
        "title": "Туристичні намети — купити | TentHill",
        "marker": "[ПІДТВЕРДИТИ]",
        "url": "/ua/palatki",
    },
}


@pytest.fixture
def site(tmp_path):
    """(address, folder) of a server on 127.0.0.1 that shows the files of the folder."""
    folder = tmp_path / "site"
    folder.mkdir()
    handler = partial(SimpleHTTPRequestHandler, directory=str(folder))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", folder
    server.shutdown()
    thread.join()
    server.server_close()


def _rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";" if path.name == "keywords.csv" else ","))


def _write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("lang", SHOPS)
def test_each_command_takes_what_the_one_before_it_wrote(tmp_path, site, lang):
    shop = SHOPS[lang]
    address, site_folder = site
    root = tmp_path / "shop"
    base = root / "uk" if lang == "uk" else root
    master = root / "data" / f"{lang}_semantics_master.csv"
    pages = {slug: base / "categories" / slug for slug in shop["places"]}
    jsons = {slug: page / "data" / f"{slug}_clean.json" for slug, page in pages.items()}

    (root / "sources").mkdir(parents=True)
    master.parent.mkdir()
    for name in ("brief.md", "project.toml"):
        text = (FIXTURES / name).read_text(encoding="utf-8")
        (root / name).write_text(text.replace("SITE", address), encoding="utf-8")
    export = root / "sources" / "keywords.csv"
    export.write_bytes((FIXTURES / lang / "keywords.csv").read_bytes())
    volumes = root / ("uk_key_all.csv" if lang == "uk" else "key_all.csv")
    volumes.write_bytes((FIXTURES / lang / "key_all.csv").read_bytes())

    def run(*args, code=0):
        result = subprocess.run(
            [str(Path(sys.executable).parent / "llm-keywords"), *map(str, args), "--lang", lang],
            env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
            input="yes\n",
            capture_output=True,
            encoding="utf-8",
        )
        assert (result.returncode, result.stderr) == (code, ""), result.stdout
        return result.stdout

    def in_files():
        """{(slug, group or "synonyms", keyword): volume}"""
        found = {}
        for slug, path in jsons.items():
            data = json.loads(path.read_text(encoding="utf-8"))
            for group, entries in {
                **data["keywords"],
                "synonyms": data.get("synonyms", []),
            }.items():
                for entry in entries:
                    assert (slug, group, entry["keyword"]) not in found
                    found[slug, group, entry["keyword"]] = entry["volume"]
        return found

    def in_master():
        """{(slug, type, use_in, keyword): volume}"""
        rows = _rows(master)
        found = {
            (r["category"], r["type"], r["use_in"], r["keyword"]): (
                int(r["volume"]) if r["volume"] else None
            )
            for r in rows
        }
        assert len(found) == len(rows)
        return found

    def as_master(entries):
        return {
            (
                slug,
                "synonym" if group == "synonyms" else "keyword",
                "meta_only" if group == "commercial" else "",
                keyword,
            ): volume
            for (slug, group, keyword), volume in entries.items()
        }

    # clean: each row of the export is there once, with its volume
    cleaned = root / f"clean_keywords_{lang}.csv"
    run("clean", export, "--output", cleaned)
    rows = _rows(cleaned)
    assert [(r["keyword"], r["volume"]) for r in rows] == [
        (r["Keyword"], r["Volume"].replace("-", "")) for r in _rows(export) if r["Keyword"]
    ]
    kept = {r["keyword"]: r["volume"] for r in rows if r["status"] == "kept"}
    merged = {r["keyword"]: r["merged_into"] for r in rows if r["status"] == "merged"}
    assert kept == {keyword: volume for keyword, (volume, _) in shop["clean"].items()}
    assert merged == {row: keyword for keyword, (_, of) in shop["clean"].items() for row in of}

    # The agent: one keyword is excluded, each other one gets its category
    del kept[shop["excluded"]]
    main = shop["places"]["palatki"]["primary"][0]
    kept[main] = ""
    slugs = {
        keyword: slug
        for slug, groups in shop["places"].items()
        for keywords in groups.values()
        for keyword in keywords
    }
    assert set(kept) == set(slugs)
    with open(master, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["keyword", "volume", "category", "type", "use_in"])
        writer.writerows([k, volume, slugs[k], "keyword", ""] for k, volume in kept.items())

    run("sync", "--apply")
    assert in_files() == {
        (slugs[keyword], "supporting", keyword): int(volume) if volume else None
        for keyword, volume in kept.items()
    }

    # The agent: names and groups
    for slug, path in jsons.items():
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = {entry["keyword"]: entry for entry in data["keywords"]["supporting"]}
        for keyword in shop["places"][slug]["commercial"]:
            entries[keyword]["use_in"] = "meta_only"
        data["name"] = shop["names"][slug]
        data["keywords"] = {
            group: [entries[keyword] for keyword in keywords]
            for group, keywords in shop["places"][slug].items()
        }
        _write_json(path, data)
    expected = {
        (slug, group, keyword): int(kept[keyword]) if kept[keyword] else None
        for slug, groups in shop["places"].items()
        for group, keywords in groups.items()
        for keyword in keywords
    }

    run("merge")
    assert in_master() == as_master(expected)

    run("volumes")
    expected = {key: shop["refreshed"].get(key[2], volume) for key, volume in expected.items()}
    assert in_files() == expected
    run("merge")
    assert in_master() == as_master(expected)

    synonym = shop["synonym"]
    run("synonyms", "report")
    prefix = "uk_" if lang == "uk" else ""
    report = root / "data" / "tasks" / f"{prefix}synonym_cleanup_report.md"
    [line] = [line for line in report.read_text(encoding="utf-8").splitlines() if "Keep" in line]
    assert f"**Keep**: `{main}` " in line
    assert f"**Move to synonyms**: `{synonym}` " in line
    run("synonyms", "cleanup")
    expected["palatki", "synonyms", synonym] = expected.pop(("palatki", "secondary", synonym))
    assert in_files() == expected
    run("merge")
    assert in_master() == as_master(expected)

    # The CSV and the files agree: a sync has nothing to write
    before = _files(root)
    run("sync", "--apply")
    assert _files(root) == before

    keywords = json.loads(run("brief", "palatki", "--json"))["keywords"]
    assert {
        ("palatki", group, entry["keyword"]): entry["volume"]
        for group, entries in keywords["groups"].items()
        for entry in entries
    } == {k: v or 0 for k, v in expected.items() if k[0] == "palatki" and k[1] != "synonyms"}
    assert keywords["primary"]["keyword"] == main
    assert keywords["total_volume"] == shop["total_volume"]
    [commercial] = shop["places"]["palatki"]["commercial"]
    assert keywords["commercial_keywords"] == [commercial]

    run("meta")
    meta = json.loads((pages["palatki"] / "meta" / "palatki_meta.json").read_text(encoding="utf-8"))
    title, description = meta["meta"]["title"], meta["meta"]["description"]
    assert (meta["h1"], title) == (shop["names"]["palatki"], shop["title"])
    assert description.startswith(f"{shop['names']['palatki']}. ")

    # The agent: a draft with a commercial phrase and an unconfirmed fact, then the text
    texts = {slug: page / "content" / f"{slug}_{lang}.md" for slug, page in pages.items()}
    for path in texts.values():
        path.parent.mkdir()
    text = (FIXTURES / lang / "palatki.md").read_text(encoding="utf-8")
    texts["palatki"].write_text(f"{text}\n{commercial} {shop['marker']}.\n", encoding="utf-8")
    out = run("check", "palatki", code=2)
    assert f"FAIL text: leftover marker {shop['marker']}\n" in out
    assert f"(`commercial` or `use_in: meta_only`): {commercial}\n" in out

    texts["palatki"].write_text(text, encoding="utf-8")
    out = run("check", "palatki")
    verdicts = [line.split() for line in out.split("\nNumbers:")[0].splitlines() if line]
    assert verdicts == [[name, "->", "PASS"] for name in CHECKS]
    assert f"main keyword «{main}»: " in out
    assert out.endswith(f"\nRESULT: PASS (palatki, {lang})\n")

    # links: a category has no link to it until the text of the other one is there
    assert "WARNING palatki: no other text links to it\n" in run("links", code=1)
    texts["spalniki"].write_bytes((FIXTURES / lang / "spalniki.md").read_bytes())
    assert run("links").splitlines() == [
        f"{lang}: 2 texts, 2 categories with a working URL",
        "RESULT: PASS (WARNING 0)",
    ]

    # The owner publishes the page, the first time with another number in the text
    page = site_folder / shop["url"].lstrip("/")
    page.parent.mkdir(exist_ok=True)
    html = (
        f'<html><head><meta charset="utf-8"><title>{title}</title>'
        f'<meta name="description" content="{description}"></head>'
        f"<body><nav><a>TentHill</a></nav>{markdown.markdown(text)}</body></html>"
    )
    # The address in brief.md is the one of the RU page
    url = ["--url", address + shop["url"]] if lang == "uk" else []
    page.write_text(html.replace("5 кг", "7 кг"), encoding="utf-8")
    out = run("published", "palatki", *url, code=1)
    assert out.count("❌") == 1
    assert "❌ Text\n" in out
    page.write_text(html, encoding="utf-8")
    assert run("published", "palatki", *url) == (
        f"Page: {address}{shop['url']}\n\nRESULT: PASS (palatki, {lang})\n"
    )

    # After all steps: the same keywords and volumes, no file of the other language
    assert in_files() == expected
    assert set(_files(root)) == {
        *("brief.md", "project.toml", "sources/keywords.csv", volumes.name, cleaned.name),
        *(path.relative_to(root).as_posix() for path in (master, report)),
        *(path.relative_to(root).as_posix() for path in (*jsons.values(), *texts.values())),
        *(f"{page.relative_to(root)}/meta/{slug}_meta.json" for slug, page in pages.items()),
    }
