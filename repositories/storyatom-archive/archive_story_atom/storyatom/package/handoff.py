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
    "compile_generation_handoff_from_graph",
    "current_authoring_revision",
    "write_cast_checkpoint",
    "write_generation_handoff",
    "write_generation_handoff_from_graph",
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
    """Stable inspection order; missing authored order is never repaired."""
    fields = dict(getattr(node, "fields", None) or {})
    value = fields.get("delivery_order")
    order = value if isinstance(value, int) and not isinstance(value, bool) else None
    return (order is None, order or 0, str(getattr(node, "cid", "")))


def _container_order(store: Any, container_id: str) -> int | None:
    """Explicit authored position for one container, or no answer."""
    node = store.node(container_id)
    if node is None:
        return None
    fields = dict(node.fields or {})
    value = fields.get("delivery_order")
    if value is None:
        value = fields.get("number")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _video_v2_manifest(store: Any, payload: dict[str, Any], scope: str | None) -> dict[str, Any]:
    """Replace legacy clip rows with authored v2 rows without minting order.

    Container position comes from its authored ``delivery_order``/``number``;
    order inside that container comes from Clip Planner's explicit ``sequence``.
    The resulting ``packages[]`` list is the executable order.  Numeric package
    fields are never renumbered into a compiler-owned scope-wide sequence.
    """
    view = store if scope is None or getattr(store, "scope", None) == scope else scoped(getattr(store, "base", store), scope)
    groups: dict[str, list[Any]] = {}
    orphan_v2_pictures: list[str] = []
    for prefix in ("frame_", "panel_"):
        for picture in view.nodes(prefix=prefix):
            container_id = frame_container_id(picture)
            if container_id:
                groups.setdefault(container_id, []).append(picture)
            elif has_video_v2_plan(view, [picture]):
                orphan_v2_pictures.append(picture.cid)
    for frames in groups.values():
        frames.sort(key=_frame_order)

    v2_containers = {cid for cid, frames in groups.items() if has_video_v2_plan(view, frames)}
    if not v2_containers and not orphan_v2_pictures:
        return payload

    original_packages = [row for row in payload.get("packages", []) if isinstance(row, dict)]
    legacy_clip_to_container = {
        str(row.get("clip_id") or row.get("package_id") or ""): str(row.get("container_id") or "")
        for row in original_packages
        if row.get("package_kind") == "clip"
    }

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
    for picture_id in orphan_v2_pictures:
        gaps.append({
            "kind": "video_v2_picture_container_missing",
            "where": picture_id,
            "detail": "picture carries a v2 field but has no agent-authored container_id/scene_id/page_id",
        })

    compiled_by_container: dict[str, list[dict[str, Any]]] = {}
    ordering_gaps: dict[str, dict[str, str]] = {}
    for container_id, frames in groups.items():
        if container_id not in v2_containers:
            continue
        compiled, _local_sequence = compile_container_v2(view, container_id, frames)
        compiled_by_container[container_id] = list(compiled.packages)
        gaps.extend({"kind": g.kind, "where": g.where, "detail": g.detail} for g in compiled.gaps)

    clip_groups: dict[str, list[dict[str, Any]]] = {}
    first_clip_position: dict[str, int] = {}
    for index, row in enumerate(original_packages):
        if row.get("package_kind") != "clip":
            continue
        container_id = str(row.get("container_id") or "")
        clip_groups.setdefault(container_id, []).append(row)
        first_clip_position.setdefault(container_id, index)
    for container_id, rows in compiled_by_container.items():
        clip_groups[container_id] = rows

    orders: dict[str, int] = {}
    by_order: dict[int, list[str]] = {}
    for container_id in clip_groups:
        order = _container_order(view, container_id)
        if order is None:
            ordering_gaps[container_id] = {
                "kind": "video_v2_container_order_missing",
                "where": container_id,
                "detail": "container has no authored positive delivery_order/number; manifest position cannot be inferred",
            }
            continue
        orders[container_id] = order
        by_order.setdefault(order, []).append(container_id)
    for order, container_ids in by_order.items():
        if len(container_ids) < 2:
            continue
        for container_id in container_ids:
            ordering_gaps[container_id] = {
                "kind": "video_v2_container_order_duplicate",
                "where": container_id,
                "detail": f"container order {order} is also authored by {', '.join(cid for cid in container_ids if cid != container_id)}",
            }

    ordered_containers = sorted(
        clip_groups,
        key=lambda container_id: (
            container_id not in orders,
            orders.get(container_id, 0),
            first_clip_position.get(container_id, len(original_packages)),
            container_id,
        ),
    )
    clip_rows: list[dict[str, Any]] = []
    for container_id in ordered_containers:
        rows = clip_groups[container_id]
        gap = ordering_gaps.get(container_id)
        if gap and container_id in v2_containers:
            gaps.append(gap)
            for row in rows:
                row = dict(row)
                row["provider_ready"] = False
                row["blocking_findings"] = [*(row.get("blocking_findings") or []), gap]
                clip_rows.append(row)
        else:
            clip_rows.extend(rows)

    # A dialogue id is one canonical performed line across the entire handoff,
    # not merely inside one scene compiler call. Preserve all authored rows for
    # observability, but fail every affected clip closed if separate packages
    # would send the same line to the provider twice.
    dialogue_packages: dict[str, set[int]] = {}
    for index, row in enumerate(clip_rows):
        if row.get("schema") != "storyatom.video_generation.v2":
            continue
        primary = row.get("acting") if isinstance(row.get("acting"), dict) else {}
        extension = row.get("extension") if isinstance(row.get("extension"), dict) else {}
        dialogue_rows = [
            *(primary.get("dialogue") if isinstance(primary.get("dialogue"), list) else []),
            *(extension.get("dialogue") if isinstance(extension.get("dialogue"), list) else []),
        ]
        for dialogue in dialogue_rows:
            if not isinstance(dialogue, dict):
                continue
            dialogue_id = str(dialogue.get("dialogue_id") or "").strip()
            if dialogue_id:
                dialogue_packages.setdefault(dialogue_id, set()).add(index)
    for dialogue_id, indices in dialogue_packages.items():
        if len(indices) < 2:
            continue
        clip_ids = [str(clip_rows[index].get("clip_id") or "") for index in sorted(indices)]
        finding = {
            "kind": "video_v2_dialogue_cross_clip_duplicate",
            "where": dialogue_id,
            "detail": f"{dialogue_id} would be sent by multiple clips: {', '.join(clip_ids)}",
        }
        gaps.append(finding)
        for index in indices:
            row = dict(clip_rows[index])
            row["provider_ready"] = False
            row["blocking_findings"] = [
                *(row.get("blocking_findings") or []),
                finding,
            ]
            clip_rows[index] = row

    packages = [row for row in original_packages if row.get("package_kind") != "clip"]
    comic_at = next(
        (index for index, row in enumerate(packages) if row.get("package_kind") == "comic_page"),
        len(packages),
    )
    packages[comic_at:comic_at] = clip_rows
    return {**payload, "packages": packages, "gaps": gaps, "package_count": len(packages)}


