"""Smoke tests for batch package — issue #14 coverage."""

from tests.fixtures.real_data import SLUG, place_category


class TestBatchPackageImports:
    """All batch submodules must be importable."""

    def test_batch_importable(self):
        import llm_keywords_pipeline.batch  # noqa: F401

    def test_generate_importable(self):
        from llm_keywords_pipeline.batch import generate  # noqa: F401


class TestGetCategoryStatus:
    """batch.generate.get_category_status reads the category files and the log."""

    def test_unknown_slug_is_pending(self):
        from llm_keywords_pipeline.batch.generate import get_category_status

        assert get_category_status("__nonexistent__", {}) == {
            "slug": "__nonexistent__",
            "stage": "pending",
            "has_clean_json": False,
            "has_raw_json": False,
            "has_content": False,
            "has_meta": False,
            "last_status": "unknown",
            "runs_count": 0,
        }

    def test_validated_category_is_completed(self, tmp_path, monkeypatch):
        from llm_keywords_pipeline.batch import generate

        place_category(tmp_path, "ru", SLUG)
        monkeypatch.setattr(generate, "CATEGORIES_DIR", tmp_path / "categories")
        entry = {"last_stage": "validate", "last_status": "WARNING", "runs": [{}, {}]}

        result = generate.get_category_status(SLUG, {"categories": {SLUG: entry}})

        assert (result["stage"], result["last_status"], result["runs_count"]) == (
            "completed",
            "WARNING",
            2,
        )


class TestExtractIssuesFromValidation:
    """extract_issues_from_validation names the failed checks."""

    def test_empty_validation(self):
        from llm_keywords_pipeline.batch.generate import extract_issues_from_validation

        assert extract_issues_from_validation({}) == []

    def test_with_failed_checks(self):
        from llm_keywords_pipeline.batch.generate import extract_issues_from_validation

        validation = {
            "data": {
                "checks": {
                    "quality": {"water": {"value": 75.0}, "nausea_classic": {"value": 2.0}},
                    "coverage": {"overall": "WARNING", "core": {"passed": False}},
                }
            }
        }
        assert extract_issues_from_validation(validation) == ["water_high", "coverage_low"]
