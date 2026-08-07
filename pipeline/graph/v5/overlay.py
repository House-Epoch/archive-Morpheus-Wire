"""Agent edits as an overlay branch over the authored graph.

Morpheus and Story Atom are separate agents writing the same graph. Until now
Morpheus edited it in place, which has three problems that cost a full day of
debugging to find:

* **Story Atom clobbers it.** Re-authoring a phase rewrites the nodes, and an
  in-place agent edit is gone with no record that it ever existed.
* **The schema rejects it.** ``CastNode`` is ``_Strict`` and carries no prose
  field, so a description edit died on "no field in this update is writable on
  the graph-v5 cast model" rather than landing anywhere.
* **It is destructive.** There is no "what did the agent change" and no way
  back to what was authored.

An overlay is the counterfactual instead: *if this edit had been there the
first time, this is what the graph would say*. The base stays untouched, the
overlay is applied on read, and it survives a re-author because it is not part
of what gets re-authored.

**Scope is the dirty closure.** An overlay rooted at a node reaches exactly the
nodes ``plan_dirty`` would mark from that root — entity → scene → beat → act →
frame → clip → page. That is deliberate: the set of things an edit invalidates
and the set of things the branch shadows are the same set, so a branch can
never claim more of the graph than its edit actually disturbs.

**Media is additive.** A branch render writes to its own path
(``…__ov_<id>.png``) and never overwrites the authored media. The old picture
stays addressable, so a branch is comparable and reversible rather than a
one-way door.

Nothing here renders or writes media. It resolves what the graph *would* say;
executing that is the render bridge's job.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.graph.v5.dirty import DirtyTarget, plan_dirty
from pipeline.graph.v5.models import NarrativeGraphV5

OVERLAY_DIR = "graph/overlays"

# Dirty kind -> the graph collections whose nodes carry that kind, with the id
# field to match on. "entity" spans four collections, matching how the
# invalidation planner treats cast/prop/location/sublocation as one kind.
_COLLECTIONS_BY_KIND: dict[str, tuple[tuple[str, str], ...]] = {
    "entity": (
        ("cast", "cast_id"),
        ("props", "prop_id"),
        ("locations", "location_id"),
        ("sublocations", "location_id"),
    ),
    "scene": (("scenes", "scene_id"),),
    "beat": (("beats", "beat_id"),),
    "frame": (("frames", "frame_id"),),
    "clip": (("video_clips", "clip_id"),),
    "page": (("pages", "page_id"),),
    "story": (("story", "story_id"),),
    "world": (("world", "world_id"),),
}


class OverlayError(RuntimeError):
    """An overlay could not be planned or resolved."""


@dataclass(frozen=True, slots=True)
class OverlayEdit:
    """One node's replacement fields — "instead of this, use this"."""

    kind: str
    target_id: str
    fields: dict[str, Any]

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.target_id}"


@dataclass(frozen=True, slots=True)
class GraphOverlay:
    overlay_id: str
    root_kind: str
    root_id: str
    edits: tuple[OverlayEdit, ...]
    # The dirty closure from the root: everything this branch may shadow.
    scope: tuple[tuple[str, str], ...]
    reason: str = ""
    actor: str = ""
    created_at: str = ""
    status: str = "queued"
    # "kind:id" -> project-relative media path this branch produced.
    media: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overlay_id": self.overlay_id,
            "root": {"kind": self.root_kind, "target_id": self.root_id},
            "edits": [
                {"kind": e.kind, "target_id": e.target_id, "fields": dict(e.fields)}
                for e in self.edits
            ],
            "scope": [{"kind": k, "target_id": t} for k, t in self.scope],
            "reason": self.reason,
            "actor": self.actor,
            "created_at": self.created_at,
            "status": self.status,
            "media": dict(self.media),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "GraphOverlay":
        root = payload.get("root") or {}
        return cls(
            overlay_id=str(payload.get("overlay_id") or ""),
            root_kind=str(root.get("kind") or ""),
            root_id=str(root.get("target_id") or ""),
            edits=tuple(
                OverlayEdit(
                    kind=str(item.get("kind") or ""),
                    target_id=str(item.get("target_id") or ""),
                    fields=dict(item.get("fields") or {}),
                )
                for item in payload.get("edits") or []
                if isinstance(item, dict)
            ),
            scope=tuple(
                (str(item.get("kind") or ""), str(item.get("target_id") or ""))
                for item in payload.get("scope") or []
                if isinstance(item, dict)
            ),
            reason=str(payload.get("reason") or ""),
            actor=str(payload.get("actor") or ""),
            created_at=str(payload.get("created_at") or ""),
            status=str(payload.get("status") or "queued"),
            media=dict(payload.get("media") or {}),
        )


def _node_index(graph: NarrativeGraphV5, kind: str, target_id: str) -> tuple[str, int] | None:
    """(collection name, index) of the node this kind/id names, or None."""
    for collection_name, id_field in _COLLECTIONS_BY_KIND.get(kind, ()):
        collection = getattr(graph, collection_name, None)
        if collection is None:
            continue
        if not isinstance(collection, list):
            # story / world are single nodes, not lists.
            if str(getattr(collection, id_field, "")) == target_id:
                return collection_name, -1
            continue
        for index, item in enumerate(collection):
            if str(getattr(item, id_field, "")) == target_id:
                return collection_name, index
    return None


