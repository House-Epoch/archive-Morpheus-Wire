"""Wave-9 clip-plan intake and structural validation.

Video planning is authored by ``video_prompt_agent``. This module only reads and
validates that authored structure. Callers may pass already-read frames/plan so a
container is not rescanned simply to validate the same facts twice.
"""
from __future__ import annotations

import json
from typing import Any

from storyatom import canon
from storyatom.package.clip import Clip, ClipExtension, Finding, TimelineEntry, VoiceBaseline, validate_plan
from storyatom.store.db import Node, Store

VIDEO_PROMPT_FIELD = "video_prompt"
VIDEO_EXTENSION_FIELD = "video_extension_prompts"
VIDEO_PLAN_FIELD = "video_prompt_plan"
VIDEO_PROMPT_WAVE = "9"
SECONDS_PER_FRAME = 2.0
MAX_GROUP_SECONDS = 10.0

__all__ = [
    "MAX_GROUP_SECONDS", "SECONDS_PER_FRAME", "VIDEO_EXTENSION_FIELD", "VIDEO_PLAN_FIELD",
    "VIDEO_PROMPT_FIELD", "agent_clip_plan", "attach_container_clip_prompts",
    "clip_for_frame", "frames_for_container", "validate_agent_clip_plan",
]


def frames_for_container(store: Store, container_id: str) -> list[Node]:
    found: list[Node] = []
    prefix = f"frame_{container_id}_"
    for node in store.nodes(prefix="frame_"):
        fields = node.fields or {}
        if str(fields.get("container_id") or "") == container_id or node.cid.startswith(prefix):
            found.append(node)
    found.sort(key=lambda node: (_delivery_order(node), node.cid))
    return found


def _delivery_order(node: Node) -> int:
    try: return int((node.fields or {}).get("delivery_order") or 0)
    except (TypeError, ValueError): return 0


def _video_node(store: Store, frame_id: str) -> Node | None:
    return store.node(f"video_{frame_id}")


