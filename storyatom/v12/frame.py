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


def validate_frame_agreement(frame: dict[str, Any], packet: dict[str, Any]) -> None:
    camera = frame.get("camera") or {}
    if camera.get("view_sector") != packet["location_view"].get("view_sector"):
        raise ValueError("Frame camera sector disagrees with authoritative location view")
    visible_ids = {row.get("cast_id") for row in (frame.get("visible") or {}).get("cast", [])} | {row.get("prop_id") for row in (frame.get("visible") or {}).get("props", [])}
    prose_ids = set(frame.get("prose_entity_ids") or [])
    if visible_ids - {None} != prose_ids:
        raise ValueError("Visible list and shot prose entity ids disagree")
    if camera.get("shot_scale") in {"extreme_wide", "wide"} and frame.get("performance", {}).get("micro_expression"):
        raise ValueError("Shot distance/FOV cannot resolve micro-expression detail")
    if "same as previous" in str(frame.get("shot_description", "")).lower() and not packet.get("reference_asset_ids"):
        raise ValueError("'Same as previous' requires an actual named reference asset")

