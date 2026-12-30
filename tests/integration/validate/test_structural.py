"""Integration tests for llm_keywords_pipeline.validate.structural module."""

import json
import os
import subprocess
import sys

import pytest

from tests.fixtures.real_data import SLUG, place_category


class TestCheckCategory:
    """Tests for check_category function."""

    def test_nonexistent_category(self):
        """Non-existent category should report missing status."""
        from llm_keywords_pipeline.validate.structural import check_category

        assert check_category("nonexistent-slug-12345") == {
            "slug": "nonexistent-slug-12345",
            "status": "MISSING_JSON",
            "issues": [],
        }

    @pytest.mark.parametrize("lang", ["ru", "uk"])
    def test_good_category_is_ok(self, tmp_path, monkeypatch, lang):
        """A category with keywords and no forbidden pattern has no issues."""
        from llm_keywords_pipeline.validate import structural

        place_category(tmp_path, lang, SLUG)
        monkeypatch.setattr(structural, "CATEGORIES_DIR", tmp_path / "categories")

        assert structural.check_category(SLUG, lang) == {
            "slug": SLUG,
            "status": "OK",
            "type": "L3",
            "kw_count": 7,
            "issues": [],
        }


RULE = '[structure.l2_forbidden]\nkonfety = ["шоколадн.*(конфет|цукерк)"]\n'
TREES = {"ru": "categories", "uk": "uk/categories"}
CLEAN = {"ru": "Леденцы и карамель.", "uk": "Льодяники та карамель."}
FORBIDDEN = {
    "ru": ("Шоколадные\nконфеты в коробках.", "шоколадные конфет"),
    "uk": ("Шоколадні\nцукерки в коробках.", "шоколадні цукерк"),
}


def _category(root, lang, text, keywords=None, slug="konfety"):
    category = root / TREES[lang] / slug
    (category / "data").mkdir(parents=True)
    (category / "content").mkdir()
    (category / "content" / f"{slug}_{lang}.md").write_text(text, encoding="utf-8")
    if keywords is not None:
        path = category / "data" / f"{slug}_clean.json"
        path.write_text(json.dumps({"keywords": keywords}), encoding="utf-8")


