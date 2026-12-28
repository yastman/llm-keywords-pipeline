"""Regression tests for audit B27 (slug fallback, dates)."""

from __future__ import annotations

import json
from datetime import date

from llm_keywords_pipeline.analyze import duplicates
from llm_keywords_pipeline.generate.semantic_review import collect_keywords


class _FakeDate(date):
    @classmethod
    def today(cls) -> _FakeDate:
        return cls(2031, 4, 5)


def test_semantic_review_slug_falls_back_to_file_name(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "with-id_clean.json").write_text(
        json.dumps({"id": "with-id", "keywords": []}), encoding="utf-8"
    )
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "no-id_clean.json").write_text(
        json.dumps({"keywords": [{"keyword": "k", "volume": 1}]}), encoding="utf-8"
    )

    data = collect_keywords(tmp_path)

    assert [c["slug"] for c in data] == ["no-id", "with-id"]
    assert data[0]["name"] == "no-id"


def test_duplicates_report_uses_current_date(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(duplicates, "date", _FakeDate, raising=False)
    monkeypatch.chdir(tmp_path)

    duplicates.main()

    assert "**Дата создания:** 2031-04-05" in capsys.readouterr().out
