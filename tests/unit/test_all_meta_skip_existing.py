"""all_meta must never overwrite an existing meta file without --force (audit B4)."""

import json

import pytest

from llm_keywords_pipeline.generate import all_meta
from tests.conftest import ULTIMATE_PROJECT_TOML

SLUG = "test-cat"


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setattr(all_meta, "PROJECT_ROOT", tmp_path)
    cat = tmp_path / "categories" / SLUG
    (cat / "data").mkdir(parents=True)
    (cat / "meta").mkdir()
    clean = {"name": "тест", "keywords": [{"keyword": "тест ключ"}], "entities": []}
    (cat / "data" / f"{SLUG}_clean.json").write_text(
        json.dumps(clean, ensure_ascii=False), encoding="utf-8"
    )
    meta_file = cat / "meta" / f"{SLUG}_meta.json"
    # LLM-written meta: no types/volumes/keywords_in_content fields
    meta_file.write_text(
        '{"slug": "test-cat", "meta": {"title": "РУЧНОЙ title", "description": "x"}}',
        encoding="utf-8",
    )
    return meta_file


@pytest.fixture
def ultimate_tree(tree):
    """Data root of `tree` with the car-care project.toml (brands skipped as types)."""
    (tree.parents[3] / "project.toml").write_bytes(ULTIMATE_PROJECT_TOML.read_bytes())
    return tree


def test_existing_meta_untouched_without_force(tree):
    before = tree.read_bytes()
    generated, _, preserved = all_meta.process_categories(lang="ru")
    assert tree.read_bytes() == before
    assert (generated, preserved) == (0, 1)


def test_existing_meta_regenerated_with_force(tree):
    generated, _, _ = all_meta.process_categories(lang="ru", force=True)
    assert generated == 1
    meta = json.loads(tree.read_text(encoding="utf-8"))
    assert meta["meta"]["title"] == "Тест ключ — купить, виды и характеристики"
    assert "производител" not in meta["meta"]["description"]
    assert "Опт" not in meta["meta"]["description"]


@pytest.mark.parametrize(
    ("lang", "title"),
    [
        ("ru", "Тест ключ — купить, виды и характеристики | SweetCo"),
        ("uk", "Тест ключ — купити, види та характеристики | SweetCo"),
    ],
)
def test_brand_suffix_from_project_toml(tree, lang, title):
    root = tree.parents[3]
    (root / "project.toml").write_text('[project]\nbrand = "SweetCo"\n', encoding="utf-8")
    generator = all_meta.generate_meta_ru if lang == "ru" else all_meta.generate_meta_uk

    meta = generator(SLUG, {"name": "тест", "keywords": [{"keyword": "тест ключ"}]})

    assert meta["meta"]["title"] == title
    assert "Ultimate" not in meta["meta"]["description"]


def test_missing_meta_generated_without_force(tree):
    tree.unlink()
    generated, _, _ = all_meta.process_categories(lang="ru")
    assert generated == 1
    assert tree.exists()


def test_types_read_from_entity_dictionary(ultimate_tree):
    data = {"entity_dictionary": {"types": ["pad", "compound"], "brands": ["Koch polish"]}}
    assert all_meta.get_types_from_entities(data) == ["pad", "compound"]


def test_types_fall_back_to_old_entities_list(ultimate_tree):
    assert all_meta.get_types_from_entities({"entities": ["pad", "Rupes pad"]}) == ["pad"]


def test_types_skip_no_brand_without_config(tree):
    data = {"entity_dictionary": {"types": ["pad", "Koch polish"]}}
    assert all_meta.get_types_from_entities(data) == ["pad", "Koch polish"]


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_short_description_gets_neutral_filler(tree, lang):
    generator = all_meta.generate_meta_ru if lang == "ru" else all_meta.generate_meta_uk

    description = generator(SLUG, {"name": "тест", "keywords": [{"keyword": "тест ключ"}]})["meta"][
        "description"
    ]

    assert description.startswith("Тест ключ. ")
    assert 100 <= len(description) <= 160