def _run(root):
    return subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.validate.structural"],
        env={**os.environ, "LLM_KEYWORDS_PROJECT_ROOT": str(root), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


GROUPS = {"primary": [{"keyword": "карамель"}]}


@pytest.mark.parametrize("keywords", [GROUPS, None], ids=["json", "no-json"])
@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_forbidden_text_is_printed_and_exits_2(tmp_path, lang, keywords):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    text, found = FORBIDDEN[lang]
    _category(tmp_path, lang, f"# Карамель\n\n{text}\n", keywords)

    result = _run(tmp_path)

    assert result.returncode == 2, result.stderr
    assert f"L2 Forbidden in text: '{found}' matches" in result.stdout


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_text_of_a_slug_without_a_rule_passes(tmp_path, lang):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    _category(tmp_path, lang, FORBIDDEN[lang][0], GROUPS, slug="karamel")
    _category(tmp_path, lang, CLEAN[lang], GROUPS)

    result = _run(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("[OK] OK") == 2


def test_rule_of_a_category_that_does_not_exist_is_named(tmp_path):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    _category(tmp_path, "ru", FORBIDDEN["ru"][0], GROUPS, slug="karamel")

    result = _run(tmp_path)

    assert result.returncode == 1, result.stdout + result.stderr
    rule = f"{tmp_path / 'project.toml'}: structure.l2_forbidden.konfety"
    assert result.stdout.splitlines()[-1] == f"⚠️  {rule}: no such category"


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize("where", ["text", "keyword"])
def test_pattern_with_a_capital_letter_works(tmp_path, lang, where):
    (tmp_path / "project.toml").write_text(RULE.replace("ш", "Ш"), encoding="utf-8")
    found = FORBIDDEN[lang][0].replace("\n", " ")
    keywords = {"primary": [{"keyword": found if where == "keyword" else "карамель"}]}
    _category(tmp_path, lang, found if where == "text" else CLEAN[lang], keywords)

    result = _run(tmp_path)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "matches 'Шоколадн" in result.stdout


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ru", "Шоколадная глазурь. Конфеты в коробках."),
        ("uk", "Шоколадна глазур. Цукерки в коробках."),
        ("ru", "## Шоколадная глазурь\nКонфеты в коробках."),
        ("uk", "## Шоколадна глазур\nЦукерки в коробках."),
        ("ru", "- шоколадная глазурь\n- конфеты"),
        ("uk", "- шоколадна глазур\n- цукерки"),
        ("ru", "| Шоколадная глазурь | Конфеты |\n| --- | --- |\n| Конфеты | 1 |"),
        ("uk", "| Шоколадна глазур | Цукерки |\n| --- | --- |\n| Цукерки | 1 |"),
        ("ru", "Шоколадная глазурь | Конфеты\n--- | ---\nКонфеты | 1"),
        ("uk", "Шоколадна глазур | Цукерки\n--- | ---\nЦукерки | 1"),
        ("ru", "Вид | Покрытие\n--- | ---\nЗефир | Шоколадная глазурь\nКонфеты | Сахарная пудра"),
        (
            "ru",
            "| Вид | Покрытие |\n| --- | --- |\n| Зефир | Шоколадная глазурь |\n| Конфеты | Сахарная пудра |",
        ),
        ("uk", "Вид | Покриття\n--- | ---\nЗефір | Шоколадна глазур\nЦукерки | Цукрова пудра"),
        (
            "uk",
            "| Вид | Покриття |\n| --- | --- |\n| Зефір | Шоколадна глазур |\n| Цукерки | Цукрова пудра |",
        ),
        ("ru", "[Карамель](/шоколадные-конфеты)"),
        ("uk", "[Карамель](/шоколадні-цукерки)"),
    ],
)
def test_rule_does_not_match_across_sentences_or_cells_or_in_a_link_url(tmp_path, lang, text):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    _category(tmp_path, lang, f"# Карамель\n\n{text}\n", GROUPS)

    result = _run(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_flat_keywords_list_is_read(tmp_path, lang):
    _category(tmp_path, lang, CLEAN[lang], [{"keyword": "карамель"}, {"keyword": "леденцы"}])

    result = _run(tmp_path)

    assert result.returncode == 0, result.stderr
    assert "| 2     | [OK] OK" in result.stdout


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_yaml_header_is_not_text(tmp_path, lang):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    header = f"---\nslug: konfety\ntags:\n- {FORBIDDEN[lang][0].replace(chr(10), ' ')}\n---\n"
    _category(tmp_path, lang, f"{header}\n# Карамель\n\n{CLEAN[lang]}\n", GROUPS)

    result = _run(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize(
    "table",
    ["| Вид | {} |\n| --- | --- |\n| 1 | 2 |", "| Вид | № |\n| --- | --- |\n| {} | 2 |"]
    + ["Вид | №\n--- | ---\n{} | 2", "| Вид | {} |"],
    ids=["header", "body", "no-outer-bars", "no-delimiter-row"],
)
def test_forbidden_table_cell_is_printed_and_exits_2(tmp_path, lang, table):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    text, found = FORBIDDEN[lang]
    table = table.format(text.replace("\n", " "))
    _category(tmp_path, lang, f"# Карамель\n\n{table}\n\n{CLEAN[lang]}\n", GROUPS)

    result = _run(tmp_path)

    assert result.returncode == 2, result.stdout + result.stderr
    assert f"L2 Forbidden in text: '{found}' matches" in result.stdout


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_forbidden_keyword_exits_2(tmp_path, lang):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    keyword = FORBIDDEN[lang][0].replace("\n", " ").lower()
    _category(tmp_path, lang, CLEAN[lang], {"primary": [{"keyword": keyword}]})

    result = _run(tmp_path)

    assert result.returncode == 2, result.stderr
    assert f"L2 Forbidden: '{keyword}' matches" in result.stdout


@pytest.mark.parametrize("lang", ["ru", "uk"])
@pytest.mark.parametrize("violation", [False, True], ids=["clean-text", "forbidden-text"])
@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ('{"keywords": {"primary": [], "supporting": []}}', "no keywords"),
        ('{"type": "Hub", "keywords": []}', "no keywords"),
        ("{", "Expecting property name"),
    ],
    ids=["cleared", "hub", "broken"],
)
def test_bad_clean_json_is_named_and_the_list_goes_on(tmp_path, lang, violation, body, reason):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    _category(tmp_path, lang, FORBIDDEN[lang][0] if violation else CLEAN[lang], GROUPS)
    _category(tmp_path, lang, CLEAN[lang], GROUPS, slug="zefir")
    path = tmp_path / TREES[lang] / "konfety/data/konfety_clean.json"
    path.write_text(body, encoding="utf-8")

    result = _run(tmp_path)

    assert result.returncode == 2, result.stdout + result.stderr
    [line] = [ln for ln in result.stdout.splitlines() if str(path) in ln]
    assert f"{path}: {reason}" in line
    assert ("L2 Forbidden in text" in result.stdout) is violation
    assert "zefir" in result.stdout
    assert "[OK] OK" in result.stdout


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_category_without_text_and_json_passes(tmp_path, lang):
    (tmp_path / "project.toml").write_text(RULE, encoding="utf-8")
    (tmp_path / TREES[lang] / "konfety").mkdir(parents=True)

    result = _run(tmp_path)

    assert result.returncode == 0, result.stderr
    assert "[?] MISSING_JSON" in result.stdout
