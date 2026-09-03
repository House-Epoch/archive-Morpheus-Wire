"""Workspace graph reads and writes, on the Story Atom graph.

Story Atom is the only story model. Node reads come from the Story Atom
projection (:mod:`web.workspace_graph_data`); node writes go through
:mod:`pipeline.storyatom.graph_edit` / :mod:`pipeline.storyatom.agent_edit`;
reference plates are stamped into Morpheus production state.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from persistence.runtime import schedule_graph_persistence
from pipeline.storyatom.agent_edit import edit_node as edit_story_atom_node
from pipeline.storyatom.graph_edit import (
    GraphEditError,
    create_node as create_story_atom_node,
    delete_node as delete_story_atom_node,
)
from web.workspace_state import (
    invalidate_workspace_snapshot_cache,
    load_workspace_state,
    mark_pipeline_invalidation,
    save_workspace_state,
)
from web.workspace_graph_data import load_workspace_graph_data


_GRAPH_COLLECTIONS = {
    "cast": "cast",
    "location": "locations",
    "locations": "locations",
    "prop": "props",
    "props": "props",
    "scene": "scenes",
    "scenes": "scenes",
    "frame": "frames",
    "frames": "frames",
    "dialogue": "dialogue",
}


def load_graph(project_dir: Path) -> dict[str, Any]:
    """The workspace read model, projected from the Story Atom graph."""
    return load_workspace_graph_data(project_dir)


def graph_collection_name(node_type: str) -> str:
    normalized = str(node_type or "").strip().lower()
    if normalized not in _GRAPH_COLLECTIONS:
        raise ValueError(f"Unsupported graph node type: {node_type}")
    return _GRAPH_COLLECTIONS[normalized]


def get_graph_node(project_dir: Path, node_type: str, node_id: str) -> dict[str, Any] | None:
    graph = load_workspace_graph_data(project_dir)
    collection_name = graph_collection_name(node_type)
    collection = graph.get(collection_name) or {}
    if not isinstance(collection, dict):
        return None
    node = collection.get(node_id)
    return node if isinstance(node, dict) else None


def patch_graph_node(
    project_dir: Path,
    node_type: str,
    node_id: str,
    updates: dict[str, Any],
    *,
    modified_by: str = "ui",
    suppress_invalidation: bool = False,
) -> dict[str, Any]:
    if not isinstance(updates, dict):
        raise ValueError("Graph updates must be an object")

    # Reject an unsupported node type before anything mutates, so the routes
    # can map it to 400 rather than a mid-write failure.
    collection_name = graph_collection_name(node_type)

    if get_graph_node(project_dir, node_type, node_id) is None:
        raise KeyError(node_id)
    try:
        edit_story_atom_node(
            project_dir,
            node_id,
            updates,
            reason=f"{modified_by}_graph_patch",
            actor=modified_by,
        )
    except GraphEditError as exc:
        raise ValueError(str(exc)) from exc
    schedule_graph_persistence(
        project_dir,
        operation="patch",
        node_type=node_type,
        node_id=node_id,
        actor=modified_by,
        payload={"updates": updates, "graphAuthority": "story_atom"},
    )
    if collection_name in {"cast", "locations", "props"}:
        record_review_entity_change(project_dir, node_type, node_id, action="updated")
        if not suppress_invalidation:
            mark_pipeline_invalidation(
                project_dir,
                4,
                "story_atom_entity_updated",
                source=modified_by,
                subject_type=node_type,
                subject_id=node_id,
                clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
            )
    elif not suppress_invalidation:
        mark_pipeline_invalidation(
            project_dir,
            5,
            "story_atom_graph_updated",
            source=modified_by,
            subject_type=node_type,
            subject_id=node_id,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
    updated = get_graph_node(project_dir, node_type, node_id)
    if updated is None:  # pragma: no cover - the edit just validated it
        raise KeyError(node_id)
    return updated


def _slug_token(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "item"


def _entity_collection_and_id_field(node_type: str) -> tuple[str, str]:
    collection_name = graph_collection_name(node_type)
    mapping = {
        "cast": ("cast", "cast_id"),
        "locations": ("locations", "location_id"),
        "props": ("props", "prop_id"),
    }
    if collection_name not in mapping:
        raise ValueError(f"Unsupported entity node type: {node_type}")
    return mapping[collection_name]


def _next_entity_id(collection: Any, node_type: str, preferred_name: str) -> str:
    prefix_map = {
        "cast": "cast",
        "location": "loc",
        "prop": "prop",
    }
    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    prefix = prefix_map.get(normalized_type, normalized_type or "entity")
    base = f"{prefix}_{_slug_token(preferred_name)}"
    candidate = base
    counter = 2
    while candidate in collection:
        candidate = f"{base}_{counter:02d}"
        counter += 1
    return candidate


def create_graph_node(
    project_dir: Path,
    node_type: str,
    data: dict[str, Any],
    *,
    modified_by: str = "ui",
) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Graph node payload must be an object")

    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    collection_name, id_field = _entity_collection_and_id_field(normalized_type)

    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Entity name is required")

    existing_graph = load_workspace_graph_data(project_dir)
    existing = existing_graph.get(collection_name) or {}
    taken_ids = set(existing) if isinstance(existing, dict) else set()
    node_id = str(data.get(id_field) or "").strip() or _next_entity_id(
        taken_ids, normalized_type, name
    )
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    fields = {
        key: value
        for key, value in data.items()
        if key not in {id_field, "id", "cid", "metadata"}
    }
    fields.update({key: value for key, value in metadata.items() if key not in fields})
    fields["name"] = name
    try:
        create_story_atom_node(
            project_dir,
            node_id,
            normalized_type,
            fields,
            reason=f"{modified_by}_entity_create",
            actor=modified_by,
        )
    except GraphEditError as exc:
        raise ValueError(str(exc)) from exc
    created_node = get_graph_node(project_dir, normalized_type, node_id)
    if created_node is None:  # pragma: no cover - native writer verified it
        raise ValueError(f"Story Atom did not expose created node {node_id}")
    schedule_graph_persistence(
        project_dir,
        operation="create",
        node_type=normalized_type,
        node_id=node_id,
        actor=modified_by,
        payload={"node": created_node, "graphAuthority": "story_atom"},
    )
    record_review_entity_change(project_dir, normalized_type, node_id, action="created")
    mark_pipeline_invalidation(
        project_dir,
        4,
        "story_atom_entity_created",
        source=modified_by,
        subject_type=normalized_type,
        subject_id=node_id,
        clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )
    return created_node


def delete_graph_node(
    project_dir: Path,
    node_type: str,
    node_id: str,
    *,
    modified_by: str = "ui",
) -> None:
    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    # Validates the node type the same way create/patch do (routes -> 400).
    _entity_collection_and_id_field(normalized_type)

    if get_graph_node(project_dir, normalized_type, node_id) is None:
        raise KeyError(node_id)
    try:
        delete_story_atom_node(
            project_dir,
            node_id,
            reason=f"{modified_by}_entity_delete",
            actor=modified_by,
        )
    except GraphEditError as exc:
        raise ValueError(str(exc)) from exc
    schedule_graph_persistence(
        project_dir,
        operation="delete",
        node_type=normalized_type,
        node_id=node_id,
        actor=modified_by,
        payload={"graphAuthority": "story_atom"},
    )
    record_review_entity_change(project_dir, normalized_type, node_id, action="deleted")
    mark_pipeline_invalidation(
        project_dir,
        4,
        "story_atom_entity_deleted",
        source=modified_by,
        subject_type=normalized_type,
        subject_id=node_id,
        clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )


def record_review_entity_change(
    project_dir: Path,
    node_type: str,
    node_id: str,
    *,
    action: str,
    image_path: str | None = None,
) -> None:
    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    if normalized_type not in {"cast", "location", "prop"}:
        return

    state = load_workspace_state(project_dir)
    entries = [item for item in state.get("reviewEntityChanges") or [] if isinstance(item, dict)]
    existing = next(
        (
            item
            for item in entries
            if item.get("nodeType") == normalized_type and item.get("nodeId") == node_id
        ),
        None,
    )
    if existing is None:
        existing = {
            "nodeType": normalized_type,
            "nodeId": node_id,
            "actions": [],
        }
        entries.append(existing)

    actions = [str(item).strip() for item in existing.get("actions") or [] if str(item).strip()]
    if action not in actions:
        actions.append(action)
    existing["actions"] = actions
    if image_path:
        existing["imagePath"] = image_path
    existing["updatedAt"] = datetime.now(timezone.utc).isoformat()
    state["reviewEntityChanges"] = entries
    save_workspace_state(project_dir, state)


def load_review_entity_changes(project_dir: Path) -> list[dict[str, Any]]:
    state = load_workspace_state(project_dir)
    return [item for item in state.get("reviewEntityChanges") or [] if isinstance(item, dict)]


def clear_review_entity_changes(project_dir: Path) -> None:
    state = load_workspace_state(project_dir)
    state["reviewEntityChanges"] = []
    save_workspace_state(project_dir, state)


def attach_entity_image(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    target_path: Path,
    *,
    modified_by: str = "ui_upload",
    storage_object_path: str | None = None,
    storage_bucket: str | None = None,
) -> dict[str, Any]:
    rel_path = target_path.relative_to(project_dir).as_posix()
    is_user_upload = modified_by.startswith("ui_") or modified_by == "user_upload"
    is_agent_upload = modified_by.startswith("morpheus") or modified_by.startswith("agent")
    is_locked_upload = is_user_upload or is_agent_upload
    composite_status = (
        "user_uploaded"
        if is_user_upload
        else "agent_locked" if is_agent_upload else "complete"
    )
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    story_atom = open_story_atom_graph(project_dir)
    if not story_atom.ready:
        raise ValueError("Attaching a reference requires a Story Atom project")
    node = story_atom.node(entity_id)
    if node is None:
        raise KeyError(entity_id)
    story_atom.stamp_image(
        entity_id,
        image_artifact_id=rel_path,
        status=composite_status,
        kind={"cast": "cast", "cast_age": "cast_age", "location": "location", "prop": "prop"}.get(
            entity_type, "reference"
        ),
        storage_object_path=str(storage_object_path or "").strip() or None,
        storage_bucket=str(storage_bucket or "").strip() or None,
        modified_by=modified_by,
    )
    story_atom.save_production()
    invalidate_workspace_snapshot_cache(project_dir)
    record_review_entity_change(
        project_dir, entity_type, entity_id, action="image_updated", image_path=rel_path
    )
    mark_pipeline_invalidation(
        project_dir,
        5 if is_locked_upload else 4,
        "user_reference_image_uploaded"
        if is_user_upload
        else "agent_reference_image_locked"
        if is_agent_upload
        else "entity_reference_image_updated",
        source=modified_by,
        subject_type=entity_type,
        subject_id=entity_id,
        clear_approvals=(
            ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt")
            if is_locked_upload
            else (
                "preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt",
                "timelineApprovedAt", "videoApprovedAt",
            )
        ),
    )
    return {**node, "image_artifact_id": rel_path, "status": composite_status}


def _split_state_tag(state_tag: str) -> tuple[str, str]:
    """Split a Studio state tag (``age_id:state_id`` or ``state_id``).

    Moved here from ``web.workspace_graph_v5``: the Studio cast card still
    addresses a state as ``age_*:state_*`` even though Story Atom nodes are the
    bare cid, so the tag has to be split before the cid can be looked up.
    """
    tag = str(state_tag or "").strip()
    age, sep, state = tag.rpartition(":")
    if sep:
        return age.strip(), state.strip()
    return "", state.strip()


def resolve_story_atom_state_upload(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str,
) -> tuple[str, str] | None:
    """Resolve a state tag against a Story Atom graph.

    The cast card addresses states as ``state_*`` cids, optionally prefixed
    with ``age_*:``. Story Atom nodes are the bare cid.
    """
    from media.paths import cast_state_variant_rel
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    story_atom = open_story_atom_graph(project_dir)
    if not story_atom.ready:
        return None
    age_part, state_part = _split_state_tag(state_tag)
    cid = state_part or str(state_tag or "").strip()
    node = story_atom.node(cid) if cid else None
    if node is None and str(state_tag or "").strip():
        node = story_atom.node(str(state_tag).strip())
        cid = str(state_tag).strip()
    if node is None or not cid:
        return None
    label = str(node.get("name") or node.get("label") or cid).strip() or cid
    if entity_type == "cast":
        age_id = age_part or str(node.get("age_id") or "").strip()
        return cast_state_variant_rel(entity_id, state_id=cid, age_id=age_id), label
    if entity_type == "prop":
        return f"props/variants/{entity_id}_{cid}.png", label
    return None


def _version_aside_plate(target: Path) -> str:
    if not target.is_file():
        return ""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    sibling = target.with_name(f"{target.stem}_cleared_{stamp}{target.suffix}")
    counter = 1
    while sibling.exists():
        sibling = target.with_name(
            f"{target.stem}_cleared_{stamp}_{counter}{target.suffix}"
        )
        counter += 1
    target.rename(sibling)
    return sibling.name


def clear_entity_reference(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str | None = None,
) -> dict[str, Any]:
    """Version-aside a plate and drop the occupancy stamp.

    The cast / state node remains. The next generate may draw the slot from
    its parent still.
    """
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.production_state import clear_image_artifact, get_artifact

    lookup = str(state_tag or "").strip()
    story_atom = open_story_atom_graph(project_dir)
    if not story_atom.ready:
        raise ValueError("Clearing a reference requires a Story Atom project")

    cid = entity_id
    if lookup:
        node = story_atom.node(lookup)
        if node is None:
            _age, state_part = _split_state_tag(lookup)
            lookup = state_part or lookup
            node = story_atom.node(lookup)
        if node is None:
            raise KeyError(f"{entity_type}:{entity_id}:{state_tag}")
        cid = str(node.get("cid") or lookup)
    elif story_atom.node(entity_id) is None:
        raise KeyError(entity_id)

    rel_path = str(get_artifact(story_atom.production, cid).get("image_artifact_id") or "").strip()
    if rel_path:
        _version_aside_plate(project_dir / rel_path)
    clear_image_artifact(story_atom.production, cid)
    story_atom.save_production()
    try:
        from persistence.runtime import schedule_graph_snapshot_sync

        schedule_graph_snapshot_sync(project_dir, reason="image_cleared")
    except Exception:
        pass
    invalidate_workspace_snapshot_cache(project_dir)
    record_review_entity_change(
        project_dir, entity_type, entity_id, action="image_cleared", image_path=rel_path
    )
    return {"ok": True, "cid": cid, "cleared": rel_path or None}


def attach_entity_state_image(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str,
    target_path: Path,
    *,
    modified_by: str = "ui_upload",
) -> dict[str, Any]:
    """Attach an uploaded reference to one specific entity state.

    The upload was written to the state's canonical variant path, so the
    reference renderer skips it and generates only the states the user did
    not supply. Invalidation matches ``attach_entity_image``'s locked-upload
    branch (``is_locked_upload``): dirty from phase 5 and clear only the
    script/timeline/video approvals — ``preAssetsApprovedAt`` and
    ``referencesApprovedAt`` are deliberately kept so an upload made during
    the reference-upload park (or reference review) never re-parks the
    project behind gates the user already passed.
    """
    rel_path = target_path.relative_to(project_dir).as_posix()
    is_user_upload = modified_by.startswith("ui_") or modified_by == "user_upload"
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    story_atom = open_story_atom_graph(project_dir)
    if not story_atom.ready:
        raise ValueError("Per-state reference uploads require a Story Atom project")

    lookup = str(state_tag or "").strip()
    node = story_atom.node(lookup)
    if node is None:
        _age, state_part = _split_state_tag(lookup)
        lookup = state_part or lookup
        node = story_atom.node(lookup)
    if node is None:
        raise KeyError(f"{entity_type}:{entity_id}:{state_tag}")
    story_atom.stamp_image(
        lookup,
        image_artifact_id=rel_path,
        status="user_uploaded" if is_user_upload else "complete",
        kind={"cast": "cast_state", "location": "location_state", "prop": "prop_state"}.get(
            entity_type, "reference_state"
        ),
        modified_by=modified_by,
    )
    story_atom.save_production()
    invalidate_workspace_snapshot_cache(project_dir)
    record_review_entity_change(
        project_dir, entity_type, entity_id, action="image_updated", image_path=rel_path
    )
    mark_pipeline_invalidation(
        project_dir,
        5,
        "user_reference_image_uploaded" if is_user_upload else "entity_reference_image_updated",
        source=modified_by,
        subject_type=entity_type,
        subject_id=entity_id,
        clear_approvals=("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )
    return {**node, "image_artifact_id": rel_path}
