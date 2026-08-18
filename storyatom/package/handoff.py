"""Observable deterministic generation-package handoff artifacts.

Unlike optional wiki/media views, these files are service contracts consumed by
Morpheuse Wire. Invalid scopes are rejected before path construction and writes
are atomic so a crash cannot leave corrupt canonical JSON behind.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from storyatom.package.contracts import compile_packages
from storyatom.package.scoped import scoped
from storyatom.package.video_contract import frame_container_id
from storyatom.package.video_v2 import compile_container_v2, has_video_v2_plan

__all__ = [
    "compile_generation_handoff",
    "current_authoring_revision",
    "write_cast_checkpoint",
    "write_generation_handoff",
]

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


def _frame_order(node: Any) -> tuple[bool, int, str]:
    """The package/compiler ordering rule, safe for old malformed projections."""
    fields = dict(getattr(node, "fields", None) or {})
    value = fields.get("delivery_order")
    if value is None:
        value = fields.get("number")
    try:
        order = int(value) if value is not None else None
    except (TypeError, ValueError):
        order = None
    return (order is None, order or 0, str(getattr(node, "cid", "")))


def _video_v2_manifest(store: Any, payload: dict[str, Any], scope: str | None) -> dict[str, Any]:
    """Replace legacy clip rows/gaps only for containers that carry a v2 plan."""
    view = store if scope is None or getattr(store, "scope", None) == scope else scoped(getattr(store, "base", store), scope)
    groups: dict[str, list[Any]] = {}
    for frame in view.nodes(prefix="frame_"):
        container_id = frame_container_id(frame)
        if container_id:
            groups.setdefault(container_id, []).append(frame)
    for frames in groups.values():
        frames.sort(key=_frame_order)

    v2_containers = {cid for cid, frames in groups.items() if has_video_v2_plan(view, frames)}
    if not v2_containers:
        return payload

    original_packages = [row for row in payload.get("packages", []) if isinstance(row, dict)]
    legacy_clip_to_container = {
        str(row.get("clip_id") or row.get("package_id") or ""): str(row.get("container_id") or "")
        for row in original_packages
        if row.get("package_kind") == "clip"
    }
    packages = [
        row for row in original_packages
        if not (
            row.get("package_kind") == "clip"
            and str(row.get("container_id") or "") in v2_containers
        )
    ]

    # The v1 clip compiler can report a fault at either the container or clip
    # id. Once that container has a layered v2 plan, none of those legacy clip
    # findings remains authoritative. Keep frame/cast/comic gaps untouched.
    gaps: list[dict[str, Any]] = []
    for row in payload.get("gaps", []):
        if not isinstance(row, dict):
            continue
        where = str(row.get("where") or "")
        if where in v2_containers:
            continue
        if legacy_clip_to_container.get(where) in v2_containers:
            continue
        gaps.append(row)

    sequence_values: list[int] = []
    for row in packages:
        try:
            sequence_values.append(int(row.get("sequence") or 0))
        except (TypeError, ValueError):
            continue
    sequence = max(sequence_values or [0])

    for container_id, frames in groups.items():
        if container_id not in v2_containers:
            continue
        compiled, sequence = compile_container_v2(view, container_id, frames, sequence_start=sequence)
        packages.extend(compiled.packages)
        gaps.extend({"kind": g.kind, "where": g.where, "detail": g.detail} for g in compiled.gaps)
    return {**payload, "packages": packages, "gaps": gaps, "package_count": len(packages)}


def _stamp_authoring_revision(
    payload: dict[str, Any],
    *,
    scope: str | None,
    authoring_revision: str | None = None,
) -> dict[str, Any]:
    """Attach the Story Atom-owned identity of one renderer-relevant checkpoint.

    The digest is deliberately over the final consumer contract, after Video-v2
    replacement and scope projection.  Store row ids, database bytes, mtimes and
    run ids are not authored truth and therefore never enter the revision.
    """
    stamped = {**payload, "scope": scope}
    if authoring_revision is None:
        canonical = json.dumps(
            stamped,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        authoring_revision = f"sha256:{hashlib.sha256(canonical).hexdigest()}"
    return {**stamped, "authoring_revision": authoring_revision}


def compile_generation_handoff(
    store: Any,
    *,
    scope: str | None = None,
) -> dict[str, Any]:
    """Compile the single canonical handoff Morpheus is allowed to execute."""
    payload = compile_packages(store, scope=scope)
    payload = _video_v2_manifest(store, payload, scope)
    return _stamp_authoring_revision(payload, scope=scope)


def current_authoring_revision(store: Any, *, scope: str | None = None) -> str:
    """Return the deterministic revision of current scoped authored truth."""
    return str(compile_generation_handoff(store, scope=scope)["authoring_revision"])


def write_cast_checkpoint(store: Any, out: Path, *, scope: str | None = None) -> Path:
    aggregate = compile_generation_handoff(store, scope=scope)
    checkpoint = _stamp_authoring_revision(
        compile_packages(store, scope=scope, families={"cast"}),
        scope=scope,
        authoring_revision=str(aggregate["authoring_revision"]),
    )
    return _write(
        _destination(out, "generation_packages.cast", scope),
        checkpoint,
    )


def write_generation_handoff(store: Any, out: Path, *, scope: str | None = None) -> Path:
    return _write(
        _destination(out, "generation_packages", scope),
        compile_generation_handoff(store, scope=scope),
    )
