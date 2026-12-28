"""Meta written by generate.all_meta passes validate.meta for the same _clean.json (RU and UK)."""

import json
from pathlib import Path

import pytest

from llm_keywords_pipeline.generate import all_meta
from llm_keywords_pipeline.sync.semantics import sync_category
from llm_keywords_pipeline.validate.meta import validate_meta_file

FIXTURES = Path(__file__).parents[1] / "fixtures"
FIXTURE = {
    "ru": FIXTURES / "sample_clean.json",
    "uk": FIXTURES / "uk" / "aktivnaya-pena_clean.json",
}
LONG_KEY = {
    "ru": "подарочные наборы шоколадных конфет для сотрудников",
    "uk": "подарункові набори шоколадних цукерок для працівників",
}
SLUG = "marmelad"

both_languages = pytest.mark.parametrize("lang", ["ru", "uk"])


@pytest.fixture
def root(data_root, monkeypatch):
    monkeypatch.setattr(all_meta, "PROJECT_ROOT", data_root)
    return data_root


def generate(lang: str, data: dict, slug: str = SLUG) -> dict:
    return (all_meta.generate_meta_ru if lang == "ru" else all_meta.generate_meta_uk)(slug, data)


def clean(keyword: str, name: str = SLUG) -> dict:
    return {"name": name, "keywords": {"primary": [{"keyword": keyword, "volume": 10}]}}


def write_config(root: Path, lang: str, template: str) -> None:
    (root / "project.toml").write_text(
        f'[project]\nbrand = "Genesis"\n[meta]\ndescription_template = {{ {lang} = "{template}" }}\n',
        encoding="utf-8",
    )


def write_brand(root: Path, brand: str) -> None:
    (root / "project.toml").write_text(f'[project]\nbrand = "{brand}"\n', encoding="utf-8")


def validate(root: Path, meta: dict, data: dict) -> dict:
    meta_path, clean_path = root / "meta.json", root / "clean.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    clean_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return validate_meta_file(str(meta_path), str(clean_path))


@both_languages
@pytest.mark.parametrize("brand", ["", "Genesis"])
def test_fixture_meta_passes(root, lang, brand):
    write_brand(root, brand)
    data = json.loads(FIXTURE[lang].read_text(encoding="utf-8"))

    result = validate(root, generate(lang, data), data)

    assert result["overall"] == "PASS", result


@both_languages
def test_long_key_stays_whole_and_passes(root, lang):
    write_brand(root, "Genesis")
    data = clean(LONG_KEY[lang])

    meta = generate(lang, data)

    assert LONG_KEY[lang] in meta["meta"]["title"].lower()
    result = validate(root, meta, data)
    assert result["overall"] == "PASS", result


@pytest.mark.parametrize(
    ("lang", "full", "short"),
    [("ru", " — купить, цены", " — купить"), ("uk", " — купити, ціни", " — купити")],
)
def test_title_drops_the_tail_then_the_brand_never_the_key(root, lang, full, short):
    write_brand(root, "Genesis")
    brand = " | Genesis"
    expected = {
        35: full + brand,
        36: short + brand,
        41: short + brand,
        42: brand,
        50: brand,
        51: "",
        61: "",
    }

    for length, ending in expected.items():
        key = "К" + "а" * (length - 1)
        assert generate(lang, clean(key))["meta"]["title"] == key + ending


@pytest.mark.parametrize(
    ("lang", "title"),
    [("ru", "Ключ — купить, цены и наличие"), ("uk", "Ключ — купити, ціни та наявність")],
)
def test_short_title_gets_the_longer_tail(root, lang, title):
    assert generate(lang, clean("ключ"))["meta"]["title"] == title


@both_languages
def test_synced_category_is_named_by_its_main_keyword(root, lang):
    write_config(root, lang, "{name}, {brand}")
    rows = [{"keyword": "мармелад", "volume": 10, "type": "keyword", "use_in": ""}]
    data = sync_category(SLUG, rows, root / "categories")["data"]
    assert data["name"] == SLUG
    keywords = data["keywords"]
    keywords["primary"] = keywords.pop("supporting")  # the clustering step

    assert generate(lang, data)["meta"]["description"] == "Мармелад, Genesis"


@both_languages
def test_own_category_name_is_kept(root, lang):
    write_config(root, lang, "{name}, {brand}")

    description = generate(lang, clean("мармелад", name="сладости"))["meta"]["description"]

    assert description == "Сладости, Genesis"


@both_languages
@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{keyword} оптом от {brand}. {types}.", "Мармелад оптом от Genesis."),
        ("{keyword} от {brand}. {types}. Опт.", "Мармелад от Genesis. Опт."),
        ("{keyword} от {brand}: {types}. Опт.", "Мармелад от Genesis. Опт."),
    ],
)
def test_empty_types_leave_no_stray_punctuation(root, lang, template, expected):
    write_config(root, lang, template)

    assert generate(lang, clean("мармелад"))["meta"]["description"] == expected
