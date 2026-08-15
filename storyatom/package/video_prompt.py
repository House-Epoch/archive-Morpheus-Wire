"""Wave-9 clip-plan intake and structural validation.

Video planning is authored by ``video_prompt_agent``. This module does not choose
clip boundaries, durations, extensions, timing, staging, performance, Arc, voice,
or presence. It only reads the plan the agent already patched onto ``video_``
leaves, turns that declared structure into validation objects, and reports
mechanical problems without repairing them.

The deterministic generation-package compiler is a separate concern owned by the
generation-package work. Nothing in this module compiles provider packages.
"""

from __future__ import annotations

import json
from typing import Any

from storyatom import canon
from storyatom.package.clip import (
    Clip,
    ClipExtension,
    Finding,
    TimelineEntry,
    VoiceBaseline,
    validate_plan,
)
from storyatom.store.db import Node, Store

VIDEO_PROMPT_FIELD = "video_prompt"
VIDEO_EXTENSION_FIELD = "video_extension_prompts"
VIDEO_PLAN_FIELD = "video_prompt_plan"
VIDEO_PROMPT_WAVE = "9"

# Compatibility constants retained for callers that display provider limits.
# They are not inputs to any planner in this module.
SECONDS_PER_FRAME = 2.0
MAX_GROUP_SECONDS = 10.0

__all__ = [
    "MAX_GROUP_SECONDS",
    "SECONDS_PER_FRAME",
    "VIDEO_EXTENSION_FIELD",
    "VIDEO_PLAN_FIELD",
    "VIDEO_PROMPT_FIELD",
    "agent_clip_plan",
    "attach_container_clip_prompts",
    "clip_for_frame",
    "frames_for_container",
    "validate_agent_clip_plan",
]


def frames_for_container(store: Store, container_id: str) -> list[Node]:
    """Return authored pictures for one wave-4 container in delivery order."""
    base = getattr(store, "base", store)
    found: list[Node] = []
    prefix = f"frame_{container_id}_"
    for node in base.nodes(prefix="frame_"):
        fields = node.fields or {}
        declared = str(fields.get("container_id") or "")
        if declared == container_id or node.cid.startswith(prefix):
            found.append(node)
    found.sort(key=lambda n: (_delivery_order(n), n.cid))
    return found


def _delivery_order(node: Node) -> int:
    try:
        return int((node.fields or {}).get("delivery_order") or 0)
    except (TypeError, ValueError):
        return 0


def _video_node(store: Store, frame_id: str) -> Node | None:
    return store.node(f"video_{frame_id}")


