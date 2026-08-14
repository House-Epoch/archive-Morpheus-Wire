from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.morpheuswire_contracts import normalize_creative_freedom_tier
from persistence.runtime import schedule_graph_persistence, sync_graph_snapshot_to_local
from pipeline.storyatom.agent_edit import edit_node as edit_story_atom_node
from pipeline.storyatom.agent_edit import is_story_atom_project
from pipeline.storyatom.graph_edit import (
    GraphEditError,
    create_node as create_story_atom_node,
    delete_node as delete_story_atom_node,
)
from web.workspace_state import (
    invalidate_workspace_snapshot_cache,
    load_json,
    load_workspace_state,
    mark_pipeline_invalidation,
    save_workspace_state,
)
from web.workspace_graph_data import load_workspace_graph_data
from web.workspace_graph_v5 import (
    attach_direct_entity_image,
    attach_direct_entity_state_image,
    create_direct_entity,
    delete_direct_entity,
    is_direct_graph,
    load_graph_v5,
    patch_direct_graph_node,
    project_is_direct_graph,
)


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


def graph_path(project_dir: Path) -> Path:
    return project_dir / "graph" / "narrative_graph.json"


def load_graph(project_dir: Path) -> dict[str, Any]:
    if is_story_atom_project(project_dir):
        return load_workspace_graph_data(project_dir)
    sync_graph_snapshot_to_local(project_dir)
    return load_json(graph_path(project_dir), {})


def save_graph(project_dir: Path, graph: dict[str, Any]) -> None:
    path = graph_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)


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


