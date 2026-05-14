"""Review alignment helpers for sidecar entity finalization."""
from __future__ import annotations

import json
from typing import Any


def review_alignment_schema(node_type: str) -> dict[str, Any]:
    if node_type == "cast":
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "head": {"type": "string"},
                "eyes": {"type": "string"},
                "hair": {"type": "string"},
                "face": {"type": "string"},
                "build": {"type": "string"},
                "stature": {"type": "string"},
                "upperbody": {"type": "string"},
                "lowerbody": {"type": "string"},
                "personality": {"type": "string"},
            },
            "required": [
                "head",
                "eyes",
                "hair",
                "face",
                "build",
                "stature",
                "upperbody",
                "lowerbody",
                "personality",
            ],
        }
    if node_type == "location":
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "description": {"type": "string"},
                "size": {"type": "string"},
                "structures": {"type": "string"},
                "appearance": {"type": "string"},
                "views": {"type": "string"},
            },
            "required": ["description", "size", "structures", "appearance", "views"],
        }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "description": {"type": "string"},
            "appearance": {"type": "string"},
            "use": {"type": "string"},
        },
        "required": ["description", "appearance", "use"],
    }


def review_alignment_instruction(node_type: str, node: Any) -> str:
    base_summary = json.dumps(node.model_dump(mode="json"), indent=2, ensure_ascii=False)
    if node_type == "cast":
        return (
            "Review this cast node against the uploaded reference image. Return concise corrections "
            "that make the canonical identity fields match the reference image while preserving the story role. "
            "Clothing belongs in cast state variants, not cast identity. Do not invent weapons, locations, or scene actions.\n\n"
            f"Current node:\n{base_summary}"
        )
    if node_type == "location":
        return (
            "Review this location node against the uploaded reference image. Return concise corrections "
            "to description, size, structures, appearance, and views so downstream prompts match the actual place.\n\n"
            f"Current node:\n{base_summary}"
        )
    return (
        "Review this prop node against the uploaded reference image. Return concise corrections "
        "to prop description, appearance, and use so downstream prompts match the actual object.\n\n"
        f"Current node:\n{base_summary}"
    )


def apply_review_alignment_patch(node_type: str, node: Any, patch: dict[str, Any]) -> None:
    if node_type == "cast":
        for field in ("head", "eyes", "hair", "face", "build", "stature", "upperbody", "lowerbody"):
            value = str(patch.get(field) or "").strip()
            if value:
                setattr(node.identity, field, value)
        node.personality = str(patch.get("personality") or node.personality or "")
        return
    if node_type == "location":
        node.description = str(patch.get("description") or node.description or "")
        for field in ("size", "structures", "appearance", "views"):
            value = str(patch.get(field) or "").strip()
            if value:
                setattr(node, field, value)
        return
    node.description = str(patch.get("description") or node.description or "")
    node.appearance = str(patch.get("appearance") or node.appearance or "")
    node.use = str(patch.get("use") or node.use or "")


def review_change_impacted_frames(graph: Any, changes: list[dict[str, Any]]) -> list[str]:
    frame_ids: set[str] = set()
    for change in changes:
        node_type = str(change.get("nodeType") or "").strip().lower()
        node_id = str(change.get("nodeId") or "").strip()
        if not node_type or not node_id:
            continue
        if node_type == "cast":
            for frame in graph.frames.values():
                if node_id in (getattr(frame, "cast_ids", []) or []):
                    frame_ids.add(frame.frame_id)
                    continue
                if any(record.cast_id == node_id for record in getattr(frame, "cast_visible", []) or []):
                    frame_ids.add(frame.frame_id)
        elif node_type == "location":
            for frame in graph.frames.values():
                if frame.location_id == node_id:
                    frame_ids.add(frame.frame_id)
        elif node_type == "prop":
            for frame in graph.frames.values():
                if node_id in (getattr(frame, "prop_ids", []) or []):
                    frame_ids.add(frame.frame_id)
                    continue
                if any(record.prop_id == node_id for record in getattr(frame, "prop_visible", []) or []):
                    frame_ids.add(frame.frame_id)
    return sorted(frame_ids)
