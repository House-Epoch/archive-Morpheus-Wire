"""Deterministic v3 compatibility -> strict v4 authored-layer projection."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pipeline.graph.v4.models import (
    AuthoredLayerV4,
    AuthoredNodeV4,
    CameraIntentV4,
    CastBindingV4,
    DialogueLineV4,
    FrameSpecV4,
    LocationBindingV4,
    NarrativeGraphV4,
    ProjectSpecV4,
    ProjectionArtifactV4,
    ProjectionLayerV4,
    PropBindingV4,
    VisualSpecV4,
    WorldSpecV4,
    stamp_content_hash,
)


_PROJECTION_FIELDS = frozenset(
    {
        "image_path",
        "video_path",
        "audio_path",
        "thumbnail_path",
        "prompt",
        "prompt_text",
        "rep_video_prompt",
        "qc",
        "qc_status",
        "generation_status",
        "provider_request_id",
        "prediction_id",
        "media_revision",
    }
)


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, dict):
        return {str(key): _dump(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_dump(child) for child in value]
    return value


def _get(value: Any, name: str, default: Any = "") -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _enum_text(value: Any) -> str:
    return str(getattr(value, "value", value) or "")


def _authored_node_fields(value: Any) -> dict[str, Any]:
    raw = _dump(value)
    if not isinstance(raw, dict):
        return {}
    return {
        key: child
        for key, child in raw.items()
        if key not in _PROJECTION_FIELDS
        and not key.endswith("_path")
        and not key.endswith("_url")
        and not key.endswith("_prompt")
    }


def _v3_hash(payload: Any) -> str:
    encoded = json.dumps(_dump(payload), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _frame_spec(frame: Any, ordinal: int) -> FrameSpecV4:
    cast_records = list(_get(frame, "cast_visible", []) or [])
    prop_records = list(_get(frame, "prop_visible", []) or [])
    dialogue_records = list(_get(frame, "dialogue", []) or [])
    return FrameSpecV4(
        frame_id=str(_get(frame, "frame_id") or ""),
        beat_id=str(_get(frame, "parent_beat_id") or _get(frame, "scene_id") or ""),
        ordinal=int(_get(frame, "sequence_index", ordinal) or ordinal),
        shot_description=str(_get(frame, "shot_description") or _get(frame, "narrative_beat") or ""),
        lighting=str(_get(frame, "lighting") or ""),
        emotion=_enum_text(_get(frame, "emotion")),
        location=LocationBindingV4(
            location_id=str(_get(frame, "location_id") or ""),
            sublocation_id=str(_get(frame, "sublocation_id") or ""),
        ),
        cast=[
            CastBindingV4(
                cast_id=str(_get(record, "cast_id") or ""),
                state_tag=str(
                    _get(record, "active_state_tag") or _get(record, "state") or ""
                ),
                screen_position=str(
                    _get(record, "screen_position") or _get(record, "position") or ""
                ),
            )
            for record in cast_records
            if str(_get(record, "cast_id") or "").strip()
        ],
        props=[
            PropBindingV4(
                prop_id=str(_get(record, "prop_id") or ""),
                state_tag=str(
                    _get(record, "active_state_tag")
                    or _get(record, "state_tag")
                    or _get(record, "condition")
                    or ""
                ),
            )
            for record in prop_records
            if str(_get(record, "prop_id") or "").strip()
        ],
        dialogue=[
            DialogueLineV4(
                speaker_id=str(
                    _get(record, "cast_id") or _get(record, "speaker_tag") or ""
                ),
                text=str(_get(record, "text") or _get(record, "raw_line") or ""),
                tone_delivery=str(_get(record, "tone_delivery") or ""),
            )
            for record in dialogue_records
            if str(_get(record, "text") or _get(record, "raw_line") or "").strip()
        ],
        camera=CameraIntentV4(
            shot_scale=_enum_text(_get(frame, "framing_tier")) or str(_get(frame, "shot_type") or ""),
            camera_height=str(_get(frame, "camera_height") or ""),
            cam_direction=str(_get(frame, "camera_facing") or ""),
            framing_notes=str(_get(frame, "camera_setup") or ""),
        ),
        continuity=[
            {
                "kind": "prior_frame_relation",
                "detail": str(_get(frame, "prior_frame_relation") or ""),
            }
        ]
        if str(_get(frame, "prior_frame_relation") or "").strip()
        else [],
    )


def v3_to_v4(graph: Any) -> NarrativeGraphV4:
    project = _get(graph, "project", {})
    world = _get(graph, "world", {})
    visual = _get(graph, "visual", {})
    frame_registry = dict(_get(graph, "frames", {}) or {})
    frame_order = list(_get(graph, "frame_order", []) or [])
    ordered_ids = [frame_id for frame_id in frame_order if frame_id in frame_registry]
    ordered_ids.extend(frame_id for frame_id in frame_registry if frame_id not in ordered_ids)

    registries = (
        ("cast", "cast"),
        ("locations", "location"),
        ("sublocations", "sublocation"),
        ("props", "prop"),
        ("beats", "beat"),
    )
    nodes: dict[str, dict[str, AuthoredNodeV4]] = {}
    for registry_name, node_type in registries:
        registry = dict(_get(graph, registry_name, {}) or {})
        nodes[node_type] = {
            str(node_id): AuthoredNodeV4(
                node_id=str(node_id),
                node_type=node_type,  # type: ignore[arg-type]
                fields=_authored_node_fields(node),
            )
            for node_id, node in sorted(registry.items())
        }

    source_hash = _v3_hash(graph)
    projection_specs = {
        "frame_prompts": ("frames/prompts", "frame_prompt_set"),
        "video_prompts": ("video/prompts", "video_prompt_set"),
        "native3d": ("spatial", "native3d_projection"),
        "media": ("frames/composed", "generated_media"),
    }
    v4 = NarrativeGraphV4(
        authored=AuthoredLayerV4(
            project=ProjectSpecV4(
                project_id=str(_get(project, "project_id") or ""),
                title=str(_get(project, "title") or ""),
                logline=str(_get(project, "extra_details") or ""),
            ),
            world=WorldSpecV4(
                era=str(_get(world, "era") or ""),
                culture=str(_get(world, "culture") or ""),
                technology_level=str(_get(world, "technology_level") or ""),
                world_description=str(_get(world, "world_description") or ""),
            ),
            visual=VisualSpecV4(
                media_style=str(_get(visual, "media_style") or _get(project, "media_style") or ""),
                color_palette=str(_get(world, "color_palette") or ""),
                lighting_philosophy=str(_get(world, "lighting_style") or ""),
            ),
            nodes=nodes,
            frames=[_frame_spec(frame_registry[frame_id], index) for index, frame_id in enumerate(ordered_ids)],
            frame_order=ordered_ids,
            beat_order=[str(value) for value in (_get(graph, "beat_order", []) or [])],
            edges=[_dump(edge) for edge in (_get(graph, "edges", []) or [])],
        ),
        projections=ProjectionLayerV4(
            generated_from_v3_hash=source_hash,
            artifacts={
                name: ProjectionArtifactV4(
                    logical_path=path,
                    kind=kind,
                    source_content_hash=source_hash,
                )
                for name, (path, kind) in projection_specs.items()
            },
        ),
    )
    return stamp_content_hash(v4)


def audit_v3_overlaps(graph: Any) -> list[dict[str, Any]]:
    """Report fields merged or retired by the v4 authored projection."""
    findings: list[dict[str, Any]] = []
    if _get(graph, "dialogue", {}):
        findings.append(
            {
                "code": "retired_top_level_dialogue",
                "action": "retire",
                "canonical": "frames[].dialogue",
            }
        )
    for frame_id, frame in dict(_get(graph, "frames", {}) or {}).items():
        cast_ids = {str(value) for value in (_get(frame, "cast_ids", []) or []) if str(value)}
        visible_cast = {
            str(_get(item, "cast_id") or "")
            for item in (_get(frame, "cast_visible", []) or [])
            if str(_get(item, "cast_id") or "")
        }
        prop_ids = {str(value) for value in (_get(frame, "prop_ids", []) or []) if str(value)}
        visible_props = {
            str(_get(item, "prop_id") or "")
            for item in (_get(frame, "prop_visible", []) or [])
            if str(_get(item, "prop_id") or "")
        }
        if cast_ids != visible_cast:
            findings.append(
                {
                    "code": "cast_presence_overlap",
                    "action": "merge",
                    "frameId": str(frame_id),
                    "canonical": "cast_visible",
                    "retired": "cast_ids",
                    "onlyInAlias": sorted(cast_ids - visible_cast),
                    "onlyInCanonical": sorted(visible_cast - cast_ids),
                }
            )
        if prop_ids != visible_props:
            findings.append(
                {
                    "code": "prop_presence_overlap",
                    "action": "merge",
                    "frameId": str(frame_id),
                    "canonical": "prop_visible",
                    "retired": "prop_ids",
                    "onlyInAlias": sorted(prop_ids - visible_props),
                    "onlyInCanonical": sorted(visible_props - prop_ids),
                }
            )
    return findings


__all__ = ["audit_v3_overlaps", "v3_to_v4"]