def plan_overlay(
    graph: NarrativeGraphV5,
    *,
    kind: str,
    target_id: str,
    fields: dict[str, Any],
    reason: str = "",
    actor: str = "",
    created_at: str = "",
    overlay_id: str = "",
) -> GraphOverlay:
    """Plan a branch rooted at one node.

    ``scope`` is the dirty closure so the branch shadows exactly what the edit
    invalidates — no more. Raises when the root does not exist, because a
    branch over a node that is not there can only ever resolve to nothing.
    """
    if not str(target_id or "").strip():
        raise OverlayError("an overlay needs a target id")
    if _node_index(graph, kind, target_id) is None:
        raise OverlayError(f"no {kind} node named {target_id!r} to branch from")
    if not fields:
        raise OverlayError("an overlay with no field changes would shadow nothing")

    closure = plan_dirty(graph, kind=kind, target_id=target_id, reason=reason or "overlay")
    return GraphOverlay(
        overlay_id=overlay_id or f"ov_{uuid.uuid4().hex[:12]}",
        root_kind=kind,
        root_id=target_id,
        edits=(OverlayEdit(kind=kind, target_id=target_id, fields=dict(fields)),),
        scope=tuple((record.kind, record.target_id) for record in closure),
        reason=reason,
        actor=actor,
        created_at=created_at,
        status="queued",
    )


def overlay_dir(project_dir: Path) -> Path:
    return Path(project_dir) / OVERLAY_DIR


def save_overlay(project_dir: Path, overlay: GraphOverlay) -> Path:
    directory = overlay_dir(project_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{overlay.overlay_id}.json"
    path.write_text(
        json.dumps(overlay.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def load_overlays(project_dir: Path) -> list[GraphOverlay]:
    """Every overlay for this project, oldest first.

    Order is the precedence order: a later overlay editing the same field wins.
    Sorted by (created_at, overlay_id) so it is stable and does not depend on
    filesystem listing order — two overlays resolving differently between runs
    would be the worst possible property for a branch to have.
    """
    directory = overlay_dir(project_dir)
    if not directory.is_dir():
        return []
    overlays: list[GraphOverlay] = []
    for path in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and payload.get("overlay_id"):
            overlays.append(GraphOverlay.from_dict(payload))
    return sorted(overlays, key=lambda item: (item.created_at, item.overlay_id))


@dataclass
class OverlayResolution:
    """The branched graph, plus what could not be applied to it."""

    graph: NarrativeGraphV5
    applied: list[str] = field(default_factory=list)
    # "kind:id.field" the base model has no home for. Reported rather than
    # dropped: a silently discarded edit is exactly the failure this whole
    # mechanism exists to end. A gap here is a schema gap to close, and the
    # caller can say so instead of claiming the edit landed.
    unsupported: list[str] = field(default_factory=list)


def apply_overlays(
    graph: NarrativeGraphV5,
    overlays: list[GraphOverlay] | None = None,
    *,
    include_statuses: tuple[str, ...] = ("queued", "applied"),
) -> OverlayResolution:
    """Resolve overlays onto the graph — the "if this edit had been there" read.

    Dict-valued fields merge (so setting one phenotype key keeps the others);
    everything else replaces. Rejected overlays are skipped, which is how a
    branch is turned off without deleting its record.
    """
    resolution = OverlayResolution(graph=graph)
    for overlay in overlays or []:
        if overlay.status not in include_statuses:
            continue
        for edit in overlay.edits:
            located = _node_index(resolution.graph, edit.kind, edit.target_id)
            if located is None:
                resolution.unsupported.append(f"{edit.key} (node absent)")
                continue
            collection_name, index = located
            container = getattr(resolution.graph, collection_name)
            existing = container if index < 0 else container[index]
            permitted = set(existing.__class__.model_fields)

            merged = existing.model_dump(mode="json")
            changed = False
            for key, value in edit.fields.items():
                if key not in permitted:
                    resolution.unsupported.append(f"{edit.key}.{key}")
                    continue
                if isinstance(merged.get(key), dict) and isinstance(value, dict):
                    merged[key] = {**merged[key], **value}
                else:
                    merged[key] = value
                changed = True
                resolution.applied.append(f"{edit.key}.{key}")
            if not changed:
                continue
            rebuilt = existing.__class__.model_validate(merged)
            if index < 0:
                resolution.graph = resolution.graph.model_copy(
                    update={collection_name: rebuilt}
                )
            else:
                updated = list(container)
                updated[index] = rebuilt
                resolution.graph = resolution.graph.model_copy(
                    update={collection_name: updated}
                )
    return resolution


def branch_media_path(base_rel: str, overlay_id: str) -> str:
    """Where a branch's render lands, beside the authored media rather than on it.

    The authored picture stays addressable so a branch can be compared against
    what it replaces and reverted by dropping the overlay. An agent edit that
    overwrote the original would make "show me what changed" impossible.
    """
    if not str(base_rel or "").strip():
        raise OverlayError("branch media needs a base path to sit beside")
    path = Path(base_rel)
    suffix = path.suffix
    stem = path.stem
    return str(path.with_name(f"{stem}__{overlay_id}{suffix}")).replace("\\", "/")


def resolve_media(
    overlays: list[GraphOverlay], kind: str, target_id: str, base_rel: str
) -> str:
    """The branch's media for this node if it has one, else the authored media."""
    key = f"{kind}:{target_id}"
    for overlay in reversed(overlays or []):
        if overlay.status == "rejected":
            continue
        candidate = str(overlay.media.get(key) or "").strip()
        if candidate:
            return candidate
    return base_rel


__all__ = [
    "GraphOverlay",
    "OverlayEdit",
    "OverlayError",
    "OverlayResolution",
    "OVERLAY_DIR",
    "apply_overlays",
    "branch_media_path",
    "load_overlays",
    "overlay_dir",
    "plan_overlay",
    "resolve_media",
    "save_overlay",
]
