"""Meta written by generate.all_meta passes validate.meta for the same _clean.json (RU and UK)."""

import json
import re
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
        f'[project]\nbrand = "SweetCo"\n[meta]\ndescription_template = {{ {lang} = "{template}" }}\n',
        encoding="utf-8",
    )


def write_brand(root: Path, brand: str) -> None:
    (root / "project.toml").write_text(f'[project]\nbrand = "{brand}"\n', encoding="utf-8")


def write_tails(root: Path, brand: str, tails: dict[str, str]) -> None:
    pairs = ", ".join(f'{lang} = "{tail}"' for lang, tail in tails.items())
    (root / "project.toml").write_text(
        f'[project]\nbrand = "{brand}"\n[meta]\ntitle_tail = {{ {pairs} }}\n', encoding="utf-8"
    )


def validate(root: Path, meta: dict, data: dict) -> dict:
    meta_path, clean_path = root / "meta.json", root / "clean.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    clean_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return validate_meta_file(str(meta_path), str(clean_path))


@both_languages
@pytest.mark.parametrize("brand", ["", "SweetCo"])
def test_fixture_meta_passes(root, lang, brand):
    write_brand(root, brand)
    data = json.loads(FIXTURE[lang].read_text(encoding="utf-8"))

    result = validate(root, generate(lang, data), data)

    assert result["overall"] == "PASS", result


@both_languages
def test_long_key_stays_whole_and_passes(root, lang):
    write_brand(root, "SweetCo")
    data = clean(LONG_KEY[lang])

    meta = generate(lang, data)

    assert LONG_KEY[lang] in meta["meta"]["title"].lower()
    result = validate(root, meta, data)
    assert result["overall"] == "PASS", result


@pytest.mark.parametrize(
    ("lang", "tail"),
    [("ru", " — купить"), ("uk", " — купити")],
)
def test_title_drops_the_tail_then_the_brand_never_the_key(root, lang, tail):
    write_brand(root, "SweetCo")
    brand = " | SweetCo"
    expected = {
        11: tail + brand,
        41: tail + brand,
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
    [
        ("ru", "Ключ — купить, виды и характеристики"),
        ("uk", "Ключ — купити, види та характеристики"),
    ],
)
def test_short_title_gets_the_longer_tail(root, lang, title):
    assert generate(lang, clean("ключ"))["meta"]["title"] == title


@both_languages
@pytest.mark.parametrize("brand", ["", "SweetCo"])
@pytest.mark.parametrize("types", [[], ["молочный", "горький"]])
def test_default_draft_promises_no_prices_or_availability(root, lang, brand, types):
    write_brand(root, brand)

    for length in range(1, 161):
        meta = generate(lang, clean("к" * length) | {"entities": types})["meta"]
        text = f"{meta['title']} {meta['description']}".lower()
        assert not re.search("цен|цін|налич|наявн", text), text


SHOPS = {
    "retail": ("SweetCo", {"ru": "купить в розницу", "uk": "купити вроздріб"}),
    "wholesale": ("BulkSweetCo", {"ru": "купить оптом от ящика", "uk": "купити оптом від ящика"}),
}


@both_languages
@pytest.mark.parametrize("shop", SHOPS)
@pytest.mark.parametrize("length", ["short", "usual", "long"])
def test_draft_of_a_shop_with_its_own_ending_passes(root, lang, shop, length):
    brand, tails = SHOPS[shop]
    write_tails(root, brand, tails)
    usual = {"ru": "шоколадные конфеты", "uk": "шоколадні цукерки"}
    data = clean({"short": "чай", "usual": usual[lang], "long": LONG_KEY[lang]}[length])

    meta = generate(lang, data)

    assert (tails[lang] in meta["meta"]["title"]) == (length != "long")
    result = validate(root, meta, data)
    assert result["overall"] == "PASS", result


