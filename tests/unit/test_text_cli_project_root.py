"""Text-production CLIs must resolve the project root via core.config (audit B1, B19)."""

import importlib

import pytest

from llm_keywords_pipeline.core import config

ROOT_ATTRS = [
    ("llm_keywords_pipeline.generate.sql", "PROJECT_DIR"),
    ("llm_keywords_pipeline.generate.all_meta", "PROJECT_ROOT"),
    ("llm_keywords_pipeline.batch.generate", "PROJECT_ROOT"),
    ("llm_keywords_pipeline.analyze.category", "PROJECT_ROOT"),
]


@pytest.mark.parametrize(("module_name", "attr"), ROOT_ATTRS)
def test_module_root_is_project_root(module_name, attr):
    module = importlib.import_module(module_name)
    root = getattr(module, attr)
    assert root == config.PROJECT_ROOT
    assert (root / "pyproject.toml").is_file()
