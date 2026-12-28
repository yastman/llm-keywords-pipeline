import json

import pytest

from llm_keywords_pipeline.analyze import category
from llm_keywords_pipeline.generate import all_meta
from llm_keywords_pipeline.validate.meta import find_all_meta_files, validate_meta_file
from tests.helpers.file_builders import CategoryBuilder

SLUG = "test-category-integration"
KEYWORD = {"ru": "тестовый товар", "uk": "тестовий товар"}


@pytest.mark.parametrize(("lang", "base"), [("ru", "categories"), ("uk", "uk/categories")])
def test_category_builder_creates_structure(tmp_path, monkeypatch, lang, base):
    """The built category has the shape the package itself writes and reads."""
    h1 = KEYWORD[lang].capitalize()
    cat_dir = (
        CategoryBuilder()
        .with_slug(SLUG)
        .with_lang(lang)
        .with_meta(title=f"{h1} 1", description=f"{h1} 2", h1=h1)
        .with_keywords([{"keyword": KEYWORD[lang], "volume": 10}])
        .with_content(f"# {h1}")
        .build(tmp_path)
    )

    assert cat_dir == tmp_path / base / SLUG
    assert (
        (cat_dir / "content" / f"{SLUG}_{lang}.md")
        .read_text(encoding="utf-8")
        .endswith(f"---\n\n# {h1}")
    )

    # Read: the validator and the brief find the files and every value
    [(meta_path, clean_path)] = find_all_meta_files(str(tmp_path))
    result = validate_meta_file(meta_path, clean_path)
    assert (result["lang"], result["errors"]) == (lang, [])
    assert (result["title"]["value"], result["description"]["value"], result["h1"]["value"]) == (
        f"{h1} 1",
        f"{h1} 2",
        h1,
    )
    monkeypatch.setattr(category, "PROJECT_ROOT", tmp_path)
    keywords = category.analyze_category(SLUG, lang=lang)["keywords"]
    assert keywords["core_keywords"] == [KEYWORD[lang]]

    # Write: generate.all_meta gives the same keys
    monkeypatch.setattr(all_meta, "PROJECT_ROOT", tmp_path)
    with open(meta_path, encoding="utf-8") as f:
        built = json.load(f)
    assert all_meta.process_categories(lang=lang, force=True) == (1, 0, 0)  # rewritten
    with open(meta_path, encoding="utf-8") as f:
        written = json.load(f)
    assert set(built) == set(written) - {"status", "updated_at"}
    assert set(built["meta"]) == set(written["meta"])
    assert built["language"] == written["language"] == lang