@pytest.mark.parametrize("unset", [{}, {"uk": ""}])
def test_language_without_its_own_ending_takes_the_default(root, unset):
    write_tails(root, "SweetCo", {"ru": "купить оптом"} | unset)
    data = clean("шоколадный набор")

    assert generate("ru", data)["meta"]["title"] == "Шоколадный набор — купить оптом | SweetCo"
    assert generate("uk", data)["meta"]["title"] == "Шоколадный набор — купити | SweetCo"


@pytest.mark.parametrize(
    ("key", "title"),
    [
        ("шоколадные конфеты с орехами", "Шоколадные конфеты с орехами — купить"),
        ("мармелад", "Мармелад — купить, виды и характеристики"),
    ],
)
def test_own_ending_over_the_limit_gives_way_to_the_default(root, key, title):
    write_tails(root, "", {"ru": "купить оптом и в розницу с доставкой по всей Украине"})
    data = clean(key)

    meta = generate("ru", data)

    assert meta["meta"]["title"] == title
    result = validate(root, meta, data)
    assert result["overall"] == "PASS", result


@both_languages
def test_synced_category_is_named_by_its_main_keyword(root, lang):
    write_config(root, lang, "{name}, {brand}")
    rows = [{"keyword": "мармелад", "volume": 10, "type": "keyword", "use_in": ""}]
    data = sync_category(SLUG, rows, root / "categories")["data"]
    assert data["name"] == SLUG
    keywords = data["keywords"]
    keywords["primary"] = keywords.pop("supporting")  # the clustering step

    assert generate(lang, data)["meta"]["description"] == "Мармелад, SweetCo"


@both_languages
def test_own_category_name_is_kept(root, lang):
    write_config(root, lang, "{name}, {brand}")

    description = generate(lang, clean("мармелад", name="сладости"))["meta"]["description"]

    assert description == "Сладости, SweetCo"


@both_languages
@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{keyword} оптом от {brand}. {types}.", "Мармелад оптом от SweetCo."),
        ("{keyword} от {brand}. {types}. Опт.", "Мармелад от SweetCo. Опт."),
        ("{keyword} от {brand}: {types}. Опт.", "Мармелад от SweetCo. Опт."),
    ],
)
def test_empty_types_leave_no_stray_punctuation(root, lang, template, expected):
    write_config(root, lang, template)

    assert generate(lang, clean("мармелад"))["meta"]["description"] == expected


@pytest.mark.parametrize(
    ("lang", "key", "name", "h1"),
    [
        ("ru", "полировальная паста", "Полировальные пасты", "Полировальные пасты"),
        ("uk", "полірувальна паста", "Полірувальні пасти", "Полірувальні пасти"),
        # the name does not hold the main keyword
        ("ru", "полировальная паста", "Автохимия", "Полировальная паста"),
        ("uk", "полірувальна паста", "Автохімія", "Полірувальна паста"),
        # no name of its own
        ("ru", "мармелад", SLUG, "Мармелад"),
        ("uk", "мармелад", "", "Мармелад"),
    ],
)
def test_h1_is_the_category_name_that_holds_the_main_keyword(root, lang, key, name, h1):
    data = clean(key, name=name)

    meta = generate(lang, data)

    assert meta["h1"] == h1
    result = validate(root, meta, data)
    assert result["overall"] == "PASS", result


def test_example_meta_section_without_a_brand_gives_a_whole_sentence(root):
    example = (Path(__file__).parents[2] / "project.toml.example").read_text(encoding="utf-8")
    section = example[example.index("[meta]\n") : example.index("[slugs.ru]")]
    (root / "project.toml").write_text(section, encoding="utf-8")
    data = json.loads(FIXTURE["uk"].read_text(encoding="utf-8"))

    meta = generate("uk", data)

    assert meta["meta"]["title"] == "Активна піна — купити оптом, види та характеристики"
    assert meta["meta"]["description"] == (
        "Активна піна оптом і вроздріб. Порівняйте види, склад і фасування в каталозі "
        "та оберіть солодощі для магазину, свята чи подарунка."
    )
    result = validate(root, meta, data)
    assert result["overall"] == "PASS", result
