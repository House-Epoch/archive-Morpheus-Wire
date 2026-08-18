"""Read-only Morpheus frame-realization context for Story Atom Video v2.

Story Atom owns semantic frame truth. Morpheus owns the generated frame media.
Before the layered Video agents run, this module publishes the currently
materialized frame images into the Story Atom sandbox as an explicitly labelled
manifest. Story Atom may inspect those pixels while directing motion, but the
manifest never mutates graph truth.
"""
from __future__ import annotations

import json
import mimetypes
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from pipeline.storyatom.packages.registry import PackageRegistry
from pipeline.storyatom.production_state import get_artifact, load_production_state
from pipeline.storyatom.v15_graph import find_sandbox_dir

VIDEO_CONTEXT_REL = Path("video_context") / "rendered_frames.json"
VIDEO_CONTEXT_FORMAT = "morpheus.storyatom_video_context.v1"
_FRAME_READY_STATUSES = frozenset({"", "complete", "approved"})


def _mime(path: Path) -> str:
    guessed, _encoding = mimetypes.guess_type(path.name)
    return guessed or "image/png"


def _container_id(package: dict[str, Any]) -> str:
    """Return only the frame owner's explicit package field.

    Canonical ids are identities, not a second schema.  Parsing a scene/cut
    relationship out of a frame id would let Morpheus repair missing agent
    truth and silently publish a relationship Story Atom did not emit.
    """
    value = package.get("container_id")
    return value.strip() if isinstance(value, str) else ""


def _artifact_path(project_dir: Path, state: dict[str, Any], frame_id: str) -> Path | None:
    """Return only a current materialized frame image for late Video context."""
    row = get_artifact(state, frame_id)
    rel = str(row.get("image_artifact_id") or row.get("storage_object_path") or "").strip()
    if not rel:
        row = get_artifact(state, f"image_{frame_id}")
        rel = str(row.get("image_artifact_id") or row.get("storage_object_path") or "").strip()
    status = str(row.get("status") or "").strip().lower()
    if status not in _FRAME_READY_STATUSES:
        return None
    if not rel:
        return None
    path = Path(rel)
    if not path.is_absolute():
        path = project_dir / path
    return path.resolve() if path.is_file() else None


def _frame_rows(project_dir: Path, scope: str | None) -> list[dict[str, Any]]:
    registry = PackageRegistry.load(project_dir, scope=scope)
    state = load_production_state(project_dir)
    rows: list[dict[str, Any]] = []
    for record in registry.iter_records():
        if record.kind != "frame":
            continue
        package = record.package
        frame_id = str(package.get("frame_id") or "").strip()
        container_id = _container_id(package)
        if not frame_id or not container_id:
            continue
        artifact = _artifact_path(project_dir, state, frame_id)
        if artifact is None:
            # Missing/stale renders remain explicit. Story Atom will report the
            # canonical frame row but run the Video layer graph-only rather than
            # silently substituting a different or superseded image.
            artifact_text = ""
            mime = ""
        else:
            artifact_text = str(artifact)
            mime = _mime(artifact)
        try:
            order = int(package.get("delivery_order") or package.get("sequence") or 0)
        except (TypeError, ValueError):
            order = 0
        rows.append({
            "container_id": container_id,
            "frame_id": frame_id,
            "order": order,
            "artifact_path": artifact_text,
            "mime": mime,
            "available": bool(artifact_text),
        })
    rows.sort(key=lambda row: (row["container_id"], int(row["order"]), row["frame_id"]))
    # Package-wide sequence is not guaranteed to restart at one per container.
    # Give the visual-context manifest a local chronological index so Story Atom
    # sees the same simple order the container owns. Story Atom still matches by
    # canonical frame_id and does not trust this ordinal as identity.
    counters: dict[str, int] = {}
    for row in rows:
        cid = row["container_id"]
        counters[cid] = counters.get(cid, 0) + 1
        row["order"] = counters[cid]
    return rows


def write_rendered_frame_context(project_dir: Path | str, *, scope: str | None = None) -> Path | None:
    """Publish current frame renders into the Story Atom sandbox.

    Returns the manifest path. If no Story Atom sandbox can be resolved, returns
    ``None`` so callers can preserve the existing graph-only fallback.
    """
    root = Path(project_dir)
    sandbox = find_sandbox_dir(root)
    if sandbox is None:
        return None
    destination = Path(sandbox) / VIDEO_CONTEXT_REL
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": VIDEO_CONTEXT_FORMAT,
        "scope": scope or "",
        "project_dir": str(root.resolve()),
        "frames": _frame_rows(root, scope),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    staged: Path | None = None
    try:
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=destination.parent,
            prefix=f".{destination.name}.", suffix=".tmp", delete=False,
        ) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
            staged = Path(handle.name)
        os.replace(staged, destination)
        staged = None
    finally:
        if staged is not None:
            try:
                staged.unlink()
            except FileNotFoundError:
                pass
    return destination


__all__ = [
    "VIDEO_CONTEXT_FORMAT",
    "VIDEO_CONTEXT_REL",
    "write_rendered_frame_context",
]
