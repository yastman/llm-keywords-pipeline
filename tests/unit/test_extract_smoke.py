"""Smoke tests for extract package — issue #14 coverage."""


class TestExtractPackageImports:
    """All extract submodules must be importable."""

    def test_extract_importable(self):
        import llm_keywords_pipeline.extract  # noqa: F401
