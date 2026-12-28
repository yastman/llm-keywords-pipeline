import json
from pathlib import Path
from typing import Any

import yaml  # type: ignore


class CategoryBuilder:
    """
    Builder для создания тестовой структуры категории.
    Позволяет создавать папки, meta.json, clean.json и контент-файлы.

    Example:
        path = CategoryBuilder() \
            .with_slug("test-cat") \
            .with_lang("uk") \
            .with_meta(title="Title", description="Description.", h1="H1") \
            .build(tmp_path)
    """

    def __init__(self):
        self._slug = "test-category"
        self._lang = "ru"
        self._meta = {"title": "Default Title | Brand", "description": "Default description."}
        self._h1 = "Default H1"
        self._keywords: Any = {"primary": [{"keyword": "main keyword", "volume": 100}]}
        self._content: str | None = None

    def with_slug(self, slug: str) -> "CategoryBuilder":
        self._slug = slug
        return self

    def with_lang(self, lang: str) -> "CategoryBuilder":
        self._lang = lang
        return self

    def with_meta(self, title: str, description: str, h1: str) -> "CategoryBuilder":
        self._meta = {"title": title, "description": description}
        self._h1 = h1
        return self

    def with_keywords(self, keywords: Any) -> "CategoryBuilder":
        """
        Принимает:
        - Список строк или словарей (авто-конвертация в {"primary": [...]})
        - Словарь {cluster: [keywords]} (используется как есть)
        """
        if isinstance(keywords, dict):
            self._keywords = keywords
            return self

        # Normalize list elements
        normalized = []
        for k in keywords:
            if isinstance(k, str):
                normalized.append({"keyword": k, "volume": 10})
            else:
                normalized.append(k)

        # Default to "primary" cluster if flat list provided
        self._keywords = {"primary": normalized}
        return self

    def with_content(self, markdown_text: str) -> "CategoryBuilder":
        self._content = markdown_text
        return self

    def build(self, root_path: Path) -> Path:
        """
        Создает структуру файлов в root_path (UK — в uk/categories).
        Возвращает путь к папке категории.
        """
        base = root_path / "uk" if self._lang == "uk" else root_path
        cat_dir = base / "categories" / self._slug

        # 1. meta/: the keys generate.all_meta writes and validate.meta reads
        self._write_json(
            cat_dir / "meta" / f"{self._slug}_meta.json",
            {"slug": self._slug, "language": self._lang, "meta": self._meta, "h1": self._h1},
        )

        # 2. data/ (clean.json): keywords as a dict of groups
        self._write_json(
            cat_dir / "data" / f"{self._slug}_clean.json",
            {"id": self._slug, "name": self._h1, "keywords": self._keywords},
        )

        # 3. Create content/
        if self._content is not None:
            content_dir = cat_dir / "content"
            content_dir.mkdir(exist_ok=True)
            content_file = content_dir / f"{self._slug}_{self._lang}.md"

            # Если нет frontmatter, добавляем дефолтный
            if not self._content.startswith("---"):
                fm_text = yaml.dump(self._meta, allow_unicode=True)
                full_text = f"---\n{fm_text}---\n\n{self._content}"
            else:
                full_text = self._content

            content_file.write_text(full_text, encoding="utf-8")

        return cat_dir

    @staticmethod
    def _write_json(path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