def test_long_description_gets_no_filler(tree):
    types = ["тип " + "а" * 50, "тип " + "б" * 50]

    description = all_meta.build_description("ru", "Тест ключ", "Тест", types)

    assert description == f"Тест ключ. {types[0].capitalize()}, {types[1]}."


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_description_template_from_project_toml(tree, lang):
    root = tree.parents[3]
    (root / "project.toml").write_text(
        '[project]\nbrand = "SweetCo"\n\n[meta]\n'
        f'description_template = {{ {lang} = "{{keyword}} оптом від {{brand}}. {{types}}." }}\n',
        encoding="utf-8",
    )
    generator = all_meta.generate_meta_ru if lang == "ru" else all_meta.generate_meta_uk
    data = {"name": "тест", "keywords": [{"keyword": "тест ключ"}], "entities": ["pad"]}

    meta = generator(SLUG, data)

    assert meta["meta"]["description"] == "Тест ключ оптом від SweetCo. Pad."


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("existing", [None, "{}"])
def test_category_without_a_main_keyword_is_named_and_not_written(
    tmp_path, monkeypatch, capsys, lang, force, existing
):
    monkeypatch.setattr(all_meta, "PROJECT_ROOT", tmp_path)
    base = tmp_path / ("categories" if lang == "ru" else "uk/categories")
    entry = {"keyword": "тест ключ", "volume": 10}
    for slug, group in (("grouped", "primary"), ("pusta", "supporting")):
        path = base / slug / "data" / f"{slug}_clean.json"
        path.parent.mkdir(parents=True)
        groups = {"primary": [], group: [entry]}
        path.write_text(json.dumps({"name": "Тест", "keywords": groups}), encoding="utf-8")
    meta_file = base / "pusta" / "meta" / "pusta_meta.json"
    if existing:
        meta_file.parent.mkdir()
        meta_file.write_text(existing, encoding="utf-8")

    counts = all_meta.process_categories(lang=lang, force=force)

    assert (meta_file.read_text(encoding="utf-8") if meta_file.exists() else None) == existing
    assert counts == (1, 1, 0)
    [line] = [ln for ln in capsys.readouterr().out.splitlines() if "no main keyword" in ln]
    assert line.endswith(": pusta")


def _uk_clean(root, slug, keyword):
    path = root / "uk" / "categories" / slug / "data" / f"{slug}_clean.json"
    path.parent.mkdir(parents=True)
    data = {"name": "Набори", "keywords": {"primary": [{"keyword": keyword}]}}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.parametrize("encoding", ["utf-8", "cp1251"])
def test_broken_clean_json_is_the_only_reason_and_the_others_are_written(
    tmp_path, monkeypatch, capsys, encoding
):
    monkeypatch.setattr(all_meta, "PROJECT_ROOT", tmp_path)
    _uk_clean(tmp_path, "good", "набори цукерок")
    broken = _uk_clean(tmp_path, "aaa", "набори")
    broken.write_text('{"name": "Набори"', encoding=encoding)

    with pytest.raises(SystemExit) as exc:
        all_meta.process_categories(lang="uk")

    assert str(exc.value.code).startswith(f"❌ No meta: {broken}: ")
    assert "\n" not in str(exc.value.code)
    out = capsys.readouterr().out
    assert "aaa" not in out
    assert "good: Generated" in out


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize(
    ("keyword", "meta", "warnings"),
    [
        ("набори цукерок", "", []),
        (
            "подарункові набори шоколадних цукерок гурт",
            'title_tail = { uk = "купити оптом для магазину" }',
            [
                "title: no room for the ending «купити оптом для магазину»: "
                "Подарункові набори шоколадних цукерок гурт — купити"
            ],
        ),
        (
            "набори " + "а" * 63,
            "",
            ["title: 70 chars, the limits are 30-60: Набори " + "а" * 63],
        ),
        (
            "набори цукерок",
            'description_template = { uk = "{keyword} оптом." }',
            ["description: 21 chars, the limits are 100-160"],
        ),
        (
            "набори цукерок",
            f'description_template = {{ uk = "{{keyword}} {"а" * 160}" }}',
            ["«Набори цукерок»: description cut from 175 chars"],
        ),
        (
            "набори цукерок",
            f'description_template = {{ uk = "{{keyword}} {"а" * 142}..." }}',
            [],
        ),
    ],
    ids=[
        "fits",
        "own ending replaced",
        "long title",
        "short description",
        "cut description",
        "160 chars with dots",
    ],
)
def test_meta_that_does_not_fit_is_named(
    tmp_path, monkeypatch, capsys, keyword, meta, warnings, dry_run
):
    monkeypatch.setattr(all_meta, "PROJECT_ROOT", tmp_path)
    (tmp_path / "project.toml").write_text(f"[meta]\n{meta}\n", encoding="utf-8")
    _uk_clean(tmp_path, "nabory", keyword)

    all_meta.process_categories(lang="uk", dry_run=dry_run)

    lines = capsys.readouterr().out.splitlines()
    assert [line.strip().removeprefix("⚠️ ") for line in lines if "⚠️" in line] == warnings
