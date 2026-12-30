"""Keyword groups of a ``_clean.json`` file, and the read and write of data files.

The canonical ``keywords`` is a dict of groups (primary/secondary/supporting/commercial);
the flat list of old files is the legacy form. Readers go through these helpers so both
forms read the same and every keyword entry comes back as stored (``intent`` and other
fields kept).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# Group name of a legacy flat ``keywords`` list
FLAT_GROUP = ""


def read_json(path: Path | str) -> Any:
    """Parse a UTF-8 JSON file, with or without a BOM; an error names the file."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except ValueError as e:
        e.add_note(f"File: {path}")
        raise


def parse_volume(cell: Any) -> int | None:
    """Volume of an Excel or CSV cell ("1 900" is 1900); None when it holds no whole number."""
    if isinstance(cell, float) and not cell.is_integer():
        return None
    try:
        return int("".join(cell.split()) if isinstance(cell, str) else cell)
    except (ValueError, TypeError):
        return None


def read_clean_json(path: Path | str) -> dict[str, Any]:
    """Read a ``_clean.json``; a volume written as text ("1 900") comes back as a number.

    A file that would lose an entry or stop a reader is a one-line ValueError with its path.
    """
    try:
        data = read_json(path)
    except ValueError as e:
        raise ValueError(f"{path}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{path}: must hold a JSON object")
    keywords = data.get("keywords", [])
    groups = keywords if isinstance(keywords, dict) else {"keywords": keywords}
    for name, entries in (*groups.items(), ("synonyms", data.get("synonyms", []))):
        if not isinstance(entries, list):
            raise ValueError(f"{path}: {name} must be a list, not {entries!r}")
        for entry in entries:
            phrase = entry.get("keyword") if isinstance(entry, dict) else None
            if not isinstance(phrase, str) or not phrase.strip():
                raise ValueError(f'{path}: {name}: must be {{"keyword": "..."}}, not {entry!r}')
            volume = entry.get("volume")
            if volume is None or isinstance(volume, (int, float)):
                continue
            entry["volume"] = parse_volume(volume)
            if entry["volume"] is None:
                raise ValueError(
                    f"{path}: the volume of «{entry['keyword']}» is not a number: {volume!r}"
                )
    return data


def write_text_atomic(path: Path, text: str) -> None:
    """Write ``text`` (line ends as given) to ``path``; a failed write leaves the old file whole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)


def write_json_atomic(path: Path, data: Any) -> None:
    """Write ``data`` as indented JSON through write_text_atomic."""
    write_text_atomic(path, json.dumps(data, ensure_ascii=False, indent=2))


def keyword_groups(data: dict[str, Any]) -> dict[str, list[dict]]:
    """Return {group: entries}; a flat list comes back as {FLAT_GROUP: entries}.

    A missing ``keywords`` gives {}; a group whose value is not a list is skipped.
    The entries are the file's own dicts, so editing them edits ``data``.
    """
    raw = data.get("keywords")
    if isinstance(raw, dict):
        return {group: items for group, items in raw.items() if isinstance(items, list)}
    if isinstance(raw, list):
        return {FLAT_GROUP: raw}
    return {}


def keyword_entries(data: dict[str, Any]) -> list[dict]:
    """All keyword entries: ``primary`` first, then the other groups in file order."""
    groups = keyword_groups(data)
    rest = [kw for group, items in groups.items() if group != "primary" for kw in items]
    return [*groups.get("primary", []), *rest]


def main_keyword(data: dict[str, Any]) -> dict | None:
    """The main keyword's entry: ``primary[0]``; in a flat list, the highest volume.

    None when there is no such entry: volume never stands in for an empty ``primary`` group.
    """
    groups = keyword_groups(data)
    if FLAT_GROUP in groups:
        return max(
            groups[FLAT_GROUP], key=lambda kw: parse_volume(kw.get("volume")) or 0, default=None
        )
    return next(iter(groups.get("primary", [])), None)


def refresh_stats_totals(data: dict[str, Any]) -> None:
    """Recompute ``stats`` totals from the keyword entries.

    ``total_volume`` is the sum of keyword volumes (null = 0); ``after``, when the key exists,
    is the keyword entry count. A file without a ``stats`` dict gets none added.
    """
    stats = data.get("stats")
    if isinstance(stats, dict):
        entries = keyword_entries(data)
        stats["total_volume"] = sum(kw.get("volume") or 0 for kw in entries)
        if "after" in stats:
            stats["after"] = len(entries)


def set_keyword_groups(data: dict[str, Any], groups: dict[str, list[dict]]) -> None:
    """Write groups back in the shape keyword_groups read: flat list or dict of groups."""
    if list(groups) == [FLAT_GROUP]:
        data["keywords"] = groups[FLAT_GROUP]
    else:
        data["keywords"] = groups
