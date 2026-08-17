"""Structural contract shared by layered Story Atom Video v2 stages.

This module answers only mechanical questions: which frame belongs to which
container, which ``video_`` leaf is the canonical opener, and which prior v2
patches must exist before a later video agent may run. It never chooses a clip,
performance, motion, or provider behavior.
"""
from __future__ import annotations

from typing import Any

from storyatom import canon
from storyatom.package.scoped import scoped
from storyatom.package.video_prompt import frames_for_container

VIDEO_LAYER_FIELDS: dict[str, str] = {
    "clip_planner_agent": "video_clip_plan_v2",
    "video_acting_agent": "video_acting_plan_v2",
    "video_motion_agent": "video_motion_plan_v2",
}
VIDEO_LAYER_FORMATS: dict[str, str] = {
    "video_clip_plan_v2": "storyatom.video_clip_plan.v2",
    "video_acting_plan_v2": "storyatom.video_acting_plan.v2",
    "video_motion_plan_v2": "storyatom.video_motion_plan.v2",
}
VIDEO_LAYER_REQUIRES: dict[str, tuple[str, ...]] = {
    "clip_planner_agent": (),
    "video_acting_agent": ("video_clip_plan_v2",),
    "video_motion_agent": ("video_clip_plan_v2", "video_acting_plan_v2"),
}


def frame_container_id(frame_or_cid: Any, fields: dict[str, Any] | None = None) -> str:
    """Return the authored wave-4 owner of one frame without guessing.

    Explicit ``container_id`` wins. Otherwise owner-scoped frame ids carry the
    complete parent cid (for example ``frame_scene_0003_0002``), which Canon can
    read mechanically. ``scene_id`` remains a compatibility fallback for older
    projected frame rows.
    """
    cid = str(getattr(frame_or_cid, "cid", frame_or_cid) or "").strip()
    values = fields
    if values is None and hasattr(frame_or_cid, "fields"):
        raw = getattr(frame_or_cid, "fields")
        values = dict(raw or {}) if isinstance(raw, dict) else {}
    values = values or {}
    explicit = str(values.get("container_id") or values.get("scene_id") or "").strip()
    if explicit:
        return explicit
    parsed = canon.parse(cid)
    owner = str(getattr(parsed, "owner_cid", None) or "").strip() if parsed is not None else ""
    return owner


def canonical_video_context(
    store: Any,
    subject: str | None,
    scope: str | None = None,
) -> tuple[Any, list[Any], Any | None]:
    """Return ``(scoped view, ordered frames, canonical opener video leaf)``."""
    view: Any = store if scope is None else scoped(store, scope)
    if not subject:
        return view, [], None
    frames = frames_for_container(view, subject)
    opener = view.node(f"video_{frames[0].cid}") if frames else None
    return view, frames, opener


def video_agent_intake_problems(
    store: Any,
    agent_name: str,
    subject: str | None,
    scope: str | None = None,
) -> list[str]:
    """Find structural reasons a layered Video agent must not be called yet.

    This is a spend guard as much as a schema guard: Acting is not invoked until
    Clip Planning has landed, and Motion is not invoked until both upstream
    layers have landed on the same canonical opener for this container.
    """
    if agent_name not in VIDEO_LAYER_FIELDS:
        return []
    if not subject:
        return [f"{agent_name}: layered video call has no container subject"]
    try:
        _view, frames, opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return [f"{agent_name}: could not resolve canonical video intake for {subject}: {type(exc).__name__}: {exc}"]
    if not frames:
        return [f"{agent_name}: {subject} has no approved frames; no video agent call is valid"]
    if opener is None:
        return [
            f"{agent_name}: canonical opener video_{frames[0].cid} is missing; "
            "wave 8 package leaves must exist before layered Video"
        ]
    fields = dict(opener.fields or {})
    problems: list[str] = []
    for required in VIDEO_LAYER_REQUIRES[agent_name]:
        value = fields.get(required)
        if not isinstance(value, dict):
            problems.append(
                f"{agent_name}: {required} is missing on {opener.cid}; "
                "the preceding Video layer must complete before this call"
            )
            continue
        expected_format = VIDEO_LAYER_FORMATS.get(required)
        actual_format = str(value.get("format") or "").strip()
        if expected_format and actual_format != expected_format:
            problems.append(
                f"{agent_name}: {opener.cid}.{required} has format {actual_format!r}; "
                f"expected {expected_format!r}"
            )
        authored_container = str(value.get("container_id") or "").strip()
        if authored_container != subject:
            problems.append(
                f"{agent_name}: {opener.cid}.{required} belongs to "
                f"{authored_container or '(no container)'}, not {subject}"
            )
    return problems


__all__ = [
    "VIDEO_LAYER_FIELDS",
    "VIDEO_LAYER_FORMATS",
    "VIDEO_LAYER_REQUIRES",
    "canonical_video_context",
    "frame_container_id",
    "video_agent_intake_problems",
]
