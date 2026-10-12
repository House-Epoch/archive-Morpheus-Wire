"""Story Atom's source material: the whole conversation and everything the creator gave.

Before each launch the studio writes the conversation (``source_files/conversation.md``)
and lists it, the director's notes (``source_files/pitch.md``) and every document or
image the creator dropped into the chat (``references/dropbox/``) as Story Atom
sources. Each is recorded as a canonical document in ``source_files/source_index.json``
so none of them is demoted behind another.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pipeline.storyatom.adapter import SUPPORTED_SOURCE_SUFFIXES

CONVERSATION = "source_files/conversation.md"
PITCH = "source_files/pitch.md"
DROPBOX = Path("references") / "dropbox"


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def conversation_markdown(root: Path) -> str:
    """The creator's and the director's turns, in order, with what each message brought along."""
    lines = ["# The conversation", "",
             "Everything the creator and the director said while shaping this project, in order.", ""]
    path = root / "chat" / "transcript.jsonl"
    try:
        raw = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raw = []
    for entry in raw:
        try:
            message = json.loads(entry)
        except ValueError:
            continue
        role, text = message.get("role"), str(message.get("content") or "").strip()
        if role not in ("user", "assistant") or not text:
            continue
        lines.append(f"**{'Creator' if role == 'user' else 'Director'}:** {text}")
        for item in message.get("attachments") or []:
            lines.append(f"- attached {item.get('kind') or 'file'}: `{item.get('path')}`")
        for item in message.get("targets") or []:
            lines.append(f"- pointing at {item.get('label') or item.get('path')}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def creator_uploads(root: Path) -> list[str]:
    """Documents and images the creator dropped in, as project-relative paths Story Atom can read."""
    box = root / DROPBOX
    if not box.is_dir():
        return []
    return [p.relative_to(root).as_posix() for p in sorted(box.iterdir())
            if p.is_file() and p.suffix.lower() in SUPPORTED_SOURCE_SUFFIXES]


def assemble_sources(root: Path) -> list[str]:
    """Write the conversation and list every source in the launch form and the source index."""
    root = Path(root).resolve()
    (root / CONVERSATION).parent.mkdir(parents=True, exist_ok=True)
    (root / CONVERSATION).write_text(conversation_markdown(root), encoding="utf-8")
    sources = ([PITCH] if (root / PITCH).is_file() else []) + [CONVERSATION] + creator_uploads(root)

    form_path = root / "source_files" / "onboarding_config.json"
    form = _read_json(form_path)
    form = form if isinstance(form, dict) else {}
    form["sourceFiles"] = sources
    form_path.write_text(json.dumps(form, indent=2, ensure_ascii=False), encoding="utf-8")

    index_path = root / "source_files" / "source_index.json"
    index = _read_json(index_path)
    index = index if isinstance(index, dict) and isinstance(index.get("documents"), dict) else {"documents": {}}
    documents = {key: item for key, item in index["documents"].items()
                 if isinstance(item, dict) and item.get("sourcePath") not in sources}
    for rel in sources:
        documents[rel] = {"sourcePath": rel, "authority": "canonical"}
    index["documents"] = documents
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    return sources
