"""Canonical frame decision and sensitivity contract."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.contracts import stable_hash


CANONICAL_WRITABLE = {"shot_description", "camera", "staging", "performance", "pose", "decision_summary", "decision_confidence", "sensitivities", "prose_entity_ids"}


def draft_frame(packet: dict[str, Any], decisions: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    allowed = set(packet["writable_fields"]) & CANONICAL_WRITABLE
    illegal = set(decisions) - allowed
    if illegal:
        raise ValueError(f"Frame attempted to write locked/non-writable fields: {sorted(illegal)}")
    slot = packet["coverage_slot"]
    target = packet["target_ids"]
    frame = {"id": "frame_" + stable_hash({"packet": packet["packet_hash"], "decision": decisions})[:16], "coverage_slot_id": slot["id"], "event_id": target["event_id"], "parent_beat_id": target["beat_id"], "parent_scene_id": target["scene_id"], "checkpoint_before_id": slot["checkpoint_before_id"], "checkpoint_after_id": slot["checkpoint_after_id"], "visible": deepcopy(packet["resolved_appearances"]), **deepcopy(decisions)}
    sensitivity_packet = {"frame_id": frame["id"], "decision_summary": frame.get("decision_summary", ""), "confidence": frame.get("decision_confidence", 0), "sensitivities": deepcopy(frame.pop("sensitivities", [])), "hard_constraint_refs": sorted(packet["locks"])}
    validate_frame_agreement(frame, packet)
    return frame, sensitivity_packet


def validate_frame_agreement(frame: dict[str, Any], packet: dict[str, Any]) -> list[dict[str, Any]]:
    """Semantic cinematic agreement — returns AI-review notes, never hard-fails."""
    notes: list[dict[str, Any]] = []
    camera = frame.get("camera") or {}
    expected_sector = packet.get("location_view", {}).get("view_sector")
    if expected_sector is not None and camera.get("view_sector") != expected_sector:
        notes.append(
            {
                "code": "CINEMATIC_DISAGREEMENT",
                "message": "Frame camera sector differs from location view (AI review)",
                "expected": expected_sector,
                "actual": camera.get("view_sector"),
            }
        )
    visible_ids = {row.get("cast_id") for row in (frame.get("visible") or {}).get("cast", [])} | {
        row.get("prop_id") for row in (frame.get("visible") or {}).get("props", [])
    }
    prose_ids = set(frame.get("prose_entity_ids") or [])
    if prose_ids and visible_ids - {None} != prose_ids:
        notes.append({"code": "CINEMATIC_DISAGREEMENT", "message": "Visible ids vs prose_entity_ids differ (AI review)"})
    if camera.get("shot_scale") in {"extreme_wide", "wide"} and frame.get("performance", {}).get("micro_expression"):
        notes.append({"code": "CINEMATIC_DISAGREEMENT", "message": "Wide scale with micro_expression (AI review)"})
    if "same as previous" in str(frame.get("shot_description", "")).lower() and not packet.get("reference_asset_ids"):
        notes.append({"code": "CINEMATIC_DISAGREEMENT", "message": "Same-as-previous without asset ref (AI review)"})
    if notes:
        frame.setdefault("_ai_review_notes", []).extend(notes)
    return notes

