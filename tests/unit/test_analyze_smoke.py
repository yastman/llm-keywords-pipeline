"""Smoke tests for analyze package — issue #14 coverage."""


def test_analyze_importable():
    import llm_keywords_pipeline.analyze  # noqa: F401
