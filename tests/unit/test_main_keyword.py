"""The main keyword is primary[0] for every reader; meta-only keywords stay out of core."""

import copy
import json
import sys

import pytest

from llm_keywords_pipeline.analyze import category
from llm_keywords_pipeline.batch import generate
from llm_keywords_pipeline.core.clean_json import main_keyword
from llm_keywords_pipeline.extract import export_uk_texts
from llm_keywords_pipeline.generate.all_meta import get_primary_keyword
from llm_keywords_pipeline.validate import content
from llm_keywords_pipeline.validate.meta import get_primary_keywords, validate_meta_file

SLUG = "konfety"
WHOLESALE = {
    "keywords": {
        "primary": [
            {"keyword": "конфеты оптом", "volume": 200},
            {"keyword": "шоколадные конфеты", "volume": 900},
        ],
        "secondary": [{"keyword": "купить карамель", "volume": 5000}],
        "supporting": [{"keyword": "цена ириса", "volume": 10}],
        "commercial": [{"keyword": "леденцы", "volume": 7000}],
    }
}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(category, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(category, "SEMANTICS_CSV", None)
    return tmp_path


def write_clean(root, data, lang="ru", name=f"{SLUG}_clean.json"):
    base = root / "uk" / "categories" if lang == "uk" else root / "categories"
    path = base / SLUG / "data" / name
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def run_json(monkeypatch, capsys, module, *args):
    monkeypatch.setattr(sys, "argv", ["prog", *args, "--json"])
    try:
        module.main()
    except SystemExit:
        pass
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_brief_names_primary_0_and_keeps_groups(root, monkeypatch, capsys, lang):
    write_clean(root, WHOLESALE, lang)

    keywords = run_json(monkeypatch, capsys, category, SLUG, "--lang", lang)["keywords"]

    assert keywords["primary"]["keyword"] == "конфеты оптом"
    assert keywords["core_keywords"] == [
        "конфеты оптом",
        "шоколадные конфеты",
        "купить карамель",
        "цена ириса",
    ]
    assert keywords["commercial_keywords"] == ["леденцы"]


def test_meta_only_entry_of_any_group_is_not_core(root):
    data = {
        "keywords": {
            "primary": [{"keyword": "конфеты", "volume": 1}],
            "secondary": [{"keyword": "карамель", "volume": 1, "use_in": "meta_only"}],
        }
    }
    write_clean(root, data)

    keywords = category.analyze_category(SLUG)["keywords"]

    assert keywords["core_keywords"] == ["конфеты"]
    assert keywords["commercial_keywords"] == ["карамель"]


@pytest.mark.parametrize("name", [f"{SLUG}_clean.json", f"{SLUG}.json"])
def test_flat_list_goes_by_volume_and_marker_words(root, name):
    flat = [
        {"keyword": "купить карамель", "volume": 10},
        {"keyword": "ирис", "volume": 20, "use_in": "meta_only"},
        {"keyword": "шоколадные конфеты", "volume": 900},
    ]
    write_clean(root, {"keywords": flat}, name=name)

    keywords = category.analyze_category(SLUG)["keywords"]

    assert keywords["primary"]["keyword"] == "шоколадные конфеты"
    assert keywords["core_keywords"] == ["шоколадные конфеты"]
    assert keywords["commercial_keywords"] == ["купить карамель", "ирис"]


def test_csv_rows_go_by_volume(root, monkeypatch):
    csv_path = root / "structure.csv"
    csv_path.write_text(f"L3: {SLUG},,\nкарамель,,50\nконфеты,,100\n", encoding="utf-8")
    monkeypatch.setattr(category, "SEMANTICS_CSV", csv_path)

    assert category.analyze_category(SLUG)["keywords"]["primary"]["keyword"] == "конфеты"


def test_grouped_raw_json_gives_primary_0(root):
    write_clean(root, WHOLESALE, name=f"{SLUG}.json")

    assert category.analyze_category(SLUG)["keywords"]["primary"]["keyword"] == "конфеты оптом"


def test_a_secondary_volume_above_the_primary_changes_no_reader(root):
    data = {
        "keywords": {
            "primary": [{"keyword": "a", "volume": 10}],
            "secondary": [{"keyword": "b", "volume": 50}],
        }
    }
    write_clean(root, data)

    assert category.analyze_category(SLUG)["keywords"]["primary"]["keyword"] == "a"
    assert get_primary_keyword(data) == "a"
    assert get_primary_keywords(data) == ["a"]


def test_all_meta_takes_the_highest_volume_of_a_flat_list():
    flat = {"keywords": [{"keyword": "a", "volume": 1}, {"keyword": "b", "volume": 2}]}

    assert get_primary_keyword(flat) == "b"


def test_empty_primary_group_has_no_main_keyword(root, monkeypatch, capsys):
    data = copy.deepcopy(WHOLESALE)
    data["keywords"]["primary"] = []
    write_clean(root, data)

    assert main_keyword(data) is None
    assert get_primary_keyword({**data, "name": "Конфеты"}) == "Конфеты"
    monkeypatch.setattr(sys, "argv", ["category", SLUG])
    category.main()
    assert "Primary: not set" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("primary", "expected"),
    [(WHOLESALE["keywords"]["primary"][0], "конфеты оптом"), (None, "konfety")],
)
def test_batch_validates_the_briefs_primary(monkeypatch, tmp_path, primary, expected):
    text = tmp_path / SLUG / "content" / f"{SLUG}_ru.md"
    text.parent.mkdir(parents=True)
    text.write_text("# x\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(generate, "CATEGORIES_DIR", tmp_path)
    monkeypatch.setattr(generate, "update_category_status", lambda *a, **k: None)
    monkeypatch.setattr(
        generate, "run_analyze", lambda slug: (True, {"keywords": {"primary": primary}})
    )
    monkeypatch.setattr(
        generate, "run_validate", lambda slug, kw: seen.append(kw) or (True, {"status": "PASS"})
    )

    assert generate.process_category(SLUG, {}) == "PASS"
    assert seen == [expected]


def test_content_takes_primary_0_and_leaves_meta_only_out_of_coverage(root, monkeypatch, capsys):
    write_clean(root, WHOLESALE)
    text = root / "text.md"
    text.write_text("# Конфеты оптом\n\nКонфеты оптом для магазинов.\n", encoding="utf-8")

    result = run_json(monkeypatch, capsys, content, str(text), "--with-analysis", SLUG)

    assert result["primary_keyword"] == "конфеты оптом"
    core = result["checks"]["coverage"]["core"]
    assert (core["found"], core["total"]) == (1, 4)
    assert "леденцы" not in core["missing_keywords"]


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize(
    ("core", "commercial", "target"),
    [(0, 3, 0), (6, 0, 60), (6, 15, 60), (8, 1, 60), (10, 0, 60), (10, 11, 60), (16, 1, 50)],
)
def test_brief_and_content_show_one_coverage_target(
    root, monkeypatch, capsys, lang, core, commercial, target
):
    groups = {
        "primary": [{"keyword": f"конфеты {n}", "volume": 1} for n in range(core)],
        "commercial": [{"keyword": f"купить {n}", "volume": 1} for n in range(commercial)],
    }
    write_clean(root, {"keywords": groups}, lang)
    text = root / "text.md"
    text.write_text("# Конфеты\n", encoding="utf-8")

    monkeypatch.setattr(sys, "argv", ["category", SLUG, "--lang", lang])
    category.main()
    assert f"Coverage Target: {target}%\n" in capsys.readouterr().out

    args = ["content", str(text), "конфеты", "--with-analysis", SLUG, "--lang", lang]
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as exc:
        content.main()
    assert exc.value.code == 2  # the one-line text has no intro
    assert f" target={target}%\n" in capsys.readouterr().out


def test_content_without_a_main_keyword_asks_for_one(root, monkeypatch, capsys):
    write_clean(root, {"keywords": {"primary": [], "supporting": [{"keyword": "ирис"}]}})
    text = root / "text.md"
    text.write_text("# Ирис\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["content", str(text), "--with-analysis", SLUG])

    with pytest.raises(SystemExit) as exc:
        content.main()

    out = capsys.readouterr().out
    assert exc.value.code == 2
    assert "missing primary keyword" in out
    assert "Could not load analysis" not in out


META_WITH_SECOND = {
    "h1": "Конфеты оптом",
    "meta": {
        "title": "Шоколадные конфеты для магазинов и кафе",
        "description": "Шоколадные конфеты для магазинов и кафе.",
    },
}


def _meta_checks(tmp_path, meta, keywords=None):
    meta_file = tmp_path / "meta.json"
    meta_file.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    result = validate_meta_file(str(meta_file), keywords and str(keywords))
    return [
        result[part]["checks"]["primary_keyword"]["passed"] for part in ("title", "description")
    ]


def test_meta_requires_primary_0_not_another_primary_key(root):
    assert _meta_checks(root, META_WITH_SECOND, write_clean(root, WHOLESALE)) == [False, False]


def test_meta_own_keyword_list_requires_its_first(tmp_path):
    own = {"keywords_in_content": {"primary": ["конфеты оптом", "шоколадные конфеты"]}}

    assert _meta_checks(tmp_path, {**META_WITH_SECOND, **own}) == [False, False]


def test_meta_category_title_does_not_replace_primary_0(root):
    clean = write_clean(root, {**WHOLESALE, "category_title": "Шоколадные конфеты"})

    assert _meta_checks(root, META_WITH_SECOND, clean) == [False, False]


@pytest.mark.parametrize(
    ("keywords", "expected"),
    [
        (WHOLESALE["keywords"], "конфеты оптом"),
        ([{"keyword": "a", "volume": 1}, {"keyword": "b", "volume": 2}], "b"),
        ({"primary": [], "supporting": [{"keyword": "a", "volume": 1}]}, ""),
    ],
)
def test_uk_export_main_keyword(tmp_path, monkeypatch, keywords, expected):
    clean = write_clean(tmp_path, {"keywords": keywords}, "uk")
    base = clean.parents[1]
    for rel, body in ((f"meta/{SLUG}_meta.json", "{}"), (f"content/{SLUG}_uk.md", "# x\n")):
        (base / rel).parent.mkdir()
        (base / rel).write_text(body, encoding="utf-8")
    monkeypatch.setattr(export_uk_texts, "UK_CATEGORIES_DIR", tmp_path / "uk" / "categories")

    [row] = export_uk_texts.build_rows([SLUG])

    assert row["main_keyword"] == expected