def _plan_candidates(
    store: Store,
    container_id: str,
    *,
    frames: list[Node] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    candidates: list[tuple[str, dict[str, Any]]] = []
    for frame in frames if frames is not None else frames_for_container(store, container_id):
        video = _video_node(store, frame.cid)
        if video is None: continue
        plan = (video.fields or {}).get(VIDEO_PLAN_FIELD)
        if isinstance(plan, dict): candidates.append((video.cid, plan))
    return candidates


def agent_clip_plan(
    store: Store,
    container_id: str,
    *,
    frames: list[Node] | None = None,
) -> tuple[dict[str, Any] | None, list[Finding]]:
    candidates = _plan_candidates(store, container_id, frames=frames)
    if not candidates:
        return None, [Finding("clip_plan_missing", container_id,
                              "video_prompt_agent has not authored video_prompt_plan for this container")]
    canonical = json.dumps(candidates[0][1], ensure_ascii=False, sort_keys=True)
    conflicts = [cid for cid, plan in candidates[1:]
                 if json.dumps(plan, ensure_ascii=False, sort_keys=True) != canonical]
    if conflicts:
        return None, [Finding("clip_plan_conflict", container_id,
                              "conflicting agent-authored clip plans on " + ", ".join(conflicts))]
    return candidates[0][1], []


def _timeline_entries(value: Any) -> tuple[TimelineEntry, ...]:
    if not isinstance(value, list): return ()
    out: list[TimelineEntry] = []
    for row in value:
        if not isinstance(row, dict): continue
        try:
            start = float(row.get("start", row.get("start_s", 0.0)))
            end = float(row.get("end", row.get("end_s", start)))
        except (TypeError, ValueError): start, end = 0.0, -1.0
        frame_ids = row.get("frame_ids") or []
        if isinstance(frame_ids, str): frame_ids = [frame_ids]
        out.append(TimelineEntry(
            kind=str(row.get("kind") or ""), start=start, end=end,
            frame_ids=tuple(str(x) for x in frame_ids if isinstance(x, str)),
            dialogue_id=str(row["dialogue_id"]) if row.get("dialogue_id") else None,
            speaker=str(row["speaker"]) if row.get("speaker") else None,
            text=str(row.get("text") or ""),
        ))
    return tuple(out)


def _voice_rows(value: Any) -> tuple[VoiceBaseline, ...]:
    if not isinstance(value, list): return ()
    return tuple(
        VoiceBaseline(
            cast_id=str(row.get("cast_id") or ""), pitch=str(row.get("pitch") or ""),
            timbre=str(row.get("timbre") or ""), tone=str(row.get("tone") or ""),
            delivery=str(row.get("delivery") or ""), age_id=str(row.get("age_id") or ""),
        )
        for row in value if isinstance(row, dict)
    )


def _extension(value: Any) -> ClipExtension | None:
    if value is None: return None
    if not isinstance(value, dict): return ClipExtension(required=True, duration_s=0)
    visible = value.get("required_visible_cast") or []
    if isinstance(visible, str): visible = [visible]
    try: duration = int(value.get("duration_s"))
    except (TypeError, ValueError): duration = 0
    try: tail = int(value.get("tail_visibility_window_s", 3))
    except (TypeError, ValueError): tail = 0
    return ClipExtension(
        required=bool(value.get("required", True)), duration_s=duration,
        source=str(value.get("source") or "primary_tail"), tail_visibility_window_s=tail,
        required_visible_cast=tuple(str(x) for x in visible if isinstance(x, str)),
        timeline=_timeline_entries(value.get("timeline")),
    )


def _list(value: Any) -> list[Any]:
    if isinstance(value, list): return value
    if isinstance(value, tuple): return list(value)
    if value is None: return []
    return [value]


def _clip_from_row(row: dict[str, Any]) -> Clip:
    try: duration = int(row.get("duration_s"))
    except (TypeError, ValueError): duration = 0
    return Clip(
        clip_id=str(row.get("clip_id") or ""),
        frame_ids=tuple(str(x) for x in _list(row.get("frame_ids") or row.get("frames_consumed")) if isinstance(x, str)),
        duration_s=duration, timeline=_timeline_entries(row.get("timeline")), extension=_extension(row.get("extension")),
        tail_visible_cast=tuple(str(x) for x in _list(row.get("tail_visible_cast")) if isinstance(x, str)),
        container_id=str(row.get("container_id") or ""),
        represented_chr=tuple(str(x) for x in _list(row.get("represented_chr") or row.get("chr_ids")) if isinstance(x, str)),
        voices=_voice_rows(row.get("voices")),
        active_arc=tuple(str(x) for x in _list(row.get("active_arc") or row.get("arc_ids")) if isinstance(x, str)),
        manifested_presence=tuple(str(x) for x in _list(row.get("manifested_presence")) if isinstance(x, str)),
    )


def _clips_from_plan(plan: dict[str, Any]) -> tuple[list[Clip], list[Finding]]:
    rows = plan.get("clips")
    if not isinstance(rows, list): return [], [Finding("clip_rows_missing", "", "video_prompt_plan.clips must be a list")]
    clips: list[Clip] = []; findings: list[Finding] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            findings.append(Finding("clip_row_invalid", str(index), "clip entry must be an object")); continue
        clip = _clip_from_row(row); clips.append(clip)
        if not clip.timeline:
            findings.append(Finding("clip_timeline_missing", clip.clip_id or str(index),
                                    "agent-authored clip plan must carry a structured primary timeline for validation"))
        if clip.extension is not None and clip.extension.required and not clip.extension.timeline:
            findings.append(Finding("extension_timeline_missing", clip.clip_id or str(index),
                                    "agent-authored extension must carry its structured local timeline"))
    return clips, findings


def _ids_from_value(value: Any):
    if isinstance(value, str):
        for _, _, cid in canon.find_cids(value): yield cid
    elif isinstance(value, dict):
        for item in value.values(): yield from _ids_from_value(item)
    elif isinstance(value, (list, tuple)):
        for item in value: yield from _ids_from_value(item)


def _authored_dialogue(store: Store, frames: list[Node]) -> dict[str, str]:
    ids: list[str] = []
    for frame in frames:
        for key in ("dialogue", "dialogue_ids"):
            for cid in _ids_from_value((frame.fields or {}).get(key)):
                if cid.startswith(("dlg_", "dlgx_")) and cid not in ids: ids.append(cid)
    out: dict[str, str] = {}
    for cid in ids:
        node = store.node(cid)
        if node is None: continue
        fields = node.fields or {}
        out[cid] = str(fields.get("line") or fields.get("text") or fields.get("dialogue") or "")
    return out


def _clip_dialogue_entries(clip: Clip, *, extension: bool = False) -> tuple[TimelineEntry, ...]:
    """Structured dialogue owned by one provider invocation of one clip."""
    timeline = clip.extension.timeline if extension and clip.extension is not None else clip.timeline
    return tuple(entry for entry in timeline if entry.kind == "dialogue" or entry.dialogue_id)


def _normal_prompt_text(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def _dialogue_leak_findings(
    clips: list[Clip],
    clip: Clip,
    prompt: str,
    *,
    extension: bool = False,
) -> list[Finding]:
    """Reject sibling-clip speech in one clip's provider-facing prompt.

    ``video_prompt_plan`` is allowed to be container-wide. ``video_prompt`` and
    ``video_extension_prompts`` are not: each provider invocation may contain
    only the speech owned by that clip invocation's structured timeline. The
    agent occasionally pasted one scene-wide prose block onto every opener;
    package compilation then faithfully handed every clip the same dialogue.

    We compare both canonical dialogue ids and exact authored text. Exact text
    is ignored when this clip owns the same words itself, so repeated short
    lines such as "No." in separate clips do not create a false sibling leak.
    """
    body = _normal_prompt_text(prompt)
    if not body:
        return []
    own_entries = _clip_dialogue_entries(clip, extension=extension)
    own_ids = {str(entry.dialogue_id or "").strip() for entry in own_entries if entry.dialogue_id}
    own_text = {_normal_prompt_text(entry.text) for entry in own_entries if str(entry.text or "").strip()}
    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for sibling in clips:
        if sibling.clip_id == clip.clip_id:
            continue
        sibling_entries = (
            *_clip_dialogue_entries(sibling, extension=False),
            *_clip_dialogue_entries(sibling, extension=True),
        )
        for entry in sibling_entries:
            dialogue_id = str(entry.dialogue_id or "").strip()
            text = _normal_prompt_text(entry.text)
            leaked_id = bool(dialogue_id and dialogue_id not in own_ids and dialogue_id.casefold() in body)
            leaked_text = bool(text and text not in own_text and text in body)
            if not (leaked_id or leaked_text):
                continue
            key = (dialogue_id, text)
            if key in seen:
                continue
            seen.add(key)
            label = dialogue_id or str(entry.text or "").strip()[:80]
            invocation = "extension prompt" if extension else "primary prompt"
            findings.append(Finding(
                "clip_prompt_dialogue_leak",
                clip.clip_id,
                f"{invocation} contains dialogue owned by sibling {sibling.clip_id}: {label}",
            ))
    return findings


def _owned_prompt_findings(clip: Clip, prompt: str, *, extension: bool = False) -> list[Finding]:
    """Require each invocation prompt to carry its own structured spoken lines."""
    body = _normal_prompt_text(prompt)
    findings: list[Finding] = []
    for entry in _clip_dialogue_entries(clip, extension=extension):
        text = _normal_prompt_text(entry.text)
        dialogue_id = str(entry.dialogue_id or "").strip()
        if text and text in body:
            continue
        if dialogue_id and dialogue_id.casefold() in body:
            continue
        invocation = "extension prompt" if extension else "primary prompt"
        findings.append(Finding(
            "clip_prompt_dialogue_missing",
            clip.clip_id,
            f"{invocation} omits timeline-owned dialogue {dialogue_id or str(entry.text or '').strip()[:80]}",
        ))
    return findings


def _prompt_field_findings(store: Store, clips: list[Clip]) -> list[Finding]:
    findings: list[Finding] = []
    for clip in clips:
        if not clip.frame_ids: continue
        opener = _video_node(store, clip.frame_ids[0])
        if opener is None:
            findings.append(Finding("clip_opener_video_missing", clip.clip_id, f"video_{clip.frame_ids[0]} does not exist")); continue
        fields = opener.fields or {}
        primary = fields.get(VIDEO_PROMPT_FIELD)
        if not isinstance(primary, str) or not str(primary).strip():
            findings.append(Finding("primary_prompt_missing", clip.clip_id, "clip opener has no agent-authored video_prompt"))
        else:
            findings.extend(_owned_prompt_findings(clip, primary))
            findings.extend(_dialogue_leak_findings(clips, clip, primary))
        extensions = fields.get(VIDEO_EXTENSION_FIELD)
        if extensions is None: extensions = []
        if not isinstance(extensions, list):
            findings.append(Finding("extension_prompts_invalid", clip.clip_id, "video_extension_prompts must be a list"))
        elif clip.extension is not None and clip.extension.required and len(extensions) != 1:
            findings.append(Finding("extension_prompt_count", clip.clip_id,
                                    f"agent plan requires one extension and opener carries {len(extensions)}"))
        elif (clip.extension is None or not clip.extension.required) and extensions:
            findings.append(Finding("unexpected_extension_prompt", clip.clip_id,
                                    "opener carries an extension prompt but the authored plan declares none"))
        elif clip.extension is not None and clip.extension.required and len(extensions) == 1:
            extension_prompt = str(extensions[0] or "")
            findings.extend(_owned_prompt_findings(clip, extension_prompt, extension=True))
            findings.extend(_dialogue_leak_findings(clips, clip, extension_prompt, extension=True))
        for covered in clip.frame_ids[1:]:
            node = _video_node(store, covered)
            if node is not None and (node.fields or {}).get(VIDEO_PROMPT_FIELD):
                findings.append(Finding("covered_frame_has_prompt", clip.clip_id,
                                        f"{covered} is owned by this clip and also carries a second video_prompt"))
    return findings


def validate_agent_clip_plan(
    store: Store,
    container_id: str,
    *,
    plan: dict[str, Any] | None = None,
    frames: list[Node] | None = None,
    intake_findings: list[Finding] | None = None,
) -> list[Finding]:
    """Validate a plan, reusing caller-provided intake/frame reads when supplied."""
    current_frames = frames if frames is not None else frames_for_container(store, container_id)
    findings = list(intake_findings or [])
    current_plan = plan
    if current_plan is None:
        current_plan, intake = agent_clip_plan(store, container_id, frames=current_frames)
        findings.extend(intake)
    if current_plan is None: return findings
    if current_plan.get("format") != "storyatom.clip_plan.v1":
        findings.append(Finding("clip_plan_format", container_id,
                                f"expected storyatom.clip_plan.v1, got {current_plan.get('format')!r}"))
    clips, parse_findings = _clips_from_plan(current_plan); findings.extend(parse_findings)
    authored = _authored_dialogue(store, current_frames)
    findings.extend(validate_plan(clips, [frame.cid for frame in current_frames],
                                  authored_dialogue=authored if authored else None))
    findings.extend(_prompt_field_findings(store, clips))
    count = current_plan.get("clip_count")
    if isinstance(count, int) and count != len(clips):
        findings.append(Finding("clip_count_mismatch", container_id,
                                f"clip_count says {count} and clips contains {len(clips)}"))
    return findings


def clip_for_frame(store: Store, container_id: str, frame_id: str) -> Clip | None:
    frames = frames_for_container(store, container_id)
    plan, findings = agent_clip_plan(store, container_id, frames=frames)
    if plan is None or findings: return None
    clips, _ = _clips_from_plan(plan)
    return next((clip for clip in clips if frame_id in clip.frame_ids), None)


def _containers_with_frames(store: Store) -> list[str]:
    found: set[str] = set()
    for node in store.nodes(prefix="frame_"):
        fields = node.fields or {}; declared = fields.get("container_id")
        if isinstance(declared, str) and declared: found.add(declared); continue
        body = node.cid[len("frame_"):]
        if "_" in body: found.add(body.rsplit("_", 1)[0])
    return sorted(found)


def attach_container_clip_prompts(
    store: Store, *, run: str = "package", author: str = "package_agent",
    seconds_per_frame: float = SECONDS_PER_FRAME, containers: list[str] | None = None,
) -> dict[str, Any]:
    del run, author, seconds_per_frame
    names = containers if containers is not None else _containers_with_frames(store)
    by_container: dict[str, Any] = {}; all_findings: list[dict[str, str]] = []
    for container_id in names:
        frames = frames_for_container(store, container_id)
        plan, intake = agent_clip_plan(store, container_id, frames=frames)
        findings = intake if plan is None else validate_agent_clip_plan(
            store, container_id, plan=plan, frames=frames, intake_findings=intake
        )
        rows = [{"kind": f.kind, "where": f.where, "detail": f.detail} for f in findings]
        by_container[container_id] = {"plan_present": plan is not None, "findings": rows}
        all_findings.extend(rows)
    return {"format": "storyatom.video_prompt_validation.v1", "containers": len(by_container),
            "by_container": by_container, "findings": all_findings}
