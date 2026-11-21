"""Story Atom's source material: the whole conversation and every text document the creator gave.

Before each launch the studio writes the conversation (``source_files/conversation.md``)
and lists it, the director's notes (``source_files/pitch.md``) and every text/document
file the creator dropped into the chat (``references/dropbox/``) as Story Atom
sources. Images dropped into ``references/dropbox/`` are assigned directly to the
graph and reference plates (and described in text by the director) — they are never
routed to Story Atom as image inputs.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CONVERSATION = "source_files/conversation.md"
PITCH = "source_files/pitch.md"
DROPBOX = Path("references") / "dropbox"
TEXT_SOURCE_SUFFIXES: frozenset[str] = frozenset(
    {".txt", ".md", ".markdown", ".json", ".pdf", ".docx"}
)
IMAGE_SOURCE_SUFFIXES: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _is_stale_image_adapter_error(text: str) -> bool:
    lowered = text.lower().replace("’", "'")
    return (
        "does not support image input" in lowered
        or "rejected image input" in lowered
        or "accept image" in lowered
        or "supports images" in lowered
        or "image-capable adapter" in lowered
        or "xai cli adapter" in lowered
        or "text-only cli adapter" in lowered
    )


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
        role = message.get("role")
        text = str(message.get("content") or "").strip()
        attachments = message.get("attachments") or []
        targets = message.get("targets") or []
        if role not in ("user", "assistant") or (not text and not attachments and not targets):
            continue
        if role == "assistant" and _is_stale_image_adapter_error(text):
            continue
        speaker = "Creator" if role == "user" else "Director"
        lines.append(f"**{speaker}:** {text}" if text else f"**{speaker}:** *(attached reference)*")
        for item in attachments:
            kind = item.get("kind") or "file"
            att_path = item.get("path") or ""
            if kind == "image" or Path(str(att_path)).suffix.lower() in IMAGE_SOURCE_SUFFIXES:
                lines.append(
                    f"- attached image reference (assigned directly to graph; described in text): `{att_path}`"
                )
            else:
                lines.append(f"- attached {kind}: `{att_path}`")
        for item in targets:
            lines.append(f"- pointing at {item.get('label') or item.get('path')}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def creator_uploads(root: Path) -> list[str]:
    """Text documents the creator dropped in, as project-relative paths Story Atom can read."""
    box = root / DROPBOX
    if not box.is_dir():
        return []
    return [p.relative_to(root).as_posix() for p in sorted(box.iterdir())
            if p.is_file() and p.suffix.lower() in TEXT_SOURCE_SUFFIXES]


def strip_sandbox_image_assets(root: Path) -> bool:
    """Remove any image assets and image files from existing Story Atom source folders so Story Atom stays text-only."""
    sa_root = root / "story_atom"
    if not sa_root.is_dir():
        return False
    removed_any = False
    for source_dir in sa_root.glob("*/source"):
        if not source_dir.is_dir():
            continue
        for child in list(source_dir.iterdir()):
            if child.is_file() and child.suffix.lower() in IMAGE_SOURCE_SUFFIXES:
                try:
                    child.unlink()
                    removed_any = True
                except OSError:
                    pass
    for grid_name in ("grid.json", "source_grid.json"):
        for grid_path in sa_root.glob(f"*/source/{grid_name}"):
            grid = _read_json(grid_path)
            if not isinstance(grid, dict):
                continue
            files = grid.get("files")
            cleaned_files = (
                [f for f in files if Path(str(f)).suffix.lower() not in IMAGE_SOURCE_SUFFIXES]
                if isinstance(files, list)
                else files
            )
            if grid.get("assets") or cleaned_files != files:
                grid["assets"] = []
                if isinstance(cleaned_files, list):
                    grid["files"] = cleaned_files
                removed_any = True
                try:
                    grid_path.write_text(json.dumps(grid, indent=2, ensure_ascii=False), encoding="utf-8")
                except OSError:
                    pass
    return removed_any


def assemble_sources(root: Path) -> list[str]:
    """Write the conversation and list every text source in the launch form and the source index."""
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
    documents = {
        key: item for key, item in index["documents"].items()
        if isinstance(item, dict)
        and item.get("sourcePath") not in sources
        and Path(str(item.get("sourcePath") or key)).suffix.lower() not in IMAGE_SOURCE_SUFFIXES
    }
    for rel in sources:
        documents[rel] = {"sourcePath": rel, "authority": "canonical"}
    index["documents"] = documents
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    strip_sandbox_image_assets(root)
    return sources

