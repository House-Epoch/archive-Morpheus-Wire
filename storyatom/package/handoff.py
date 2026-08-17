"""Observable deterministic generation-package handoff artifacts.

Unlike optional wiki/media views, these files are service contracts consumed by
Morpheuse Wire. Invalid scopes are rejected before path construction and writes
are atomic so a crash cannot leave corrupt canonical JSON behind.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from storyatom.package.contracts import compile_packages
from storyatom.package.scoped import scoped
from storyatom.package.video_contract import frame_container_id
from storyatom.package.video_v2 import compile_container_v2, has_video_v2_plan

__all__ = ["write_cast_checkpoint", "write_generation_handoff"]

_ALLOWED_SCOPES = frozenset({
    "full-feature", "feature-length", "short-film", "comic", "trailer",
})


def _destination(out: Path, name: str, scope: str | None) -> Path:
    if scope is not None and scope not in _ALLOWED_SCOPES:
        raise ValueError(f"invalid package scope {scope!r}")
    suffix = f".{scope}" if scope else ""
    path = Path(out) / "graph" / f"{name}{suffix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write(path: Path, payload: dict[str, Any]) -> Path:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    staged: Path | None = None
    try:
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.",
            suffix=".tmp", delete=False,
        ) as handle:
            handle.write(text); handle.flush(); os.fsync(handle.fileno()); staged = Path(handle.name)
        os.replace(staged, path); staged = None
    finally:
        if staged is not None:
            try: staged.unlink()
            except FileNotFoundError: pass
    return path


def _video_v2_manifest(store: Any, payload: dict[str, Any], scope: str | None) -> dict[str, Any]:
    """Replace legacy clip rows only for containers that carry a v2 plan.

    The aggregate handoff format remains ``storyatom.generation_packages.v1`` so
    existing Morpheus readers can ingest mixed old/new package items. Individual
    v2 clips advertise their stronger contract through ``schema``.

    Frame ownership is resolved from canonical frame identity as well as the
    convenience ``container_id`` projection. A real owner-scoped frame such as
    ``frame_scene_0003_0002`` must not disappear from Video v2 merely because a
    package projection omitted a redundant scene field.
    """
    view = store if scope is None or getattr(store, "scope", None) == scope else scoped(getattr(store, "base", store), scope)
    groups: dict[str, list[Any]] = {}
    for frame in view.nodes(prefix="frame_"):
        container_id = frame_container_id(frame)
        if container_id:
            groups.setdefault(container_id, []).append(frame)
    for frames in groups.values():
        frames.sort(key=lambda node: (
            (node.fields or {}).get("delivery_order") is None,
            int((node.fields or {}).get("delivery_order") or 0),
            node.cid,
        ))

    v2_containers = {cid for cid, frames in groups.items() if has_video_v2_plan(view, frames)}
    if not v2_containers:
        return payload

    packages = [
        row for row in payload.get("packages", [])
        if not (
            isinstance(row, dict)
            and row.get("package_kind") == "clip"
            and str(row.get("container_id") or "") in v2_containers
        )
    ]
    # Legacy clip validation findings are not authoritative once the same
    # container opted into v2. Keep unrelated family/container gaps.
    gaps = [
        row for row in payload.get("gaps", [])
        if not (
            isinstance(row, dict)
            and str(row.get("where") or "") in v2_containers
            and str(row.get("kind") or "").startswith(("clip_", "primary_prompt", "extension_prompt", "video_prompt"))
        )
    ]
    sequence = max(
        [int(row.get("sequence") or 0) for row in packages if isinstance(row, dict)] or [0]
    )
    for container_id, frames in groups.items():
        if container_id not in v2_containers:
            continue
        compiled, sequence = compile_container_v2(view, container_id, frames, sequence_start=sequence)
        packages.extend(compiled.packages)
        gaps.extend({"kind": g.kind, "where": g.where, "detail": g.detail} for g in compiled.gaps)
    return {**payload, "packages": packages, "gaps": gaps, "package_count": len(packages)}


def write_cast_checkpoint(store: Any, out: Path, *, scope: str | None = None) -> Path:
    return _write(
        _destination(out, "generation_packages.cast", scope),
        compile_packages(store, scope=scope, families={"cast"}),
    )


def write_generation_handoff(store: Any, out: Path, *, scope: str | None = None) -> Path:
    payload = compile_packages(store, scope=scope)
    payload = _video_v2_manifest(store, payload, scope)
    return _write(_destination(out, "generation_packages", scope), payload)
