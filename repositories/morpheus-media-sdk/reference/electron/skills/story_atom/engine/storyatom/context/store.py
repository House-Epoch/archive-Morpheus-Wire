"""The pooled context store: every piece of context written once, by content.

A run writes its source, expanded story, namespaces, slices and tools here, each
under a digest of its own bytes. A pack (`storyatom.context.pack`) is then only a
manifest that points at the objects one call may read, so ten agents and five
waves that share a namespace share one file, and a namespace that has not changed
since the last wave is not written again.

    <sandbox>/context/
        store/source/<digest>.txt
        store/expanded/<digest>.md
        store/ns/<prefix>/<digest>.md     the namespace as the payload printed it
        store/ns/<prefix>/<digest>.json   its nodes, declared edges and mentioned ids
        store/slices/<digest>.md
        store/tools/<digest>/query.py
        packs/<digest>/                   manifest.json, INDEX.md, communities
        latest.json                       the newest pack, for readers outside a call
        queries.jsonl, telemetry.jsonl    every query and every delivery
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path

__all__ = ["ContextStore", "digest_of"]


def digest_of(text: str, length: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


class ContextStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @property
    def objects(self) -> Path:
        return self.root / "store"

    @property
    def packs(self) -> Path:
        return self.root / "packs"

    def put(self, relative_dir: str, text: str, suffix: str, *, digest: str | None = None,
            name: str | None = None) -> Path:
        """Write `text` once under `store/<relative_dir>/`; return its path.

        The file name is the digest of the text unless `digest` pairs it with another
        object (a namespace's .md and .json share one), or `name` fixes it inside a
        digest folder (a tool that must keep its file name).
        """
        key = digest or digest_of(text)
        folder = self.objects / relative_dir
        path = (folder / key / name) if name else (folder / f"{key}{suffix}")
        if path.is_file():
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(text, encoding="utf-8")
        try:
            os.replace(tmp, path)
        except OSError:
            tmp.unlink(missing_ok=True)
            if not path.is_file():
                raise
        return path

    def put_json(self, relative_dir: str, data: object, *, digest: str) -> Path:
        return self.put(relative_dir, json.dumps(data, ensure_ascii=False), ".json", digest=digest)

    def relative(self, path: Path) -> str:
        return Path(path).relative_to(self.root).as_posix()

    def append(self, name: str, record: dict) -> None:
        """Append one JSON line to a log at the context root; never raise."""
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / name).open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass
