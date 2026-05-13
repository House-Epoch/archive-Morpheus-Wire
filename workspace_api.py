"""UI-facing workspace snapshot helpers for Morpheus runtime projects."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from supabase_persistence import schedule_graph_persistence, sync_graph_snapshot_to_local
from media_paths import (
    cast_composite_path,
    cast_composites_dir,
    entity_image_candidates,
    entity_upload_media_path,
    frame_composed_dir,
    frame_image_candidates,
    frame_image_path,
    frame_video_candidates,
    frame_video_path,
    frame_video_path_for_storage,
    location_primary_dir,
    location_primary_path,
    prop_generated_dir,
    prop_image_path,
    video_clips_dir,
)


# Upper bound for how long a cached snapshot may serve without even checking the
# filesystem signature. Kept short because in production the web and worker
# pods have no shared filesystem, so local stat-based invalidation cannot react
# to worker-side media writes between two scaffold refreshes. The TTL is the
# safety net that bounds that gap.
_WORKSPACE_SNAPSHOT_TTL_SECONDS = max(
    0.5,
    float(os.environ.get("SCREENWIRE_WORKSPACE_SNAPSHOT_TTL_SECONDS", "5") or 5.0),
)
_WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE = 200
_WORKSPACE_SNAPSHOT_CACHE: dict[str, tuple[float, tuple[tuple[str, int, int, int], ...], dict[str, Any]]] = {}
_WORKSPACE_SNAPSHOT_KEY_FILES = (
    "project_manifest.json",
    "source_files/onboarding_config.json",
    "creative_output/outline_skeleton.md",
    "creative_output/creative_output.md",
    "bible/bible_cast.json",
    "bible/bible_locations.json",
    "bible/bible_props.json",
    "bible/bible_summary.json",
    "scene_packs/manifest.json",
    "graph/narrative_graph.json",
    "logs/ui_workspace_state.json",
    "logs/ui_timeline_overrides.json",
    "logs/ui_chat_history.json",
    "logs/pipeline/ui_phase_report.json",
    "reports/project_report.md",
    "reports/video_prompt_projection.md",
    "reports/project_cover_summary.md",
    "reports/project_cover.png",
    "reports/project_cover_meta.json",
)
_PROJECT_COVER_IMAGE_REL = "reports/project_cover.png"
_PROJECT_COVER_SUMMARY_REL = "reports/project_cover_summary.md"
_PROJECT_COVER_META_REL = "reports/project_cover_meta.json"
# Directory signatures are intentionally shallow. The authoritative source of
# truth for remote worker writes is the refreshed scaffold/manifest, not a full
# recursive walk over media-heavy folders on every workspace GET. Local UI-side
# edits still call invalidate_workspace_snapshot_cache(...) directly.
_WORKSPACE_SNAPSHOT_KEY_DIRS = (
    "source_files",
    cast_composites_dir(),
    location_primary_dir(),
    prop_generated_dir(),
    frame_composed_dir(),
    "frames/prompts",
    video_clips_dir(),
    "video/export",
    "bible",
    "scene_packs",
)
_SOURCE_DOCUMENT_PREVIEW_CHARS = 120_000
_SOURCE_DOCUMENT_TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".csv",
    ".tsv",
    ".srt",
    ".vtt",
    ".pdf",
    ".docx",
}


def load_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def read_text(path: Path, fallback: str = "") -> str:
    if not path.exists():
        return fallback
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return fallback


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
    graph = load_graph(project_dir)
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

    collection_name = graph_collection_name(node_type)
    from graph.runtime_state import save_graph_projection
    from graph.store import GraphStore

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
        if not suppress_invalidation:
            mark_pipeline_invalidation(
                project_dir,
                4,
                "entity_graph_updated",
                source=modified_by,
                subject_type=node_type,
                subject_id=node_id,
                clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
            )
    elif (
        not suppress_invalidation
        and collection_name in {"scenes", "frames", "dialogue"}
    ):
        mark_pipeline_invalidation(
            project_dir,
            5,
            "graph_downstream_updated",
            source=modified_by,
            subject_type=node_type,
            subject_id=node_id,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
    return updated_model.model_dump()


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
        creative_freedom=str(onboarding.get("creativeFreedom") or onboarding.get("creativeFreedomLevel") or "balanced"),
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
    from graph.api import upsert_node
    from graph.runtime_state import save_graph_projection
    from graph.store import GraphStore

    if not isinstance(data, dict):
        raise ValueError("Graph node payload must be an object")

    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    collection_name, id_field = _entity_collection_and_id_field(normalized_type)
    sync_graph_snapshot_to_local(project_dir, force=True)
    store = GraphStore(project_dir)
    graph = _load_or_initialize_graph(store, project_dir)
    registry = getattr(graph, collection_name)

    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Entity name is required")

    node_id = str(data.get(id_field) or "").strip() or _next_entity_id(registry, normalized_type, name)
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
    schedule_graph_persistence(
        project_dir,
        operation="create",
        node_type=normalized_type,
        node_id=node_id,
        actor=modified_by,
        payload={"node": getattr(graph, collection_name)[node_id].model_dump()},
    )
    record_review_entity_change(project_dir, normalized_type, node_id, action="created")
    mark_pipeline_invalidation(
        project_dir,
        4,
        "entity_created",
        source=modified_by,
        subject_type=normalized_type,
        subject_id=node_id,
        clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
    )
    return getattr(graph, collection_name)[node_id].model_dump()


def _context_review_field(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text.replace("|", "/")


def _context_review_entity_image(entity_type: str, item: dict[str, Any]) -> str:
    if entity_type == "cast":
        return _context_review_field(item.get("composite_path") or item.get("storage_object_path") or "")
    if entity_type == "location":
        return _context_review_field(item.get("primary_image_path") or item.get("storage_object_path") or "")
    return _context_review_field(item.get("image_path") or item.get("storage_object_path") or "")


def write_context_review_from_graph(project_dir: Path) -> Path:
    """Mirror UI-authored graph entity notes into source_files.

    Phase 1 reads source_files directly. Keeping this compact text mirror
    lets the Creative Coordinator see operator-provided entities, image
    labels, and embedded state/sublocation hints before it writes the
    parser-owned skeleton, without making graph edits rewrite Phase 1 on
    already-running projects.
    """

    graph = load_json(graph_path(project_dir), {})
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    starting_idea = onboarding.get("extraDetails") or read_text(project_dir / "source_files" / "pitch.md")
    out_path = project_dir / "source_files" / "context_review.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = [
        "# Context_Review",
        "",
        "Starting idea:",
        _context_review_field(starting_idea),
        "",
        "These operator-provided story items are suggestions for Phase 1. Preserve ids/names when they match the source, reconcile contradictions with the uploaded story, and keep one persona per cast id.",
        "",
        "**Cast",
    ]

    cast_registry = _graph_registry(graph, "cast")
    for cast_id, item in sorted(cast_registry.items()):
        identity = item.get("identity") if isinstance(item.get("identity"), dict) else {}
        appearance = _context_review_field(
            " ".join(
                part
                for part in [
                    str(identity.get("head") or ""),
                    str(identity.get("eyes") or ""),
                    str(identity.get("hair") or ""),
                    str(identity.get("face") or ""),
                    str(identity.get("skin") or ""),
                    str(identity.get("build") or ""),
                    str(identity.get("stature") or ""),
                    str(identity.get("upperbody") or ""),
                    str(identity.get("lowerbody") or ""),
                ]
                if part
            )
        )
        description = _context_review_field(item.get("story_summary") or item.get("personality") or item.get("arc_summary") or "")
        lines.extend(
            [
                "///Cast",
                f"/:id={cast_id}",
                f"/:name={_context_review_field(item.get('name') or item.get('display_name') or cast_id)}",
                f"/:description={description}",
                f"/:appearance={appearance}",
                f"/:reference_image_path={_context_review_entity_image('cast', item)}",
            ]
        )
        variants = item.get("state_variants") if isinstance(item.get("state_variants"), dict) else {}
        for tag, raw in sorted(variants.items()):
            if str(tag) == "base" or not isinstance(raw, dict):
                continue
            lines.extend(
                [
                    "//:State",
                    f"/:id={_context_review_field(raw.get('state_tag') or tag)}",
                    f"/:name={_context_review_field(raw.get('name') or raw.get('state_tag') or tag)}",
                    f"/:description={_context_review_field(raw.get('description') or '')}",
                ]
            )
        lines.append("")

    lines.append("**Location")
    location_registry = _graph_registry(graph, "locations")
    for location_id, item in sorted(location_registry.items()):
        lines.extend(
            [
                "///Locations",
                f"/:id={location_id}",
                f"/:name={_context_review_field(item.get('name') or location_id)}",
                f"/:description={_context_review_field(item.get('story_summary') or item.get('description') or '')}",
                f"/:size={_context_review_field(item.get('size') or '')}",
                f"/:structures={_context_review_field(item.get('structures') or '')}",
                f"/:appearance={_context_review_field(item.get('appearance') or item.get('description') or '')}",
                f"/:views={_context_review_field(item.get('views') or '')}",
                f"/:parent={_context_review_field(item.get('parent_location_id') or '')}",
                f"/:reference_image_path={_context_review_entity_image('location', item)}",
                "",
            ]
        )

    lines.append("**Props")
    prop_registry = _graph_registry(graph, "props")
    for prop_id, item in sorted(prop_registry.items()):
        lines.extend(
            [
                "///Props",
                f"/:id={prop_id}",
                f"/:name={_context_review_field(item.get('name') or prop_id)}",
                f"/:description={_context_review_field(item.get('story_summary') or item.get('description') or '')}",
                f"/:appearance={_context_review_field(item.get('appearance') or item.get('description') or '')}",
                f"/:use={_context_review_field(item.get('use') or '')}",
                f"/:reference_image_path={_context_review_entity_image('prop', item)}",
            ]
        )
        variants = item.get("state_variants") if isinstance(item.get("state_variants"), dict) else {}
        for tag, raw in sorted(variants.items()):
            if not isinstance(raw, dict):
                continue
            lines.extend(
                [
                    "//:State",
                    f"/:id={_context_review_field(raw.get('state_tag') or tag)}",
                    f"/:name={_context_review_field(raw.get('name') or raw.get('state_tag') or tag)}",
                    f"/:description={_context_review_field(raw.get('description') or raw.get('appearance') or '')}",
                    f"/:use={_context_review_field(raw.get('use') or raw.get('operation') or '')}",
                ]
            )
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)
    return out_path


def delete_graph_node(
    project_dir: Path,
    node_type: str,
    node_id: str,
    *,
    modified_by: str = "ui",
) -> None:
    from graph.frame_dialogue import iter_frame_dialogue_records
    from graph.runtime_state import save_graph_projection
    from graph.store import GraphStore

    normalized_type = str(node_type or "").strip().lower().rstrip("s")
    collection_name, _id_field = _entity_collection_and_id_field(normalized_type)
    sync_graph_snapshot_to_local(project_dir, force=True)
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
        clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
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
    # `user_uploaded` is a sentinel status that the Phase 4 asset
    # generator honours to skip regeneration — uploads should
    # OVERRIDE generation, not be overwritten by it. Default
    # generated assets stay marked "complete" as before. Agent-owned
    # replacements get their own locked tier: Morpheus can intentionally
    # replace a user upload, but later automatic generation still cannot
    # replace the agent-selected reference.
    composite_status = (
        "user_uploaded"
        if is_user_upload
        else "agent_locked" if is_agent_upload else "complete"
    )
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
    # Keep the graph's storage pointer aligned with the canonical logical path.
    # A user upload can replace `*.jpg` with canonical `*.png`; leaving the old
    # storage pointer lets web-only snapshots keep serving the stale sibling.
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
    # Locked uploads should NOT trigger Phase 4 regen — they ARE the
    # reference. They do, however, dirty downstream frame/video outputs so
    # any already-started visual generation can restart from the new source.
    # Only non-upload writers invalidate Phase 4 because those changes came
    # from automation and need the reference set rebuilt.
    if is_locked_upload:
        mark_pipeline_invalidation(
            project_dir,
            5,
            "user_reference_image_uploaded" if is_user_upload else "agent_reference_image_locked",
            source=modified_by,
            subject_type=entity_type,
            subject_id=entity_id,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
    else:
        mark_pipeline_invalidation(
            project_dir,
            4,
            "entity_reference_image_updated",
            source=modified_by,
            subject_type=entity_type,
            subject_id=entity_id,
            clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
    return updated


def build_frame_context(project_dir: Path, frame_id: str) -> dict[str, Any] | None:
    graph = load_graph(project_dir)
    frames = graph.get("frames") or {}
    if not isinstance(frames, dict):
        return None
    frame = frames.get(frame_id)
    if not isinstance(frame, dict):
        return None

    scenes = graph.get("scenes") or {}
    frame_scene = scenes.get(frame.get("scene_id")) if isinstance(scenes, dict) else None
    frame_dialogue = _frame_dialogue_records_from_graph(frame, graph)

    frame_cast_states = [
        state for state in (frame.get("cast_visible") or [])
        if isinstance(state, dict)
    ]
    frame_cast_states.sort(key=lambda item: str(item.get("cast_id") or ""))

    frame_prop_states = [
        state for state in (frame.get("prop_visible") or [])
        if isinstance(state, dict)
    ]
    frame_prop_states.sort(key=lambda item: str(item.get("prop_id") or ""))

    frame_location_states = []
    if frame.get("location_id"):
        frame_location_states.append({
            "location_id": frame.get("location_id"),
            "frame_id": frame_id,
            "condition_modifiers": frame.get("location_condition_modifiers") or [],
            "atmosphere_override": frame.get("location_atmosphere_override") or "",
            "lighting_override": frame.get("location_lighting_override") or "",
            "damage_level": frame.get("location_damage_level") or "none",
        })

    return {
        "frame": frame,
        "scene": frame_scene if isinstance(frame_scene, dict) else None,
        "dialogue": frame_dialogue,
        "castStates": frame_cast_states,
        "propStates": frame_prop_states,
        "locationStates": frame_location_states,
    }


def workspace_state_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "ui_workspace_state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ui_event_log_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "pipeline" / "ui_events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ui_phase_report_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "pipeline" / "ui_phase_report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _workspace_snapshot_cache_key(project_dir: Path) -> str:
    return str(project_dir.resolve())


def invalidate_workspace_snapshot_cache(project_dir: Path) -> None:
    _WORKSPACE_SNAPSHOT_CACHE.pop(_workspace_snapshot_cache_key(project_dir), None)


def _path_signature(path: Path) -> tuple[int, int, int]:
    try:
        stat = path.stat()
    except FileNotFoundError:
        return (0, 0, 0)

    if path.is_file():
        return (1, stat.st_mtime_ns, stat.st_size)

    try:
        child_count = sum(1 for _ in path.iterdir())
    except Exception:
        child_count = 0
    # Deliberately shallow for hot-path cache checks. Recursive media scans were
    # the main source of workspace refresh churn; worker-side writes are picked
    # up by the short TTL + refreshed manifest/graph files instead.
    return (child_count, stat.st_mtime_ns, 0)


def _workspace_snapshot_signature(project_dir: Path) -> tuple[tuple[str, int, int, int], ...]:
    parts: list[tuple[str, int, int, int]] = []
    for rel_path in _WORKSPACE_SNAPSHOT_KEY_FILES:
        exists_or_count, mtime_ns, size_or_total = _path_signature(project_dir / rel_path)
        parts.append((rel_path, exists_or_count, mtime_ns, size_or_total))
    for rel_path in _WORKSPACE_SNAPSHOT_KEY_DIRS:
        file_count, mtime_ns, total_size = _path_signature(project_dir / rel_path)
        parts.append((rel_path, file_count, mtime_ns, total_size))
    return tuple(parts)


def load_workspace_state(project_dir: Path) -> dict[str, Any]:
    data = load_json(
        workspace_state_path(project_dir),
        {
            "approvals": {},
            "changeRequests": [],
            "reviewEntityChanges": [],
            "pipelineInvalidations": {},
        },
    )
    if not isinstance(data, dict):
        data = {}
    return {
        "approvals": dict(data.get("approvals") or {}),
        "changeRequests": list(data.get("changeRequests") or []),
        "reviewEntityChanges": list(data.get("reviewEntityChanges") or []),
        "pipelineInvalidations": _normalize_pipeline_invalidations(data.get("pipelineInvalidations")),
    }


def save_workspace_state(project_dir: Path, state: dict[str, Any]) -> None:
    payload = {
        "approvals": dict(state.get("approvals") or {}),
        "changeRequests": list(state.get("changeRequests") or []),
        "reviewEntityChanges": list(state.get("reviewEntityChanges") or []),
        "pipelineInvalidations": _normalize_pipeline_invalidations(state.get("pipelineInvalidations")),
    }
    target = workspace_state_path(project_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Atomic write: temp file + os.replace, mirroring `graph/store.py::save`.
    # A crash mid-write would otherwise leave an empty / partially-written
    # workspace_state.json — and the loader's defensive `load_json(default={})`
    # silently swallows that as "no approvals", causing the user to lose every
    # gate approval on the next workspace fetch. The temp file lives in the
    # same directory so `os.replace` stays atomic on Windows + POSIX.
    fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp", prefix=f"{target.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, indent=2) + "\n")
        os.replace(tmp_path, str(target))
    except Exception:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise
    invalidate_workspace_snapshot_cache(project_dir)


def _normalize_pipeline_invalidations(value: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(value, dict):
        return {}

    normalized: dict[str, dict[str, Any]] = {}
    for raw_key, raw_payload in value.items():
        phase_key = str(raw_key or "").strip().lower()
        if not re.fullmatch(r"phase_\d+", phase_key):
            continue
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        try:
            phase_number = int(phase_key.split("_", 1)[1])
        except (IndexError, ValueError):
            continue
        normalized[phase_key] = {
            "phase": phase_number,
            "dirtyAt": str(payload.get("dirtyAt") or ""),
            "reason": str(payload.get("reason") or ""),
            "source": str(payload.get("source") or ""),
            "subjectType": str(payload.get("subjectType") or ""),
            "subjectId": str(payload.get("subjectId") or ""),
        }
    return normalized


def load_pipeline_invalidations(project_dir: Path) -> dict[str, dict[str, Any]]:
    state = load_workspace_state(project_dir)
    return _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))


def dirty_pipeline_phases(project_dir: Path) -> list[int]:
    invalidations = load_pipeline_invalidations(project_dir)
    phases: list[int] = []
    for key in invalidations:
        try:
            phases.append(int(key.split("_", 1)[1]))
        except (IndexError, ValueError):
            continue
    return sorted(set(phases))


def _parse_iso_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def mark_pipeline_invalidation(
    project_dir: Path,
    start_phase: int,
    reason: str,
    *,
    source: str = "ui",
    subject_type: str | None = None,
    subject_id: str | None = None,
    clear_approvals: tuple[str, ...] = (),
) -> dict[str, dict[str, Any]]:
    normalized_start = max(0, min(7, int(start_phase)))
    state = load_workspace_state(project_dir)
    invalidations = _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))
    timestamp = datetime.now(timezone.utc).isoformat()

    for phase_number in range(normalized_start, 8):
        phase_key = f"phase_{phase_number}"
        invalidations[phase_key] = {
            "phase": phase_number,
            "dirtyAt": timestamp,
            "reason": str(reason or "").strip(),
            "source": str(source or "").strip(),
            "subjectType": str(subject_type or "").strip(),
            "subjectId": str(subject_id or "").strip(),
        }

    approvals = dict(state.get("approvals") or {})
    for approval_key in clear_approvals:
        approvals.pop(approval_key, None)
    state["approvals"] = approvals
    state["pipelineInvalidations"] = invalidations
    save_workspace_state(project_dir, state)
    return invalidations


def clear_pipeline_invalidations(
    project_dir: Path,
    *phase_numbers: int,
    not_after: datetime | None = None,
) -> dict[str, dict[str, Any]]:
    state = load_workspace_state(project_dir)
    invalidations = _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))
    cutoff = not_after
    if isinstance(cutoff, datetime):
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)
        else:
            cutoff = cutoff.astimezone(timezone.utc)
    for phase_number in phase_numbers:
        phase_key = f"phase_{int(phase_number)}"
        payload = invalidations.get(phase_key)
        if payload is None:
            continue
        if cutoff is None:
            invalidations.pop(phase_key, None)
            continue
        dirty_at = _parse_iso_datetime(payload.get("dirtyAt"))
        if dirty_at is None or dirty_at <= cutoff:
            invalidations.pop(phase_key, None)
    state["pipelineInvalidations"] = invalidations
    save_workspace_state(project_dir, state)
    return invalidations


def rewind_manifest_phases(
    project_dir: Path,
    start_phase: int,
    reason: str,
    *,
    source: str = "ui",
) -> dict[str, Any]:
    normalized_start = max(1, min(7, int(start_phase)))
    manifest_path = project_dir / "project_manifest.json"
    manifest = load_json(manifest_path, {})
    if not isinstance(manifest, dict):
        manifest = {}

    timestamp = datetime.now(timezone.utc).isoformat()
    phases = manifest.get("phases")
    if not isinstance(phases, dict):
        phases = {}

    for phase_number in range(normalized_start, 8):
        phase_key = f"phase_{phase_number}"
        phase_payload = phases.get(phase_key)
        if not isinstance(phase_payload, dict):
            phase_payload = {}
        phase_payload["status"] = "ready" if phase_number == normalized_start else "pending"
        phase_payload.pop("completedAt", None)
        phase_payload["invalidatedAt"] = timestamp
        phase_payload["invalidationReason"] = str(reason or "").strip()
        phase_payload["invalidationSource"] = str(source or "").strip()
        phases[phase_key] = phase_payload

    manifest["phases"] = phases
    manifest["updatedAt"] = timestamp
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def mark_project_file_change(
    project_dir: Path,
    rel_path: str | Path,
    *,
    source: str = "ui_write",
) -> dict[str, Any] | None:
    normalized = Path(rel_path).as_posix().lstrip("./")
    if not normalized:
        return None
    invalidate_workspace_snapshot_cache(project_dir)

    if normalized.startswith("source_files/"):
        reason = "concept_source_updated"
        mark_pipeline_invalidation(
            project_dir,
            1,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("skeletonApprovedAt", "preAssetsApprovedAt", "referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
        rewind_manifest_phases(project_dir, 1, reason, source=source)
        return {"startPhase": 1, "reason": reason}

    if normalized.startswith("creative_output/"):
        reason = "creative_output_updated"
        mark_pipeline_invalidation(
            project_dir,
            3,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("skeletonApprovedAt", "preAssetsApprovedAt", "referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
        rewind_manifest_phases(project_dir, 3, reason, source=source)
        return {"startPhase": 3, "reason": reason}

    if normalized.startswith("graph/"):
        reason = "graph_artifact_updated"
        mark_pipeline_invalidation(
            project_dir,
            5,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 5, "reason": reason}

    if normalized.startswith(("cast/", "locations/", "props/")):
        reason = "reference_asset_updated"
        mark_pipeline_invalidation(
            project_dir,
            5,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("preAssetsApprovedAt", "referencesApprovedAt", "timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 5, "reason": reason}

    if normalized.startswith("frames/prompts/"):
        reason = "frame_prompt_updated"
        mark_pipeline_invalidation(
            project_dir,
            5,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 5, "reason": reason}

    if normalized.startswith("video/prompts/"):
        reason = "video_prompt_updated"
        mark_pipeline_invalidation(
            project_dir,
            6,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("videoApprovedAt",),
        )
        return {"startPhase": 6, "reason": reason}

    if normalized.startswith(f"{frame_composed_dir()}/"):
        reason = "frame_asset_updated"
        mark_pipeline_invalidation(
            project_dir,
            6,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )
        return {"startPhase": 6, "reason": reason}

    if normalized.startswith(f"{video_clips_dir()}/"):
        reason = "video_clip_updated"
        mark_pipeline_invalidation(
            project_dir,
            7,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("videoApprovedAt",),
        )
        return {"startPhase": 7, "reason": reason}

    if normalized.startswith("video/export/"):
        reason = "video_export_updated"
        mark_pipeline_invalidation(
            project_dir,
            7,
            reason,
            source=source,
            subject_type="file",
            subject_id=normalized,
            clear_approvals=("videoApprovedAt",),
        )
        return {"startPhase": 7, "reason": reason}

    return None


def append_ui_event(project_dir: Path, event: dict[str, Any]) -> None:
    path = ui_event_log_path(project_dir)
    payload = dict(event)
    payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def load_ui_events(project_dir: Path) -> list[dict[str, Any]]:
    path = ui_event_log_path(project_dir)
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except Exception:
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return events


def timeline_overrides_path(project_dir: Path) -> Path:
    path = project_dir / "logs" / "ui_timeline_overrides.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_timeline_overrides(project_dir: Path) -> dict[str, Any]:
    data = load_json(
        timeline_overrides_path(project_dir),
        {
            "hiddenFrameIds": [],
            "expandedFrames": [],
            "frameOverrides": {},
            "dialogueOverrides": {},
        },
    )
    if not isinstance(data, dict):
        data = {}
    return {
        "hiddenFrameIds": list(data.get("hiddenFrameIds") or []),
        "expandedFrames": list(data.get("expandedFrames") or []),
        "frameOverrides": dict(data.get("frameOverrides") or {}),
        "dialogueOverrides": dict(data.get("dialogueOverrides") or {}),
    }


def save_timeline_overrides(project_dir: Path, overrides: dict[str, Any], *, mark_dirty: bool = True) -> None:
    path = timeline_overrides_path(project_dir)
    payload = {
        "hiddenFrameIds": list(overrides.get("hiddenFrameIds") or []),
        "expandedFrames": list(overrides.get("expandedFrames") or []),
        "frameOverrides": dict(overrides.get("frameOverrides") or {}),
        "dialogueOverrides": dict(overrides.get("dialogueOverrides") or {}),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)
    if mark_dirty:
        mark_pipeline_invalidation(
            project_dir,
            5,
            "timeline_override_updated",
            source="timeline_override",
            clear_approvals=("timelineApprovedAt", "videoApprovedAt"),
        )


_VERSIONED_ASSET_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".svg",
    ".mp4",
    ".mov",
    ".webm",
}


def _project_file_url(project_dir: Path, rel_path: str | Path | None) -> str | None:
    if not rel_path:
        return None
    rel = Path(rel_path).as_posix().lstrip("./")
    if not rel:
        return None
    project_id = project_dir.name
    url = f"/api/projects/{project_id}/file/{rel}"
    target = (project_dir / rel).resolve()
    if target.exists() and target.is_file() and target.suffix.lower() in _VERSIONED_ASSET_SUFFIXES:
        stat = target.stat()
        return f"{url}?v={stat.st_mtime_ns}"
    return url


def _safe_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        try:
            return int(float(str(value).strip()))
        except Exception:
            return fallback


def _safe_float(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return fallback


def _manifest_export_path(manifest: dict[str, Any]) -> str | None:
    project = manifest.get("project") if isinstance(manifest.get("project"), dict) else {}
    value = project.get("exportPath") or manifest.get("exportPath")
    text = str(value or "").strip()
    return text or None


def _sequence_for_frame(frame: dict[str, Any], fallback: int) -> int:
    value = frame.get("sequenceIndex", fallback)
    try:
        return int(value)
    except Exception:
        return fallback


def pipeline_artifact_progress(
    project_dir: Path,
    manifest: dict[str, Any],
    graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    graph_data = graph if graph is not None else _graph_data(project_dir)
    manifest_frames = _materialized_manifest_frames(manifest, graph_data)
    expected_frame_count = len(manifest_frames)

    composed_frame_count = 0
    clip_count = 0
    for frame in manifest_frames:
        frame_id = str(frame.get("frameId") or "").strip()
        if not frame_id:
            continue
        if _resolve_frame_image_rel(
            project_dir,
            frame_id,
            frame.get("generatedImagePath"),
            storage_object_path=frame.get("storage_object_path"),
        ):
            composed_frame_count += 1
        clip_rel = _resolve_frame_video_rel(
            project_dir,
            frame_id,
            frame.get("videoPath"),
            storage_object_path=frame.get("video_storage_object_path"),
        )
        if clip_rel:
            clip_count += 1

    return {
        "expectedFrameCount": expected_frame_count,
        "composedFrameCount": composed_frame_count,
        "clipCount": clip_count,
        "hasAnyComposedFrames": composed_frame_count > 0,
        "hasAnyClips": clip_count > 0,
        "allComposedFramesReady": expected_frame_count > 0 and composed_frame_count >= expected_frame_count,
        "allClipsReady": expected_frame_count > 0 and clip_count >= expected_frame_count,
    }


def _phase_checkpoint_path(project_dir: Path, phase_number: int) -> Path:
    return project_dir / "logs" / "pipeline" / f"phase_{int(phase_number)}_checkpoint.json"


def load_phase_checkpoint(project_dir: Path, phase_number: int) -> dict[str, Any]:
    data = load_json(_phase_checkpoint_path(project_dir, phase_number), {})
    return data if isinstance(data, dict) else {}


def _safe_ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return max(0.0, min(1.0, numerator / denominator))


# User-facing progress bands. These are aligned to approval checkpoints,
# not raw wall-clock minutes:
# phase 0   onboard        ->  0-5%
# phase 1   creative outline ->  5-20%   (creative outline review parks here)
# phase 2   REP writing      -> 20-30%
# phase 3   graphing         -> 30-42%   (graph review parks here)
# phase 4   references       -> 42-58%   (reference image review parks here)
# phase 5   frames           -> 58-75%   (frame review parks here)
# phase 6   video clips      -> 75-95%
# phase 7   export           -> 95-100%
PHASE_SEGMENTS: tuple[dict[str, Any], ...] = (
    {"key": "0", "phase": 0, "weight": 5},
    {"key": "1", "phase": 1, "weight": 15},
    {"key": "2", "phase": 2, "weight": 10},
    {"key": "3", "phase": 3, "weight": 12},
    {"key": "4", "phase": 4, "weight": 16},
    {"key": "5", "phase": 5, "weight": 17},
    {"key": "6", "phase": 6, "weight": 20},
    {"key": "7", "phase": 7, "weight": 5},
)
PHASE_WEIGHTS: dict[int, int] = {
    phase: sum(int(segment["weight"]) for segment in PHASE_SEGMENTS if int(segment["phase"]) == phase)
    for phase in range(8)
}
CHECKPOINT_PROGRESS = {
    "skeleton_review": 20,
    "entity_review": 42,
    "reference_review": 58,
    "timeline_review": 75,
    "complete": 100,
}


def _phase_weight_cumulative(phase_number: int) -> tuple[int, int]:
    """Return the (low, high) cumulative % bound for `phase_number`.

    low = sum of weights of all phases strictly before this one
    high = low + this phase's weight

    Each phase has one segment in the 8-phase pipeline.
    """
    phase = int(phase_number)
    matching_indexes = [
        idx for idx, segment in enumerate(PHASE_SEGMENTS) if int(segment["phase"]) == phase
    ]
    if not matching_indexes:
        return 0, 0
    low = sum(int(segment["weight"]) for segment in PHASE_SEGMENTS[: matching_indexes[0]])
    high = sum(int(segment["weight"]) for segment in PHASE_SEGMENTS[: matching_indexes[-1] + 1])
    return low, high


def _phase_1_progress_value(subprogress: float) -> int:
    """Legacy helper for the prose band, now Phase 2 (20-30)."""
    clamped = max(0.0, min(1.0, float(subprogress)))
    return int(round(CHECKPOINT_PROGRESS["skeleton_review"] + (10 * clamped)))


def _phase_progress_value(phase_number: int, subprogress: float) -> int:
    """Project-level 0-100 progress given which phase is active and
    how far through it we are. `subprogress` in [0.0, 1.0]."""
    low, high = _phase_weight_cumulative(phase_number)
    clamped = max(0.0, min(1.0, float(subprogress)))
    return int(round(low + (high - low) * clamped))


# CONCURRENCY_ROADMAP F3 — structured sub-progress. Exposed alongside
# the 0-100 progress integer so the UI can render "17/26 frames" next
# to the bar without string-parsing the `message` field. Kinds map 1:1
# to the artifact counters in _active_phase_detail.
_SUB_PROGRESS_KIND_BY_PHASE: dict[int, str] = {
    2: "scenes_written",
    3: "frame_contracts",
    4: "reference_entities",
    5: "frames_composed",
    6: "clips_rendered",
}


def _phase_1_scene_state(project_dir: Path, checkpoint: dict[str, Any]) -> tuple[int, int, bool, bool]:
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    scenes_dir = project_dir / "creative_output" / "scenes"

    expected_scene_count = _safe_int(checkpoint.get("expected_scene_count"), 0)
    if expected_scene_count <= 0 and skeleton_path.exists():
        skeleton_text = read_text(skeleton_path, "")
        header_matches = {
            int(match)
            for match in re.findall(r"^\s*(?:#+\s*)?(?:SCENE|Scene)\s+(\d+)\b", skeleton_text, re.MULTILINE)
        }
        if header_matches:
            expected_scene_count = len(header_matches)
        else:
            expected_scene_count = len(re.findall(r"^///(?:BEAT|SCENE):\s*", skeleton_text, re.MULTILINE))

    completed_scene_count = _safe_int(checkpoint.get("completed_scene_count"), 0)
    if completed_scene_count <= 0 and scenes_dir.exists():
        completed_scene_count = len(
            [
                path
                for path in scenes_dir.glob("scene_*_draft.md")
                if path.is_file() and path.stat().st_size >= 200
            ]
        )

    skeleton_exists = bool(checkpoint.get("skeleton_exists")) or (
        skeleton_path.exists() and skeleton_path.stat().st_size > 0
    )
    creative_output_exists = bool(checkpoint.get("creative_output_exists")) or (
        creative_output_path.exists() and creative_output_path.stat().st_size > 1000
    )
    return expected_scene_count, completed_scene_count, skeleton_exists, creative_output_exists


def _lookup_nested(data: dict[str, Any], *paths: tuple[str, ...]) -> Any:
    for path in paths:
        current: Any = data
        matched = True
        for segment in path:
            if not isinstance(current, dict) or segment not in current:
                matched = False
                break
            current = current.get(segment)
        if matched:
            return current
    return None


def _frame_has_core_enrichment(frame: dict[str, Any]) -> bool:
    action_summary = _lookup_nested(frame, ("action_summary",), ("actionSummary",))
    if not str(action_summary or "").strip():
        return False

    prompt_block = _lookup_nested(
        frame,
        ("video_optimized_prompt_block",),
        ("videoOptimizedPromptBlock",),
    )
    if not str(prompt_block or "").strip():
        return False

    visual_flow = _lookup_nested(frame, ("visual_flow_element",), ("visualFlowElement",))
    if not visual_flow:
        return False

    shot = _lookup_nested(frame, ("composition", "shot"))
    angle = _lookup_nested(frame, ("composition", "angle"))
    movement = _lookup_nested(frame, ("composition", "movement"))
    if not str(shot or "").strip() or not str(angle or "").strip() or not str(movement or "").strip():
        return False

    dramatic_purpose = _lookup_nested(frame, ("directing", "dramatic_purpose"), ("directing", "dramaticPurpose"))
    beat_turn = _lookup_nested(frame, ("directing", "beat_turn"), ("directing", "beatTurn"))
    pov_owner = _lookup_nested(frame, ("directing", "pov_owner"), ("directing", "povOwner"))
    if not str(dramatic_purpose or "").strip() or not str(beat_turn or "").strip() or not str(pov_owner or "").strip():
        return False

    lighting_direction = _lookup_nested(
        frame,
        ("environment", "lighting", "direction"),
    )
    lighting_quality = _lookup_nested(
        frame,
        ("environment", "lighting", "quality"),
    )
    return lighting_direction is not None and lighting_quality is not None


def _sub_progress(phase_number: int, done: int, expected: int) -> dict[str, Any] | None:
    """Return the structured sub-progress dict for an enumerable phase.

    None when the phase isn't enumerable (phase 0 verify, phase 7 export
    without per-item subdivision) or when `expected <= 0` (kicks before
    we know the target count). Frontend uses this to render "17/26
    frames" next to the bar — no more string-parsing the message.
    """
    kind = _SUB_PROGRESS_KIND_BY_PHASE.get(int(phase_number))
    if not kind or int(expected) <= 0:
        return None
    return {
        "kind": kind,
        "done": max(0, int(done)),
        "expected": int(expected),
    }


def _pipeline_job_stalled_seconds(status_hint: dict[str, Any]) -> int | None:
    """Return the age in seconds of the `updated_at` field on a
    `screenwire_pipeline_jobs` row, or None when it can't be parsed.

    Used by `_active_phase_detail` to decide whether a running job has
    gone silent for so long that the workspace should render a
    "stalled — investigating" indicator instead of the frozen progress
    bar. Graph-state-persistence 2026-04-23 / Fix 1.
    """
    raw = status_hint.get("updated_at")
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        updated_dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if updated_dt.tzinfo is None:
        updated_dt = updated_dt.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - updated_dt).total_seconds()
    if age < 0:
        return 0
    return int(age)


def _active_phase_detail(
    project_dir: Path,
    manifest: dict[str, Any],
    active_phase: int,
    graph: dict[str, Any] | None = None,
    pipeline_job_status: dict[str, Any] | None = None,
) -> tuple[int, str, dict[str, Any] | None]:
    """Return (progress, message, sub_progress) for the active phase.

    `sub_progress` is a structured {kind, done, expected} dict for
    enumerable phases (1/2/3/4/5 — scenes, frames, references, composed
    frames, clips) or None otherwise. Frontend reads this instead of
    regexing the message string.

    When `pipeline_job_status` is provided (expected shape:
    ``{"status": str, "updated_at": str, "message": str,
    "payload": {"failure_cause": str | None, "circuit_breaker": {...}}}``)
    the function honours `screenwire_pipeline_jobs.status` per Pillar 2.4B
    of `docs/operational_symmetry_and_observability_plan.md` and Fix 1 of
    `docs/inspections/graph_state_persistence_2026-04-23.md`:

    * ``status == "error"`` → progress pinned at end-of-active-phase,
      message set to ``payload.failure_cause`` (or ``"Build failed"``),
      and a structured ``{"kind": "failure", "retryable": True,
      "lastFailureMessage": <message>}`` sentinel so the workspace can
      swap the frozen progress bar for a red failure badge + Retry CTA.
    * ``status == "running"`` with ``updated_at`` older than 60 s → keep
      the computed progress but override the message with
      ``"Build appears stalled — investigating..."`` and a
      ``{"kind": "stalled", "stalledForSeconds": ...}`` sentinel so the
      UI can render an amber pulsing indicator.

    When `pipeline_job_status` is None (default) the behaviour is
    identical to the pre-Fix-1 implementation — every existing caller
    that passes no job-status dict sees zero change.
    """
    status_hint = pipeline_job_status if isinstance(pipeline_job_status, dict) else None
    if status_hint is not None:
        status_value = str(status_hint.get("status") or "").strip().lower()
        cancel_flag = bool(status_hint.get("cancel_requested"))
        message = str(status_hint.get("message") or "").strip()
        # Pause-vs-fail split. A user cancel can land on the row in two
        # shapes:
        #   1. status="cancel_requested" (mid-flight — worker hasn't
        #      finalized yet)
        #   2. status="error" + cancel_requested=True (finalized — see
        #      workers/supabase_pipeline_worker.py ~L2007)
        # Both are user-initiated and should render yellow Paused with
        # a Resume CTA, NOT red Failed with Retry.
        if status_value == "cancel_requested" or (status_value == "error" and cancel_flag):
            return (
                _phase_progress_value(active_phase, 1.0),
                message or "Paused by user",
                {
                    "kind": "paused",
                    "retryable": True,
                    "lastMessage": message,
                },
            )
        if status_value == "error":
            payload = status_hint.get("payload")
            payload = payload if isinstance(payload, dict) else {}
            failure_cause = str(payload.get("failure_cause") or "").strip() or "Build failed"
            return (
                _phase_progress_value(active_phase, 1.0),
                failure_cause,
                {
                    "kind": "failure",
                    "retryable": True,
                    "lastFailureMessage": message,
                },
            )

    progress, message, sub = _compute_active_phase_detail(
        project_dir, manifest, active_phase, graph
    )

    if status_hint is not None:
        status_value = str(status_hint.get("status") or "").strip().lower()
        if status_value == "running":
            stalled_seconds = _pipeline_job_stalled_seconds(status_hint)
            if stalled_seconds is not None and stalled_seconds > 60:
                return (
                    progress,
                    "Build appears stalled — investigating...",
                    {
                        "kind": "stalled",
                        "stalledForSeconds": int(stalled_seconds),
                    },
                )

    return progress, message, sub


def _compute_active_phase_detail(
    project_dir: Path,
    manifest: dict[str, Any],
    active_phase: int,
    graph: dict[str, Any] | None = None,
) -> tuple[int, str, dict[str, Any] | None]:
    """Deterministic-from-disk progress computation.

    Factored out of `_active_phase_detail` so the new
    `pipeline_job_status` gate (Fix 1 — graph_state_persistence
    2026-04-23) can wrap this pure on-disk pass without churning the
    existing per-phase early-return ladder. Behaviour must match the
    pre-Fix-1 implementation byte-for-byte when the workspace is not
    consulting `screenwire_pipeline_jobs`.
    """
    graph_data = graph if graph is not None else _graph_data(project_dir)

    if active_phase == 0:
        return _phase_progress_value(0, 0.5), "Verifying project scaffold...", None

    if active_phase == 1:
        checkpoint = load_phase_checkpoint(project_dir, 1)
        stage = str(checkpoint.get("stage") or "").strip().lower()
        skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
        manifest_doc = project_dir / "creative_output" / "manifest.md"
        skeleton_exists = (
            (skeleton_path.exists() and skeleton_path.stat().st_size > 0)
            or (manifest_doc.exists() and manifest_doc.stat().st_size > 0)
        )
        bible_ready = all(
            (project_dir / "bible" / name).exists()
            for name in ("bible_cast.json", "bible_locations.json", "bible_props.json", "bible_summary.json")
        )
        scene_packs_ready = (project_dir / "scene_packs" / "manifest.json").exists()
        if skeleton_exists and bible_ready and scene_packs_ready:
            return _phase_progress_value(1, 0.98), "Creative outline ready for review.", None
        if skeleton_exists or stage == "skeleton_complete":
            return _phase_progress_value(1, 0.75), "Extracting Bible and Scene Packs...", None
        if stage == "phase_1_start":
            return _phase_progress_value(1, 0.08), "Building creative outline...", None
        return _phase_progress_value(1, 0.15), "Building creative outline...", None

    if active_phase == 2:
        checkpoint = load_phase_checkpoint(project_dir, 2) or load_phase_checkpoint(project_dir, 1)
        stage = str(checkpoint.get("stage") or "").strip().lower()
        manifest_doc = project_dir / "creative_output" / "manifest.md"
        if manifest_doc.exists() and manifest_doc.stat().st_size > 0:
            return _phase_progress_value(2, 0.9), "Validating manifest checkpoint...", None
        expected_scene_count, completed_scene_count, skeleton_exists, creative_output_exists = _phase_1_scene_state(
            project_dir,
            checkpoint,
        )
        ratio = _safe_ratio(completed_scene_count, expected_scene_count)
        sub = _sub_progress(2, completed_scene_count, expected_scene_count)

        if stage in {"assembly_complete", "assembly_rebuilt"} or (
            creative_output_exists and expected_scene_count > 0 and completed_scene_count >= expected_scene_count
        ):
            return _phase_progress_value(2, 0.95), "Assembling creative output...", sub
        if skeleton_exists and expected_scene_count > 0:
            if completed_scene_count < expected_scene_count:
                return (
                    _phase_progress_value(2, ratio),
                    f"Writing scene prose ({completed_scene_count}/{expected_scene_count} scenes complete)...",
                    sub,
                )
            return _phase_progress_value(2, 0.9), "Assembling creative output...", sub
        return _phase_progress_value(2, 0.12), "Writing scene prose with REP coordination...", sub

    if active_phase == 3:
        frames = graph_data.get("frames") if isinstance(graph_data.get("frames"), dict) else {}
        frame_count = len(frames)
        enriched_count = sum(1 for frame in frames.values() if isinstance(frame, dict) and _frame_has_core_enrichment(frame))
        sub = _sub_progress(3, enriched_count, frame_count)
        if frame_count > 0:
            ratio = _safe_ratio(enriched_count, frame_count)
            if enriched_count < frame_count:
                return (
                    _phase_progress_value(3, 0.2 + (0.65 * ratio)),
                    f"Resolving frame contracts ({enriched_count}/{frame_count})...",
                    sub,
                )
            # All frames carry core writer/schema contract fields. The
            # remaining graphing steps (tagging, continuity, prompt materialization)
            # used to share one "Finalizing..." label and go silent for
            # 35-80s; fan them out from filesystem + graph signals so the
            # UI can narrate which sub-step is running.
            tagged_count = sum(
                1
                for frame in frames.values()
                if isinstance(frame, dict)
                and isinstance(frame.get("cinematic_tag"), dict)
                and str(frame["cinematic_tag"].get("tag") or "").strip()
            )
            dialogue_ready = (project_dir / "dialogue.json").exists()
            prompts_dir = project_dir / "frames" / "prompts"
            prompts_ready = prompts_dir.is_dir() and any(prompts_dir.glob("*_image.json"))
            if tagged_count < frame_count:
                return (
                    _phase_progress_value(3, 0.86),
                    f"Tagging cinematic frames ({tagged_count}/{frame_count})...",
                    sub,
                )
            if not dialogue_ready:
                return _phase_progress_value(3, 0.9), "Validating continuity...", sub
            if not prompts_ready:
                return _phase_progress_value(3, 0.94), "Assembling prompts and materializing graph...", sub
            return _phase_progress_value(3, 0.97), "Assembling prompts and materializing graph...", sub
        # No frames yet — scene count is not a progress signal during
        # Phase 3 (scenes were written in Phase 2); don't imply it is.
        return _phase_progress_value(3, 0.12), "Building narrative graph...", None

    if active_phase == 4:
        reference_expected = _expected_reference_entity_count(project_dir, manifest, graph_data)
        reference_ready = _completed_reference_entity_count(project_dir, manifest, graph_data)
        sub = _sub_progress(4, reference_ready, reference_expected)
        if reference_expected > 0:
            ratio = _safe_ratio(reference_ready, reference_expected)
            return (
                _phase_progress_value(4, ratio),
                f"Populating reference images ({reference_ready}/{reference_expected} complete)...",
                sub,
            )
        return _phase_progress_value(4, 0.6), "Populating reference images...", None

    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph_data)
    expected_frame_count = _safe_int(artifact_progress.get("expectedFrameCount"), 0)

    if active_phase == 5:
        composed_frame_count = _safe_int(artifact_progress.get("composedFrameCount"), 0)
        sub = _sub_progress(5, composed_frame_count, expected_frame_count)
        if expected_frame_count > 0:
            ratio = _safe_ratio(composed_frame_count, expected_frame_count)
            phase_five = ((manifest.get("phases") or {}).get("phase_5") or {})
            phase_five_complete = str(phase_five.get("status") or "").strip().lower() == "complete"
            if phase_five_complete and composed_frame_count < expected_frame_count:
                # Phase 5 was already approved/advanced once and we're healing
                # partial artifacts. Keep the progress bar in the late-phase
                # band instead of snapping back to the start of frame compose.
                ratio = 0.6 + (0.4 * ratio)
            return (
                _phase_progress_value(5, ratio),
                f"Generating approved frames ({composed_frame_count}/{expected_frame_count} complete)...",
                sub,
            )
        return _phase_progress_value(5, 0.4), "Generating approved frames...", None

    if active_phase == 6:
        clip_count = _safe_int(artifact_progress.get("clipCount"), 0)
        sub = _sub_progress(6, clip_count, expected_frame_count)
        if expected_frame_count > 0:
            ratio = _safe_ratio(clip_count, expected_frame_count)
            return (
                _phase_progress_value(6, ratio),
                f"Generating approved video clips ({clip_count}/{expected_frame_count} complete)...",
                sub,
            )
        return _phase_progress_value(6, 0.4), "Generating approved video clips...", None

    final_export = _resolve_existing_rel_path(
        project_dir,
        [
            "video/export/*_final.mp4",
            "video/export/*_final.mov",
            "video/export/*_final.webm",
            "video/export/*.mp4",
            "video/export/*.mov",
            "video/export/*.webm",
        ],
        _manifest_export_path(manifest),
    )
    if final_export:
        return _phase_progress_value(7, 1.0), "Final export completed.", None
    return _phase_progress_value(7, 0.55), "Exporting final sequence...", None


def pipeline_runtime_progress(
    project_dir: Path,
    manifest: dict[str, Any],
    target_phase: int,
    pipeline_job_status: dict[str, Any] | None = None,
    completion_state: dict[int, bool] | None = None,
) -> dict[str, Any]:
    """Canonical 0-100 project progress + active phase + sub-progress.

    CONCURRENCY_ROADMAP F1/F2/F3:
      - Uses monotonic cumulative phase bands that match the review
        gates users see in the product. A half-written narrative pass
        reads materially underway instead of ~5%, while later repair
        runs stay in their late-phase bands rather than snapping back
        to the start of the pipeline.
      - Keeps the true 0-100 range. A fully-exported project reads
        100%.
      - Returns a structured `subProgress: {kind, done, expected}` so
        the UI can render "17/26 frames" without string-parsing the
        `message`.

    `pipeline_job_status` is the optional
    `screenwire_pipeline_jobs` row (or an equivalent dict shape) that
    matches the active phase. When supplied, `_active_phase_detail`
    will surface failure / stalled sentinels via `subProgress.kind`
    per graph_state_persistence 2026-04-23 Fix 1 (Pillar 2.4B). The
    caller is responsible for looking the row up at most once per
    workspace snapshot and forwarding it here — the function itself
    performs no Supabase I/O.
    """
    completion_state = completion_state or phase_completion_state(project_dir, manifest)
    dirty_phases = set(phase for phase in dirty_pipeline_phases(project_dir) if phase <= int(target_phase))
    active_phase = int(target_phase)

    for phase_number in range(int(target_phase) + 1):
        if phase_number not in dirty_phases and completion_state.get(phase_number):
            continue
        active_phase = phase_number
        break
    else:
        # All phases through target are complete.
        progress, message, sub_progress = _active_phase_detail(
            project_dir,
            manifest,
            active_phase,
            pipeline_job_status=pipeline_job_status,
        )
        if int(target_phase) >= 7:
            # Pipeline's done end-to-end; expose a clean 100%.
            progress = 100
            message = message or "Pipeline complete."
        return {
            "activePhase": active_phase,
            "progress": int(max(0, min(100, progress))),
            "message": message,
            "subProgress": sub_progress,
        }

    progress, message, sub_progress = _active_phase_detail(
        project_dir,
        manifest,
        active_phase,
        pipeline_job_status=pipeline_job_status,
    )
    return {
        "activePhase": active_phase,
        "progress": int(max(0, min(100, progress))),
        "message": message,
        "subProgress": sub_progress,
    }


def phase_completion_state(project_dir: Path, manifest: dict[str, Any]) -> dict[int, bool]:
    phases = manifest.get("phases") or {}
    graph = _graph_data(project_dir)
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)
    reference_expected = _expected_reference_entity_count(project_dir, manifest, graph)
    reference_ready = _completed_reference_entity_count(project_dir, manifest, graph)
    final_export = _resolve_existing_rel_path(
        project_dir,
        [
            "video/export/*_final.mp4",
            "video/export/*_final.mov",
            "video/export/*_final.webm",
            "video/export/*.mp4",
            "video/export/*.mov",
            "video/export/*.webm",
        ],
        _manifest_export_path(manifest),
    )

    # The manifest file is one of two independent sources of truth about
    # phase completion (the other is the graph + Supabase Storage asset
    # set). In production, the web pod's scaffold rehydrate can pull a
    # stale `_fs/project_manifest.json` — e.g. the stub written right
    # after create_project, before the worker managed to flush an updated
    # copy — while the DB graph snapshot and `screenwire_project_assets`
    # rows already prove every phase has landed. In that window,
    # strictly requiring `manifest.phase_N.status == 'complete'` caused
    # `_next_pipeline_target` to return ("preproduction_build", 3) on
    # every project open, respawning Phase 3 and thrashing the worker.
    #
    # Trust the artifact evidence from the graph as a second, authoritative
    # proof. For each phase we compute a pair of signals:
    #   - manifest says complete?  (the fast path when the file is fresh)
    #   - do the artifacts on Supabase Storage prove completion?
    # A phase is considered complete if either is true. Implicit-complete
    # phases (0/1 proven by Phase 2 artifacts existing; 2 proven by the
    # graph being non-empty) mirror the pipeline's own resume logic
    # (run_pipeline.py Phase 3a uses the same "graph has content" signal
    # to skip the parser).
    has_graph_content = bool(
        (graph.get("frames") if isinstance(graph, dict) else None)
        or (graph.get("cast") if isinstance(graph, dict) else None)
        or (graph.get("locations") if isinstance(graph, dict) else None)
    )
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_doc_path = project_dir / "creative_output" / "manifest.md"
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    bible_complete_via_artifacts = all(
        (project_dir / "bible" / name).exists()
        for name in ("bible_cast.json", "bible_locations.json", "bible_props.json", "bible_summary.json")
    )
    scene_packs_complete_via_artifacts = (project_dir / "scene_packs" / "manifest.json").exists()
    phase1_outline_via_artifacts = (
        (
            skeleton_path.exists()
            and skeleton_path.stat().st_size > 0
            and bible_complete_via_artifacts
            and scene_packs_complete_via_artifacts
        )
        or (manifest_doc_path.exists() and manifest_doc_path.stat().st_size > 0)
    )
    phase2_prose_via_artifacts = (
        creative_output_path.exists()
        and creative_output_path.stat().st_size > 1000
    )

    # Phase-3 completion tightening (2026-04-24): "graph has frames"
    # alone is too loose — the Phase-2 parser writes frames into the
    # graph BEFORE the cinematic-tag enrichment pass (Phase 3d) fills
    # in `cinematic_tag.tag`. The old heuristic flipped phase_2 to
    # complete as soon as Phase 3a landed, so UI/worker leapt to
    # Phase 4 against unenriched frames and compounded the reference
    # loop. True Phase-3 completion requires every frame to carry a
    # non-empty `cinematic_tag.tag` — the same gate Phase 3d writes
    # before advance_phase(3, 4). Matches existing tests in
    # tests/test_workspace_api.py (graph_state_persistence 2026-04-23
    # Fix 1 fixture now expects activePhase=3 when frames are unenriched).
    phase3_enriched_via_graph = False
    if isinstance(graph, dict):
        frames_dict = graph.get("frames")
        if isinstance(frames_dict, dict) and frames_dict:
            phase3_enriched_via_graph = all(
                bool(
                    isinstance(frame, dict)
                    and isinstance(frame.get("cinematic_tag"), dict)
                    and str(frame["cinematic_tag"].get("tag") or "").strip()
                )
                for frame in frames_dict.values()
            )
    refs_complete_via_artifacts = (
        reference_expected > 0 and reference_ready >= reference_expected
    )
    frames_complete_via_artifacts = (
        int(artifact_progress["expectedFrameCount"] or 0) > 0
        and artifact_progress["allComposedFramesReady"]
    )
    clips_complete_via_artifacts = (
        int(artifact_progress["expectedFrameCount"] or 0) > 0
        and artifact_progress["allClipsReady"]
    )

    state: dict[int, bool] = {}
    for phase_number in range(8):
        phase = phases.get(f"phase_{phase_number}", {}) or {}
        manifest_complete = str(phase.get("status") or "").strip().lower() == "complete"

        if phase_number == 0:
            state[phase_number] = manifest_complete or has_graph_content
        elif phase_number == 1:
            # Phase 1 produces the outline skeleton plus Bible and Scene Packs.
            state[phase_number] = manifest_complete or phase1_outline_via_artifacts or has_graph_content
        elif phase_number == 2:
            # Phase 2 writes the scene drafts and assembled creative output.
            state[phase_number] = manifest_complete or phase2_prose_via_artifacts or has_graph_content
        elif phase_number == 3:
            # Phase 3 fills and enriches the graph.
            state[phase_number] = manifest_complete or phase3_enriched_via_graph
        elif phase_number == 4:
            if reference_expected <= 0:
                # Nothing to produce — whatever the manifest says wins.
                state[phase_number] = manifest_complete
            else:
                state[phase_number] = (
                    manifest_complete and reference_ready >= reference_expected
                ) or refs_complete_via_artifacts
        elif phase_number == 5:
            if int(artifact_progress["expectedFrameCount"] or 0) <= 0:
                state[phase_number] = manifest_complete
            else:
                state[phase_number] = (
                    manifest_complete and artifact_progress["allComposedFramesReady"]
                ) or frames_complete_via_artifacts
        elif phase_number == 6:
            if int(artifact_progress["expectedFrameCount"] or 0) <= 0:
                state[phase_number] = manifest_complete
            else:
                state[phase_number] = (
                    manifest_complete and artifact_progress["allClipsReady"]
                ) or clips_complete_via_artifacts
        elif phase_number == 7:
            state[phase_number] = manifest_complete or bool(final_export)
        else:
            state[phase_number] = manifest_complete

    return state


def is_phase_artifact_complete(project_dir: Path, manifest: dict[str, Any], phase_number: int) -> bool:
    return bool(phase_completion_state(project_dir, manifest).get(int(phase_number), False))


def resolve_dirty_phase_status(
    approvals: dict[str, Any],
    dirty_phases: dict[str, Any] | set[str] | list[str] | tuple[str, ...],
    artifact_progress: dict[str, Any],
    *,
    has_skeleton: bool = False,
    has_reference_assets: bool = False,
    phase_2_complete: bool = False,
    phase_3_complete: bool = False,
    pre_assets_approved: bool = False,
    has_submitted_concept: bool = False,
    phase_1_started: bool = False,
) -> str | None:
    """Resolve a project's status purely from dirty-phase + approval state.

    This is the canonical dirty-phase decision used by BOTH
    `_status_from_phase_files` (sidecar) and `derive_workflow_status`
    (web_gateway). When `pipelineInvalidations` marks a phase dirty,
    the caller must NEVER fall through to the non-dirty status logic —
    a dirty phase signals the project is being reworked, so reporting
    a stale "complete"/"timeline_review" status from leftover artifacts
    is wrong (audit finding B3).

    `dirty_phases` accepts any iterable yielding phase keys
    ("phase_1".."phase_7"); typically a normalized invalidations dict.

    Returns the status string, or None if no dirty phase applies (the
    caller should then run its normal non-dirty status logic).
    """
    approvals = approvals or {}
    dirty_keys = set(dirty_phases) if dirty_phases else set()
    if not dirty_keys:
        return None

    dirty_preproduction = any(key in dirty_keys for key in ("phase_1", "phase_2", "phase_3"))
    dirty_phase_4 = "phase_4" in dirty_keys
    dirty_phase_5 = "phase_5" in dirty_keys
    dirty_phase_6 = "phase_6" in dirty_keys

    if dirty_preproduction:
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
                return "generating_references"
            return "generating_assets"
        if has_skeleton:
            return "skeleton_review"
        if has_submitted_concept or phase_1_started:
            return "generating_assets"
        return "onboarding"

    if dirty_phase_6:
        if approvals.get("timelineApprovedAt"):
            return "generating_video"
        if artifact_progress.get("allComposedFramesReady"):
            return "timeline_review"
        # B3: previously fell through to non-dirty logic, which could
        # return a stale "complete"/"generating_video" from leftover
        # clips on disk. A dirty phase MUST resolve to a status that
        # reflects the rework. If composed frames aren't ready yet
        # we walk back the gate ladder. The intermediate
        # entity_review/generating_references/generating_assets cases
        # mirror the original (correct) fall-through into the
        # skeletonApproved branch — preserving that behavior is
        # intentional; what we MUST avoid is leaking through to
        # `complete` or `generating_video`.
        if approvals.get("referencesApprovedAt"):
            return "generating_frames"
        if has_reference_assets:
            return "reference_review"
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    if dirty_phase_5:
        if approvals.get("referencesApprovedAt"):
            return "generating_frames"
        if has_reference_assets:
            return "reference_review"
        # B3: same fall-through bug as phase_5. A dirty phase_4
        # without referencesApprovedAt and without ready reference
        # assets means we're back at asset generation/review — not at
        # any later stage even if stale frames/clips are on disk.
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    if dirty_phase_4:
        if has_reference_assets:
            return "reference_review"
        if pre_assets_approved or approvals.get("referencesApprovedAt"):
            return "generating_references"
        if approvals.get("skeletonApprovedAt"):
            if phase_3_complete and not pre_assets_approved:
                return "entity_review"
            if phase_3_complete and pre_assets_approved:
                return "generating_references"
            return "generating_assets"
        return "skeleton_review" if has_skeleton else "onboarding"

    # phase_7 (export) or other dirty phases: no specialized handling
    # yet — let the caller's normal logic decide.
    return None


def resolve_clean_phase_status(
    approvals: dict[str, Any],
    artifact_progress: dict[str, Any],
    *,
    has_skeleton: bool,
    has_reference_assets: bool,
    phase_2_complete: bool,
    phase_3_complete: bool,
    pre_assets_approved: bool,
    has_submitted_concept: bool = False,
    phase_1_started: bool = False,
) -> str:
    """Status string when no pipeline phase is dirty.

    Companion to ``resolve_dirty_phase_status`` (audit finding I1). Both
    `_status_from_phase_files` (sidecar) and `web_gateway.derive_workflow_status`
    (gateway HTTP) call this helper so the home-screen card and the
    in-project navbar always derive the same status from the same inputs.

    Without the shared helper the gateway returned ``"generating_video"``
    whenever ``timelineApprovedAt`` was set, even if the composed frames
    weren't on disk yet — observed live on ``frame_budget_test_*`` where
    the home card said "Rendering Film" but the project workspace
    correctly read "Generating Frames" because the sidecar rolled back
    when ``allComposedFramesReady`` was false. Routing both surfaces
    through this function eliminates that drift.

    The two optional kwargs (``has_submitted_concept`` / ``phase_1_started``)
    are gateway-only signals used to surface a nascent project as
    ``"generating_assets"`` before any artifacts land. The sidecar leaves
    them at the False default and falls through to ``"onboarding"`` for
    the same case, which matches its previous behaviour.
    """
    if artifact_progress.get("allClipsReady"):
        return "complete"
    if approvals.get("timelineApprovedAt"):
        if not artifact_progress.get("allComposedFramesReady"):
            return "generating_frames"
        return "generating_video"
    if artifact_progress.get("hasAnyClips"):
        return "generating_video"
    if artifact_progress.get("allComposedFramesReady"):
        return "timeline_review"
    if approvals.get("referencesApprovedAt") or artifact_progress.get("hasAnyComposedFrames"):
        return "generating_frames"
    if has_reference_assets:
        return "reference_review"
    if approvals.get("skeletonApprovedAt"):
        if phase_3_complete and not pre_assets_approved:
            return "entity_review"
        if phase_3_complete and pre_assets_approved:
            return "generating_references"
        return "generating_assets"
    if has_skeleton:
        return "skeleton_review"
    if has_submitted_concept or phase_1_started:
        return "generating_assets"
    return "onboarding"


def _status_from_phase_files(
    project_dir: Path,
    manifest: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> tuple[str, int]:
    completion_state = completion_state or phase_completion_state(project_dir, manifest)
    try:
        runtime = pipeline_runtime_progress(project_dir, manifest, 7, completion_state=completion_state)
        progress = int(runtime.get("progress") or 0)
    except Exception:
        completed = sum(1 for idx in range(8) if completion_state.get(idx))
        progress = round((completed / 8) * 100)

    creative_output = project_dir / "creative_output" / "creative_output.md"
    skeleton = project_dir / "creative_output" / "outline_skeleton.md"
    manifest_doc = project_dir / "creative_output" / "manifest.md"
    graph = _graph_data(project_dir)
    state = load_workspace_state(project_dir)
    approvals = state.get("approvals") or {}
    invalidations = _normalize_pipeline_invalidations(state.get("pipelineInvalidations"))
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)

    has_skeleton = skeleton.exists() or creative_output.exists() or manifest_doc.exists()
    reference_expected = _expected_reference_entity_count(project_dir, manifest, graph)
    reference_ready = _completed_reference_entity_count(project_dir, manifest, graph)
    has_reference_assets = reference_expected > 0 and reference_ready >= reference_expected
    phase_2_complete = bool(completion_state.get(2))
    phase_3_complete = bool(completion_state.get(3))
    pre_assets_approved = bool(approvals.get("preAssetsApprovedAt") or approvals.get("referencesApprovedAt"))
    onboarding_cfg = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    has_submitted_concept = bool(str(onboarding_cfg.get("conceptSubmittedAt") or "").strip())
    phase_1_started = (manifest.get("phases") or {}).get("phase_1", {}).get("status") in {
        "running",
        "in_progress",
        "complete",
    }

    # Dirty-phase resolution is delegated to the shared helper so the
    # web_gateway and sidecar produce identical statuses for the same
    # project (audit finding I1).
    dirty_status = resolve_dirty_phase_status(
        approvals,
        invalidations,
        artifact_progress,
        has_skeleton=has_skeleton,
        has_reference_assets=has_reference_assets,
        phase_2_complete=phase_2_complete,
        phase_3_complete=phase_3_complete,
        pre_assets_approved=pre_assets_approved,
        has_submitted_concept=has_submitted_concept,
        phase_1_started=phase_1_started,
    )
    if dirty_status is not None:
        return dirty_status, progress

    return resolve_clean_phase_status(
        approvals,
        artifact_progress,
        has_skeleton=has_skeleton,
        has_reference_assets=has_reference_assets,
        phase_2_complete=phase_2_complete,
        phase_3_complete=phase_3_complete,
        pre_assets_approved=pre_assets_approved,
    ), progress


_PIPELINE_BLOCKED_PHASE_LABELS = {
    1: "Creative Outline",
    2: "Creative Writer Parallel (REP)",
    3: "Graphing",
    4: "Reference Image Populate",
    5: "Frame Generation",
    6: "Video Generation",
    7: "Video Export",
}


def derive_pipeline_blocked(
    manifest: dict[str, Any],
    artifact_progress: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Surface a "phase N blocked" record from the manifest, or ``None``.

    Two paths feed this surface:

    1. **Explicit block** — ``run_pipeline.block_phase`` writes
       ``manifest.phases.phase_N.status = "blocked"`` plus ``blockedReason`` /
       ``blockedDetails`` / ``blockedAt`` when a phase ran to its natural end
       without producing the expected artifacts (zero references uploaded,
       zero video clips generated, etc.). This is the new Phase-5 guard added
       2026-04-27 mirroring the existing Phase-3 partial-checkpoint pattern.

    2. **Implicit block** — older projects that ran before the explicit guards
       landed can sit at ``phase_N.status = "complete"`` in the manifest
       while ``allComposedFramesReady`` / ``allClipsReady`` are still ``False``.
       The status-derivation logic correctly holds them at
       ``generating_frames`` / ``generating_video`` because the artifact floor
       is unmet, but the UI parks on a "RENDERING …" pill forever (see the
       live "FEED STALLED" report on the Frame Budget Test project — phase 5
       worker reported complete with ``failedCount=192, completedCount=0``,
       leaving the project stuck for ~16 h before the staleness banner kicked
       in). When ``artifact_progress`` is passed, infer the block from the
       phase=complete + artifacts-missing combination so the UI surfaces the
       correct error without waiting for a manifest backfill.

    Pick the highest-numbered blocked phase (the one closest to the export
    side of the pipeline) so the surfaced reason matches what the user was
    most recently trying to do. Returns ``None`` when nothing is blocked.

    Pure / read-only — no side effects, no I/O. Safe to call inside the
    workspace snapshot cache hot path.
    """
    phases = manifest.get("phases") if isinstance(manifest, dict) else None
    if not isinstance(phases, dict):
        return None

    # 1. Explicit block first — operator-actionable record wins over inference.
    for phase_number in range(7, -1, -1):
        phase = phases.get(f"phase_{phase_number}")
        if not isinstance(phase, dict):
            continue
        status = str(phase.get("status") or "").strip().lower()
        if status != "blocked":
            continue
        details = phase.get("blockedDetails")
        if not isinstance(details, dict):
            details = None
        return {
            "phase": phase_number,
            "phaseLabel": _PIPELINE_BLOCKED_PHASE_LABELS.get(phase_number, f"Phase {phase_number}"),
            "reason": str(phase.get("blockedReason") or "").strip() or "unknown",
            "blockedAt": phase.get("blockedAt") or None,
            "details": details,
            "source": "manifest",
        }

    # 2. Implicit block — phase says complete, artifacts say not.
    if not isinstance(artifact_progress, dict):
        return None
    expected_frames = int(artifact_progress.get("expectedFrameCount") or 0)
    if expected_frames <= 0:
        return None

    def _phase_complete(num: int) -> bool:
        phase = phases.get(f"phase_{num}")
        if not isinstance(phase, dict):
            return False
        return str(phase.get("status") or "").strip().lower() == "complete"

    # Phase 6 inferred: video phase claims complete, no clips on disk.
    if _phase_complete(6) and not artifact_progress.get("allClipsReady"):
        clip_count = int(artifact_progress.get("clipCount") or 0)
        return {
            "phase": 6,
            "phaseLabel": _PIPELINE_BLOCKED_PHASE_LABELS[6],
            "reason": "video_clips_incomplete",
            "blockedAt": None,
            "details": {
                "expected_clips": expected_frames,
                "produced_clips": clip_count,
            },
            "source": "inferred_from_artifacts",
        }
    # Phase 5 inferred: frame phase claims complete, no composed frames on disk.
    if _phase_complete(5) and not artifact_progress.get("allComposedFramesReady"):
        composed = int(artifact_progress.get("composedFrameCount") or 0)
        return {
            "phase": 5,
            "phaseLabel": _PIPELINE_BLOCKED_PHASE_LABELS[5],
            "reason": "composed_frames_incomplete",
            "blockedAt": None,
            "details": {
                "expected_frames": expected_frames,
                "produced_frames": composed,
            },
            "source": "inferred_from_artifacts",
        }
    return None


def classify_ui_gate(path: str) -> str:
    text = str(path or "").lower()
    if "/concept" in text:
        return "onboarding"
    if "/skeleton" in text:
        return "skeleton"
    if "/entities" in text or "/storyboard" in text:
        return "references"
    if "/timeline" in text:
        return "timeline"
    if "/chat" in text or "/graph" in text or "/workspace" in text:
        return "workspace"
    if "/video" in text:
        return "video"
    return "workspace"


def _artifact_stats(project_dir: Path, graph: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    count = lambda pattern: len(list(pattern))
    artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph)

    def _graph_storage_count(registry_name: str) -> int:
        return sum(
            1
            for record in _graph_registry(graph, registry_name).values()
            if str(record.get("storage_object_path") or "").strip()
        )

    cast_reference_count = max(
        count((project_dir / "cast" / "composites").glob("*.png")),
        _graph_storage_count("cast"),
    )
    location_reference_count = max(
        count((project_dir / "locations" / "primary").glob("*.png")),
        _graph_storage_count("locations"),
    )
    prop_reference_count = max(
        count((project_dir / "props" / "generated").glob("*.png")),
        _graph_storage_count("props"),
    )
    project_cover_present = _project_cover_known(
        project_dir,
        manifest=manifest,
    )
    frame_count = len(graph.get("frames") or {}) if isinstance(graph.get("frames"), dict) else len(manifest.get("frames") or [])
    image_prompt_count = count((project_dir / "frames" / "prompts").glob("*_image.json"))
    video_prompt_count = count((project_dir / "video" / "prompts").glob("*_video.json"))
    if frame_count and _manifest_phase_complete(manifest, 3):
        # Railway web hydrates media/prompt artifacts cloud-first, so the local
        # sidecar often has the graph/manifest but not prompt JSON files. Once
        # Phase 3 is complete, those prompts are part of the graph build
        # contract and can be signed from Storage even when local glob counts
        # are zero.
        image_prompt_count = max(image_prompt_count, frame_count)
        video_prompt_count = max(video_prompt_count, frame_count)

    return {
        "hasOnboardingConfig": (project_dir / "source_files" / "onboarding_config.json").exists(),
        "hasSkeleton": (
            (project_dir / "creative_output" / "outline_skeleton.md").exists()
            or (project_dir / "creative_output" / "manifest.md").exists()
        ),
        "hasCreativeOutput": (project_dir / "creative_output" / "creative_output.md").exists(),
        "hasGraph": (project_dir / "graph" / "narrative_graph.json").exists(),
        "hasDialogue": (project_dir / "dialogue.json").exists(),
        "castReferenceCount": cast_reference_count,
        "locationReferenceCount": location_reference_count,
        "locationVariantCount": count((project_dir / "locations" / "variants").glob("*.png")),
        "propReferenceCount": prop_reference_count,
        "imagePromptCount": image_prompt_count,
        "videoPromptCount": video_prompt_count,
        "composedFrameCount": artifact_progress["composedFrameCount"],
        "clipCount": artifact_progress["clipCount"],
        "projectCoverPresent": project_cover_present,
        "sceneCount": len(graph.get("scenes") or {}) if isinstance(graph.get("scenes"), dict) else 0,
        "frameCount": frame_count,
        "expectedFrameCount": artifact_progress["expectedFrameCount"],
        "dialogueNodeCount": len(graph.get("dialogue") or {}) if isinstance(graph.get("dialogue"), dict) else 0,
    }


def _route_stats(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "route": "",
            "gate": "workspace",
            "total": 0,
            "success": 0,
            "errors": 0,
            "avgDurationMs": 0.0,
            "lastStatus": None,
            "lastError": None,
            "lastAt": None,
        }
    )
    duration_sums: dict[str, float] = defaultdict(float)
    for event in events:
        route = str(event.get("path") or "")
        bucket = buckets[route]
        bucket["route"] = route
        bucket["gate"] = str(event.get("gate") or classify_ui_gate(route))
        bucket["total"] += 1
        status_code = _safe_int(event.get("statusCode"), 0)
        if status_code < 400:
            bucket["success"] += 1
        else:
            bucket["errors"] += 1
            if event.get("error"):
                bucket["lastError"] = event.get("error")
        duration_sums[route] += _safe_float(event.get("durationMs"), 0.0)
        bucket["lastStatus"] = status_code
        bucket["lastAt"] = event.get("timestamp")
    rows = []
    for route, bucket in buckets.items():
        total = max(1, _safe_int(bucket["total"], 1))
        bucket["avgDurationMs"] = round(duration_sums[route] / total, 2)
        rows.append(bucket)
    rows.sort(key=lambda item: (-_safe_int(item["errors"]), -_safe_int(item["total"]), str(item["route"])))
    return rows


def _ui_break_findings(workflow: dict[str, Any], artifacts: dict[str, Any], route_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    approvals = workflow.get("approvals") or {}
    findings: list[dict[str, Any]] = []

    def add(severity: str, code: str, message: str) -> None:
        findings.append({"severity": severity, "code": code, "message": message})

    if not artifacts["hasOnboardingConfig"]:
        add("error", "missing_onboarding", "Onboarding config is missing.")
    if approvals.get("skeletonApprovedAt") and not artifacts["hasSkeleton"]:
        add("error", "approved_without_skeleton", "Skeleton was approved but outline_skeleton.md is missing.")
    if approvals.get("skeletonApprovedAt") and not artifacts["hasCreativeOutput"]:
        add("warning", "approved_without_creative_output", "Skeleton was approved but creative_output.md is missing.")
    if artifacts["hasCreativeOutput"] and not artifacts["hasGraph"]:
        add("error", "creative_output_without_graph", "Creative output exists but the narrative graph is missing.")
    if approvals.get("referencesApprovedAt") and (
        artifacts["castReferenceCount"] + artifacts["locationReferenceCount"] + artifacts["propReferenceCount"] == 0
    ):
        add("error", "approved_without_references", "References were approved but no cast/location/prop reference images exist.")
    expected_frames = _safe_int(artifacts.get("expectedFrameCount") or artifacts.get("frameCount"), 0)
    if approvals.get("timelineApprovedAt") and expected_frames and artifacts["composedFrameCount"] < expected_frames:
        add(
            "error",
            "approved_without_frames",
            f"Timeline was approved but only {artifacts['composedFrameCount']} of {expected_frames} composed frames exist.",
        )
    if approvals.get("videoApprovedAt") and expected_frames and artifacts["clipCount"] < expected_frames:
        add(
            "error",
            "approved_without_clips",
            f"Video was approved but only {artifacts['clipCount']} of {expected_frames} rendered clips exist.",
        )
    if artifacts["frameCount"] and artifacts["imagePromptCount"] < artifacts["frameCount"]:
        add("warning", "missing_image_prompts", "Image prompt count is lower than graph frame count.")
    if artifacts["frameCount"] and artifacts["videoPromptCount"] < artifacts["frameCount"]:
        add("warning", "missing_video_prompts", "Video prompt count is lower than graph frame count.")
    if artifacts["hasGraph"] and artifacts["sceneCount"] == 0:
        add("error", "empty_scene_graph", "Narrative graph exists but contains no scenes.")

    failing_routes = [row for row in route_rows if _safe_int(row.get("errors"), 0) > 0]
    if failing_routes:
        top = failing_routes[0]
        add(
            "warning",
            "ui_route_failures",
            f"UI route failures detected. Worst route: {top.get('route')} ({top.get('errors')} errors).",
        )

    return findings


def build_ui_phase_report(project_id: str, project_dir: Path) -> dict[str, Any]:
    manifest = load_json(project_dir / "project_manifest.json", {})
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    graph = load_graph(project_dir)
    workflow = load_workspace_state(project_dir)
    status, progress = _status_from_phase_files(project_dir, manifest)
    events = load_ui_events(project_dir)
    routes = _route_stats(events)
    artifacts = _artifact_stats(project_dir, graph, manifest)
    findings = _ui_break_findings(workflow, artifacts, routes)

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "projectId": project_id,
        "projectName": manifest.get("projectName") or onboarding.get("projectName") or project_id,
        "status": status,
        "progress": progress,
        "approvals": workflow.get("approvals") or {},
        "changeRequests": workflow.get("changeRequests") or [],
        "artifacts": artifacts,
        "eventSummary": {
            "totalEvents": len(events),
            "errorEvents": sum(1 for event in events if _safe_int(event.get("statusCode"), 0) >= 400),
            "lastEventAt": events[-1].get("timestamp") if events else None,
        },
        "routes": routes,
        "breakFindings": findings,
    }


def write_ui_phase_report(project_id: str, project_dir: Path) -> Path:
    report = build_ui_phase_report(project_id, project_dir)
    path = ui_phase_report_path(project_dir)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)
    return path


def load_ui_phase_report(project_dir: Path) -> dict[str, Any]:
    data = load_json(ui_phase_report_path(project_dir), {})
    return data if isinstance(data, dict) else {}


def _load_project_cover_meta(project_dir: Path) -> dict[str, Any]:
    meta = load_json(project_dir / "reports" / "project_cover_meta.json", {})
    return meta if isinstance(meta, dict) else {}


def _manifest_phase_complete(manifest: dict[str, Any], phase_number: int) -> bool:
    phases = manifest.get("phases") if isinstance(manifest, dict) else {}
    phase = (phases or {}).get(f"phase_{phase_number}") if isinstance(phases, dict) else None
    return isinstance(phase, dict) and str(phase.get("status") or "").strip().lower() == "complete"


def _manifest_project_cover(manifest: dict[str, Any]) -> dict[str, Any]:
    project = manifest.get("project") if isinstance(manifest, dict) else {}
    project = project if isinstance(project, dict) else {}
    cover = project.get("cover")
    cover = cover if isinstance(cover, dict) else {}
    return {
        "imagePath": cover.get("imagePath") or project.get("coverImagePath") or manifest.get("coverImagePath"),
        "summaryPath": cover.get("summaryPath") or project.get("coverSummaryPath") or manifest.get("coverSummaryPath"),
        "metaPath": cover.get("metaPath") or project.get("coverMetaPath") or manifest.get("coverMetaPath"),
        "summary": cover.get("summary") or project.get("coverSummary") or manifest.get("coverSummary"),
    }


def _project_cover_known(
    project_dir: Path,
    *,
    manifest: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> bool:
    if (project_dir / _PROJECT_COVER_IMAGE_REL).exists():
        return True
    cover_meta = _load_project_cover_meta(project_dir)
    if str(cover_meta.get("imagePath") or "").strip():
        return True
    if str(_manifest_project_cover(manifest).get("imagePath") or "").strip():
        return True
    if completion_state is not None:
        return bool(completion_state.get(4))
    return _manifest_phase_complete(manifest, 4)


def _project_cover_rel(
    project_dir: Path,
    *,
    manifest: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> str | None:
    cover_meta = _load_project_cover_meta(project_dir)
    manifest_cover = _manifest_project_cover(manifest)
    image_rel = (
        cover_meta.get("imagePath")
        or manifest_cover.get("imagePath")
        or _PROJECT_COVER_IMAGE_REL
    )
    if _project_cover_known(project_dir, manifest=manifest, completion_state=completion_state):
        return Path(str(image_rel)).as_posix().lstrip("./")
    return None


def _project_selection_description(project_dir: Path, onboarding: dict[str, Any]) -> str:
    graph = _graph_data(project_dir)
    world = graph.get("world") if isinstance(graph, dict) else {}
    if isinstance(world, dict):
        world_description = _sentence_limited_summary(
            world.get("world_description"),
            world.get("culture"),
            world.get("era"),
        )
        if world_description:
            return world_description

    bible_summary = load_json(project_dir / "bible" / "bible_summary.json", {})
    if isinstance(bible_summary, dict):
        bible_description = _sentence_limited_summary(
            bible_summary.get("story_premise"),
            bible_summary.get("foundation_excerpt"),
        )
        if bible_description:
            return bible_description

    cover_meta = _load_project_cover_meta(project_dir)
    cover_description = _sentence_limited_summary(cover_meta.get("summary"))
    if cover_description:
        return cover_description

    return _sentence_limited_summary(onboarding.get("extraDetails"))


def _build_project_summary(
    project_id: str,
    project_dir: Path,
    manifest: dict[str, Any],
    onboarding: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> dict[str, Any]:
    status, progress = _status_from_phase_files(project_dir, manifest, completion_state=completion_state)
    phase0 = (manifest.get("phases") or {}).get("phase_0", {}) or {}
    created_at = phase0.get("completedAt") or datetime.now(timezone.utc).isoformat()
    updated_at = manifest.get("updatedAt") or created_at
    cover_meta = _load_project_cover_meta(project_dir)
    manifest_cover = _manifest_project_cover(manifest)
    cover_rel = _project_cover_rel(project_dir, manifest=manifest, completion_state=completion_state)
    return {
        "id": project_id,
        "name": manifest.get("projectName") or onboarding.get("projectName") or project_id,
        "description": _project_selection_description(project_dir, onboarding),
        "status": status,
        "createdAt": created_at,
        "updatedAt": updated_at,
        "creativityLevel": onboarding.get("creativeFreedom", "balanced"),
        "generationMode": "assisted",
        "progress": progress,
        "coverImageUrl": _project_file_url(project_dir, cover_rel),
        "coverSummary": cover_meta.get("summary") or manifest_cover.get("summary"),
    }


def _build_creative_concept(
    project_dir: Path,
    manifest: dict[str, Any],
    onboarding: dict[str, Any],
) -> dict[str, Any]:
    project_name = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name
    pitch_md = read_text(project_dir / "source_files" / "pitch.md")
    source_summary = onboarding.get("extraDetails") or pitch_md.strip()
    first_line = next((line.strip() for line in source_summary.splitlines() if line.strip()), "")
    genres = onboarding.get("genre") or onboarding.get("genres") or []
    if isinstance(genres, str):
        genre_text = genres
    else:
        genre_text = ", ".join(str(item) for item in genres if str(item).strip())
    moods = onboarding.get("mood") or []
    if isinstance(moods, str):
        tone = moods
    else:
        tone = ", ".join(str(item) for item in moods if str(item).strip())

    return {
        "title": project_name,
        "logline": first_line or f"{project_name} concept",
        "synopsis": source_summary,
        "tone": tone,
        "genre": genre_text,
        "sourceText": source_summary,
        "sourceDocuments": _build_source_documents(project_dir),
    }


def _build_source_documents(project_dir: Path) -> list[dict[str, Any]]:
    source_dir = project_dir / "source_files"
    if not source_dir.is_dir():
        return []

    system_names = {"onboarding_config.json", "scene_map.json", "context_review.md"}
    onboarding = load_json(source_dir / "onboarding_config.json", {})
    declared_paths: list[Path] = []
    seen_declared: set[Path] = set()
    for item in (onboarding.get("sourceFiles") or []) if isinstance(onboarding, dict) else []:
        if not isinstance(item, str) or not item.strip():
            continue
        raw_path = Path(item.strip())
        candidates = [project_dir / raw_path]
        if not raw_path.is_absolute():
            candidates.append(source_dir / raw_path)
        for candidate in candidates:
            if candidate in seen_declared:
                continue
            if candidate.is_file():
                declared_paths.append(candidate)
                seen_declared.add(candidate)
                break

    declared_user_uploads = [path for path in declared_paths if path.name != "pitch.md"]
    candidate_paths = declared_user_uploads or declared_paths or sorted(source_dir.iterdir(), key=lambda item: item.name.lower())
    documents: list[dict[str, Any]] = []
    for path in candidate_paths:
        if not path.is_file() or path.name in system_names:
            continue
        suffix = path.suffix.lower()
        if suffix not in _SOURCE_DOCUMENT_TEXT_EXTENSIONS:
            continue
        try:
            text = _read_source_document_text(path)
            size = path.stat().st_size
        except OSError:
            continue
        if not text.strip():
            continue
        truncated = len(text) > _SOURCE_DOCUMENT_PREVIEW_CHARS
        documents.append({
            "name": path.name,
            "path": str(path.relative_to(project_dir)),
            "size": size,
            "text": text[:_SOURCE_DOCUMENT_PREVIEW_CHARS],
            "truncated": truncated,
        })
    return documents


def _read_source_document_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()
        except Exception:
            return ""
    if suffix == ".docx":
        try:
            from docx import Document
            document = Document(str(path))
            return "\n".join(paragraph.text for paragraph in document.paragraphs).strip()
        except Exception:
            return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _graph_data(project_dir: Path) -> dict[str, Any]:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    return load_json(graph_path, {})


def _parse_scene_drafts(project_dir: Path) -> list[dict[str, Any]]:
    """Fallback: parse ///BEAT/SCENE tags from creative_output/scenes/ when graph is empty."""
    import re
    scenes_dir = project_dir / "creative_output" / "scenes"
    if not scenes_dir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for scene_file in sorted(scenes_dir.glob("scene_*_draft.md")):
        text = scene_file.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"///(?:BEAT|SCENE):\s*(.*)", text)
        if not m:
            continue
        tags: dict[str, str] = {}
        for pair in m.group(1).split("|"):
            pair = pair.strip()
            if "=" in pair:
                k, v = pair.split("=", 1)
                tags[k.strip()] = v.strip()
        scene_id = tags.get("id", scene_file.stem)
        cast_list = [c.strip() for c in tags.get("cast", "").split(",") if c.strip()]
        items.append(
            {
                "id": scene_id,
                "number": len(items) + 1,
                "heading": tags.get("title", scene_id),
                "description": f"{tags.get('mood', '')} — {tags.get('int_ext', '')}. {tags.get('time_of_day', '')}".strip(" —."),
                "location": tags.get("location", ""),
                "characters": cast_list,
                "estimatedFrames": 0,
            }
        )
    return items


def _unique_warnings(*payloads: Any) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        for item in payload.get("warnings") or []:
            text = str(item).strip()
            if text and text not in seen:
                out.append(text)
                seen.add(text)
    return out


def _camel_summary(summary: dict[str, Any]) -> dict[str, Any]:
    entity_counts = summary.get("entity_counts") if isinstance(summary.get("entity_counts"), dict) else {}
    return {
        "foundationExcerpt": str(summary.get("foundation_excerpt") or "").strip(),
        "storyPremise": str(summary.get("story_premise") or "").strip(),
        "arcSummary": str(summary.get("arc_summary") or "").strip(),
        "thematicThroughLines": [
            str(item).strip()
            for item in (summary.get("thematic_through_lines") or [])
            if str(item).strip()
        ],
        "sceneCount": _safe_int(summary.get("scene_count"), 0),
        "sceneTitles": [
            str(item).strip()
            for item in (summary.get("scene_titles") or [])
            if str(item).strip()
        ],
        "entityCounts": {
            "cast": _safe_int(entity_counts.get("cast"), 0),
            "locations": _safe_int(entity_counts.get("locations"), 0),
            "props": _safe_int(entity_counts.get("props"), 0),
        },
    }


def _build_outline_bible(project_dir: Path) -> dict[str, Any]:
    cast_payload = load_json(project_dir / "bible" / "bible_cast.json", {})
    locations_payload = load_json(project_dir / "bible" / "bible_locations.json", {})
    props_payload = load_json(project_dir / "bible" / "bible_props.json", {})
    summary_payload = load_json(project_dir / "bible" / "bible_summary.json", {})

    cast = cast_payload.get("cast") if isinstance(cast_payload, dict) else []
    locations = locations_payload.get("locations") if isinstance(locations_payload, dict) else []
    props = props_payload.get("props") if isinstance(props_payload, dict) else []
    return {
        "cast": cast if isinstance(cast, list) else [],
        "locations": locations if isinstance(locations, list) else [],
        "props": props if isinstance(props, list) else [],
        "summary": _camel_summary(summary_payload if isinstance(summary_payload, dict) else {}),
        "warnings": _unique_warnings(cast_payload, locations_payload, props_payload, summary_payload),
        "artifactPaths": {
            "cast": "bible/bible_cast.json",
            "locations": "bible/bible_locations.json",
            "props": "bible/bible_props.json",
            "summary": "bible/bible_summary.json",
        },
    }


def _build_outline_scene_packs(project_dir: Path) -> list[dict[str, Any]]:
    manifest = load_json(project_dir / "scene_packs" / "manifest.json", {})
    scene_packs = manifest.get("scene_packs") if isinstance(manifest, dict) else {}
    beat_order = manifest.get("beat_order") if isinstance(manifest, dict) else []
    scene_order = manifest.get("scene_order") if isinstance(manifest, dict) else []
    if not isinstance(scene_packs, dict):
        return []
    ordered_ids = beat_order if isinstance(beat_order, list) and beat_order else scene_order
    if not isinstance(ordered_ids, list) or not ordered_ids:
        ordered_ids = list(scene_packs.keys())

    out: list[dict[str, Any]] = []
    for beat_id in ordered_ids:
        rel_dir = scene_packs.get(beat_id)
        if not isinstance(rel_dir, str) or not rel_dir:
            continue
        scene_dir = project_dir / rel_dir
        contract = load_json(scene_dir / "scene_contract.json", {})
        staging = load_json(scene_dir / "staging_sequence.json", {})
        summary = load_json(scene_dir / "summary.json", {})
        dialogue = load_json(scene_dir / "dialogue_by_speaker.json", {})
        if not isinstance(contract, dict):
            contract = {}
        if not isinstance(staging, dict):
            staging = {}
        if not isinstance(summary, dict):
            summary = {}
        canonical_beat_id = str(contract.get("beat_id") or contract.get("scene_id") or beat_id)
        out.append(
            {
                "beatId": canonical_beat_id,
                "sceneId": canonical_beat_id,
                "sceneNumber": _safe_int(contract.get("scene_number"), len(out) + 1),
                "title": str(contract.get("title") or ""),
                "summary": str(summary.get("summary") or "").strip(),
                "contract": contract,
                "stagingSequence": staging.get("beats") if isinstance(staging.get("beats"), dict) else {},
                "dialogueBySpeaker": dialogue if isinstance(dialogue, dict) else {},
                "positionBlockPlan": contract.get("position_block_plan") if isinstance(contract.get("position_block_plan"), dict) else {},
                "artifactPaths": {
                    "sceneContract": f"{rel_dir}/scene_contract.json",
                    "stagingSequence": f"{rel_dir}/staging_sequence.json",
                    "summary": f"{rel_dir}/summary.json",
                    "dialogueBySpeaker": f"{rel_dir}/dialogue_by_speaker.json",
                },
            }
        )
    return out


def _location_name_map_from_bible(bible: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in bible.get("locations") or []:
        if not isinstance(item, dict):
            continue
        loc_id = str(item.get("location_id") or item.get("id") or "").strip()
        name = str(item.get("name") or item.get("display_name") or "").strip()
        if loc_id and name:
            out[loc_id] = name
    return out


def _staging_plan_from_pack(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for beat_name in ("start", "mid", "end"):
        beat = raw.get(beat_name)
        if not isinstance(beat, dict):
            continue
        out[beat_name] = {
            "castPositions": beat.get("cast_positions") or {},
            "castLookingAt": beat.get("cast_looking_at") or {},
            "castFacing": beat.get("cast_facing") or {},
            "castEyeDirection": beat.get("cast_eye_direction") or {},
            "propPositions": beat.get("prop_positions") or {},
            "propCastRelations": beat.get("prop_cast_relations") or {},
        }
    return out


def _parse_outline_tag_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for segment in (body.split(" | ") if " | " in body else body.split("|")):
        segment = segment.strip()
        match = re.match(r"([\w\-]+)\s*=\s*(.*)$", segment)
        if match:
            fields[match.group(1).strip()] = match.group(2).strip()
    return fields


def _parse_outline_slash_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    if not text:
        return fields
    for match in re.finditer(
        r"/:\s*([\w\-]+)\s*(?:=|:)?\s*(.*?)(?=(?:\s*/:\s*[\w\-]+\s*(?:=|:)?|\s*//:\s*[\w\-]+|\Z))",
        text,
        re.DOTALL,
    ):
        key = match.group(1).strip()
        value = re.sub(r"\s+", " ", match.group(2)).strip(" ,;\n\t")
        if key and value:
            fields[key] = value
    return fields


def _outline_block_after_tag(markdown: str, start_index: int) -> str:
    match = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|FRAME|FRAME_CONTRACT|DIALOGUE|DIALGOUE|DLG|ADDITION_JUSTIFICATION):",
        markdown[start_index:],
        re.MULTILINE | re.IGNORECASE,
    )
    end_index = start_index + match.start() if match else len(markdown)
    return markdown[start_index:end_index]


def _outline_frame_child_block_after_tag(markdown: str, start_index: int) -> str:
    match = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SCENE|SCENE_STAGING|FRAME|FRAME_CONTRACT|DLG|ADDITION_JUSTIFICATION):",
        markdown[start_index:],
        re.MULTILINE | re.IGNORECASE,
    )
    end_index = start_index + match.start() if match else len(markdown)
    return markdown[start_index:end_index]


def _merge_outline_main_fields(fields: dict[str, str], raw: str, block: str) -> dict[str, str]:
    parent_text = raw + "\n" + re.sub(r"\[\s*//:\s*[\w\-]+.*?\]", "", block or "", flags=re.DOTALL)
    merged = dict(fields)
    for key, value in _parse_outline_slash_fields(parent_text).items():
        merged.setdefault(key, value)
    return merged


def _parse_outline_embedded_fields(block: str, names: tuple[str, ...]) -> list[dict[str, str]]:
    if not block:
        return []
    group_alt = "|".join(re.escape(name) for name in names)
    out: list[dict[str, str]] = []
    for match in re.finditer(rf"\[\s*//:\s*(?:{group_alt})\b(?P<body>.*?)\]", block, re.IGNORECASE | re.DOTALL):
        fields = _parse_outline_slash_fields(match.group("body"))
        if fields:
            out.append(fields)
    return out


def _outline_frame_dialogue_line(fields: dict[str, str]) -> str:
    for key in ("line", "dialogue", "dialogue_text", "text", "raw_line"):
        value = re.sub(r"\s+", " ", str(fields.get(key) or "")).strip()
        if value and value.lower() not in {"none", "false", "0", "no", "silent"}:
            return value
    return ""


def _outline_frame_dialogue_records(markdown: str, frame_end_index: int) -> list[dict[str, str]]:
    block = _outline_frame_child_block_after_tag(markdown, frame_end_index)
    matches = list(re.finditer(r"^///DIA(?:LOGUE|LGOUE):\s*(.*)$", block, re.MULTILINE | re.IGNORECASE))
    records: list[dict[str, str]] = []
    for index, match in enumerate(matches):
        raw = match.group(1)
        child_end = matches[index + 1].start() if index + 1 < len(matches) else len(block)
        owned = block[match.end():child_end]
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, owned)
        line = _outline_frame_dialogue_line(fields)
        if not line:
            continue
        cast_id = str(fields.get("cast_id") or fields.get("cast") or "").strip()
        speaker = str(fields.get("speaker") or fields.get("name") or "").strip()
        records.append({
            "speaker": speaker,
            "castId": cast_id,
            "line": line,
            "performanceNote": str(fields.get("performance_note") or fields.get("perf") or fields.get("delivery") or "").strip(),
        })
    return records


def _outline_frame_dialogue_text(records: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for record in records:
        line = str(record.get("line") or "").strip()
        if not line:
            continue
        speaker = str(record.get("speaker") or "").strip()
        lines.append(f"{speaker}: {line}" if speaker else line)
    return "\n".join(lines).strip()


def _outline_csv(value: Any) -> list[str]:
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _outline_bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "dlg", "dialogue", "spoken"}


def _outline_cam(value: Any, fallback_index: int = 0) -> str:
    raw = str(value or "").strip().lower()
    if "→" in raw:
        raw = raw.split("→", 1)[0].strip()
    if "->" in raw:
        raw = raw.split("->", 1)[0].strip()
    aliases = {"overhead": "above", "top": "above", "high": "above", "ground": "low", "floor": "low"}
    choices = ("north", "south", "east", "west", "above", "low")
    for token in re.split(r"[^a-z]+", raw):
        candidate = aliases.get(token, token)
        if candidate in choices:
            return candidate
    return choices[fallback_index % len(choices)]


def _outline_scene_blocks(markdown: str) -> list[tuple[str, str, int]]:
    matches = list(re.finditer(r"^///(?:BEAT|SCENE):\s*(.*)$", markdown, re.MULTILINE))
    blocks: list[tuple[str, str, int]] = []
    for index, match in enumerate(matches):
        fields = _parse_outline_tag_fields(match.group(1))
        scene_id = fields.get("id") or f"scene_{index + 1:02d}"
        block_end = matches[index + 1].start() if index + 1 < len(matches) else len(markdown)
        blocks.append((scene_id, markdown[match.end():block_end], index + 1))
    return blocks


def _outline_section_text(scene_block: str, section_name: str) -> str:
    active = False
    collected: list[str] = []
    section_pattern = re.compile(
        r"^(?:#+\s*)?\*\*\s*(summary|beats|cast|location|props|setting)\b",
        re.IGNORECASE,
    )
    for raw_line in scene_block.splitlines():
        stripped = raw_line.strip()
        heading = section_pattern.match(stripped)
        if heading:
            if active:
                break
            active = heading.group(1).lower() == section_name.lower()
            continue
        if not active:
            continue
        if (
            stripped.startswith("///FRAME:")
            or stripped.startswith("///BEAT:")
            or stripped.startswith("///SCENE:")
            or stripped.startswith("///BEAT_STAGING:")
            or stripped.startswith("///SCENE_STAGING:")
        ):
            break
        collected.append(raw_line)
    return "\n".join(collected).strip()


def _outline_summary_conditions(markdown: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for scene_id, block, _number in _outline_scene_blocks(markdown):
        summary_text = _outline_section_text(block, "summary")
        if not summary_text:
            continue
        fields = {"entry": "", "exit": ""}
        current_key = ""
        for raw_line in summary_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            match = re.match(r"^(entry(?:\s+conditions)?|exit(?:\s+conditions)?)\s*[:=-]\s*(.*)$", line, re.IGNORECASE)
            if match:
                current_key = "entry" if match.group(1).lower().startswith("entry") else "exit"
                fields[current_key] = " ".join(part for part in (fields[current_key], match.group(2).strip()) if part)
                continue
            if current_key:
                fields[current_key] = " ".join(part for part in (fields[current_key], line) if part)
        if fields["entry"] or fields["exit"]:
            out[scene_id] = fields
    return out


def _legacy_outline_beat_lines(scene_block: str) -> list[str]:
    active = False
    beats: list[str] = []
    for line in scene_block.splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if re.match(r"^(?:#+\s*)?(?:\*\*)?beats\b", lower) or lower == "beats:":
            active = True
            continue
        if active and (
            re.match(r"^(?:#+\s*)?(?:\*\*)?(dialogue|exit|continuity|visual|summary|cast|location|props|setting)\b", lower)
            or stripped.startswith("///BEAT:")
            or stripped.startswith("///SCENE:")
            or stripped.startswith("///BEAT_STAGING:")
            or stripped.startswith("///SCENE_STAGING:")
        ):
            break
        if active and re.match(r"^\d+\.\s+", stripped):
            beats.append(stripped)
    return beats


def _parse_outline_frames(markdown: str) -> dict[str, list[dict[str, Any]]]:
    by_scene: dict[str, list[dict[str, Any]]] = {}
    for scene_id, block, _number in _outline_scene_blocks(markdown):
        frames: list[dict[str, Any]] = []
        for match in re.finditer(r"^///FRAME:\s*(.*)$", block, re.MULTILINE):
            raw = match.group(1)
            fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, _outline_block_after_tag(block, match.end()))
            dialogue_records = _outline_frame_dialogue_records(block, match.end())
            dialogue_text = _outline_frame_dialogue_text(dialogue_records) or fields.get("dialogue") or fields.get("dialogue_gist") or ""
            try:
                local_frame = int(fields.get("local_frame") or fields.get("frame") or len(frames) + 1)
            except (TypeError, ValueError):
                local_frame = len(frames) + 1
            cast_tokens = _outline_csv(fields.get("cast") or fields.get("visible_cast") or "")
            frames.append({
                "localFrame": max(1, local_frame),
                "description": fields.get("description") or fields.get("action") or fields.get("beat") or fields.get("summary") or "",
                "camera": _outline_cam(fields.get("camera") or fields.get("cam") or fields.get("camera_direction"), len(frames)),
                "shotTypeTag": fields.get("shot_type_tag") or fields.get("shot") or "",
                "locationId": fields.get("location") or fields.get("loc") or "",
                "cast": [token.split(":", 1)[0].strip() for token in cast_tokens if token.strip()],
                "castVariants": {
                    token.split(":", 1)[0].strip(): token.split(":", 1)[1].strip()
                    for token in cast_tokens
                    if ":" in token and token.split(":", 1)[0].strip()
                },
                "props": _outline_csv(fields.get("props") or fields.get("prop") or ""),
                "hasDialogue": _outline_bool(fields.get("has_dialogue")) or str(dialogue_text or "").strip().lower() not in {"", "none", "false", "0", "no"},
                "dialogue": dialogue_text,
                "dialogueLines": dialogue_records,
                "blocking": fields.get("blocking") or fields.get("position") or "",
                "source": "stage1_frame",
            })
        if not frames:
            for beat in _legacy_outline_beat_lines(block):
                m = re.match(r"^(\d+)\.\s*(?:\[camera:\s*([^\]]+)\]\s*)?(.*)$", beat, re.I)
                if not m:
                    continue
                frames.append({
                    "localFrame": int(m.group(1)),
                    "description": (m.group(3) or "").strip(),
                    "camera": _outline_cam(m.group(2) or "", len(frames)),
                    "shotTypeTag": "",
                    "locationId": "",
                    "cast": [],
                    "castVariants": {},
                    "props": [],
                    "hasDialogue": bool(re.search(r"\b(says|asks|answers|tells|whispers|shouts|speaks|dialogue)\b", m.group(3) or "", re.I)),
                    "dialogue": "",
                    "dialogueLines": [],
                    "blocking": "",
                    "source": "legacy_beat",
                })
        if frames:
            by_scene[scene_id] = sorted(frames, key=lambda item: _safe_int(item.get("localFrame"), 0))
    return by_scene


def _frame_dialogue_records_from_graph(frame: dict[str, Any], graph: dict[str, Any]) -> list[dict[str, str]]:
    def _record_from_turn(turn: Any) -> dict[str, str] | None:
        if isinstance(turn, str):
            line = turn.strip()
            if not line or line.lower() in {"none", "false", "0", "no", "silent"}:
                return None
            return {
                "speaker": str(frame.get("speaker_tag") or "").strip(),
                "castId": "",
                "line": line,
                "performanceNote": str(frame.get("tone_delivery") or "").strip(),
            }
        if not isinstance(turn, dict):
            return None
        line = str(
            turn.get("text")
            or turn.get("line")
            or turn.get("dialogue")
            or turn.get("raw_line")
            or ""
        ).strip()
        if not line or line.lower() in {"none", "false", "0", "no", "silent"}:
            return None
        return {
            "speaker": str(turn.get("speaker_tag") or turn.get("speaker") or frame.get("speaker_tag") or "").strip(),
            "castId": str(turn.get("cast_id") or "").strip(),
            "line": line,
            "performanceNote": str(
                turn.get("tone_delivery")
                or turn.get("performance_note")
                or turn.get("performanceDirection")
                or frame.get("tone_delivery")
                or ""
            ).strip(),
        }

    records: list[dict[str, str]] = []
    frame_dialogue = frame.get("dialogue")
    if isinstance(frame_dialogue, list):
        for turn in frame_dialogue:
            record = _record_from_turn(turn)
            if record:
                records.append(record)
    else:
        record = _record_from_turn(frame_dialogue)
        if record:
            records.append(record)
    if records:
        return records

    graph_lines = {
        str(item.get("dialogueId") or ""): item
        for item in _graph_dialogue_lines(graph)
        if str(item.get("dialogueId") or "")
    }
    for dialogue_id in frame.get("dialogue_ids") or []:
        item = graph_lines.get(str(dialogue_id))
        if not item:
            continue
        line = str(item.get("rawLine") or item.get("line") or "").strip()
        if not line:
            continue
        records.append({
            "speaker": str(item.get("speaker") or "").strip(),
            "castId": str(item.get("castId") or "").strip(),
            "line": line,
            "performanceNote": str(item.get("performanceDirection") or item.get("performanceNote") or "").strip(),
        })
    if records:
        return records

    dialogue_nodes = graph.get("dialogue") if isinstance(graph.get("dialogue"), dict) else {}
    for dialogue_id in frame.get("dialogue_ids") or []:
        node = dialogue_nodes.get(str(dialogue_id)) if isinstance(dialogue_nodes, dict) else None
        if not isinstance(node, dict):
            continue
        line = str(node.get("raw_line") or node.get("line") or "").strip()
        if not line:
            continue
        records.append({
            "speaker": str(node.get("speaker") or "").strip(),
            "castId": str(node.get("cast_id") or "").strip(),
            "line": line,
            "performanceNote": str(node.get("performance_direction") or "").strip(),
        })
    return records


