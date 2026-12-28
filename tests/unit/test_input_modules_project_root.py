"""Input, sync, extract and validate modules resolve paths via core.config (audit A1, C18)."""

import importlib

import pytest

from llm_keywords_pipeline.core import config

ROOT_ATTRS = [
    ("llm_keywords_pipeline.sync.merge_master", "ROOT"),
    ("llm_keywords_pipeline.sync.semantics", "ROOT"),
    ("llm_keywords_pipeline.sync.update_volume", "ROOT"),
    ("llm_keywords_pipeline.extract.export_uk_texts", "ROOT"),
    ("llm_keywords_pipeline.core.synonyms", "PROJECT_ROOT"),
]

CATEGORIES_MODULES = [name for name, _ in ROOT_ATTRS] + [
    "llm_keywords_pipeline.validate.structural",
    "llm_keywords_pipeline.analyze.duplicates",
]
CATEGORIES_MODULES.remove("llm_keywords_pipeline.extract.export_uk_texts")


@pytest.mark.parametrize(("module_name", "attr"), ROOT_ATTRS)
def test_module_root_is_project_root(module_name, attr):
    module = importlib.import_module(module_name)
    root = getattr(module, attr)
    assert root == config.PROJECT_ROOT
    assert (root / "pyproject.toml").is_file()


@pytest.mark.parametrize("module_name", CATEGORIES_MODULES)
def test_module_categories_dir_is_config_value(module_name):
    module = importlib.import_module(module_name)
    assert module.CATEGORIES_DIR == config.CATEGORIES_DIR


@pytest.mark.parametrize(
    ("module_name", "attr"),
    [
        ("llm_keywords_pipeline.sync.merge_master", "DEFAULT_OUTPUT"),
        ("llm_keywords_pipeline.sync.semantics", "DEFAULT_CSV"),
    ],
)
def test_master_csv_is_under_config_data_dir(module_name, attr):
    module = importlib.import_module(module_name)
    assert getattr(module, attr) == config.DATA_DIR / "ru_semantics_master.csv"
