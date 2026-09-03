"""The Obsidian vault is the repository's documentation surface."""

from __future__ import annotations

import re
from pathlib import Path


WIKILINK = re.compile(r"(?<!!)\[\[([^\]]+)\]\]")


def test_every_docs_wikilink_resolves_to_a_note() -> None:
    docs_root = Path(__file__).resolve().parents[1] / "docs"
    notes = sorted(docs_root.rglob("*.md"))
    by_name = {note.stem.casefold() for note in notes}
    by_path = {
        note.relative_to(docs_root).with_suffix("").as_posix().casefold()
        for note in notes
    }
    missing: list[str] = []

    for note in notes:
        for match in WIKILINK.finditer(note.read_text(encoding="utf-8")):
            target = match.group(1).split("|", 1)[0].split("#", 1)[0].strip()
            normalized = target.removesuffix(".md").replace("\\", "/").casefold()
            if normalized and normalized not in by_name and normalized not in by_path:
                missing.append(f"{note.relative_to(docs_root)} -> [[{match.group(1)}]]")

    assert missing == [], "Unresolved docs wikilinks:\n" + "\n".join(missing)
