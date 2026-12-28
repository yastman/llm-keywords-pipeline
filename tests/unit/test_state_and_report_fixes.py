"""Regression tests for audit B27 (dates)."""

from __future__ import annotations

from datetime import date

from llm_keywords_pipeline.analyze import duplicates


class _FakeDate(date):
    @classmethod
    def today(cls) -> _FakeDate:
        return cls(2031, 4, 5)


def test_duplicates_report_uses_current_date(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(duplicates, "date", _FakeDate, raising=False)
    monkeypatch.chdir(tmp_path)

    duplicates.main()

    assert "**Дата создания:** 2031-04-05" in capsys.readouterr().out