def _graph_outline_frames_by_beat(graph: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    frames = graph.get("frames") if isinstance(graph.get("frames"), dict) else {}
    frame_order = graph.get("frame_order") if isinstance(graph.get("frame_order"), list) else list(frames.keys())
    out: dict[str, list[dict[str, Any]]] = {}
    local_counts: dict[str, int] = {}
    for fallback_index, frame_id in enumerate(frame_order, start=1):
        frame = frames.get(str(frame_id)) if isinstance(frames, dict) else None
        if not isinstance(frame, dict):
            continue
        beat_id = str(frame.get("parent_beat_id") or frame.get("scene_id") or "beat_01").strip()
        local_counts[beat_id] = local_counts.get(beat_id, 0) + 1
        local_frame = local_counts[beat_id]
        cast_visible = [item for item in (frame.get("cast_visible") or []) if isinstance(item, dict)]
        prop_visible = [item for item in (frame.get("prop_visible") or []) if isinstance(item, dict)]
        cast_ids = [
            str(item.get("cast_id") or "").strip()
            for item in cast_visible
            if str(item.get("cast_id") or "").strip()
        ] or [str(item).strip() for item in (frame.get("cast_ids") or []) if str(item).strip()]
        prop_ids = [
            str(item.get("prop_id") or "").strip()
            for item in prop_visible
            if str(item.get("prop_id") or "").strip()
        ] or [str(item).strip() for item in (frame.get("prop_ids") or []) if str(item).strip()]
        dialogue_lines = _frame_dialogue_records_from_graph(frame, graph)
        dialogue_text = _outline_frame_dialogue_text(dialogue_lines)
        shot_description = str(frame.get("shot_description") or "").strip()
        background_visual = str(frame.get("background_visual_description") or "").strip()
        action_summary = str(frame.get("action_summary") or "").strip()
        narrative_beat = str(frame.get("narrative_beat") or frame.get("source_text") or "").strip()
        blocking_parts = [
            str(item.get("interaction_document") or "").strip()
            for item in cast_visible
            if str(item.get("interaction_document") or "").strip()
        ]
        out.setdefault(beat_id, []).append({
            "localFrame": local_frame,
            "frameId": str(frame.get("frame_id") or frame_id),
            "description": shot_description or action_summary or narrative_beat or background_visual,
            "camera": str((frame.get("background") or {}).get("camera_facing") or "").strip() if isinstance(frame.get("background"), dict) else "",
            "shotTypeTag": shot_description or str((frame.get("composition") or {}).get("shot") or "").strip() if isinstance(frame.get("composition"), dict) else shot_description,
            "shotDescription": shot_description,
            "backgroundVisualDescription": background_visual,
            "sfxDescription": str(frame.get("sfx_description") or "").strip(),
            "atmosphericSoundDescription": str(frame.get("atmospheric_sound_description") or "").strip(),
            "lighting": str(frame.get("lighting") or "").strip(),
            "emotion": str(frame.get("emotion") or "").strip(),
            "locationId": str(frame.get("location_id") or "").strip(),
            "cast": cast_ids,
            "castVisible": cast_visible,
            "castVariants": {
                str(item.get("cast_id") or "").strip(): str(item.get("state") or "").strip()
                for item in cast_visible
                if str(item.get("cast_id") or "").strip() and str(item.get("state") or "").strip()
            },
            "props": prop_ids,
            "propVisible": prop_visible,
            "hasDialogue": bool(dialogue_lines),
            "dialogue": dialogue_text,
            "dialogueLines": dialogue_lines,
            "blocking": "; ".join(blocking_parts),
            "source": "graph_frame",
            "sequence": _safe_int(frame.get("sequence_index"), fallback_index - 1) + 1,
        })
    return out


def _outline_entity_cards_from_graph(graph: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    cast_cards: list[dict[str, Any]] = []
    locations_cards: list[dict[str, Any]] = []
    prop_cards: list[dict[str, Any]] = []

    cast = graph.get("cast") if isinstance(graph.get("cast"), dict) else {}
    for cast_id, node in cast.items():
        if not isinstance(node, dict):
            continue
        identity = node.get("identity") if isinstance(node.get("identity"), dict) else {}
        variants: list[dict[str, Any]] = []
        state_variants = node.get("state_variants") if isinstance(node.get("state_variants"), dict) else {}
        for tag, variant in state_variants.items():
            if not isinstance(variant, dict):
                continue
            variants.append({
                "name": variant.get("name") or str(tag).replace("_", " "),
                "stateTag": variant.get("state_tag") or tag,
                "description": variant.get("description") or "",
                "clothing": variant.get("clothing") or "",
                "top": variant.get("top") or "",
                "bottom": variant.get("bottom") or "",
                "headwear": variant.get("headwear") or "",
                "footwear": variant.get("footwear") or "",
                "accessory": variant.get("accessory") or "",
                "condition": variant.get("condition") or "",
            })
        cast_cards.append({
            "id": str(cast_id),
            "name": node.get("name") or node.get("display_name") or cast_id,
            "age": identity.get("age_descriptor") or "",
            "description": node.get("story_summary") or "",
            "head": identity.get("head") or "",
            "eyes": identity.get("eyes") or "",
            "hair": identity.get("hair") or "",
            "face": identity.get("face") or "",
            "skin": identity.get("skin") or "",
            "build": identity.get("build") or "",
            "stature": identity.get("stature") or "",
            "upperbody": identity.get("upperbody") or "",
            "lowerbody": identity.get("lowerbody") or "",
            "variants": variants,
            "focusType": "cast",
            "editSectionType": "cast",
            "editEntityId": str(cast_id),
        })

    locations = graph.get("locations") if isinstance(graph.get("locations"), dict) else {}
    sublocations = graph.get("sublocations") if isinstance(graph.get("sublocations"), dict) else {}
    sub_by_parent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sub_id, sub in sublocations.items():
        if not isinstance(sub, dict):
            continue
        parent_id = str(sub.get("parent_location_id") or "").strip()
        if not parent_id:
            continue
        sub_by_parent[parent_id].append({
            "id": str(sub_id),
            "name": sub.get("name") or sub_id,
            "description": sub.get("description") or "",
            "size": sub.get("size") or "",
            "structures": sub.get("structures") or "",
            "appearance": sub.get("appearance") or "",
            "views": sub.get("views") or "",
        })
    for loc_id, node in locations.items():
        if not isinstance(node, dict):
            continue
        parent = str(node.get("parent_location_id") or "").strip()
        if parent:
            sub_by_parent[parent].append({
                "id": str(loc_id),
                "name": node.get("name") or loc_id,
                "description": node.get("description") or "",
                "size": node.get("size") or "",
                "structures": node.get("structures") or "",
                "appearance": node.get("appearance") or "",
                "views": node.get("views") or "",
            })
            continue
        locations_cards.append({
            "id": str(loc_id),
            "name": node.get("name") or loc_id,
            "description": node.get("description") or "",
            "size": node.get("size") or "",
            "structures": node.get("structures") or "",
            "appearance": node.get("appearance") or "",
            "views": node.get("views") or "",
            "northfacing": node.get("northfacing") or "",
            "southfacing": node.get("southfacing") or "",
            "eastfacing": node.get("eastfacing") or "",
            "westfacing": node.get("westfacing") or "",
            "sublocations": sub_by_parent.get(str(loc_id), []),
            "focusType": "location",
            "editSectionType": "location",
            "editEntityId": str(loc_id),
        })

    props = graph.get("props") if isinstance(graph.get("props"), dict) else {}
    for prop_id, node in props.items():
        if not isinstance(node, dict):
            continue
        variants = []
        state_variants = node.get("state_variants") if isinstance(node.get("state_variants"), dict) else {}
        for tag, variant in state_variants.items():
            if isinstance(variant, dict):
                variants.append({
                    "name": variant.get("name") or tag,
                    "stateTag": variant.get("state_tag") or tag,
                    "description": variant.get("description") or "",
                    "appearance": variant.get("appearance") or "",
                    "use": variant.get("use") or variant.get("operation") or "",
                })
        prop_cards.append({
            "id": str(prop_id),
            "name": node.get("name") or prop_id,
            "description": node.get("description") or "",
            "appearance": node.get("appearance") or "",
            "use": node.get("use") or "",
            "variants": variants,
            "focusType": "prop",
            "editSectionType": "prop",
            "editEntityId": str(prop_id),
        })

    return {"cast": cast_cards, "locations": locations_cards, "props": prop_cards}


def _outline_entity_cards(markdown: str) -> dict[str, list[dict[str, Any]]]:
    cast: list[dict[str, Any]] = []
    locations: list[dict[str, Any]] = []
    props: list[dict[str, Any]] = []
    location_dirs: dict[str, list[dict[str, str]]] = defaultdict(list)

    for match in re.finditer(r"^///LOCATION_DIR:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, _outline_block_after_tag(markdown, match.end()))
        loc_id = fields.get("id") or fields.get("location") or ""
        if loc_id:
            location_dirs[loc_id].append({
                "direction": fields.get("direction") or "",
                "description": fields.get("description") or "",
                "features": fields.get("features") or "",
            })

    for match in re.finditer(r"^///CAST:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        block = _outline_block_after_tag(markdown, match.end())
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, block)
        state_tags = [tag for tag in _outline_csv(fields.get("state_tags") or "") if tag and tag != "base"]
        embedded_variants = _parse_outline_embedded_fields(block, ("variants", "variant"))
        variant_cards = [{"name": tag, "stateTag": tag} for tag in state_tags]
        for variant in embedded_variants:
            name = variant.get("name") or variant.get("state_tag") or variant.get("tag") or ""
            if not name:
                continue
            variant_cards.append({
                "name": name,
                "stateTag": variant.get("state_tag") or variant.get("tag") or name,
                "age": variant.get("age") or "",
                "appearance": variant.get("appearance") or variant.get("description") or variant.get("wardrobe") or "",
                "hair": variant.get("hair") or "",
                "eye": variant.get("eye") or variant.get("eyes") or "",
                "build": variant.get("build") or "",
            })
        cast.append({
            "id": fields.get("id") or "",
            "name": fields.get("name") or fields.get("id") or "",
            "age": fields.get("age") or "",
            "appearance": fields.get("appearance") or fields.get("wardrobe") or fields.get("clothing") or "",
            "hair": fields.get("hair") or "",
            "eye": fields.get("eye") or fields.get("eyes") or "",
            "build": fields.get("build") or "",
            "variants": variant_cards,
            "focusType": "cast",
            "editSectionType": "cast",
            "editEntityId": fields.get("id") or "",
        })

    raw_locations: list[dict[str, Any]] = []
    for match in re.finditer(r"^///LOCATION:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        block = _outline_block_after_tag(markdown, match.end())
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, block)
        loc_id = fields.get("id") or ""
        embedded_sublocations = _parse_outline_embedded_fields(block, ("sublocations", "sublocation", "variants", "variant"))
        raw_locations.append({
            "id": loc_id,
            "name": fields.get("name") or loc_id,
            "description": fields.get("description") or fields.get("appearance") or fields.get("structures") or "",
            "directionalViews": location_dirs.get(loc_id, []),
            "parent": fields.get("parent") or "",
            "focusType": "location",
            "editSectionType": "location",
            "editEntityId": loc_id,
            "sublocations": [
                {
                    "id": item.get("id") or item.get("location_id") or "",
                    "name": item.get("name") or "",
                    "description": item.get("description") or item.get("appearance") or "",
                    "directionalViews": item.get("directional_views") or item.get("directionalViews") or "",
                }
                for item in embedded_sublocations
                if item.get("name")
            ],
        })
    locations_by_id = {str(item.get("id") or ""): item for item in raw_locations}
    for item in raw_locations:
        parent = str(item.get("parent") or "")
        if parent and parent in locations_by_id:
            locations_by_id[parent].setdefault("sublocations", []).append(item)
        elif not parent:
            locations.append(item)

    for match in re.finditer(r"^///PROP:\s*(.*)$", markdown, re.MULTILINE):
        raw = match.group(1)
        block = _outline_block_after_tag(markdown, match.end())
        fields = _merge_outline_main_fields(_parse_outline_tag_fields(raw), raw, block)
        embedded_variants = _parse_outline_embedded_fields(block, ("variants", "variant"))
        props.append({
            "id": fields.get("id") or "",
            "name": fields.get("name") or fields.get("id") or "",
            "appearance": fields.get("appearance") or fields.get("description") or "",
            "operation": fields.get("operation") or fields.get("function") or fields.get("significance") or "",
            "variants": embedded_variants,
            "focusType": "prop",
            "editSectionType": "prop",
            "editEntityId": fields.get("id") or "",
        })

    return {"cast": cast, "locations": locations, "props": props}


def _build_outline_sections(
    markdown: str,
    scenes: list[dict[str, Any]],
    bible: dict[str, Any],
    graph: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    entity_cards = _outline_entity_cards(markdown)
    graph_entity_cards = _outline_entity_cards_from_graph(graph or {})
    for key in ("cast", "locations", "props"):
        if graph_entity_cards.get(key):
            entity_cards[key] = graph_entity_cards[key]
    summary = bible.get("summary") if isinstance(bible.get("summary"), dict) else {}
    summary_by_scene = _outline_summary_conditions(markdown)
    summary_items: list[dict[str, Any]] = []
    beat_items: list[dict[str, Any]] = []

    def _focus_sentence(value: Any) -> str:
        return str(value or "none").strip().rstrip(".") or "none"

    for scene in scenes:
        scene_id = str(scene.get("id") or "").strip()
        scene_number = _safe_int(scene.get("number"), len(summary_items) + 1)
        scene_title = str(scene.get("title") or scene.get("heading") or scene_id or f"Scene {scene_number}").strip()
        conditions = summary_by_scene.get(scene_id) or {}
        entry = str(conditions.get("entry") or scene.get("entryConditions") or "").strip()
        exit_value = str(conditions.get("exit") or scene.get("exitConditions") or "").strip()
        if entry or exit_value:
            summary_items.append({
                "id": f"{scene_id}:summary" if scene_id else f"scene_{scene_number:02d}:summary",
                "sceneId": scene_id,
                "sceneNumber": scene_number,
                "focusName": f"Beat {scene_number} Summary",
                "entry": entry,
                "exit": exit_value,
                "focusType": "beat",
                "editSectionType": "scene_spec",
                "editEntityId": scene_id,
                "focusContext": f"Beat summary for {scene_title}. Entry: {_focus_sentence(entry)}. Exit: {_focus_sentence(exit_value)}.",
            })
        for frame in scene.get("frames") or []:
            if not isinstance(frame, dict):
                continue
            local_frame = _safe_int(frame.get("localFrame"), len(beat_items) + 1)
            frame_id = f"{scene_id}:frame_{local_frame}" if scene_id else f"scene_{scene_number:02d}:frame_{local_frame}"
            cast_ids = frame.get("cast") if isinstance(frame.get("cast"), list) else []
            prop_ids = frame.get("props") if isinstance(frame.get("props"), list) else []
            dialogue = str(frame.get("dialogue") or "").strip()
            dialogue_lines = frame.get("dialogueLines") if isinstance(frame.get("dialogueLines"), list) else []
            beat_items.append({
                "id": frame_id,
                "sceneId": scene_id,
                "sceneNumber": scene_number,
                "beatId": scene_id,
                "beatTimeOfDay": scene.get("timeOfDay") or "",
                "beatPrimaryLocation": scene.get("location") or scene.get("locationId") or "",
                "beatCastPresent": scene.get("characters") if isinstance(scene.get("characters"), list) else [],
                "beatPropsPresent": scene.get("propsPresent") if isinstance(scene.get("propsPresent"), list) else [],
                "name": f"Beat {scene_number} · Frame {local_frame}",
                "localFrame": local_frame,
                "description": frame.get("description") or "",
                "camera": frame.get("camera") or "",
                "shotTypeTag": frame.get("shotTypeTag") or "",
                "locationId": frame.get("locationId") or "",
                "cast": cast_ids,
                "castVariants": frame.get("castVariants") if isinstance(frame.get("castVariants"), dict) else {},
                "props": prop_ids,
                "hasDialogue": bool(frame.get("hasDialogue")),
                "dialogue": dialogue if dialogue.lower() not in {"none", "false", "0", "no"} else "",
                "dialogueLines": dialogue_lines,
                "blocking": frame.get("blocking") or "",
                "focusType": "outline_frame",
                "editSectionType": "scene_spec",
                "editEntityId": scene_id,
                "focusContext": (
                    f"Stage 1 frame in {scene_title}: local_frame={local_frame}; "
                    f"description={frame.get('description') or 'none'}; camera={frame.get('camera') or 'unspecified'}; "
                    f"shot={frame.get('shotTypeTag') or 'unspecified'}; cast={', '.join(str(item) for item in cast_ids) or 'none'}; "
                    f"props={', '.join(str(item) for item in prop_ids) or 'none'}; dialogue={dialogue or 'none'}."
                ),
            })
    return [
        {
            "title": "Summary",
            "kind": "summary",
            "items": summary_items,
        },
        {
            "title": "Beats",
            "kind": "beats",
            "items": beat_items,
        },
        {"title": "Cast", "kind": "cast", "items": entity_cards.get("cast") or bible.get("cast") or []},
        {"title": "Location", "kind": "locations", "items": entity_cards.get("locations") or bible.get("locations") or []},
        {"title": "Props", "kind": "props", "items": entity_cards.get("props") or bible.get("props") or []},
        {
            "title": "Setting",
            "kind": "setting",
            "items": [{
                "worldDescription": summary.get("foundationExcerpt") or summary.get("storyPremise") or "",
                "year": "",
                "technologyLevel": "",
                "principles": summary.get("thematicThroughLines") or [],
                "focusType": "setting",
                "editSectionType": "story_foundation",
                "editEntityId": "story_foundation",
            }],
        },
    ]


def _scene_items_from_scene_packs(scene_packs: list[dict[str, Any]], bible: dict[str, Any]) -> list[dict[str, Any]]:
    location_names = _location_name_map_from_bible(bible)
    items: list[dict[str, Any]] = []
    for pack in scene_packs:
        contract = pack.get("contract") if isinstance(pack.get("contract"), dict) else {}
        location_id = str(contract.get("location_id") or "")
        frame_budget = contract.get("frame_budget")
        estimated_frames = _safe_int(frame_budget, 0)
        items.append(
            {
                "id": str(pack.get("sceneId") or contract.get("scene_id") or f"scene_{len(items) + 1:02d}"),
                "number": _safe_int(pack.get("sceneNumber") or contract.get("scene_number"), len(items) + 1),
                "heading": str(contract.get("title") or pack.get("sceneId") or ""),
                "title": str(contract.get("title") or ""),
                "description": str(pack.get("summary") or ""),
                "location": location_names.get(location_id, location_id),
                "locationId": location_id,
                "characters": list(contract.get("cast_present") or []),
                "propsPresent": list(contract.get("props_present") or []),
                "estimatedFrames": estimated_frames,
                "timeOfDay": contract.get("time_of_day") or None,
                "intExt": contract.get("int_ext") or "",
                "moodKeywords": list(contract.get("mood_keywords") or []),
                "pacing": contract.get("pacing") or None,
                "entryConditions": None,
                "exitConditions": None,
                "continuityNotes": None,
                "tensionScore": None,
                "stagingPlan": _staging_plan_from_pack(pack.get("stagingSequence")) or None,
                "scenePack": pack,
            }
        )
    return items


def _build_skeleton_plan(project_dir: Path) -> dict[str, Any]:
    graph = _graph_data(project_dir)
    beats = graph.get("beats") if isinstance(graph.get("beats"), dict) else {}
    beat_order = graph.get("beat_order") if isinstance(graph.get("beat_order"), list) else []
    legacy_scenes = graph.get("scenes") or {}
    legacy_scene_order = graph.get("scene_order") or sorted(legacy_scenes.keys())
    locations = _graph_registry(graph, "locations")
    skeleton_markdown = read_text(project_dir / "creative_output" / "outline_skeleton.md")
    if not skeleton_markdown.strip():
        skeleton_markdown = read_text(project_dir / "creative_output" / "manifest.md")
    bible = _build_outline_bible(project_dir)
    scene_packs = _build_outline_scene_packs(project_dir)
    scene_pack_by_id = {str(pack.get("beatId") or pack.get("sceneId") or ""): pack for pack in scene_packs}
    outline_frames_by_scene = _parse_outline_frames(skeleton_markdown)
    graph_frames_by_beat = _graph_outline_frames_by_beat(graph)
    if graph_frames_by_beat:
        outline_frames_by_scene = graph_frames_by_beat

    def _staging_plan(raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict):
            return {}
        out: dict[str, Any] = {}
        for beat_name in ("start", "mid", "end"):
            beat = raw.get(beat_name)
            if not isinstance(beat, dict):
                continue
            out[beat_name] = {
                "castPositions": beat.get("cast_positions") or {},
                "castLookingAt": beat.get("cast_looking_at") or {},
                "castFacing": beat.get("cast_facing") or {},
                "castEyeDirection": beat.get("cast_eye_direction") or {},
                "propPositions": beat.get("prop_positions") or {},
                "propCastRelations": beat.get("prop_cast_relations") or {},
            }
        return out

    items: list[dict[str, Any]] = []
    if beats:
        ordered_beat_ids = [str(item) for item in beat_order if str(item) in beats] or list(beats.keys())
        for beat_id in ordered_beat_ids:
            beat = beats.get(beat_id) if isinstance(beats.get(beat_id), dict) else {}
            location_id = str(beat.get("primary_location") or "").strip()
            location_node = locations.get(location_id, {})
            location_name = location_node.get("name") or location_id or ""
            frames_for_beat = outline_frames_by_scene.get(str(beat_id), [])
            items.append(
                {
                    "id": beat_id,
                    "beatId": beat_id,
                    "sceneId": beat_id,
                    "number": len(items) + 1,
                    "heading": beat.get("title") or beat_id,
                    "title": beat.get("title") or "",
                    "description": " ".join(
                        part
                        for part in [
                            str(beat.get("time_of_day") or "").strip(),
                            f"Location: {location_name}" if location_name else "",
                        ]
                        if part
                    ),
                    "location": location_name,
                    "locationId": location_id,
                    "characters": list(beat.get("cast_present") or []),
                    "propsPresent": list(beat.get("props_present") or []),
                    "estimatedFrames": len(frames_for_beat) or len(beat.get("frame_ids") or []),
                    "timeOfDay": beat.get("time_of_day") or None,
                    "intExt": "",
                    "moodKeywords": [],
                    "pacing": None,
                    "entryConditions": None,
                    "exitConditions": None,
                    "continuityNotes": None,
                    "tensionScore": None,
                    "stagingPlan": None,
                    "scenePack": scene_pack_by_id.get(str(beat_id)),
                    "frames": frames_for_beat,
                }
            )

    if not items:
        for scene_id in legacy_scene_order:
            scene = legacy_scenes.get(scene_id) or {}
            beat_id = str(scene.get("beat_id") or scene_id)
            location_id = scene.get("location_id")
            location_node = locations.get(str(location_id or ""), {})
            location_name = location_node.get("name") or location_id or ""
            staging_plan = _staging_plan(scene.get("staging_plan"))
            scene_pack = scene_pack_by_id.get(str(scene_id))
            pack_summary = str((scene_pack or {}).get("summary") or "").strip()
            pack_contract = (scene_pack or {}).get("contract") if isinstance((scene_pack or {}).get("contract"), dict) else {}
            items.append(
                {
                    "id": scene_id,
                    "beatId": beat_id,
                    "sceneId": beat_id,
                    "number": scene.get("scene_number") or len(items) + 1,
                    "heading": scene.get("scene_heading") or scene.get("title") or scene_id,
                    "title": scene.get("title") or "",
                    "description": pack_summary or scene.get("emotional_arc") or scene.get("entry_conditions") or scene.get("title") or "",
                    "location": location_name,
                    "locationId": location_id or "",
                    "characters": list(scene.get("cast_present") or []),
                    "propsPresent": list(scene.get("props_present") or []),
                    "estimatedFrames": _safe_int(scene.get("frame_count"), _safe_int(pack_contract.get("frame_budget"), len(scene.get("frame_ids") or []))),
                    "timeOfDay": scene.get("time_of_day") or None,
                    "intExt": scene.get("int_ext") or "",
                    "moodKeywords": list(scene.get("mood_keywords") or []),
                    "pacing": scene.get("pacing") or None,
                    "entryConditions": scene.get("entry_conditions") or None,
                    "exitConditions": scene.get("exit_conditions") or None,
                    "continuityNotes": scene.get("continuity_notes") or None,
                    "tensionScore": scene.get("tension_score") if scene.get("tension_score") is not None else None,
                    "stagingPlan": staging_plan or None,
                    "scenePack": scene_pack,
                    "frames": outline_frames_by_scene.get(str(scene_id), []),
                }
            )

    # Fallback: Phase 1 review happens before graphing; Scene Packs are the
    # authoritative structured outline in that window.
    if not items:
        items = _scene_items_from_scene_packs(scene_packs, bible) or _parse_scene_drafts(project_dir)
        for item in items:
            item["frames"] = outline_frames_by_scene.get(str(item.get("id") or ""), [])

    return {
        "scenes": items,
        "totalScenes": len(items),
        "estimatedDuration": max(0, len(items) * 8),
        "markdown": skeleton_markdown,
        "outlineSections": _build_outline_sections(skeleton_markdown, items, bible, graph),
        "summary": bible.get("summary") or {},
        "bible": bible,
        "scenePacks": scene_packs,
    }


def _manifest_frame_map(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        frame.get("frameId"): frame
        for frame in (manifest.get("frames") or [])
        if isinstance(frame, dict) and frame.get("frameId")
    }


def _relative_image_path_from_url(image_url: str | None) -> str | None:
    if not image_url:
        return None
    image_url = str(image_url).split("?", 1)[0]
    project_prefix = "/api/projects/"
    legacy_prefix = "/api/project/file/"
    if image_url.startswith(project_prefix):
        parts = image_url.split("/", 5)
        if len(parts) >= 6 and parts[4] == "file":
            return parts[5]
    if image_url.startswith(legacy_prefix):
        return image_url[len(legacy_prefix):]
    return image_url


_IMAGE_ASSET_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")


def _resolve_path_with_variants(project_dir: Path, rel_path: str | None) -> str | None:
    if not rel_path:
        return None
    normalized = Path(rel_path).as_posix().lstrip("./")
    if not normalized:
        return None

    if any(token in normalized for token in ("*", "?", "[")):
        for match in sorted(project_dir.glob(normalized)):
            if match.is_file():
                return match.relative_to(project_dir).as_posix()
        return None

    target = project_dir / normalized
    if target.exists() and target.is_file():
        return normalized

    stem = target.with_suffix("")
    for suffix in _IMAGE_ASSET_SUFFIXES:
        variant = stem.with_suffix(suffix)
        if variant.exists() and variant.is_file():
            return variant.relative_to(project_dir).as_posix()
    return None


def _resolve_frame_image_rel(
    project_dir: Path,
    frame_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return the project-relative image path for a frame, or None if unavailable.

    Resolution order:
    1. `declared` path or standard candidates — if the file exists in the
       current runtime cache.
    2. Storage-backed declared path — when the graph/asset index confirms the
       object is on Supabase Storage and the file is absent locally.
    3. `storage_object_path` canonical fallback — when the local file is gone and
       `composed_image_path` was never set, but the frame was uploaded to
       Supabase Storage.  Returns the canonical rel-path so the file-serving
       endpoint can look up the asset by logical_path and sign-redirect.
    """
    result = _resolve_existing_rel_path(
        project_dir,
        frame_image_candidates(frame_id),
        declared,
        allow_declared_absent=bool(storage_object_path),
    )
    if result is not None:
        return result
    # Local file absent and no composed_image_path in graph.  If we know the
    # frame reached Supabase Storage (storage_object_path is set), return the
    # canonical rel-path so _project_file_url builds a URL that the server's
    # _project_file_response can sign-redirect to Storage.
    if storage_object_path:
        return frame_image_path(frame_id)
    return None


def _resolve_frame_image_display_rel(
    project_dir: Path,
    frame_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return a signable display path, even while completion is still pending.

    The web file endpoint can resolve declared logical paths through
    `screenwire_project_assets` even before the graph snapshot has a storage
    pointer. Completion/status code must stay stricter and use
    `_resolve_frame_image_rel`; display code uses this helper so storyboard and
    timeline cards do not blank during asset-index/graph sync races.
    """
    result = _resolve_existing_rel_path(
        project_dir,
        frame_image_candidates(frame_id),
        declared,
        allow_declared_absent=True,
    )
    if result is not None:
        return result
    if storage_object_path:
        return frame_image_path(frame_id)
    return None


def _resolve_frame_video_rel(
    project_dir: Path,
    frame_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    result = _resolve_existing_rel_path(
        project_dir,
        frame_video_candidates(frame_id),
        declared,
        allow_declared_absent=bool(storage_object_path),
    )
    if result is not None:
        return result
    if storage_object_path:
        return frame_video_path_for_storage(frame_id, storage_object_path)
    return None


def _resolve_entity_image_rel(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return the project-relative image path for a cast/location/prop entity, or None.

    Mirrors _resolve_frame_image_rel for entity card images.

    Resolution order:
    1. `declared` path or standard candidates — if the file exists locally.
    2. `declared` unconditional fallback — non-None declared path even when the
       file is absent (server will sign-redirect via Supabase Storage).
    3. `storage_object_path` fallback — when the local file is gone and the
       declared path was never set, but the entity image was uploaded to Supabase
       Storage. Returns the canonical rel-path (first candidate) so the
       file-serving endpoint can sign-redirect to Storage.
    """
    candidates = _entity_path_candidates(entity_type, entity_id)
    result = _resolve_existing_rel_path(
        project_dir,
        candidates,
        declared,
        allow_declared_absent=bool(storage_object_path),
    )
    if result is not None:
        return result
    # Local file absent and no declared path. If we know the entity image reached
    # Supabase Storage, return the canonical rel-path so _project_file_url builds
    # a URL the server's _project_file_response can sign-redirect to Storage.
    if storage_object_path:
        return candidates[0]
    return None


def _resolve_entity_image_display_rel(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return a signable entity image path for UI display.

    Completion checks stay stricter via _resolve_entity_image_rel. Display can
    safely emit a declared logical path because /api/projects/{id}/file signs
    through screenwire_project_assets and fails closed when no Storage row
    exists. This preserves web-only behavior without blanking cards during
    graph/storage-pointer sync races.
    """
    candidates = _entity_path_candidates(entity_type, entity_id)
    result = _resolve_existing_rel_path(
        project_dir,
        candidates,
        declared,
        allow_declared_absent=True,
    )
    if result is not None:
        return result
    if storage_object_path:
        return candidates[0]
    return None


def _asset_available(project_dir: Path, rel_path: str | None, storage_object_path: str | None = None) -> bool:
    if not rel_path:
        return False
    if str(storage_object_path or "").strip():
        return True
    return (project_dir / rel_path).exists()


def _build_expanded_frame(project_dir: Path, source_frame: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    rel_image = override.get("imageRel") or _relative_image_path_from_url(source_frame.get("imageUrl"))
    rel_video = override.get("videoRel") or _relative_image_path_from_url(source_frame.get("videoUrl"))
    source_duration = _safe_float(source_frame.get("duration"), 5.0)
    frame = {
        "id": override.get("id"),
        "storyboardId": override.get("storyboardId") or source_frame.get("storyboardId") or source_frame.get("id"),
        "sequence": 0,
        "imageUrl": _project_file_url(project_dir, rel_image),
        "videoUrl": _project_file_url(project_dir, rel_video),
        "imagePath": rel_image,
        "videoPath": rel_video,
        "mediaShape": "image_frame",
        "prompt": override.get("prompt") or source_frame.get("prompt") or "",
        "status": "complete" if rel_image else "pending",
        "duration": max(2, min(10, _safe_float(override.get("duration"), source_duration or 5.0))),
        "dialogueId": override.get("dialogueId", source_frame.get("dialogueId")),
        "trimStart": _safe_float(
            override.get("trimStart") if override.get("trimStart") is not None else source_frame.get("trimStart"),
            0.0,
        ),
        "trimEnd": _safe_float(
            override.get("trimEnd") if override.get("trimEnd") is not None else source_frame.get("trimEnd"),
            0.0,
        ),
        "sourceFrameId": override.get("sourceFrameId") or source_frame.get("sourceFrameId") or source_frame.get("id"),
        "isExpanded": True,
        "direction": override.get("direction"),
    }
    return frame


def _video_push_base_id(video_path: str | None, fallback: str) -> str:
    source = Path(str(video_path or fallback)).stem or str(fallback)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", source).strip("_")
    return slug or str(fallback)


def _annotate_timeline_video_pushes(timeline: list[dict[str, Any]]) -> None:
    """Annotate contiguous timeline frames that resolve to the same generated clip.

    Phase 6 can now produce one clip from several continuous frames. The image
    timeline remains one cell per frame, but the video timeline needs clip-level
    metadata so the client does not assume frame/video 1:1 alignment.
    """
    cursor = 0
    while cursor < len(timeline):
        frame = timeline[cursor]
        video_url = frame.get("videoUrl")
        video_path = frame.get("videoPath")
        if not video_url:
            cursor += 1
            continue

        key = str(video_path or video_url)
        end = cursor + 1
        while end < len(timeline):
            next_frame = timeline[end]
            if not next_frame.get("videoUrl"):
                break
            next_key = str(next_frame.get("videoPath") or next_frame.get("videoUrl"))
            if next_key != key:
                break
            end += 1

        segment = timeline[cursor:end]
        span = len(segment)
        frame_ids = [str(item.get("id") or "") for item in segment if item.get("id")]
        sequences = [_safe_int(item.get("sequence"), 0) for item in segment]
        start_sequence = min(sequences) if sequences else _safe_int(frame.get("sequence"), cursor + 1)
        end_sequence = max(sequences) if sequences else start_sequence
        push_id = f"vpush_{start_sequence}_{_video_push_base_id(str(video_path or ''), str(frame.get('id') or start_sequence))}"
        push_duration = round(sum(_safe_float(item.get("duration"), 0.0) for item in segment), 1)
        video_shape = "bundle" if span > 1 else "single"

        for offset, item in enumerate(segment):
            if span == 1:
                role = "single"
            elif offset == 0:
                role = "start"
            elif offset == span - 1:
                role = "end"
            else:
                role = "middle"
            item["videoPushId"] = push_id
            item["videoPushFrameIds"] = frame_ids
            item["videoPushStartFrameId"] = frame_ids[0] if frame_ids else item.get("id")
            item["videoPushEndFrameId"] = frame_ids[-1] if frame_ids else item.get("id")
            item["videoPushStartSequence"] = start_sequence
            item["videoPushEndSequence"] = end_sequence
            item["videoPushSpan"] = span
            item["videoPushIndex"] = offset
            item["videoPushRole"] = role
            item["videoPushDuration"] = push_duration
            item["videoShape"] = video_shape

        cursor = end


def _entity_path_candidates(entity_type: str, entity_id: str) -> list[str]:
    return entity_image_candidates(entity_type, entity_id)


def _resolve_existing_rel_path(
    project_dir: Path,
    candidates: list[str],
    declared: str | None = None,
    *,
    allow_declared_absent: bool = True,
) -> str | None:
    paths = ([declared] if declared else []) + candidates
    for rel in paths:
        if not rel:
            continue
        resolved = _resolve_path_with_variants(project_dir, rel)
        if resolved:
            return resolved
    if allow_declared_absent and declared:
        normalized = Path(declared).as_posix().lstrip("./")
        if normalized:
            return normalized
    return None


def _graph_registry(graph: dict[str, Any], registry_name: str) -> dict[str, dict[str, Any]]:
    registry = graph.get(registry_name) or {}
    if not isinstance(registry, dict):
        return {}
    return {str(key): value for key, value in registry.items() if isinstance(value, dict)}


def _graph_dialogue_lines(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Return dialogue.json-shaped rows from frame-owned dialogue or legacy registry."""
    frames = _graph_registry(graph, "frames")
    legacy_dialogue = _graph_registry(graph, "dialogue")
    frame_order = [
        str(frame_id)
        for frame_id in (graph.get("frame_order") or [])
        if str(frame_id) in frames
    ]
    frame_order.extend(frame_id for frame_id in frames.keys() if frame_id not in frame_order)

    linked_frames_by_dialogue: dict[str, list[str]] = defaultdict(list)
    for frame_id in frame_order:
        frame = frames.get(frame_id) or {}
        for dialogue_id in frame.get("dialogue_ids") or []:
            dialogue_id = str(dialogue_id or "").strip()
            if dialogue_id and frame_id not in linked_frames_by_dialogue[dialogue_id]:
                linked_frames_by_dialogue[dialogue_id].append(frame_id)

    def _extension_prompts(frame: dict[str, Any], legacy: dict[str, Any]) -> list[str]:
        prompts = [
            str(prompt).strip()
            for prompt in (
                frame.get("video_extension_prompts")
                or legacy.get("video_extension_prompts")
                or []
            )
            if str(prompt).strip()
        ]
        single_prompt = str(legacy.get("video_extension_prompt") or "").strip()
        if single_prompt and single_prompt not in prompts:
            prompts.insert(0, single_prompt)
        return prompts

    def _segments(legacy: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for index, seg in enumerate(legacy.get("frame_segments") or []):
            if not isinstance(seg, dict):
                continue
            frame_id = str(seg.get("frame_id") or "").strip()
            text = str(seg.get("text") or "").strip()
            if not frame_id or not text:
                continue
            out.append({"frameId": frame_id, "text": text, "order": int(seg.get("order", index) or 0)})
        return out

    def _line_from_values(
        *,
        dialogue_id: str,
        frame_id: str,
        frame: dict[str, Any],
        legacy: dict[str, Any],
        turn: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        turn = turn or {}
        line = str(
            turn.get("text")
            or turn.get("raw_line")
            or turn.get("line")
            or legacy.get("raw_line")
            or legacy.get("line")
            or ""
        ).strip()
        cast_id = str(turn.get("cast_id") or legacy.get("cast_id") or "").strip()
        speaker = str(
            turn.get("speaker_tag")
            or turn.get("speaker")
            or legacy.get("speaker")
            or cast_id
            or "UNKNOWN"
        ).strip()
        primary_frame = str(
            legacy.get("primary_visual_frame")
            or legacy.get("start_frame")
            or frame_id
        ).strip()
        start_frame = str(legacy.get("start_frame") or primary_frame).strip()
        end_frame = str(legacy.get("end_frame") or start_frame).strip()
        reaction_ids = [
            str(fid).strip()
            for fid in list(legacy.get("reaction_frame_ids") or []) + linked_frames_by_dialogue.get(dialogue_id, [])
            if str(fid).strip() and str(fid).strip() != primary_frame
        ]
        reaction_ids = list(dict.fromkeys(reaction_ids))
        environment = frame.get("dialogue_environment") if isinstance(frame.get("dialogue_environment"), dict) else {}
        prompts = _extension_prompts(frame, legacy)
        return {
            "dialogueId": dialogue_id,
            "line": line,
            "rawLine": str(legacy.get("raw_line") or line).strip(),
            "speaker": speaker,
            "castId": cast_id,
            "performanceDirection": str(
                turn.get("tone_delivery")
                or turn.get("performance_direction")
                or legacy.get("performance_direction")
                or ""
            ).strip(),
            "primaryVisualFrame": primary_frame,
            "reactionFrameIds": reaction_ids,
            "frameId": primary_frame,
            "startFrameId": start_frame,
            "endFrameId": end_frame,
            "frameSegments": _segments(legacy),
            "estimatedDurationSec": legacy.get("estimated_duration_sec") or frame.get("estimated_dialogue_duration_sec"),
            "primaryClipDurationSec": legacy.get("primary_clip_duration_sec") or frame.get("primary_clip_duration_sec"),
            "videoExtensionRequired": bool(legacy.get("video_extension_required") or frame.get("video_extension_required")),
            "videoExtensionCount": int(legacy.get("video_extension_count") or frame.get("video_extension_count") or 0),
            "videoExtensionTotalDurationSec": _safe_float(
                legacy.get("video_extension_total_duration_sec") or frame.get("video_extension_total_duration_sec"),
                0.0,
            ),
            "videoExtensionSegmentDurationSec": int(legacy.get("video_extension_segment_duration_sec") or 0),
            "videoExtensionPrompt": str(legacy.get("video_extension_prompt") or (prompts[0] if prompts else "") or ""),
            "videoExtensionPaths": list(legacy.get("video_extension_paths") or frame.get("video_extension_paths") or []),
            "envMedium": legacy.get("env_medium") or environment.get("medium"),
            "envIntensity": legacy.get("env_intensity") or environment.get("intensity"),
            "envAtmosphere": legacy.get("env_atmosphere") or environment.get("atmosphere") or [],
        }

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for frame_id in frame_order:
        frame = frames.get(frame_id) or {}
        turns = frame.get("dialogue") or []
        if not isinstance(turns, list):
            turns = [turns]
        for index, raw_turn in enumerate(turns, start=1):
            if isinstance(raw_turn, str):
                turn = {"text": raw_turn}
            elif isinstance(raw_turn, dict):
                turn = raw_turn
            else:
                continue
            line = str(turn.get("text") or turn.get("raw_line") or turn.get("line") or "").strip()
            cast_id = str(turn.get("cast_id") or "").strip()
            if not line and not cast_id:
                continue
            dialogue_id = str(
                turn.get("text_coordinate")
                or turn.get("dialogue_id")
                or f"{frame_id}_dialogue_{index:02d}"
            ).strip()
            if not dialogue_id:
                continue
            rows.append(
                _line_from_values(
                    dialogue_id=dialogue_id,
                    frame_id=frame_id,
                    frame=frame,
                    legacy=legacy_dialogue.get(dialogue_id, {}),
                    turn=turn,
                )
            )
            seen.add(dialogue_id)

    dialogue_order = [
        str(dialogue_id)
        for dialogue_id in (graph.get("dialogue_order") or [])
        if str(dialogue_id) in legacy_dialogue
    ]
    dialogue_order.extend(
        dialogue_id
        for dialogue_id, _item in sorted(
            legacy_dialogue.items(),
            key=lambda item: (int(item[1].get("order") or 0), item[0]),
        )
        if dialogue_id not in dialogue_order
    )
    for dialogue_id in dialogue_order:
        if dialogue_id in seen:
            continue
        legacy = legacy_dialogue.get(dialogue_id) or {}
        primary_frame = str(legacy.get("primary_visual_frame") or legacy.get("start_frame") or "").strip()
        frame = frames.get(primary_frame) or {}
        rows.append(
            _line_from_values(
                dialogue_id=dialogue_id,
                frame_id=primary_frame,
                frame=frame,
                legacy=legacy,
            )
        )
    return [row for row in rows if str(row.get("line") or row.get("rawLine") or "").strip()]


def _graph_entity_records(graph: dict[str, Any], registry_name: str, id_field: str) -> list[dict[str, Any]]:
    registry = _graph_registry(graph, registry_name)
    return [
        {id_field: entity_id, **item}
        for entity_id, item in registry.items()
    ]


def _sentence_limited_summary(*parts: Any) -> str:
    fragments: list[str] = []
    for part in parts:
        text = str(part or "").strip()
        if text:
            fragments.append(text)
    if not fragments:
        return ""
    summary = " ".join(fragments)
    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+", summary) if item.strip()]
    if not sentences:
        sentences = [summary]
    return " ".join(sentences[:2]).strip()


def _entity_story_summary(entity_type: str, graph_item: dict[str, Any], manifest_item: dict[str, Any] | None = None) -> str:
    summary = str(graph_item.get("story_summary") or "").strip()
    if summary:
        return _sentence_limited_summary(summary)

    manifest_item = manifest_item or {}
    if entity_type == "cast":
        return _sentence_limited_summary(
            graph_item.get("arc_summary"),
            graph_item.get("role"),
            graph_item.get("personality"),
        )
    if entity_type == "location":
        return _sentence_limited_summary(
            graph_item.get("description"),
            graph_item.get("appearance"),
            graph_item.get("structures"),
            manifest_item.get("name"),
        )
    return _sentence_limited_summary(
        graph_item.get("story_summary"),
        graph_item.get("description"),
        graph_item.get("appearance"),
        graph_item.get("use"),
        manifest_item.get("name"),
    )


def _expected_reference_entity_count(project_dir: Path, manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    cast_items = list(manifest.get("cast") or []) or _graph_entity_records(graph, "cast", "castId")
    location_items = list(manifest.get("locations") or []) or _graph_entity_records(graph, "locations", "locationId")
    prop_items = list(manifest.get("props") or []) or _graph_entity_records(graph, "props", "propId")
    return sum(
        1
        for item in [*cast_items, *location_items, *prop_items]
        if isinstance(item, dict)
    )


def _completed_reference_entity_count(project_dir: Path, manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    # A cold web pod intentionally hydrates scaffold metadata without bulk
    # media downloads. Count the same deploy-signable entity image paths that
    # _build_entities exposes to the UI, and do not treat declared-only
    # manifest paths as remotely available without Storage backing.

    def _graph_storage_lookup(registry: str) -> dict[str, str]:
        out: dict[str, str] = {}
        records = _graph_registry(graph, registry) if registry in {"cast", "locations", "props"} else {}
        if isinstance(records, dict):
            for entity_id, record in records.items():
                path = ""
                if isinstance(record, dict):
                    path = str(record.get("storage_object_path") or "").strip()
                if path:
                    out[str(entity_id)] = path
        return out

    storage_by_cast = _graph_storage_lookup("cast")
    storage_by_location = _graph_storage_lookup("locations")
    storage_by_prop = _graph_storage_lookup("props")

    def _count(
        items: list[dict[str, Any]],
        entity_type: str,
        id_key: str,
        path_key: str,
        storage_lookup: dict[str, str],
    ) -> int:
        completed = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            entity_id = str(item.get(id_key) or "").strip()
            if not entity_id:
                continue
            declared = str(item.get(path_key) or "").strip()
            storage_object_path = storage_lookup.get(entity_id)
            rel_path = _resolve_entity_image_rel(
                project_dir,
                entity_type,
                entity_id,
                declared,
                storage_object_path=storage_object_path,
            )
            if rel_path:
                if _asset_available(project_dir, rel_path, storage_object_path):
                    completed += 1
        return completed

    cast_items = list(manifest.get("cast") or []) or _graph_entity_records(graph, "cast", "castId")
    location_items = list(manifest.get("locations") or []) or _graph_entity_records(graph, "locations", "locationId")
    prop_items = list(manifest.get("props") or []) or _graph_entity_records(graph, "props", "propId")
    return (
        _count(cast_items, "cast", "castId", "compositePath", storage_by_cast)
        + _count(location_items, "location", "locationId", "primaryImagePath", storage_by_location)
        + _count(prop_items, "prop", "propId", "imagePath", storage_by_prop)
    )


def _build_cast_variant_entities(
    project_dir: Path,
    cast_id: str,
    base_name: str,
    graph_item: dict[str, Any],
) -> list[dict[str, Any]]:
    """Emit one top-level entity row per non-base cast state_variant.

    The studio's entity panel renders ONE card per row in the entities
    list. Previously cast variants were nested inside the parent cast
    row's `stateVariants` array, so a cast member with a `drenched`
    variant rendered as a single card with a thumbnail strip. Users
    expected each clothing/condition state to be its own card (one
    Replicate render = one card). This builder produces those
    additional cards as siblings of the base cast row, with
    `type="cast_variant"`, `parentId` pointing back at the base, and
    a `tag` field naming the state. The base cast row stays unchanged
    (still carries `stateVariants` for any UI code that wants the
    nested view), so consumers can pick whichever shape fits.
    """
    state_variants = graph_item.get("state_variants") or {}
    if not isinstance(state_variants, dict):
        return []
    base_composite_path = (
        graph_item.get("composite_path")
        or graph_item.get("storage_object_path")
        or ""
    )
    # Same trust-the-graph rationale as _build_cast_state_variants —
    # variant rows carry media_path after a successful upload.
    base_available = bool((base_composite_path or "").strip())
    rows: list[dict[str, Any]] = []
    for tag, raw in sorted(state_variants.items()):
        tag_clean = str(tag or "").strip()
        if not tag_clean or tag_clean == "base":
            continue
        if not isinstance(raw, dict):
            continue
        variant_image_path = (raw.get("media_path") or raw.get("image_path") or "").strip() or None
        if variant_image_path:
            status = "ready"
        elif not base_available:
            status = "skipped"
        else:
            status = "pending"
        # Pretty-tag the display name. e.g. "Lyra (drenched)" or
        # "Lyra (formal_dress)". Operators can spot which variant a
        # card represents at a glance.
        pretty_tag = tag_clean.replace("_", " ")
        display_name = f"{base_name} ({pretty_tag})" if base_name else f"{cast_id} ({pretty_tag})"
        image_url = (
            _project_file_url(project_dir, variant_image_path)
            if variant_image_path
            else None
        )
        rows.append(
            {
                "id": f"{cast_id}:{tag_clean}",
                "type": "cast_variant",
                "parentId": cast_id,
                "tag": tag_clean,
                "name": display_name,
                "description": str(raw.get("description") or "").strip()
                or f"State variant of {base_name or cast_id}: {pretty_tag}",
                "storySummary": str(raw.get("description") or "").strip(),
                "imageUrl": image_url,
                "status": status,
                "triggerFrame": raw.get("trigger_frame") or None,
                # Keep the parent's bible group reachable for any UI
                # code that wants to render the variant card with the
                # same clothing/wardrobe summary as the base.
                "metadata": {
                    "parent_cast_id": cast_id,
                    "parent_name": base_name,
                    "state_tag": tag_clean,
                    "derived_from": raw.get("derived_from") or "base",
                    "media_path": variant_image_path,
                    "image_path": variant_image_path,
                    # `storage_object_path` removed — when the
                    # trust-graph readiness fix dropped variant_storage
                    # local lookup, this metadata key was left dangling
                    # at NameError. Variants no longer carry a separate
                    # storage path; media_path IS the canonical
                    # reference (graph-resolved). Surface raw value if
                    # the row has one, fall back to None.
                    "storage_object_path": raw.get("storage_object_path"),
                },
            }
        )
    return rows


def _build_cast_state_variants(
    project_dir: Path,
    cast_id: str,
    graph_item: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build the per-variant payload the frontend renders as placeholder
    cards next to a cast member.

    Without this, the frontend has no awareness that variants exist —
    when generation fails or hasn't run yet the user just sees a missing
    image and assumes the whole entity broke. Surfacing the variant's
    `tag`, `status`, and (if generated) `imageUrl` lets the UI render
    deterministic placeholder cards before generation, "ready" cards
    after, and a clear "skipped" badge when the base composite never
    landed (skips emitted by `skills/graph_generate_assets` carry the
    same semantic).

    Status mapping:
      * `ready`   — variant image exists locally OR has a storage path
      * `pending` — variant declared, base composite is available, but
        no variant image yet (generation queued or in flight)
      * `skipped` — variant declared but the cast base composite is
        missing too. The variant generator's `_build_cast_variant_work_items`
        skips this case at runtime; surfacing it here makes the
        "why nothing rendered" answer obvious in the UI.
    """
    state_variants = graph_item.get("state_variants") or {}
    if not isinstance(state_variants, dict):
        return []
    base_composite_path = (
        graph_item.get("composite_path")
        or graph_item.get("storage_object_path")
        or ""
    )
    # Trust graph paths as authoritative. The cast variant generator only
    # writes `media_path` (and the base `composite_path`) AFTER a
    # successful Replicate response + Supabase Storage upload — see
    # `mark_cast_variant_asset` in graph/runtime_state.py and the post-
    # generation `mark_cast_variant_asset` calls in skills/graph_generate_assets.
    # The only place a stale path can leak in is a local disk wipe between
    # runs, which never happens in production. Previously this branch
    # called `_asset_available` which checked local-disk-OR-storage_object
    # path; the per-variant graph rows don't carry storage_object_path
    # AND the gateway has no local disk copy, so every successful
    # variant came back as `status: pending` and the Studio per-state
    # cards rendered as placeholders forever.
    base_available = bool((base_composite_path or "").strip())
    variants: list[dict[str, Any]] = []
    for tag, raw in sorted(state_variants.items()):
        tag_clean = str(tag or "").strip()
        if not tag_clean or tag_clean == "base":
            continue
        if not isinstance(raw, dict):
            continue
        variant_image_path = (raw.get("media_path") or raw.get("image_path") or "").strip() or None
        if variant_image_path:
            status = "ready"
        elif not base_available:
            # No base composite path AT ALL means Phase 4 cast
            # generation never ran or the graph row hasn't been
            # back-filled yet. Variants can't generate without it.
            status = "skipped"
        else:
            status = "pending"
        variants.append(
            {
                "tag": tag_clean,
                "description": (str(raw.get("description") or "").strip() or None),
                "imageUrl": _project_file_url(project_dir, variant_image_path) if variant_image_path else None,
                "mediaPath": variant_image_path,
                "status": status,
                "triggerFrame": raw.get("trigger_frame") or None,
            }
        )
    return variants


def _build_entities(project_dir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    graph = _graph_data(project_dir)
    entities: list[dict[str, Any]] = []

    graph_cast = _graph_registry(graph, "cast")
    seen_ids: set[tuple[str, str]] = set()

    for item in manifest.get("cast") or []:
        cast_id = item.get("castId")
        if not cast_id:
            continue
        graph_item = graph_cast.get(cast_id, {})
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "cast",
            cast_id,
            item.get("compositePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "cast",
            cast_id,
            item.get("compositePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        cast_display_name = graph_item.get("display_name") or graph_item.get("name") or item.get("name") or cast_id
        entities.append(
            {
                "id": cast_id,
                "type": "cast",
                "name": cast_display_name,
                "description": graph_item.get("description") or graph_item.get("personality") or item.get("description") or "",
                "storySummary": _entity_story_summary("cast", graph_item, item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": item.get("compositeStatus") or graph_item.get("composite_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": _build_cast_state_variants(project_dir, cast_id, graph_item),
                "metadata": graph_item,
            }
        )
        # Emit one sibling entity row per non-base state_tag so each
        # rendered Replicate variant becomes its own card in the UI.
        entities.extend(
            _build_cast_variant_entities(
                project_dir, cast_id, cast_display_name, graph_item
            )
        )
        seen_ids.add(("cast", cast_id))

    for cast_id, graph_item in graph_cast.items():
        if ("cast", cast_id) in seen_ids:
            continue
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "cast",
            cast_id,
            graph_item.get("composite_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "cast",
            cast_id,
            graph_item.get("composite_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        cast_display_name = graph_item.get("display_name") or graph_item.get("name") or cast_id
        entities.append(
            {
                "id": cast_id,
                "type": "cast",
                "name": cast_display_name,
                "description": graph_item.get("description") or graph_item.get("personality") or "",
                "storySummary": _entity_story_summary("cast", graph_item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("composite_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": _build_cast_state_variants(project_dir, cast_id, graph_item),
                "metadata": graph_item,
            }
        )
        # Sibling cast_variant rows — see graph-only-loop equivalent above.
        entities.extend(
            _build_cast_variant_entities(
                project_dir, cast_id, cast_display_name, graph_item
            )
        )
        seen_ids.add(("cast", cast_id))

    graph_locations = _graph_registry(graph, "locations")
    for item in manifest.get("locations") or []:
        location_id = item.get("locationId")
        if not location_id:
            continue
        graph_item = graph_locations.get(location_id, {})
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "location",
            location_id,
            item.get("primaryImagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "location",
            location_id,
            item.get("primaryImagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": location_id,
                "type": "location",
                "name": graph_item.get("name") or item.get("name") or location_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or item.get("description") or "",
                "storySummary": _entity_story_summary("location", graph_item, item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": item.get("imageStatus") or graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "metadata": graph_item,
            }
        )
        seen_ids.add(("location", location_id))

    for location_id, graph_item in graph_locations.items():
        if ("location", location_id) in seen_ids:
            continue
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "location",
            location_id,
            graph_item.get("primary_image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "location",
            location_id,
            graph_item.get("primary_image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": location_id,
                "type": "location",
                "name": graph_item.get("name") or location_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or "",
                "storySummary": _entity_story_summary("location", graph_item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "metadata": graph_item,
            }
        )
        seen_ids.add(("location", location_id))

    graph_props = _graph_registry(graph, "props")
    for item in manifest.get("props") or []:
        prop_id = item.get("propId")
        if not prop_id:
            continue
        graph_item = graph_props.get(prop_id, {})
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "prop",
            prop_id,
            item.get("imagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "prop",
            prop_id,
            item.get("imagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": prop_id,
                "type": "prop",
                "name": graph_item.get("name") or item.get("name") or prop_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or item.get("description") or "",
                "storySummary": _entity_story_summary("prop", graph_item, item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": item.get("imageStatus") or graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "metadata": graph_item,
            }
        )
        seen_ids.add(("prop", prop_id))

    for prop_id, graph_item in graph_props.items():
        if ("prop", prop_id) in seen_ids:
            continue
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "prop",
            prop_id,
            graph_item.get("image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "prop",
            prop_id,
            graph_item.get("image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": prop_id,
                "type": "prop",
                "name": graph_item.get("name") or prop_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or "",
                "storySummary": _entity_story_summary("prop", graph_item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "metadata": graph_item,
            }
        )

    return entities


def _prompt_path(project_dir: Path, frame_id: str, kind: str) -> Path:
    return project_dir / ("video" if kind == "video" else "frames") / "prompts" / f"{frame_id}_{kind}.json"


def _visible_cast_ids_for_frame(graph: dict[str, Any], frame_id: str) -> list[str]:
    frames = graph.get("frames") or {}
    if not isinstance(frames, dict):
        return []
    frame = frames.get(frame_id) or {}
    if not isinstance(frame, dict):
        return []
    ids: list[str] = []
    for state in frame.get("cast_visible") or []:
        if not isinstance(state, dict):
            continue
        cast_id = str(state.get("cast_id") or "").strip()
        frame_role = str(state.get("frame_role") or "").strip().lower()
        if cast_id and frame_role != "referenced":
            ids.append(cast_id)
    return sorted(dict.fromkeys(ids))


def _prop_ids_for_frame(graph: dict[str, Any], frame_id: str) -> list[str]:
    frames = graph.get("frames") or {}
    if not isinstance(frames, dict):
        return []
    frame = frames.get(frame_id) or {}
    if not isinstance(frame, dict):
        return []
    ids: list[str] = []
    for state in frame.get("prop_visible") or []:
        if not isinstance(state, dict):
            continue
        prop_id = str(state.get("prop_id") or "").strip()
        if prop_id:
            ids.append(prop_id)
    return sorted(dict.fromkeys(ids))


def _materialized_manifest_frames(manifest: dict[str, Any], graph: dict[str, Any]) -> list[dict[str, Any]]:
    graph_frames = _graph_registry(graph, "frames")
    manifest_frames: list[dict[str, Any]] = []
    for frame in (manifest.get("frames") or []):
        if not isinstance(frame, dict) or not frame.get("frameId"):
            continue
        materialized = dict(frame)
        frame_id = str(frame.get("frameId") or "").strip()
        graph_frame = graph_frames.get(frame_id) or {}
        if isinstance(graph_frame, dict):
            # Web deployment hydrates manifest/graph scaffolds separately from
            # bulk media. The worker may patch storage pointers into the graph
            # after the manifest frame list is already materialized; merge those
            # pointers here so timeline/storyboard cards get signable URLs
            # without relying on local media files.
            if not materialized.get("generatedImagePath") and graph_frame.get("composed_image_path"):
                materialized["generatedImagePath"] = graph_frame.get("composed_image_path")
            for key in (
                "storage_object_path",
                "storage_bucket",
                "video_storage_object_path",
                "video_storage_bucket",
            ):
                if not materialized.get(key) and graph_frame.get(key):
                    materialized[key] = graph_frame.get(key)
        manifest_frames.append(materialized)
    scene_registry = _graph_registry(graph, "scenes")
    order = list(graph.get("frame_order") or [])

    existing_ids = {
        str(frame.get("frameId") or "").strip()
        for frame in manifest_frames
        if str(frame.get("frameId") or "").strip()
    }

    for fallback_index, frame_id in enumerate(order or sorted(graph_frames.keys()), start=1):
        frame = graph_frames.get(frame_id)
        if not frame or frame_id in existing_ids:
            continue
        scene = scene_registry.get(str(frame.get("scene_id") or ""), {})
        cast_ids = _visible_cast_ids_for_frame(graph, frame_id) or list(scene.get("cast_present") or [])
        prop_ids = _prop_ids_for_frame(graph, frame_id)
        manifest_frames.append(
            {
                "frameId": frame_id,
                "sceneId": frame.get("scene_id"),
                "sequenceIndex": frame.get("sequence_index") or fallback_index,
                "castIds": cast_ids,
                "locationId": frame.get("location_id"),
                "propIds": prop_ids,
                "narrativeBeat": frame.get("narrative_beat") or frame.get("source_text") or "",
                "actionSummary": frame.get("action_summary") or "",
                "suggestedDuration": frame.get("suggested_duration") or 5,
                "dialogueIds": list(frame.get("dialogue_ids") or []),
                "dialogueRef": (frame.get("dialogue_ids") or [None])[0],
                "sourceText": frame.get("source_text") or "",
                "composition": frame.get("composition") or {},
                "background": frame.get("background") or {},
                "generatedImagePath": frame.get("composed_image_path"),
                # Supabase Storage keys written by sync_project_tree after
                # local files are unlinked; used as fallback URL sources when
                # the web pod runs scaffold-only hydration.
                "storage_object_path": frame.get("storage_object_path"),
                "storage_bucket": frame.get("storage_bucket"),
                "video_storage_object_path": frame.get("video_storage_object_path"),
                "video_storage_bucket": frame.get("video_storage_bucket"),
            }
        )

    return manifest_frames


def _build_timeline_frames(project_dir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    graph = _graph_data(project_dir)
    overrides = load_timeline_overrides(project_dir)
    hidden_ids = set(str(item) for item in overrides.get("hiddenFrameIds") or [])
    frame_overrides = overrides.get("frameOverrides") or {}
    frames = sorted(
        _materialized_manifest_frames(manifest, graph),
        key=lambda item: _sequence_for_frame(item, 10**9),
    )

    timeline: list[dict[str, Any]] = []
    base_by_id: dict[str, dict[str, Any]] = {}
    for frame in frames:
        frame_id = frame.get("frameId")
        if not frame_id:
            continue
        image_prompt = load_json(_prompt_path(project_dir, frame_id, "image"), {})
        video_prompt = load_json(_prompt_path(project_dir, frame_id, "video"), {})

        image_ready_rel = _resolve_frame_image_rel(
            project_dir,
            frame_id,
            frame.get("generatedImagePath"),
            storage_object_path=frame.get("storage_object_path"),
        )
        image_display_rel = _resolve_frame_image_display_rel(
            project_dir,
            frame_id,
            frame.get("generatedImagePath"),
            storage_object_path=frame.get("storage_object_path"),
        )
        video_rel = _resolve_frame_video_rel(
            project_dir,
            frame_id,
            frame.get("videoPath"),
            storage_object_path=frame.get("video_storage_object_path"),
        )

        frame_override = frame_overrides.get(frame_id) or {}
        dialogue_id = frame_override.get("dialogueId", frame.get("dialogueRef"))
        # Surface EVERY dialogue linked to this frame, not just the
        # first. When the graph attaches multiple DLGs to one frame
        # (two lines spoken over the same shot, beat overlaps), the
        # old single `dialogueId` dropped all but the first from the
        # timeline overlay's matchesPrimaryDialogue fallback path,
        # which is why users saw dialogues "correctly used on the
        # prompt but not shown in the timeline view" for verbose
        # projects like interknotted. Frontend will iterate this
        # list when deciding which DialogueBlocks to render on a
        # given frame card.
        dialogue_ids = list(frame.get("dialogueIds") or [])
        if dialogue_id and dialogue_id not in dialogue_ids:
            dialogue_ids = [dialogue_id, *dialogue_ids]
        base_duration = _safe_float(video_prompt.get("duration") or frame.get("suggestedDuration"), 5.0)

        base = {
            "id": frame_id,
            "storyboardId": frame_id,
            # Scene linkage on every timeline frame. _build_storyboard_frames
            # pulls sceneId from the same manifest_frame and surfaces it
            # correctly; the timeline builder previously dropped it,
            # leaving the studio unable to group timeline frames by
            # scene, render scene boundaries, or wire the scene-jump
            # navigation. The two builders should agree on every
            # cross-reference field — this brings them in sync.
            "sceneId": frame.get("sceneId") or "",
            "sequence": _sequence_for_frame(frame, len(timeline) + 1),
            "imageUrl": _project_file_url(project_dir, image_display_rel),
            "videoUrl": _project_file_url(project_dir, video_rel),
            "imagePath": image_display_rel,
            "videoPath": video_rel,
            "mediaShape": "image_frame",
            "prompt": image_prompt.get("prompt") or frame.get("narrativeBeat") or frame.get("sourceText") or "",
            "status": "complete" if image_ready_rel else "pending",
            "duration": max(2, min(10, base_duration)),
            "dialogueId": dialogue_id,
            "dialogueIds": dialogue_ids,
            "trimStart": max(0.0, _safe_float(frame_override.get("trimStart"), 0.0)),
            "trimEnd": max(0.0, _safe_float(frame_override.get("trimEnd"), 0.0)),
            "sourceFrameId": frame_id,
            "isExpanded": False,
        }
        base_by_id[frame_id] = base

    expanded_before: dict[str, list[dict[str, Any]]] = {}
    expanded_after: dict[str, list[dict[str, Any]]] = {}
    for override in overrides.get("expandedFrames") or []:
        if not isinstance(override, dict):
            continue
        source_frame_id = override.get("sourceFrameId")
        if not source_frame_id or source_frame_id not in base_by_id:
            continue
        expanded_frame = _build_expanded_frame(project_dir, base_by_id[source_frame_id], override)
        bucket = expanded_before if override.get("direction") == "before" else expanded_after
        bucket.setdefault(source_frame_id, []).append(expanded_frame)

    for frame in frames:
        frame_id = frame.get("frameId")
        if not frame_id or frame_id not in base_by_id:
            continue
        timeline.extend(expanded_before.get(frame_id, []))
        if frame_id not in hidden_ids:
            timeline.append(base_by_id[frame_id])
        timeline.extend(expanded_after.get(frame_id, []))

    for index, frame in enumerate(timeline, start=1):
        frame["sequence"] = index

    _annotate_timeline_video_pushes(timeline)

    return timeline


def _storyboard_cell_rel_by_frame(project_dir: Path, manifest: dict[str, Any], graph: dict[str, Any]) -> dict[str, str]:
    """Return displayable storyboard cell paths keyed by frame id.

    Phase 3 stores storyboard grids separately from final composed frames. The
    storyboard UI should still render those cells before phase 4 has generated
    final frame images, and after web hydration has left bulk media in Storage.
    """
    grids: list[dict[str, Any]] = []
    graph_grids = graph.get("storyboard_grids")
    if isinstance(graph_grids, dict):
        grids.extend(grid for grid in graph_grids.values() if isinstance(grid, dict))
    manifest_grids = manifest.get("storyboardGrids")
    if isinstance(manifest_grids, list):
        grids.extend(grid for grid in manifest_grids if isinstance(grid, dict))

    resolved: dict[str, str] = {}
    for grid in grids:
        grid_id = str(grid.get("grid_id") or grid.get("gridId") or "").strip()
        frame_ids = [
            str(item).strip()
            for item in (grid.get("frame_ids") or grid.get("frameIds") or [])
            if str(item).strip()
        ]
        cell_map = grid.get("cell_map") or grid.get("cellMap") or {}
        if isinstance(cell_map, dict):
            for value in cell_map.values():
                value_str = str(value).strip()
                if value_str and value_str not in frame_ids:
                    frame_ids.append(value_str)
        if not frame_ids:
            continue

        cell_dir = str(grid.get("cell_image_dir") or grid.get("cellImageDir") or "").strip().replace("\\", "/")
        status = str(grid.get("storyboard_status") or grid.get("storyboardStatus") or "").strip().lower()
        for frame_id in frame_ids:
            candidates: list[str] = []
            if cell_dir:
                base = cell_dir.strip("/")
                candidates.extend([f"{base}/{frame_id}.png", f"{base}/{frame_id}_cell.png"])
            if grid_id:
                candidates.extend(
                    [
                        f"frames/storyboards/{grid_id}/frames/{frame_id}.png",
                        f"frames/storyboards/cells/{grid_id}/{frame_id}_cell.png",
                    ]
                )
            for candidate in dict.fromkeys(candidates):
                if (project_dir / candidate).exists():
                    resolved.setdefault(frame_id, candidate)
                    break
            if frame_id not in resolved and cell_dir and status == "generated":
                # Local bulk media may have been unlinked after upload. Return
                # the logical path so the file endpoint can sign-redirect via
                # the persisted asset row.
                resolved.setdefault(frame_id, f"{cell_dir.strip('/')}/{frame_id}.png")
    return resolved


def _build_storyboard_frames(project_dir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    graph = _graph_data(project_dir)
    frames = _build_timeline_frames(project_dir, manifest)
    storyboard: list[dict[str, Any]] = []
    manifest_frames = {
        frame.get("frameId"): frame
        for frame in _materialized_manifest_frames(manifest, graph)
        if isinstance(frame, dict) and frame.get("frameId")
    }
    storyboard_cells = _storyboard_cell_rel_by_frame(project_dir, manifest, graph)
    for frame in frames:
        source_frame_id = frame.get("sourceFrameId") or frame["id"]
        manifest_frame = manifest_frames.get(source_frame_id, {})
        storyboard_cell_rel = None if frame.get("isExpanded") else storyboard_cells.get(str(source_frame_id))
        image_url = _project_file_url(project_dir, storyboard_cell_rel) or frame["imageUrl"]
        status = "approved" if storyboard_cell_rel or frame.get("status") == "complete" else "pending"
        storyboard.append(
            {
                "id": frame["id"],
                "sceneId": manifest_frame.get("sceneId") or "",
                "sequence": frame["sequence"],
                "description": manifest_frame.get("narrativeBeat") or manifest_frame.get("sourceText") or frame["prompt"],
                "shotType": ((manifest_frame.get("composition") or {}).get("shot") or manifest_frame.get("formulaTag") or ("expanded" if frame.get("isExpanded") else "frame")).title(),
                "imageUrl": image_url,
                "status": status,
            }
        )
    return storyboard


def _build_dialogue_blocks(project_dir: Path, timeline_frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    dialogue_path = project_dir / "dialogue.json"
    graph = _graph_data(project_dir)
    overrides = load_timeline_overrides(project_dir)
    dialogue_overrides = overrides.get("dialogueOverrides") or {}
    raw = load_json(dialogue_path, {"dialogue": []})
    lines = raw.get("dialogue", []) if isinstance(raw, dict) else raw
    if not lines:
        lines = _graph_dialogue_lines(graph)
    frame_index = {frame["id"]: frame["sequence"] for frame in timeline_frames}
    frame_duration = {frame["id"]: frame["duration"] for frame in timeline_frames}

    # Forward-compat back-reference: still pick up frame.dialogueId linkage
    # for any dialogue authored via the legacy dialogue.json flow that
    # hasn't been updated to carry startFrameId/endFrameId yet.
    legacy_frames_by_dialogue: dict[str, list[str]] = {}
    for frame in timeline_frames:
        dialogue_id = frame.get("dialogueId")
        if dialogue_id:
            legacy_frames_by_dialogue.setdefault(dialogue_id, []).append(frame["id"])

    blocks: list[dict[str, Any]] = []
    for item in lines:
        if not isinstance(item, dict):
            continue
        dialogue_id = item.get("dialogueId")
        if not dialogue_id:
            continue

        # Build linkedFrameIds from the dialogue's OWN span, not the
        # frame-side back-reference. The prior implementation ran
        # back-references through `frame.dialogueId` — one frame per
        # dialogue — which hid multi-frame spans and, combined with the
        # parser's "pile onto last frame" fallback, produced
        # 3-lines-stacked-on-one-frame duplication.
        start_frame_id = item.get("startFrameId") or item.get("primaryVisualFrame") or item.get("frameId")
        end_frame_id = item.get("endFrameId") or start_frame_id
        reaction_ids = [fid for fid in (item.get("reactionFrameIds") or []) if fid in frame_index]

        span_ids: list[str] = []
        # Walk timeline_frames in order and include every frame whose
        # sequence sits inside [start_frame_id..end_frame_id]. This covers
        # spans even when reaction_frame_ids wasn't populated.
        if start_frame_id and end_frame_id and start_frame_id in frame_index and end_frame_id in frame_index:
            start_seq = frame_index[start_frame_id]
            end_seq = frame_index[end_frame_id]
            span_ids = [
                frame["id"]
                for frame in timeline_frames
                if start_seq <= frame["sequence"] <= end_seq
            ]

        # Union with explicit reaction frame ids and legacy back-ref.
        linked_frame_ids = list(dict.fromkeys(span_ids + reaction_ids))
        if not linked_frame_ids:
            linked_frame_ids = [
                fid for fid in legacy_frames_by_dialogue.get(dialogue_id, []) if fid in frame_index
            ]
        if not linked_frame_ids and start_frame_id and start_frame_id in frame_index:
            linked_frame_ids = [start_frame_id]
        if not linked_frame_ids:
            continue

        sequences = sorted(frame_index[fid] for fid in linked_frame_ids)
        duration = round(sum(_safe_float(frame_duration.get(fid), 0.0) for fid in linked_frame_ids), 1) or float(max(2, len(linked_frame_ids) * 2))
        override = dialogue_overrides.get(dialogue_id) or {}

        # frame_segments: prefer authored segments (from the parser's
        # line-splitter), fall back to a single full-line segment on the
        # primary frame so the UI always has a segment to render.
        raw_segments = list(item.get("frameSegments") or [])
        frame_segments: list[dict[str, Any]] = []
        if raw_segments:
            for seg in raw_segments:
                if not isinstance(seg, dict):
                    continue
                seg_fid = seg.get("frameId")
                seg_text = seg.get("text")
                if not seg_fid or not seg_text:
                    continue
                if seg_fid not in frame_index:
                    continue
                frame_segments.append(
                    {
                        "frameId": seg_fid,
                        "text": seg_text,
                        "order": int(seg.get("order", len(frame_segments))),
                    }
                )

        blocks.append(
            {
                "id": dialogue_id,
                "text": override.get("text") or item.get("line") or item.get("rawLine") or "",
                "character": override.get("character") or item.get("speaker") or item.get("castId") or "UNKNOWN",
                "startFrame": _safe_int(override.get("startFrame"), sequences[0]),
                "endFrame": _safe_int(override.get("endFrame"), sequences[-1]),
                "duration": round(_safe_float(override.get("duration"), duration), 1),
                "linkedFrameIds": linked_frame_ids,
                "primaryVisualFrameId": start_frame_id,
                "reactionFrameIds": reaction_ids,
                "frameSegments": frame_segments,
                "estimatedDurationSec": item.get("estimatedDurationSec"),
                "primaryClipDurationSec": item.get("primaryClipDurationSec"),
                "videoExtensionRequired": bool(item.get("videoExtensionRequired")),
                "videoExtensionCount": int(item.get("videoExtensionCount") or 0),
                "videoExtensionTotalDurationSec": _safe_float(item.get("videoExtensionTotalDurationSec"), 0.0),
                "videoExtensionSegmentDurationSec": int(item.get("videoExtensionSegmentDurationSec") or 0),
                "videoExtensionPrompt": item.get("videoExtensionPrompt") or "",
                "videoExtensionPaths": item.get("videoExtensionPaths") or [],
            }
        )

    return blocks


def _build_chat_history(project_dir: Path) -> list[dict[str, Any]]:
    history = load_json(project_dir / "logs" / "ui_chat_history.json", [])
    return history if isinstance(history, list) else []


def detect_schema_staleness(project_dir: Path) -> dict[str, Any]:
    """Legacy schema-lift endpoint compatibility.

    The simplified manifest schema writes world fields only on WorldContext.
    Graph construction inherits those fields into location/prop graph nodes
    and all PromptNodes, so no compatibility backfill endpoint is needed.
    """
    return {"stale": False}


def refresh_schema(project_dir: Path) -> dict[str, Any]:
    """Compatibility endpoint retained for older clients.

    There is no client-triggered schema lift in the simplified manifest flow.
    Stage 1 writes canonical fields, and graph construction copies WorldContext
    into location/prop nodes plus PromptNodes when graphing completes.
    """
    return {"applied": False, "reason": "simplified_manifest_schema"}


def _build_workspace_snapshot_uncached(project_id: str, project_dir: Path) -> dict[str, Any]:
    try:
        manifest = load_json(project_dir / "project_manifest.json", {})
        onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
        completion_state = phase_completion_state(project_dir, manifest)
        graph_for_artifacts = _graph_data(project_dir)
        artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph_for_artifacts)
        project = _build_project_summary(project_id, project_dir, manifest, onboarding, completion_state=completion_state)
        creative_concept = _build_creative_concept(project_dir, manifest, onboarding)
        skeleton_plan = _build_skeleton_plan(project_dir)
        entities = _build_entities(project_dir, manifest)
        timeline_frames = _build_timeline_frames(project_dir, manifest)
        dialogue_blocks = _build_dialogue_blocks(project_dir, timeline_frames)
        storyboard_frames = _build_storyboard_frames(project_dir, manifest)
        creative_output = read_text(project_dir / "creative_output" / "creative_output.md")
        report_path = project_dir / "reports" / "project_report.md"
        video_projection = project_dir / "reports" / "video_prompt_projection.md"
        final_export = _resolve_existing_rel_path(
            project_dir,
            [
                "video/export/*_final.mp4",
                "video/export/*_final.mov",
                "video/export/*_final.webm",
                "video/export/*.mp4",
                "video/export/*.mov",
                "video/export/*.webm",
            ],
            _manifest_export_path(manifest),
        )
        cover_summary = project_dir / "reports" / "project_cover_summary.md"
        cover_meta = project_dir / "reports" / "project_cover_meta.json"
        manifest_cover = _manifest_project_cover(manifest)
        cover_known = _project_cover_known(project_dir, manifest=manifest, completion_state=completion_state)
        cover_image_rel = _project_cover_rel(project_dir, manifest=manifest, completion_state=completion_state)
        cover_summary_rel = Path(str(manifest_cover.get("summaryPath") or _PROJECT_COVER_SUMMARY_REL)).as_posix().lstrip("./")
        cover_meta_rel = Path(str(manifest_cover.get("metaPath") or _PROJECT_COVER_META_REL)).as_posix().lstrip("./")
        ui_phase_report = ui_phase_report_path(project_dir)
        workspace_state = load_workspace_state(project_dir)

        return {
            "project": project,
            "creativeConcept": creative_concept,
            "skeletonPlan": skeleton_plan,
            "scriptText": creative_output,
            "entities": entities,
            "storyboardFrames": storyboard_frames,
            "timelineFrames": timeline_frames,
            "dialogueBlocks": dialogue_blocks,
            "workers": [],
            "messages": _build_chat_history(project_dir),
            "workflow": workspace_state,
            # Surface manifest.phase_N.status='blocked' as a top-level field so
            # the UI can render an actionable "Phase X blocked: <reason>" banner
            # instead of parking on a stale RENDERING pill. Centralised in
            # derive_pipeline_blocked so the gateway, sidecar, and any future
            # consumer agree on the shape — see also CONCURRENCY_ROADMAP B3.
            "pipelineBlocked": derive_pipeline_blocked(manifest, artifact_progress),
            # AUDIT-2 follow-up: surface stale-schema notification so the
            # Morpheus chat / studio can render an "Update" callout. Empty
            # when the project is fully on-spec; carries counts + summary
            # text when fields exist in the outline but aren't lifted onto
            # the structured graph nodes.
            "schemaUpdate": detect_schema_staleness(project_dir),
            "reports": {
                "projectReport": _project_file_url(project_dir, report_path.relative_to(project_dir)) if report_path.exists() else None,
                "videoPromptProjection": _project_file_url(project_dir, video_projection.relative_to(project_dir)) if video_projection.exists() else None,
                "finalExport": _project_file_url(project_dir, final_export),
                "projectCover": _project_file_url(project_dir, cover_image_rel) if cover_known else None,
                "projectCoverSummary": _project_file_url(project_dir, cover_summary_rel) if cover_known or cover_summary.exists() else None,
                "projectCoverMeta": _project_file_url(project_dir, cover_meta_rel) if cover_known or cover_meta.exists() else None,
                "greenlightReport": _project_file_url(project_dir, ui_phase_report.relative_to(project_dir)) if ui_phase_report.exists() else None,
                "uiPhaseReport": _project_file_url(project_dir, ui_phase_report.relative_to(project_dir)) if ui_phase_report.exists() else None,
            },
        }
    except Exception:
        logger.exception(
            "workspace_snapshot_failed project_id=%s dir=%s",
            project_id,
            project_dir,
        )
        return {
            "project": {"id": project_id, "title": "", "status": "initializing"},
            "creativeConcept": None,
            "skeletonPlan": None,
            "scriptText": None,
            "entities": {"cast": [], "locations": [], "props": []},
            "storyboardFrames": [],
            "timelineFrames": [],
            "dialogueBlocks": [],
            "workers": [],
            "messages": [],
            "workflow": None,
            "pipelineBlocked": None,
            "schemaUpdate": {"stale": False},
            "reports": {
                "projectReport": None,
                "videoPromptProjection": None,
                "finalExport": None,
                "projectCover": None,
                "projectCoverSummary": None,
                "projectCoverMeta": None,
                "greenlightReport": None,
                "uiPhaseReport": None,
            },
            "_incomplete": True,
        }


def build_workspace_snapshot(project_id: str, project_dir: Path) -> dict[str, Any]:
    try:
        cache_key = _workspace_snapshot_cache_key(project_dir)
        signature = _workspace_snapshot_signature(project_dir)
        cached = _WORKSPACE_SNAPSHOT_CACHE.get(cache_key)
        now = time.monotonic()
        if cached is not None:
            cached_at, cached_signature, snapshot = cached
            if cached_signature == signature and (now - cached_at) < _WORKSPACE_SNAPSHOT_TTL_SECONDS:
                return snapshot
            if cached_signature == signature:
                _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (now, cached_signature, snapshot)
                return snapshot
    except Exception as exc:
        logger.warning(
            "build_workspace_snapshot cache lookup failed for project %s: %s",
            project_id,
            exc,
        )
        now = time.monotonic()
        cache_key = None

    snapshot = _build_workspace_snapshot_uncached(project_id, project_dir)

    if cache_key is not None:
        try:
            _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (now, signature, snapshot)
            if len(_WORKSPACE_SNAPSHOT_CACHE) > _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE:
                oldest = sorted(_WORKSPACE_SNAPSHOT_CACHE, key=lambda k: _WORKSPACE_SNAPSHOT_CACHE[k][0])
                for k in oldest[: len(_WORKSPACE_SNAPSHOT_CACHE) - _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE]:
                    _WORKSPACE_SNAPSHOT_CACHE.pop(k, None)
        except Exception as exc:
            logger.warning(
                "build_workspace_snapshot cache store failed for project %s: %s",
                project_id,
                exc,
            )

    return snapshot


def entity_upload_path(project_dir: Path, entity_id: str, entity_type: str, filename_suffix: str) -> Path:
    raw = str(filename_suffix or "").strip()
    ext = raw.lower() if raw.startswith(".") and "/" not in raw and "\\" not in raw else Path(raw).suffix.lower()
    ext = ext or ".png"
    return project_dir / entity_upload_media_path(entity_type, entity_id, ext)


def frame_upload_path(project_dir: Path, frame_id: str, filename_suffix: str) -> Path:
    raw = str(filename_suffix or "").strip()
    ext = raw.lower() if raw.startswith(".") and "/" not in raw and "\\" not in raw else Path(raw).suffix.lower()
    ext = ext or ".png"
    return project_dir / frame_image_path(frame_id, ext)
