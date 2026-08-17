"""Structural contract shared by layered Story Atom Video v2 stages.

This module answers only mechanical questions: which frame belongs to which
container, which ``video_`` leaf is the canonical opener, and whether prior v2
patches are structurally usable by the next agent. It never chooses a clip,
performance, motion, or provider behavior.
"""
from __future__ import annotations

from collections import Counter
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
_ANCHOR_ROLES = frozenset({"opening_anchor", "intermediate_anchor", "terminal_anchor"})


def frame_container_id(frame_or_cid: Any, fields: dict[str, Any] | None = None) -> str:
    """Return the authored wave-4 owner of one frame without guessing."""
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
    return str(getattr(parsed, "owner_cid", None) or "").strip() if parsed is not None else ""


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


def _ids(value: Any, *prefixes: str) -> list[str]:
    found: list[str] = []
    def walk(item: Any) -> None:
        if isinstance(item, str):
            for _, _, cid in canon.find_cids(item):
                if (not prefixes or cid.startswith(prefixes)) and cid not in found:
                    found.append(cid)
        elif isinstance(item, dict):
            for child in item.values(): walk(child)
        elif isinstance(item, (list, tuple)):
            for child in item: walk(child)
    walk(value)
    return found


def _clip_plan_problems(plan: dict[str, Any], frames: list[Any]) -> list[str]:
    problems: list[str] = []
    rows = plan.get("clips")
    if not isinstance(rows, list) or not rows:
        return ["video_clip_plan_v2.clips must be a non-empty list"]
    expected = [frame.cid for frame in frames]
    position = {cid: index for index, cid in enumerate(expected)}
    declared_count = plan.get("clip_count")
    if not isinstance(declared_count, int) or isinstance(declared_count, bool) or declared_count != len(rows):
        problems.append(f"video_clip_plan_v2.clip_count must equal clips length {len(rows)}")
    ids: list[str] = []; sequences: list[int] = []; owned: list[str] = []; ordered_rows: list[tuple[int, list[str]]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append(f"video_clip_plan_v2.clips[{index}] is not an object"); continue
        clip_id = str(row.get("clip_id") or "").strip(); ids.append(clip_id)
        if not clip_id: problems.append(f"video_clip_plan_v2.clips[{index}] has no clip_id")
        sequence = row.get("sequence")
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence <= 0:
            problems.append(f"{clip_id or f'clips[{index}]'} has no positive sequence"); sequence = index + 1
        else: sequences.append(sequence)
        frame_rows = row.get("frames")
        if not isinstance(frame_rows, list) or not frame_rows:
            problems.append(f"{clip_id or f'clips[{index}]'} has no frames[]"); continue
        frame_ids: list[str] = []; roles: list[str] = []
        for item in frame_rows:
            if not isinstance(item, dict):
                problems.append(f"{clip_id or f'clips[{index}]'} has a non-object frame row"); continue
            frame_id = str(item.get("frame_id") or "").strip(); role = str(item.get("role") or "").strip()
            frame_ids.append(frame_id); roles.append(role); owned.append(frame_id)
            if frame_id not in position: problems.append(f"{clip_id}: {frame_id or '(missing frame id)'} is outside the canonical container")
            if role not in _ANCHOR_ROLES: problems.append(f"{clip_id}: {role or '(missing role)'} is not a legal anchor role")
        valid_positions = [position[cid] for cid in frame_ids if cid in position]
        if valid_positions and valid_positions != list(range(valid_positions[0], valid_positions[0] + len(valid_positions))):
            problems.append(f"{clip_id}: frames are not one consecutive canonical span")
        if roles and roles[0] != "opening_anchor": problems.append(f"{clip_id}: first frame must be opening_anchor")
        if len(roles) > 1 and roles[-1] != "terminal_anchor": problems.append(f"{clip_id}: multi-frame clip must end on terminal_anchor")
        if len(roles) > 2 and any(role != "intermediate_anchor" for role in roles[1:-1]): problems.append(f"{clip_id}: interior frames must be intermediate_anchor")
        primary = row.get("primary_duration_s"); extension = row.get("extension_budget_s", 0)
        if not isinstance(primary, int) or isinstance(primary, bool) or not 2 <= primary <= 10:
            problems.append(f"{clip_id}: primary_duration_s must be integer 2..10")
        if not isinstance(extension, int) or isinstance(extension, bool) or (extension != 0 and not 2 <= extension <= 15):
            problems.append(f"{clip_id}: extension_budget_s must be 0 or integer 2..15")
        ordered_rows.append((int(sequence), frame_ids))
    if len([cid for cid in ids if cid]) != len(set(cid for cid in ids if cid)): problems.append("video_clip_plan_v2 clip_id values are duplicated")
    if len(sequences) != len(set(sequences)): problems.append("video_clip_plan_v2 sequence values are duplicated")
    counts = Counter(owned)
    for frame_id in expected:
        if counts[frame_id] != 1: problems.append(f"{frame_id} must belong to exactly one Planner clip; got {counts[frame_id]}")
    flattened = [frame_id for _seq, frame_ids in sorted(ordered_rows) for frame_id in frame_ids]
    if flattened != expected: problems.append("Planner clip sequence does not reproduce canonical frame order exactly")
    return problems


def _canonical_dialogue(view: Any, subject: str, frames: list[Any]) -> dict[str, str]:
    values: list[Any] = []
    container = view.node(subject)
    if container is not None: values.append(dict(container.fields or {}))
    values.extend(dict(frame.fields or {}) for frame in frames)
    out: dict[str, str] = {}
    for cid in _ids(values, "dlg_", "dlgx_"):
        node = view.node(cid)
        if node is None: continue
        fields = dict(node.fields or {})
        out[cid] = str(fields.get("speaker") or fields.get("speaker_id") or "").strip()
    return out


def _acting_plan_problems(
    acting: dict[str, Any],
    clip_plan: dict[str, Any],
    view: Any,
    subject: str,
    frames: list[Any],
) -> list[str]:
    """Prove Acting is complete enough to become Motion's input."""
    problems: list[str] = []
    clip_rows = [row for row in clip_plan.get("clips") or [] if isinstance(row, dict)]
    valid_clips = {str(row.get("clip_id") or "").strip() for row in clip_rows}
    budgets = {
        str(row.get("clip_id") or "").strip(): {
            "primary": row.get("primary_duration_s"),
            "extension": row.get("extension_budget_s", 0),
        }
        for row in clip_rows
    }
    rows = acting.get("dialogue_ownership")
    if not isinstance(rows, list): return ["video_acting_plan_v2.dialogue_ownership must be a list"]
    canonical = _canonical_dialogue(view, subject, frames)
    counts: Counter[str] = Counter()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append(f"video_acting_plan_v2.dialogue_ownership[{index}] is not an object"); continue
        dialogue_id = str(row.get("dialogue_id") or "").strip(); clip_id = str(row.get("clip_id") or "").strip()
        speaker = str(row.get("speaker_id") or "").strip(); segment = str(row.get("segment") or "").strip()
        if dialogue_id: counts[dialogue_id] += 1
        if dialogue_id not in canonical:
            problems.append(f"acting row {index} targets {dialogue_id or '(no dialogue id)'}, which is not canonical dialogue in {subject}")
        if clip_id not in valid_clips: problems.append(f"{dialogue_id or f'acting row {index}'} targets unknown Planner clip {clip_id or '(none)'}")
        canonical_speaker = canonical.get(dialogue_id, "")
        if not speaker: problems.append(f"{dialogue_id or f'acting row {index}'} has no speaker_id")
        elif canonical_speaker and speaker != canonical_speaker:
            problems.append(f"{dialogue_id}: speaker {speaker} does not match canonical {canonical_speaker}")
        if segment not in {"primary", "extension"}: problems.append(f"{dialogue_id or f'acting row {index}'} has invalid segment {segment!r}")
        try: start = float(row.get("start_s")); end = float(row.get("end_s"))
        except (TypeError, ValueError):
            problems.append(f"{dialogue_id or f'acting row {index}'} has invalid timestamps"); continue
        if start < 0 or end <= start: problems.append(f"{dialogue_id or f'acting row {index}'} has non-positive timing span")
        budget = budgets.get(clip_id, {}).get(segment)
        if not isinstance(budget, int) or isinstance(budget, bool) or end > budget:
            problems.append(f"{dialogue_id or f'acting row {index}'} timing {start:g}-{end:g}s does not fit {segment} budget for {clip_id or '(no clip)'}")
    for dialogue_id in canonical:
        if counts[dialogue_id] == 0: problems.append(f"{dialogue_id} is missing from the Acting ownership ledger")
        elif counts[dialogue_id] > 1: problems.append(f"{dialogue_id} appears {counts[dialogue_id]} times in the Acting ownership ledger")
    return problems


def video_agent_intake_problems(
    store: Any,
    agent_name: str,
    subject: str | None,
    scope: str | None = None,
) -> list[str]:
    """Find structural reasons a layered Video agent must not be called yet."""
    if agent_name not in VIDEO_LAYER_FIELDS: return []
    if not subject: return [f"{agent_name}: layered video call has no container subject"]
    try: view, frames, opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return [f"{agent_name}: could not resolve canonical video intake for {subject}: {type(exc).__name__}: {exc}"]
    if not frames: return [f"{agent_name}: {subject} has no approved frames; no video agent call is valid"]
    if opener is None: return [f"{agent_name}: canonical opener video_{frames[0].cid} is missing; wave 8 package leaves must exist before layered Video"]
    fields = dict(opener.fields or {}); problems: list[str] = []; required_values: dict[str, dict[str, Any]] = {}
    for required in VIDEO_LAYER_REQUIRES[agent_name]:
        value = fields.get(required)
        if not isinstance(value, dict):
            problems.append(f"{agent_name}: {required} is missing on {opener.cid}; the preceding Video layer must complete before this call"); continue
        required_values[required] = value
        expected_format = VIDEO_LAYER_FORMATS.get(required); actual_format = str(value.get("format") or "").strip()
        if expected_format and actual_format != expected_format: problems.append(f"{agent_name}: {opener.cid}.{required} has format {actual_format!r}; expected {expected_format!r}")
        authored_container = str(value.get("container_id") or "").strip()
        if authored_container != subject: problems.append(f"{agent_name}: {opener.cid}.{required} belongs to {authored_container or '(no container)'}, not {subject}")
    clip_plan = required_values.get("video_clip_plan_v2")
    if clip_plan is not None: problems.extend(f"{agent_name}: {problem}" for problem in _clip_plan_problems(clip_plan, frames))
    acting = required_values.get("video_acting_plan_v2")
    if acting is not None and clip_plan is not None:
        problems.extend(f"{agent_name}: {problem}" for problem in _acting_plan_problems(acting, clip_plan, view, subject, frames))
    return problems


__all__ = [
    "VIDEO_LAYER_FIELDS", "VIDEO_LAYER_FORMATS", "VIDEO_LAYER_REQUIRES",
    "canonical_video_context", "frame_container_id", "video_agent_intake_problems",
]