def _stamp_authoring_revision(
    payload: dict[str, Any],
    *,
    scope: str | None,
    authoring_revision: str | None = None,
) -> dict[str, Any]:
    """Attach the package fingerprint carried in the legacy wire field.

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
    if any(gap.get('kind') == 'authoring_incomplete' for gap in payload['gaps']):
        for package in payload['packages']:
            package['provider_ready'] = False
    return _stamp_authoring_revision(payload, scope=scope)


def compile_generation_handoff_from_graph(
    graph_path: Path | str, *, scope: str | None = None,
) -> dict[str, Any]:
    """Compile from the durable exact graph projection when SQLite is absent.

    Story Atom remains the reader and compiler.  The projected node ``fields``
    are passed through unchanged to the same package compiler used by a live
    Store; no graph validation or semantic reconstruction occurs here.
    """
    from storyatom.package.projected_store import ProjectedStore

    return compile_generation_handoff(ProjectedStore.read(graph_path), scope=scope)


def current_authoring_revision(store: Any, *, scope: str | None = None) -> str:
    """Return the deterministic fingerprint of the current scoped package."""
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


def write_generation_handoff_from_graph(
    graph_path: Path | str, out: Path, *, scope: str | None = None,
) -> Path:
    return _write(
        _destination(out, "generation_packages", scope),
        compile_generation_handoff_from_graph(graph_path, scope=scope),
    )