def _plan_candidates(store: Store, container_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Every agent-authored plan copy found on clip-opening video leaves."""
    candidates: list[tuple[str, dict[str, Any]]] = []
    for frame in frames_for_container(store, container_id):
        video = _video_node(store, frame.cid)
        if video is None:
            continue
        plan = (video.fields or {}).get(VIDEO_PLAN_FIELD)
        if isinstance(plan, dict):
            candidates.append((video.cid, plan))
    return candidates


def agent_clip_plan(store: Store, container_id: str) -> tuple[dict[str, Any] | None, list[Finding]]:
    """Read the container clip plan exactly as authored by the Video agent.

    Multiple opener leaves may carry the same container-wide plan. Identical
    copies are harmless; conflicting copies are reported and no winner is chosen.
    """
    candidates = _plan_candidates(store, container_id)
    if not candidates:
        return None, [Finding(
            "clip_plan_missing",
            container_id,
            "video_prompt_agent has not authored video_prompt_plan for this container",
        )]

    canonical = json.dumps(candidates[0][1], ensure_ascii=False, sort_keys=True)
    conflicts = [
        cid for cid, plan in candidates[1:]
        if json.dumps(plan, ensure_ascii=False, sort_keys=True) != canonical
    ]
    if conflicts:
        return None, [Finding(
            "clip_plan_conflict",
            container_id,
            "conflicting agent-authored clip plans on " + ", ".join(conflicts),
        )]
    return candidates[0][1], []


def _timeline_entries(value: Any) -> tuple[TimelineEntry, ...]:
    if not isinstance(value, list):
        return ()
    out: list[TimelineEntry] = []
    for row in value:
        if not isinstance(row, dict):
            continue
        try:
            start = float(row.get("start", row.get("start_s", 0.0)))
            end = float(row.get("end", row.get("end_s", start)))
        except (TypeError, ValueError):
            start = 0.0
            end = -1.0
        frame_ids = row.get("frame_ids") or []
        if isinstance(frame_ids, str):
            frame_ids = [frame_ids]
        out.append(TimelineEntry(
            kind=str(row.get("kind") or ""),
            start=start,
            end=end,
            frame_ids=tuple(str(x) for x in frame_ids if isinstance(x, str)),
            dialogue_id=(str(row["dialogue_id"]) if row.get("dialogue_id") else None),
            speaker=(str(row["speaker"]) if row.get("speaker") else None),
            text=str(row.get("text") or ""),
        ))
    return tuple(out)


def _voice_rows(value: Any) -> tuple[VoiceBaseline, ...]:
    if not isinstance(value, list):
        return ()
    out: list[VoiceBaseline] = []
    for row in value:
        if not isinstance(row, dict):
            continue
        out.append(VoiceBaseline(
            cast_id=str(row.get("cast_id") or ""),
            pitch=str(row.get("pitch") or ""),
            timbre=str(row.get("timbre") or ""),
            tone=str(row.get("tone") or ""),
            delivery=str(row.get("delivery") or ""),
            age_id=str(row.get("age_id") or ""),
        ))
    return tuple(out)


def _extension(value: Any) -> ClipExtension | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        return ClipExtension(required=True, duration_s=0)
    timeline = _timeline_entries(value.get("timeline"))
    required_visible = value.get("required_visible_cast") or []
    if isinstance(required_visible, str):
        required_visible = [required_visible]
    try:
        duration = int(value.get("duration_s"))
    except (TypeError, ValueError):
        duration = 0
    try:
        tail_window = int(value.get("tail_visibility_window_s", 3))
    except (TypeError, ValueError):
        tail_window = 0
    return ClipExtension(
        required=bool(value.get("required", True)),
        duration_s=duration,
        source=str(value.get("source") or "primary_tail"),
        tail_visibility_window_s=tail_window,
        required_visible_cast=tuple(
            str(x) for x in required_visible if isinstance(x, str)
        ),
        timeline=timeline,
    )


def _clip_from_row(row: dict[str, Any]) -> Clip:
    frame_ids = row.get("frame_ids") or row.get("frames_consumed") or []
    if isinstance(frame_ids, str):
        frame_ids = [frame_ids]
    represented = row.get("represented_chr") or row.get("chr_ids") or []
    if isinstance(represented, str):
        represented = [represented]
    tail_visible = row.get("tail_visible_cast") or []
    if isinstance(tail_visible, str):
        tail_visible = [tail_visible]
    active_arc = row.get("active_arc") or row.get("arc_ids") or []
    if isinstance(active_arc, str):
        active_arc = [active_arc]
    presence = row.get("manifested_presence") or []
    if isinstance(presence, str):
        presence = [presence]
    try:
        duration = int(row.get("duration_s"))
    except (TypeError, ValueError):
        duration = 0
    return Clip(
        clip_id=str(row.get("clip_id") or ""),
        frame_ids=tuple(str(x) for x in frame_ids if isinstance(x, str)),
        duration_s=duration,
        timeline=_timeline_entries(row.get("timeline")),
        extension=_extension(row.get("extension")),
        tail_visible_cast=tuple(str(x) for x in tail_visible if isinstance(x, str)),
        container_id=str(row.get("container_id") or ""),
        represented_chr=tuple(str(x) for x in represented if isinstance(x, str)),
        voices=_voice_rows(row.get("voices")),
        active_arc=tuple(str(x) for x in active_arc if isinstance(x, str)),
        manifested_presence=tuple(str(x) for x in presence if isinstance(x, str)),
    )


def _clips_from_plan(plan: dict[str, Any]) -> tuple[list[Clip], list[Finding]]:
    rows = plan.get("clips")
    if not isinstance(rows, list):
        return [], [Finding("clip_rows_missing", "", "video_prompt_plan.clips must be a list")]
    clips: list[Clip] = []
    findings: list[Finding] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            findings.append(Finding(
                "clip_row_invalid", str(index), "clip entry must be an object"
            ))
            continue
        clip = _clip_from_row(row)
        clips.append(clip)
        if not clip.timeline:
            findings.append(Finding(
                "clip_timeline_missing",
                clip.clip_id or str(index),
                "agent-authored clip plan must carry a structured primary timeline for validation",
            ))
        if clip.extension is not None and clip.extension.required and not clip.extension.timeline:
            findings.append(Finding(
                "extension_timeline_missing",
                clip.clip_id or str(index),
                "agent-authored extension must carry its structured local timeline",
            ))
    return clips, findings


def _ids_from_value(value: Any):
    if isinstance(value, str):
        for _, _, cid in canon.find_cids(value):
            yield cid
    elif isinstance(value, dict):
        for item in value.values():
            yield from _ids_from_value(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _ids_from_value(item)


def _authored_dialogue(store: Store, frames: list[Node]) -> dict[str, str]:
    ids: list[str] = []
    for frame in frames:
        fields = frame.fields or {}
        for key in ("dialogue", "dialogue_ids"):
            for cid in _ids_from_value(fields.get(key)):
                if (cid.startswith("dlg_") or cid.startswith("dlgx_")) and cid not in ids:
                    ids.append(cid)
    authored: dict[str, str] = {}
    for cid in ids:
        node = store.node(cid)
        if node is None:
            continue
        fields = node.fields or {}
        text = fields.get("line") or fields.get("text") or fields.get("dialogue") or ""
        authored[cid] = str(text)
    return authored


def _prompt_field_findings(store: Store, clips: list[Clip]) -> list[Finding]:
    findings: list[Finding] = []
    for clip in clips:
        if not clip.frame_ids:
            continue
        opener = _video_node(store, clip.frame_ids[0])
        if opener is None:
            findings.append(Finding(
                "clip_opener_video_missing", clip.clip_id, f"video_{clip.frame_ids[0]} does not exist"
            ))
            continue
        fields = opener.fields or {}
        if not isinstance(fields.get(VIDEO_PROMPT_FIELD), str) or not str(fields.get(VIDEO_PROMPT_FIELD)).strip():
            findings.append(Finding(
                "primary_prompt_missing", clip.clip_id, "clip opener has no agent-authored video_prompt"
            ))
        extensions = fields.get(VIDEO_EXTENSION_FIELD)
        if extensions is None:
            extensions = []
        if not isinstance(extensions, list):
            findings.append(Finding(
                "extension_prompts_invalid", clip.clip_id, "video_extension_prompts must be a list"
            ))
        elif clip.extension is not None and clip.extension.required and len(extensions) != 1:
            findings.append(Finding(
                "extension_prompt_count", clip.clip_id,
                f"agent plan requires one extension and opener carries {len(extensions)}",
            ))
        elif (clip.extension is None or not clip.extension.required) and len(extensions) != 0:
            findings.append(Finding(
                "unexpected_extension_prompt", clip.clip_id,
                "opener carries an extension prompt but the authored plan declares none",
            ))

        # Covered leaves do not need a second prompt. Ownership is derivable from
        # the container plan; no side-channel marker is required.
        for covered in clip.frame_ids[1:]:
            node = _video_node(store, covered)
            if node is not None and (node.fields or {}).get(VIDEO_PROMPT_FIELD):
                findings.append(Finding(
                    "covered_frame_has_prompt", clip.clip_id,
                    f"{covered} is owned by this clip and also carries a second video_prompt",
                ))
    return findings


def validate_agent_clip_plan(store: Store, container_id: str) -> list[Finding]:
    """Validate the Video agent's declared plan without choosing or repairing it."""
    plan, findings = agent_clip_plan(store, container_id)
    if plan is None:
        return findings
    if plan.get("format") != "storyatom.clip_plan.v1":
        findings.append(Finding(
            "clip_plan_format", container_id,
            f"expected storyatom.clip_plan.v1, got {plan.get('format')!r}",
        ))

    clips, parse_findings = _clips_from_plan(plan)
    findings.extend(parse_findings)
    frames = frames_for_container(store, container_id)
    delivered = [frame.cid for frame in frames]
    authored = _authored_dialogue(store, frames)
    findings.extend(validate_plan(
        clips,
        delivered,
        authored_dialogue=authored if authored else None,
    ))
    findings.extend(_prompt_field_findings(store, clips))

    declared_count = plan.get("clip_count")
    if isinstance(declared_count, int) and declared_count != len(clips):
        findings.append(Finding(
            "clip_count_mismatch", container_id,
            f"clip_count says {declared_count} and clips contains {len(clips)}",
        ))
    return findings


def clip_for_frame(store: Store, container_id: str, frame_id: str) -> Clip | None:
    """Return the agent-authored clip that owns ``frame_id``; never plan one."""
    plan, findings = agent_clip_plan(store, container_id)
    if plan is None or findings:
        return None
    clips, _ = _clips_from_plan(plan)
    for clip in clips:
        if frame_id in clip.frame_ids:
            return clip
    return None


def _containers_with_frames(store: Store) -> list[str]:
    found: set[str] = set()
    base = getattr(store, "base", store)
    for node in base.nodes(prefix="frame_"):
        fields = node.fields or {}
        declared = fields.get("container_id")
        if isinstance(declared, str) and declared:
            found.add(declared)
            continue
        body = node.cid[len("frame_"):]
        if "_" in body:
            found.add(body.rsplit("_", 1)[0])
    return sorted(found)


def attach_container_clip_prompts(
    store: Store,
    *,
    run: str = "package",
    author: str = "package_agent",
    seconds_per_frame: float = SECONDS_PER_FRAME,
    containers: list[str] | None = None,
) -> dict[str, Any]:
    """Compatibility audit hook used by the renderer.

    Despite the historic name, this function **attaches nothing and writes
    nothing**. It only validates plans already authored by ``video_prompt_agent``.
    ``run``, ``author`` and ``seconds_per_frame`` are accepted so existing callers
    do not become a migration project inside this PR.
    """
    del run, author, seconds_per_frame
    names = containers if containers is not None else _containers_with_frames(store)
    by_container: dict[str, Any] = {}
    all_findings: list[dict[str, str]] = []
    for container_id in names:
        plan, intake = agent_clip_plan(store, container_id)
        findings = intake if plan is None else validate_agent_clip_plan(store, container_id)
        rows = [
            {"kind": f.kind, "where": f.where, "detail": f.detail}
            for f in findings
        ]
        by_container[container_id] = {
            "plan_present": plan is not None,
            "findings": rows,
        }
        all_findings.extend(rows)
    return {
        "format": "storyatom.video_prompt_validation.v1",
        "containers": len(by_container),
        "by_container": by_container,
        "findings": all_findings,
    }
