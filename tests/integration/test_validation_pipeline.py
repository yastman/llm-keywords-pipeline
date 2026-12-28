# tests/integration/test_validation_pipeline.py
"""Integration tests for the full validation pipeline on the RU and UK fixtures."""

import json

import pytest

from llm_keywords_pipeline.analyze import category
from llm_keywords_pipeline.core.clean_json import keyword_entries
from llm_keywords_pipeline.core.text import extract_h1
from llm_keywords_pipeline.validate import content, meta
from llm_keywords_pipeline.validate.content import validate_content
from llm_keywords_pipeline.validate.density import analyze_text
from llm_keywords_pipeline.validate.meta import validate_meta_file
from tests.fixtures.real_data import SLUG, fixture_file, place_category

MAIN_KEYWORD = {"ru": "активная пена", "uk": "активна піна"}
MISSING = {
    "ru": {"core": "пена для мойки двигателя", "commercial": "активная пена цена"},
    "uk": {"core": "піна для миття двигуна", "commercial": "активна піна ціна"},
}
# Without this keyword core coverage is 3 of 5, below the target
KEYWORD_GONE = {"ru": ("еногенератор", "рибор"), "uk": ("іногенератор", "рилад")}
H1_WITHOUT_KEYWORD = {
    "ru": ("# Активная пена", "# Густая пена"),
    "uk": ("# Активна піна", "# Густа піна"),
}


def _read(path):
    return path.read_text(encoding="utf-8")


def _replace(path, old, new):
    text = _read(path)
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def _split(lang):
    """Core and commercial keywords of the fixture _clean.json."""
    groups = json.loads(_read(fixture_file(lang, SLUG, "clean")))["keywords"]
    core = [k["keyword"] for g in ("primary", "secondary", "supporting") for k in groups[g]]
    return core, [k["keyword"] for k in groups["commercial"]]


@pytest.fixture
def run(data_root, monkeypatch, capsys):
    """Run a validator's main() with --json; return its exit code and result."""
    monkeypatch.setattr(category, "PROJECT_ROOT", data_root)
    monkeypatch.setattr(category, "SEMANTICS_CSV", None)

    def _run(module, *argv):
        monkeypatch.setattr("sys.argv", ["prog", *map(str, argv), "--json"])
        with pytest.raises(SystemExit) as exc:
            module.main()
        return exc.value.code, json.loads(capsys.readouterr().out)

    return _run


class TestFullValidationPipeline:
    """The commands of the workflow, with the keyword source, on one category."""

    @staticmethod
    def _content(run, files, lang):
        return run(content, files["content"], "--with-analysis", SLUG, "--lang", lang)

    @staticmethod
    def _meta(run, files, lang):
        return run(meta, files["meta"], "--keywords", files["clean"], "--lang", lang)

    def _check_good_category(self, run, root, lang):
        files = place_category(root, lang, SLUG)

        code, result = self._meta(run, files, lang)
        assert (code, result["overall"], result["errors"]) == (0, "PASS", [])
        assert result["title"]["checks"]["primary_keyword"]["message"] == (
            f"Found: {MAIN_KEYWORD[lang]}"
        )
        assert result["h1"]["validation"]["form"] == "exact"

        code, result = self._content(run, files, lang)
        assert code == 0
        assert result["summary"] == {"overall": "PASS", "blockers": [], "warnings": []}
        assert result["primary_keyword"] == MAIN_KEYWORD[lang]
        coverage = result["checks"]["coverage"]
        assert coverage["overall"] == "PASS"
        assert coverage["core"] == {
            "total": 5,
            "found": 4,
            "coverage_percent": 80.0,
            "target": 70,
            "passed": True,
            "missing_keywords": [MISSING[lang]["core"]],
        }
        commercial = coverage["commercial"]
        assert (commercial["found"], commercial["total"]) == (1, 2)
        assert commercial["coverage_percent"] == 50.0
        assert commercial["missing_keywords"] == [MISSING[lang]["commercial"]]

        density = analyze_text(_read(files["content"]), lang=lang)
        assert (density["total_words"], density["spam_detected"]) == (257, False)

    def test_full_ru_validation_pipeline(self, run, data_root):
        """RU category: every step passes with the expected coverage."""
        self._check_good_category(run, data_root, "ru")

    def test_full_uk_validation_pipeline(self, run, data_root):
        """UK category: every step passes with the expected coverage."""
        self._check_good_category(run, data_root, "uk")

    @pytest.mark.parametrize("lang", ["ru", "uk"])
    def test_coverage_below_the_target_warns(self, run, data_root, lang):
        files = place_category(data_root, lang, SLUG)
        _replace(files["content"], *KEYWORD_GONE[lang])

        code, result = self._content(run, files, lang)

        assert code == 1
        assert result["summary"] == {"overall": "WARNING", "blockers": [], "warnings": ["coverage"]}
        coverage = result["checks"]["coverage"]
        assert coverage["overall"] == "WARNING"
        core = coverage["core"]
        assert (core["found"], core["total"], core["coverage_percent"]) == (3, 5, 60.0)
        assert core["passed"] is False

    @pytest.mark.parametrize("lang", ["ru", "uk"])
    def test_main_keyword_missing_from_h1_fails(self, run, data_root, lang):
        files = place_category(data_root, lang, SLUG)
        _replace(files["content"], *H1_WITHOUT_KEYWORD[lang])

        code, result = self._content(run, files, lang)

        assert code == 2
        assert result["summary"] == {
            "overall": "FAIL",
            "blockers": ["primary_keyword"],
            "warnings": [],
        }

    @pytest.mark.parametrize("lang", ["ru", "uk"])
    @pytest.mark.parametrize(
        ("suffix", "verdict", "code"), [(" x" * 15, "WARNING", 1), (": x", "FAIL", 2)]
    )
    def test_broken_title_changes_the_meta_verdict(
        self, run, data_root, lang, suffix, verdict, code
    ):
        files = place_category(data_root, lang, SLUG)
        title = json.loads(_read(files["meta"]))["meta"]["title"]
        _replace(files["meta"], f'"{title}"', f'"{title}{suffix}"')

        result = self._meta(run, files, lang)

        assert (result[0], result[1]["overall"]) == (code, verdict)
        assert result[1]["title"]["overall"] == verdict
        assert result[1]["description"]["overall"] == "PASS"


