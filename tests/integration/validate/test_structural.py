"""Integration tests for llm_keywords_pipeline.validate.structural module."""

import os
import subprocess
import sys


class TestCheckCategory:
    """Tests for check_category function."""

    def test_nonexistent_category(self):
        """Non-existent category should report missing status."""
        from llm_keywords_pipeline.validate.structural import check_category

        result = check_category("nonexistent-slug-12345")

        # Returns dict with status field
        assert "status" in result
        assert result["status"] == "MISSING_JSON"

    def test_returns_dict(self):
        """Function should return a dict."""
        from llm_keywords_pipeline.validate.structural import check_category

        result = check_category("test-slug")

        assert isinstance(result, dict)
        assert "slug" in result


def test_missing_categories_directory_is_named_in_one_line(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "llm_keywords_pipeline.validate.structural"],
        env={
            **os.environ,
            "LLM_KEYWORDS_PROJECT_ROOT": str(tmp_path),
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 1
    assert result.stderr == f"❌ Directory not found: {tmp_path / 'categories'}\n"
    assert result.stdout == ""
