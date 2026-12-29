# tests/smoke/test_validators_smoke.py
"""Smoke tests for validators on the hand-written category fixtures."""

import json

import pytest

from llm_keywords_pipeline.validate.content import validate_content
from llm_keywords_pipeline.validate.density import analyze_text, check_keyword_density
from llm_keywords_pipeline.validate.meta import validate_meta_file
from tests.fixtures.real_data import FAIL_SLUG, SLUG, WARNING_SLUG, fixture_file


def _validate_meta(slug, lang):
    return validate_meta_file(
        str(fixture_file(lang, slug, "meta")), str(fixture_file(lang, slug, "clean")), lang=lang
    )


def _validate_content(slug, lang):
    """Quality mode with the keywords of the category's _clean.json."""
    clean = json.loads(fixture_file(lang, slug, "clean").read_text(encoding="utf-8"))
    groups = {g: [k["keyword"] for k in items] for g, items in clean["keywords"].items()}
    return validate_content(
        str(fixture_file(lang, slug, "content")),
        primary_keyword=groups["primary"][0],
        core_keywords=groups["primary"] + groups["secondary"] + groups["supporting"],
        commercial_keywords=groups["commercial"],
        lang=lang,
    )


def _coverage(result):
    """(found, total, percent) of the core and the commercial keywords."""
    coverage = result["checks"]["coverage"]
    return [
        (part["found"], part["total"], part["coverage_percent"])
        for part in (coverage["core"], coverage["commercial"])
    ]


class TestValidateMetaSmoke:
    """Smoke tests for validate.meta."""

    @pytest.mark.parametrize(
        ("slug", "verdict"), [(SLUG, "PASS"), (WARNING_SLUG, "WARNING"), (FAIL_SLUG, "FAIL")]
    )
    def test_validate_meta_ru_real_file(self, slug, verdict):
        """The title sets the verdict; the other fields are good in every fixture."""
        result = _validate_meta(slug, "ru")

        assert (result["overall"], result["title"]["overall"]) == (verdict, verdict)
        assert result["description"]["overall"] == "PASS"
        assert result["h1"]["validation"]["passed"] is True
        assert result["errors"] == []

    def test_validate_meta_uk_real_file(self):
        """UK meta passes."""
        result = _validate_meta(SLUG, "uk")

        assert (result["overall"], result["lang"]) == ("PASS", "uk")
        assert result["title"]["overall"] == result["description"]["overall"] == "PASS"


class TestValidateContentSmoke:
    """Smoke tests for validate_content."""

    def test_validate_content_ru_real_file(self):
        """RU content passes with non-zero coverage."""
        result = _validate_content(SLUG, "ru")

        assert result["summary"] == {"overall": "PASS", "blockers": [], "warnings": []}
        assert _coverage(result) == [(4, 5, 80.0), (1, 2, 50.0)]

    def test_validate_content_uk_real_file(self):
        """UK content passes with non-zero coverage."""
        result = _validate_content(SLUG, "uk")

        assert result["summary"] == {"overall": "PASS", "blockers": [], "warnings": []}
        assert _coverage(result) == [(4, 5, 80.0), (1, 2, 50.0)]

    def test_validate_content_structure_checks(self):
        """validate_content returns the structure of the text."""
        structure = _validate_content(SLUG, "ru")["checks"]["structure"]

        assert structure["overall"] == "PASS"
        assert structure["h1"]["value"] == "Активная пена для бесконтактной мойки"
        assert structure["intro"]["words"] == 39
        assert structure["h2_count"]["h2s"] == [
            "Как выбрать активную пену",
            "Как наносить",
            "Частые ошибки",
            "Уход после мойки",
        ]


class TestValidateDensitySmoke:
    """Smoke tests for validate.density."""

    def test_analyze_text_ru_real_file(self):
        """RU text: the stem «вод» is above 2.5% of the words, a WARNING."""
        text = fixture_file("ru", SLUG, "content").read_text(encoding="utf-8")
        result = analyze_text(text, top_n=20, lang="ru")

        assert (result["total_words"], result["content_words"]) == (257, 189)
        top = result["word_frequencies"][0]
        assert (top["word"], top["count"], top["status"]) == ("мойки", 5, "OK")
        stem = result["stem_frequencies"][0]
        assert (stem["stem"], stem["count"], stem["status"]) == ("вод*", 7, "WARNING")
        assert (result["spam_detected"], result["warning_detected"]) == (False, True)

    def test_analyze_text_uk_real_file(self):
        """UK text: UK stopwords are removed, word forms share a lemma that warns."""
        text = fixture_file("uk", SLUG, "content").read_text(encoding="utf-8")
        result = analyze_text(text, top_n=20, lang="uk")

        assert (result["total_words"], result["content_words"]) == (257, 188)
        stem = result["stem_frequencies"][0]
        assert (stem["stem"], stem["count"], stem["forms"]) == ("вода*", 7, "вода, води, водою")
        assert (result["spam_detected"], result["warning_detected"]) == (False, True)

    def test_check_keyword_density_specific_keyword(self):
        """Inflected forms count: 4 of 257 words."""
        text = fixture_file("ru", SLUG, "content").read_text(encoding="utf-8")

        assert check_keyword_density(text, "пена", lang="ru") == {
            "keyword": "пена",
            "found": True,
            "exact_count": 4,
            "partial_count": 4,
            "total_words": 257,
            "exact_density": 1.56,
            "status": "OK",
        }


class TestMultipleCategoriesSmoke:
    """Categories whose fixtures carry a defect."""

    @pytest.mark.parametrize(
        ("slug", "summary", "core"),
        [
            (
                WARNING_SLUG,
                {
                    "overall": "WARNING",
                    "blockers": [],
                    "warnings": ["coverage", "quality", "length"],
                },
                (1, 4, 25.0),
            ),
            (
                FAIL_SLUG,
                {
                    "overall": "FAIL",
                    "blockers": ["primary_keyword"],
                    "warnings": ["quality", "length"],
                },
                (2, 2, 100.0),
            ),
        ],
    )
    def test_validate_content_multiple_categories(self, slug, summary, core):
        """The verdict names each defect of the text."""
        result = _validate_content(slug, "ru")

        assert result["summary"] == summary
        assert _coverage(result)[0] == core