class TestCrossValidation:
    """Test validation consistency across components."""

    def test_meta_content_h1_consistency(self):
        """The fixtures of one category carry one H1."""
        meta_h1 = json.loads(_read(fixture_file("ru", SLUG, "meta")))["h1"]

        assert meta_h1 == "Активная пена для бесконтактной мойки"
        assert extract_h1(_read(fixture_file("ru", SLUG, "content"))) == meta_h1

    def test_keywords_in_content(self):
        """The keywords of _clean.json the text holds verbatim, main keyword first."""
        text = _read(fixture_file("ru", SLUG, "content")).lower()
        entries = keyword_entries(json.loads(_read(fixture_file("ru", SLUG, "clean"))))

        assert [k["keyword"] for k in entries if k["keyword"] in text] == [
            "активная пена",
            "пена для бесконтактной мойки",
            "концентрат для мойки",
            "пеногенератор",
            "купить активную пену",
        ]


class TestValidationModes:
    """One text with core coverage below the target, in both modes."""

    @staticmethod
    def _validate(tmp_path, mode):
        text = tmp_path / "text.md"
        text.write_text(_read(fixture_file("ru", SLUG, "content")), encoding="utf-8")
        _replace(text, *KEYWORD_GONE["ru"])
        core, commercial = _split("ru")
        return validate_content(
            str(text),
            primary_keyword="активная пена",
            core_keywords=core,
            commercial_keywords=commercial,
            mode=mode,
            lang="ru",
        )

    def test_seo_mode_returns_expected_structure(self, tmp_path):
        """SEO mode reports the coverage figures but does not count them."""
        result = self._validate(tmp_path, "seo")

        assert result["summary"] == {"overall": "PASS", "blockers": [], "warnings": []}
        checks = result["checks"]
        assert checks["structure"]["overall"] == "PASS"
        assert checks["primary_keyword"]["overall"] == "PASS"
        assert checks["coverage"]["overall"] == "INFO"
        assert checks["coverage"]["core"]["coverage_percent"] == 60.0
        assert checks["quality"]["overall"] == "SKIPPED"

    def test_quality_mode_returns_expected_structure(self, tmp_path):
        """Quality mode warns about the same coverage and measures the text."""
        result = self._validate(tmp_path, "quality")

        assert result["summary"] == {"overall": "WARNING", "blockers": [], "warnings": ["coverage"]}
        checks = result["checks"]
        assert checks["coverage"]["overall"] == "WARNING"
        assert checks["coverage"]["core"]["coverage_percent"] == 60.0
        assert checks["quality"]["overall"] == "PASS"


class TestLanguageSupport:
    """Test RU/UK language switching."""

    def test_meta_validation_respects_lang_parameter(self):
        """The lang argument wins over the "language" key of the meta file."""
        path = str(fixture_file("uk", SLUG, "meta"))
        clean = str(fixture_file("uk", SLUG, "clean"))

        for lang in ("uk", "ru"):
            result = validate_meta_file(path, clean, lang=lang)
            assert (result["lang"], result["overall"]) == (lang, "PASS")

    def test_content_validation_respects_lang_parameter(self):
        """UK text: PASS as uk; as ru its stopwords are unknown and the water is too low."""
        core, commercial = _split("uk")

        def validate(lang):
            return validate_content(
                str(fixture_file("uk", SLUG, "content")),
                primary_keyword="активна піна",
                core_keywords=core,
                commercial_keywords=commercial,
                lang=lang,
            )

        result = validate("uk")
        assert result["summary"] == {"overall": "PASS", "blockers": [], "warnings": []}
        assert result["checks"]["coverage"]["core"]["found"] == 4
        assert result["checks"]["quality"]["water"]["value"] == 62.8

        as_ru = validate("ru")
        assert as_ru["checks"]["quality"]["water"]["status"] == "WARNING"
        assert "quality" in as_ru["summary"]["warnings"]