def _deep_merge_node(current: Any, updates: Any) -> Any:
    if isinstance(current, dict) and isinstance(updates, dict):
        merged = {**current}
        for key, value in updates.items():
            if value is None:
                merged[key] = None
            else:
                merged[key] = _deep_merge_node(merged.get(key), value)
        return merged
    return updates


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

    # Reject an unsupported node type before anything mutates, so both the
    # direct and legacy branches below fail the same way (routes map this to 400).
    collection_name = graph_collection_name(node_type)

    if is_story_atom_project(project_dir):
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

    # The direct-graph choke point plans DirtyRecords AND emits the legacy
    # workspace phase-row projection; the local mark_pipeline_invalidation
    # calls below then only run for legacy manifest projects (no double rows).
    direct_updated = patch_direct_graph_node(
        project_dir,
        node_type,
        node_id,
        updates,
        reason=f"{modified_by}_graph_patch",
        source=modified_by,
        emit_projection=not suppress_invalidation,
    )
    direct_projection_emitted = direct_updated is not None and not suppress_invalidation

    if project_is_direct_graph(project_dir):
        # Everything below is the LEGACY graph path, and on a direct project it
        # cannot run: `graph/narrative_graph.json` is a byte-for-byte mirror of
        # the v5 graph, so `GraphStore.load()` raises GraphSchemaDriftError.
        #
        # That made every Studio entity edit a half-commit: patch_direct_graph_node
        # had already written v5 and emitted the phase-4 `entity_graph_updated`
        # projection, then the request 500'd. The change was live, the user saw an
        # error -- and the stranded invalidation is exactly what later drove the
        # frame-generation prelaunch into the same drift (live 2026-07-27).
        #
        # The remote persist is NOT part of the legacy path and must still run:
        # patch_direct_graph_node only writes locally, and this is what pushes
        # the snapshot (upsert_graph_snapshot) to Supabase.
        if direct_updated is None:
            # patch_direct_graph_node collapses "no such node" and "nothing in
            # this patch is writable on the v5 model" into None. Tell them apart.
            existing = get_graph_node(project_dir, node_type, node_id)
            if existing is None:
                raise KeyError(node_id)
            # Returning `existing` here would answer 200 with the node
            # unchanged: the Studio shows the edit as saved and the graph never
            # sees it. That is worse than the pre-fix 500, which at least did
            # not claim success. `_normalize_v5_updates` aliases only part of
            # the legacy workspace write model, so this fires for real edits --
            # a cast `personality` / `identity` change carries no v5 field
            # today. Fail loudly and name the keys until those aliases exist.
            raise ValueError(
                f"No field in this update is writable on the graph-v5 "
                f"{node_type} model: {', '.join(sorted(str(k) for k in updates)) or '(empty)'}"
            )
        schedule_graph_persistence(
            project_dir,
            operation="patch",
            node_type=node_type,
            node_id=node_id,
            actor=modified_by,
            payload={"updates": updates},
        )
        return direct_updated

    from pipeline.graph.runtime_state import save_graph_projection
    from pipeline.graph.store import GraphStore

    sync_graph_snapshot_to_local(project_dir, force=True)
    store = GraphStore(project_dir)
    graph = store.load()
    collection = getattr(graph, collection_name, None)
    if collection is None:
        raise ValueError(f"Graph collection '{collection_name}' is not editable")
    existing = collection.get(node_id)
    if existing is None:
        raise KeyError(node_id)

    updated = _deep_merge_node(existing.model_dump(), updates)
    updated_model = existing.__class__.model_validate(updated)
    provenance = getattr(updated_model, "provenance", None)
    if provenance is not None:
        provenance.last_modified_at = datetime.now(timezone.utc).isoformat()
        provenance.last_modified_by = modified_by
    collection[node_id] = updated_model
    save_graph_projection(graph, project_dir, store=store)
    schedule_graph_persistence(
        project_dir,
        operation="patch",
        node_type=node_type,
        node_id=node_id,
        actor=modified_by,
        payload={"updates": updates},
    )
    if collection_name in {"cast", "locations", "props"}:
        record_review_entity_change(project_dir, node_type, node_id, action="updated")
        if not suppress_invalidation and not direct_projection_emitted:
            mark_pipeline_invalidation(
                project_dir,
                4,
                "entity_graph_updated",
                source=modified_by,
                subject_type=node_type,
                subject_id=node_id,
                clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
            )
    elif not suppress_invalidation and direct_projection_emitted:
        pass
    elif not suppress_invalidation and collection_name in {"scenes", "dialogue"}:
        mark_pipeline_invalidation(
            project_dir,
            5,
            "graph_downstream_updated",
            source=modified_by,
            subject_type=node_type,
            subject_id=node_id,
            clear_approvals=("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
    elif not suppress_invalidation and collection_name == "frames":
        mark_pipeline_invalidation(
            project_dir,
            5,
            "graph_downstream_updated",
            source=modified_by,
            subject_type=node_type,
            subject_id=node_id,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
    return direct_updated or updated_model.model_dump()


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


def _direct_entity_ids(project_dir: Path, collection_name: str, id_field: str) -> set[str]:
    """Ids already taken in one graph-v5 registry.

    The v5 registries are lists, not the legacy id-keyed dicts, so this is what
    stands in for the legacy `registry` when allocating a new entity id on a
    direct project.
    """
    graph = load_graph_v5(project_dir)
    collection = graph.get(collection_name)
    if not isinstance(collection, list):
        return set()
    return {
        str(item.get(id_field) or "")
        for item in collection
        if isinstance(item, dict) and item.get(id_field)
    }


def _direct_entity_reference_conflict(
    project_dir: Path,
    normalized_type: str,
    node_id: str,
) -> str | None:
    """Port of the legacy delete refusals onto the v5 graph, plus the v5-only ones.

    Two separate reasons a direct delete has to be screened before it runs:

    1. `delete_direct_entity` is a CASCADING delete -- for a location it drops
       every beat and frame set there. The legacy path this replaces refused
       instead, and that refusal has been the live contract because the legacy
       load raised before ever reaching the cascade. Enabling the cascade
       silently would turn a 409 into unrecoverable data loss.

    2. Rows the writer does not reach. `ages` and `location.critical_prop_ids`
       are handled in `delete_direct_entity` itself -- ages are OWNED by their
       cast so they go with it, and a critical-prop pointer is stripped like
       any other pointer. Refusing on those would have made cast deletion
       impossible in practice, since pipeline-authored cast always carry ages.

       What is left here is what genuinely belongs to someone else: top-level
       `dialogue.speaker_id`, which carries NO validator (so the delete would
       silently succeed and strand the speaker -- the dangling reference the
       legacy path refused via `iter_frame_dialogue_records`), and
       `sublocation.parent_location_id`, which IS validated (models.py:731) and
       whose children would otherwise have to be cascade-deleted with the
       parent.
    """
    graph = load_graph_v5(project_dir)

    def _rows(key: str) -> list[dict[str, Any]]:
        value = graph.get(key)
        return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []

    if normalized_type == "cast":
        for beat in _rows("beats"):
            for record in beat.get("performance") or []:
                if isinstance(record, dict) and str(record.get("cast_id") or "") == node_id:
                    return f"Cannot delete cast '{node_id}' while dialogue still references it"
        # Top-level dialogue carries no validator, so nothing downstream would
        # catch this for us.
        for line in _rows("dialogue"):
            if str(line.get("speaker_id") or "") == node_id:
                return f"Cannot delete cast '{node_id}' while dialogue still references it"
    elif normalized_type == "location":
        for key in ("beats", "frames"):
            for row in _rows(key):
                if str(row.get("location_id") or "") == node_id:
                    return (
                        f"Cannot delete location '{node_id}' while beats or frames "
                        "still reference it"
                    )
        for sublocation in _rows("sublocations"):
            if str(sublocation.get("parent_location_id") or "") == node_id:
                return (
                    f"Cannot delete location '{node_id}' while sublocations still "
                    "reference it"
                )
    return None


def _load_or_initialize_graph(store: Any, project_dir: Path) -> Any:
    if store.exists():
        return store.load()
    manifest = load_json(project_dir / "project_manifest.json", {})
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    project_name = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name
    return store.initialize(
        project_dir.name,
        title=str(project_name or project_dir.name),
        pipeline=str(onboarding.get("pipeline") or "story_upload"),
        creative_freedom=normalize_creative_freedom_tier(
            onboarding.get("creativeFreedom") or onboarding.get("creativeFreedomLevel")
        ),
        extra_details=str(onboarding.get("extraDetails") or ""),
        source_files=[
            str(item)
            for item in (onboarding.get("sourceFiles") or [])
            if isinstance(item, str)
        ],
    )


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

    if is_story_atom_project(project_dir):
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

    # On a direct graph-v5 project the legacy store cannot be opened at all:
    # graph/narrative_graph.json is a mirror of the v5 graph, so GraphStore
    # raises GraphSchemaDriftError. Allocate the id from the v5 registry and
    # let create_direct_entity below be the only writer.
    # Force-sync BEFORE reading ids on either branch. The legacy path always did
    # this; the direct branch originally skipped it, so a pod with a stale local
    # v5 could hand out an id the remote graph had already taken and overwrite
    # that entity on the next push.
    sync_graph_snapshot_to_local(project_dir, force=True)

    direct = project_is_direct_graph(project_dir)
    graph: Any = None
    store: Any = None
    if direct:
        taken_ids: Any = _direct_entity_ids(project_dir, collection_name, id_field)
    else:
        from pipeline.graph.store import GraphStore

        store = GraphStore(project_dir)
        graph = _load_or_initialize_graph(store, project_dir)
        taken_ids = getattr(graph, collection_name)

    node_id = str(data.get(id_field) or "").strip() or _next_entity_id(taken_ids, normalized_type, name)
    description = str(data.get("description") or "").strip()
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    metadata_identity = metadata.get("identity") if isinstance(metadata.get("identity"), dict) else {}
    appearance = str(metadata.get("appearance") or "").strip()

    if normalized_type == "cast":
        identity_payload = {
            "age_descriptor": str(metadata_identity.get("age_descriptor") or metadata.get("age") or "").strip() or None,
            "gender": str(metadata_identity.get("gender") or metadata.get("gender") or "").strip() or None,
            "ethnicity": str(metadata_identity.get("ethnicity") or metadata.get("ethnicity") or "").strip() or None,
            "head": str(metadata_identity.get("head") or metadata.get("head") or appearance or "").strip(),
            "eyes": str(metadata_identity.get("eyes") or metadata.get("eyes") or "").strip(),
            "hair": str(metadata_identity.get("hair") or metadata.get("hair") or "").strip(),
            "face": str(metadata_identity.get("face") or metadata.get("face") or "").strip(),
            "skin": str(metadata_identity.get("skin") or metadata.get("skin") or "").strip() or None,
            "build": str(metadata_identity.get("build") or metadata.get("build") or "").strip() or None,
            "stature": str(metadata_identity.get("stature") or metadata.get("stature") or "").strip(),
            "upperbody": str(metadata_identity.get("upperbody") or metadata.get("upperbody") or "").strip(),
            "lowerbody": str(metadata_identity.get("lowerbody") or metadata.get("lowerbody") or "").strip(),
        }
        payload = {
            "cast_id": node_id,
            "name": name,
            "display_name": name,
            "source_name": name,
            "personality": description,
            "story_summary": str(metadata.get("story_summary") or description),
            "identity": identity_payload,
        }
    elif normalized_type == "location":
        payload = {
            "location_id": node_id,
            "name": name,
            "description": description,
            "size": str(metadata.get("size") or "").strip(),
            "structures": str(metadata.get("structures") or metadata.get("structure") or "").strip(),
            "appearance": str(metadata.get("appearance") or appearance or description).strip(),
            "views": str(metadata.get("views") or metadata.get("directional_views") or "").strip(),
            "northfacing": str(metadata.get("northfacing") or metadata.get("north_facing") or "").strip(),
            "southfacing": str(metadata.get("southfacing") or metadata.get("south_facing") or "").strip(),
            "eastfacing": str(metadata.get("eastfacing") or metadata.get("east_facing") or "").strip(),
            "westfacing": str(metadata.get("westfacing") or metadata.get("west_facing") or "").strip(),
            "story_summary": str(metadata.get("story_summary") or description),
            "parent_location_id": str(metadata.get("parent_location_id") or metadata.get("parent") or "").strip() or None,
        }
    else:
        payload = {
            "prop_id": node_id,
            "name": name,
            "description": description,
            "appearance": str(metadata.get("appearance") or appearance or description).strip(),
            "use": str(metadata.get("use") or metadata.get("operation") or "").strip(),
            "story_summary": str(metadata.get("story_summary") or description),
            "state_variants": metadata.get("state_variants") if isinstance(metadata.get("state_variants"), dict) else {},
        }

    if not direct:
        from pipeline.graph.api import upsert_node
        from pipeline.graph.runtime_state import save_graph_projection

        upsert_node(
            graph,
            normalized_type,
            payload,
            {
                "source_prose_chunk": f"UI entity creation: {name}",
                "generated_by": modified_by,
                "confidence": 1.0,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        save_graph_projection(graph, project_dir, store=store)
    direct_payload: dict[str, Any] = {"id": node_id, "name": name}
    if normalized_type == "cast":
        direct_payload.update(
            {
                "age": str(metadata_identity.get("age_descriptor") or metadata.get("age") or ""),
                "genotype": {
                    "gender": str(metadata_identity.get("gender") or metadata.get("gender") or ""),
                    "hair_color": str(metadata.get("hair_color") or ""),
                    "eye_color": str(metadata.get("eye_color") or ""),
                    "species": str(metadata.get("species") or "human"),
                },
                "phenotype": {
                    "hair_length": str(metadata.get("hair_length") or ""),
                    "height": str(metadata.get("height") or ""),
                    "stature": str(metadata_identity.get("stature") or metadata.get("stature") or ""),
                },
            }
        )
    elif normalized_type == "location":
        direct_payload["description"] = description
    else:
        direct_payload.update(
            {
                "appearance": str(metadata.get("appearance") or appearance or description),
                "function": str(metadata.get("use") or metadata.get("operation") or ""),
            }
        )
    direct_created = create_direct_entity(project_dir, normalized_type, direct_payload)
    if direct and direct_created is None:
        raise ValueError(f"Graph node type '{node_type}' is not creatable on this project")
    created_node = direct_created or getattr(graph, collection_name)[node_id].model_dump()
    schedule_graph_persistence(
        project_dir,
        operation="create",
        node_type=normalized_type,
        node_id=node_id,
        actor=modified_by,
        payload={"node": created_node},
    )
    record_review_entity_change(project_dir, normalized_type, node_id, action="created")
    mark_pipeline_invalidation(
        project_dir,
        4,
        "entity_created",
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
    collection_name, id_field = _entity_collection_and_id_field(normalized_type)

    if is_story_atom_project(project_dir):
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
        return

    # Same reason as create: the legacy branch below force-syncs, so the direct
    # branch must too or an entity that exists only on the hydrated remote graph
    # 404s here.
    sync_graph_snapshot_to_local(project_dir, force=True)

    if project_is_direct_graph(project_dir):
        # Legacy GraphStore is unopenable here (v5 mirror -> schema drift), so
        # the v5 cascade in delete_direct_entity is the only implementation. It
        # does NOT carry the legacy refusals, so they are enforced first --
        # otherwise deleting a location would silently drop its beats and frames.
        if node_id not in _direct_entity_ids(project_dir, collection_name, id_field):
            raise KeyError(node_id)
        conflict = _direct_entity_reference_conflict(project_dir, normalized_type, node_id)
        if conflict:
            raise ValueError(conflict)
        if not delete_direct_entity(project_dir, normalized_type, node_id):
            raise KeyError(node_id)
        schedule_graph_persistence(
            project_dir,
            operation="delete",
            node_type=normalized_type,
            node_id=node_id,
            actor=modified_by,
            payload={},
        )
        mark_pipeline_invalidation(
            project_dir,
            4,
            "entity_deleted",
            source=modified_by,
            subject_type=normalized_type,
            subject_id=node_id,
            clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
        return

    from pipeline.graph.frame_dialogue import iter_frame_dialogue_records
    from pipeline.graph.runtime_state import save_graph_projection
    from pipeline.graph.store import GraphStore

    store = GraphStore(project_dir)
    graph = store.load()
    registry = getattr(graph, collection_name)
    if node_id not in registry:
        raise KeyError(node_id)

    if normalized_type == "cast":
        if any(record.get("cast_id") == node_id for record in iter_frame_dialogue_records(graph)):
            raise ValueError(f"Cannot delete cast '{node_id}' while dialogue still references it")
        for scene in graph.beats.values():
            scene.cast_present = [cast_id for cast_id in scene.cast_present if cast_id != node_id]
        for frame in graph.frames.values():
            frame.cast_visible = [record for record in frame.cast_visible if record.cast_id != node_id]
            frame.cast_ids = [cast_id for cast_id in frame.cast_ids if cast_id != node_id]
    elif normalized_type == "location":
        if any(scene.location_id == node_id for scene in graph.beats.values()) or any(
            frame.location_id == node_id for frame in graph.frames.values()
        ):
            raise ValueError(f"Cannot delete location '{node_id}' while beats or frames still reference it")
        for frame in graph.frames.values():
            if frame.location_id == node_id:
                frame.location_id = None
                frame.location_condition_modifiers = []
                frame.location_atmosphere_override = ""
                frame.location_lighting_override = ""
                frame.location_damage_level = "none"
    elif normalized_type == "prop":
        for scene in graph.beats.values():
            scene.props_present = [prop_id for prop_id in scene.props_present if prop_id != node_id]
        for frame in graph.frames.values():
            frame.prop_visible = [record for record in frame.prop_visible if record.prop_id != node_id]
            frame.prop_ids = [prop_id for prop_id in frame.prop_ids if prop_id != node_id]

    graph.edges = [
        edge for edge in graph.edges
        if edge.source_id != node_id and edge.target_id != node_id
    ]
    registry.pop(node_id, None)
    save_graph_projection(graph, project_dir, store=store)
    delete_direct_entity(project_dir, normalized_type, node_id)
    schedule_graph_persistence(
        project_dir,
        operation="delete",
        node_type=normalized_type,
        node_id=node_id,
        actor=modified_by,
        payload={},
    )
    record_review_entity_change(project_dir, normalized_type, node_id, action="deleted")
    mark_pipeline_invalidation(
        project_dir,
        4,
        "entity_deleted",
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
    if story_atom.ready:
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
    if is_direct_graph(load_graph_v5(project_dir)):
        updated = attach_direct_entity_image(
            project_dir,
            entity_type,
            entity_id,
            rel_path,
            reason=(
                "user_reference_image_uploaded"
                if is_user_upload
                else "agent_reference_image_locked"
                if is_agent_upload
                else "entity_reference_image_updated"
            ),
        )
        if updated is None:
            raise KeyError(entity_id)
        invalidate_workspace_snapshot_cache(project_dir)
        record_review_entity_change(project_dir, entity_type, entity_id, action="image_updated", image_path=rel_path)
        mark_pipeline_invalidation(
            project_dir,
            5 if is_locked_upload else 4,
            "user_reference_image_uploaded" if is_user_upload else "agent_reference_image_locked" if is_agent_upload else "entity_reference_image_updated",
            source=modified_by,
            subject_type=entity_type,
            subject_id=entity_id,
            clear_approvals=(
                ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt")
                if is_locked_upload
                else ("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt")
            ),
        )
        return updated
    if entity_type == "cast":
        updates = {
            "composite_path": rel_path,
            "composite_status": composite_status,
        }
    elif entity_type == "location":
        updates = {
            "primary_image_path": rel_path,
            "image_status": composite_status,
        }
    else:
        updates = {
            "image_path": rel_path,
            "image_status": composite_status,
        }
    updates["storage_object_path"] = str(storage_object_path or "").strip() or None
    updates["storage_bucket"] = str(storage_bucket or "").strip() or None
    updated = patch_graph_node(
        project_dir,
        entity_type,
        entity_id,
        updates,
        modified_by=modified_by,
        suppress_invalidation=True,
    )
    record_review_entity_change(project_dir, entity_type, entity_id, action="image_updated", image_path=rel_path)
    if is_locked_upload:
        mark_pipeline_invalidation(
            project_dir,
            5,
            "user_reference_image_uploaded" if is_user_upload else "agent_reference_image_locked",
            source=modified_by,
            subject_type=entity_type,
            subject_id=entity_id,
            clear_approvals=("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
    else:
        mark_pipeline_invalidation(
            project_dir,
            4,
            "entity_reference_image_updated",
            source=modified_by,
            subject_type=entity_type,
            subject_id=entity_id,
            clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
    return updated


def resolve_story_atom_state_upload(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    state_tag: str,
) -> tuple[str, str] | None:
    """Resolve a state tag against a Story Atom graph.

    The new cast card addresses states as ``state_*`` cids, optionally
    prefixed with ``age_*:`` for the v5 resolver. SA nodes are the bare cid.
    """
    from media.paths import cast_state_variant_rel
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from web.workspace_graph_v5 import _split_state_tag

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
        from web.workspace_graph_v5 import _split_state_tag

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
    try:
        from web.workspace_graph_v5 import clear_direct_entity_reference

        clear_direct_entity_reference(
            project_dir, entity_type, entity_id, state_tag=lookup or None, rel_path=rel_path
        )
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
    """Attach an uploaded reference to one specific entity state (graph-v5 only).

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
    if story_atom.ready:
        from web.workspace_graph_v5 import _split_state_tag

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
    if not is_direct_graph(load_graph_v5(project_dir)):
        raise ValueError("Per-state reference uploads require a graph-v5 project")
    reason = (
        "user_reference_image_uploaded"
        if is_user_upload
        else "entity_reference_image_updated"
    )
    updated = attach_direct_entity_state_image(
        project_dir,
        entity_type,
        entity_id,
        state_tag,
        rel_path,
        reason=reason,
    )
    if updated is None:
        raise KeyError(f"{entity_type}:{entity_id}:{state_tag}")
    invalidate_workspace_snapshot_cache(project_dir)
    record_review_entity_change(project_dir, entity_type, entity_id, action="image_updated", image_path=rel_path)
    mark_pipeline_invalidation(
        project_dir,
        5,
        reason,
        source=modified_by,
        subject_type=entity_type,
        subject_id=entity_id,
        clear_approvals=("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )
    return updated
