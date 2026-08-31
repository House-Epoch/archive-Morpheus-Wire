"""Pack Story Atom frames into Grok Imagine 1.5 video clip nodes.

Division of labour
------------------
* **Story Atom (wave 9)** authors motion, continuous *camera* groups, dlg ids,
  and may leave a machine-readable ``video_prompt`` on ``video_`` leaves.
* **Morpheus Wire** owns the **ship unit**: one ``VideoClipNode`` = one Grok
  Imagine 1.5 R2V call (duration clamped 1–10s), with:
  - ordered ``segments`` (frame ↔ time window ↔ dialogue)
  - self-tagged ``reference_artifact_ids`` (cast age/state + location)
  - ``video_prompt`` in the timed prose format the model is sent

Continuous pack rule (MW ship layer)
------------------------------------
Frames may merge into one clip when, in delivery order:

1. they are **continuous** (same beat / same location+sublocation, no hard cut
   signal), and
2. sum of segment durations would stay **≤ MAX_CLIP_SECONDS** (10.0).

Otherwise start a new clip. A 18s dance sequence is **two or more** clips,
not one prompt.

Default segment length matches SA ``SECONDS_PER_FRAME`` (2.0s) when the
timeline does not carry an explicit duration.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from pipeline.graph.v5.models import (
    EntityStateBinding,
    FrameNode,
    NarrativeGraphV5,
    TimelineFrameSelection,
    VideoClipNode,
    VideoClipSegment,
)

# Grok Imagine video 1.5 (reference-to-video): 1–10 seconds.
MIN_CLIP_SECONDS = 1.0
MAX_CLIP_SECONDS = 10.0
# Align with Story Atom package.video_prompt.SECONDS_PER_FRAME.
DEFAULT_SEGMENT_SECONDS = 2.0


@dataclass(frozen=True, slots=True)
class FrameTiming:
    frame: FrameNode
    duration_seconds: float
    beat_id: str
    continuous_with_prev: bool


def clamp_clip_duration(seconds: float) -> float:
    """Provider clamp for Grok Imagine 1.5 (float seconds on the graph node)."""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        value = DEFAULT_SEGMENT_SECONDS
    if value < MIN_CLIP_SECONDS:
        return MIN_CLIP_SECONDS
    if value > MAX_CLIP_SECONDS:
        return MAX_CLIP_SECONDS
    return value


def video_request_duration_seconds(seconds: float | int | None) -> int:
    """Integer seconds for the Grok Imagine 1.5 video API ``duration`` field.

    Uses the planned clip length (``VideoClipNode.duration_seconds`` /
    pack plan sum of segment windows). Ceils fractional seconds so timed
    prompt windows are never longer than the request, then clamps 1–10.
    """
    import math

    try:
        value = float(seconds) if seconds is not None else DEFAULT_SEGMENT_SECONDS
    except (TypeError, ValueError):
        value = DEFAULT_SEGMENT_SECONDS
    if value <= 0:
        value = DEFAULT_SEGMENT_SECONDS
    # Cover the last segment end (e.g. 7.2s plan must not become 7).
    whole = int(math.ceil(value - 1e-9))
    if whole < int(MIN_CLIP_SECONDS):
        return int(MIN_CLIP_SECONDS)
    if whole > int(MAX_CLIP_SECONDS):
        return int(MAX_CLIP_SECONDS)
    return whole


def format_time_range(t0: float, t1: float) -> str:
    """``0.00–2.00s`` style stamp (en-dash)."""
    return f"{t0:.2f}–{t1:.2f}s"


def dialogue_for_frame(graph: NarrativeGraphV5, frame: FrameNode) -> tuple[str, list[str]]:
    """Join spoken lines for a frame in id order; return (text, dialogue_ids)."""
    by_id = {item.dialogue_id: item for item in graph.dialogue}
    lines: list[str] = []
    ids: list[str] = []
    for dialogue_id in frame.dialogue_ids or []:
        row = by_id.get(dialogue_id)
        if row is None:
            continue
        text = str(row.text or "").strip()
        if not text:
            continue
        ids.append(dialogue_id)
        speaker = str(getattr(row, "speaker_name", "") or "").strip()
        if not speaker:
            speaker = next(
                (
                    str(c.name or "").strip()
                    for c in graph.cast
                    if c.cast_id == row.speaker_id and c.name
                ),
                "",
            )
        if speaker:
            lines.append(f'{speaker}: "{text}"')
        else:
            lines.append(f'"{text}"')
    return (" ".join(lines), ids)


def segment_motion_prose(frame: FrameNode, *, cast_names: dict[str, str] | None = None) -> str:
    """Build one-window motion prose from the frame node (no time stamp).

    Fallback when no Story Atom wave-9 beat is available. Prefer
    :func:`segment_motion_from_sa` for event + motion granularity.
    """
    cast_names = cast_names or {}
    parts: list[str] = []
    shot = str(frame.image_prompt or "").strip()
    if shot:
        parts.append(shot.rstrip("."))
    cam = frame.authored_camera
    cam_bits = [
        bit
        for bit in (
            str(cam.angle or "").strip(),
            str(cam.focus or "").strip(),
            str(cam.focal_length or "").strip(),
        )
        if bit
    ]
    if cam_bits:
        parts.append("Camera: " + "; ".join(cam_bits))
    tod = str(frame.time_of_day_note or "").strip()
    if tod:
        parts.append(f"Time of day: {tod}")
    atm = str(frame.atmosphere or "").strip()
    if atm:
        parts.append(atm)
    for block in frame.cast_blocking or []:
        name = cast_names.get(block.cast_id, block.cast_id)
        action = str(block.action or "").strip()
        pose = str(block.pose or "").strip()
        detail = "; ".join(bit for bit in (action, pose) if bit)
        if detail:
            parts.append(f"{name}: {detail}")
    return ". ".join(parts).strip()


def segment_motion_from_sa(
    frame: FrameNode,
    sa_beat: Any | None,
    *,
    cast_names: dict[str, str] | None = None,
) -> str:
    """Prefer SA event + motion; fall back to frame still prose."""
    if sa_beat is None:
        return segment_motion_prose(frame, cast_names=cast_names)
    from pipeline.storyatom.sa_video_prompt import granular_motion_windows

    windows = granular_motion_windows(sa_beat, clip_t0=0.0)
    if not windows:
        return segment_motion_prose(frame, cast_names=cast_names)
    # Single-window body (multi-window handled in _build_clip_node).
    if len(windows) == 1:
        body = windows[0][2]
        if body:
            return body
    # Join phase bodies without nested stamps (outer assembler stamps).
    joined = " | ".join(w[2] for w in windows if w[2])
    return joined or segment_motion_prose(frame, cast_names=cast_names)


def assemble_timed_video_prompt(segments: Sequence[VideoClipSegment]) -> str:
    """As-sent Grok body: one timed paragraph per segment, dialogue in place.

    Example::

        0.00–2.00s: Medium shot at the fountain. Subject adjusts earphones. Dialogue: Lila: "Hold."
        2.00–4.00s: Subject turns 180 degrees and begins a slow hip sway.
    """
    lines: list[str] = []
    for seg in segments:
        stamp = format_time_range(seg.t_start, seg.t_end)
        body = str(seg.motion_prompt or "").strip()
        dialogue = str(seg.dialogue_text or "").strip()
        if dialogue:
            # Keep dialogue inside the window prose (lip-sync / native audio).
            if body:
                body = f"{body.rstrip('.')} Dialogue: {dialogue}"
            else:
                body = f"Dialogue: {dialogue}"
        if not body:
            body = f"Continue action for frame {seg.frame_id}."
        lines.append(f"{stamp}: {body}")
    return "\n".join(lines).strip()


def _timeline_durations(graph: NarrativeGraphV5, frame_ids: Sequence[str]) -> dict[str, float]:
    """Map frame_id → duration from beat timeline selections when present."""
    out: dict[str, float] = {}
    for beat in graph.beats:
        for sel in beat.timeline_slot.frames or []:
            if not isinstance(sel, TimelineFrameSelection):
                continue
            fid = str(sel.frame_id or "")
            if not fid:
                continue
            try:
                dur = float(sel.duration_seconds)
            except (TypeError, ValueError):
                continue
            if dur > 0:
                out[fid] = dur
    for fid in frame_ids:
        out.setdefault(fid, DEFAULT_SEGMENT_SECONDS)
    return out


def _frame_continuity_key(frame: FrameNode) -> tuple[str, str, str, str]:
    """Same key ⇒ eligible to stay in one continuous pack (before time budget)."""
    cam = frame.authored_camera
    # Prefer camera identity when present; fall back to place.
    angle = str(getattr(cam, "angle", "") or "").strip().lower()
    facing = str(getattr(cam, "facing_direction", "") or "").strip().lower()
    place = str(frame.sublocation_id or frame.location_id or "").strip()
    beat = str(frame.beat_id or "").strip()
    return (beat, place, angle, facing)


def _is_continuous(prev: FrameNode | None, cur: FrameNode) -> bool:
    if prev is None:
        return False
    # Frame continuity is never inferred from camera/place adjacency or a
    # video-prompt flag. Story Atom's explicit position.reuse edge is the sole
    # authority for passing a still chain into video planning.
    reuse_of = str(getattr(cur, "reuse_of_frame_id", "") or "").strip()
    same = int(getattr(cur, "reuse_same", 0) or 0)
    difference = str(getattr(cur, "reuse_difference", "") or "").strip()
    if not reuse_of or same < 75 or not difference:
        return False
    return reuse_of in {
        str(getattr(prev, "frame_id", "") or "").strip(),
        str(getattr(prev, "source_frame_id", "") or "").strip(),
    }


def _cast_states_for_frame(frame: FrameNode) -> list[EntityStateBinding]:
    if frame.bound_states:
        return list(frame.bound_states)
    out: list[EntityStateBinding] = []
    for block in frame.cast_blocking or []:
        out.append(
            EntityStateBinding(
                entity_id=block.cast_id,
                state_id=str(block.state_id or "") or "state",
                age_id=str(block.age_id or ""),
            )
        )
    return out


def collect_clip_reference_ids(
    graph: NarrativeGraphV5,
    frame_ids: Sequence[str],
) -> list[str]:
    """Union of reference artifacts for frames in the clip (≤ provider pack later)."""
    by_id = {f.frame_id: f for f in graph.frames}
    refs: list[str] = []
    seen: set[str] = set()

    def _add(path: str) -> None:
        text = str(path or "").strip().replace("\\", "/")
        if text and text not in seen:
            seen.add(text)
            refs.append(text)

    for fid in frame_ids:
        frame = by_id.get(fid)
        if frame is None:
            continue
        for path in frame.reference_artifact_ids or []:
            _add(str(path))
        for block in frame.cast_blocking or []:
            cast = next((c for c in graph.cast if c.cast_id == block.cast_id), None)
            if cast is None:
                continue
            # Prefer age/state plates stamped on ages then flat states.
            for age in graph.ages:
                if age.cast_id != block.cast_id:
                    continue
                if block.age_id and age.source_age_id not in {
                    block.age_id,
                    age.age_id,
                }:
                    # Allow loose match when age_id is empty.
                    if str(block.age_id) and str(block.age_id) not in {
                        age.source_age_id,
                        age.age_id,
                    }:
                        continue
                for path in age.reference_artifact_ids or []:
                    _add(str(path))
                for state in age.states or []:
                    if block.state_id and state.state_id != block.state_id:
                        continue
                    for path in state.reference_artifact_ids or []:
                        _add(str(path))
            for state in cast.states or []:
                if block.state_id and state.state_id != block.state_id:
                    continue
                for path in state.reference_artifact_ids or []:
                    _add(str(path))
        # Location / sublocation grids
        loc_id = frame.sublocation_id or frame.location_id
        for loc in (*graph.sublocations, *graph.locations):
            if loc.location_id != loc_id:
                continue
            for path in loc.spatial.grid_artifact_ids or []:
                _add(str(path))
            # Only a root LocationNode carries a base identity plate; a
            # SubLocationNode has no such field and raises on attribute access.
            # This never fired while frames carried no sublocation_id, so the
            # loop only ever matched root locations.
            base_identity = str(getattr(loc, "uploaded_base_identity", "") or "")
            if base_identity:
                _add(base_identity)
    return refs


def _sa_beat_for_frame(
    frame: FrameNode,
    sa_beats: dict[str, Any] | None,
) -> Any | None:
    if not sa_beats:
        return None
    from pipeline.storyatom.sa_video_prompt import resolve_sa_frame_id

    return resolve_sa_frame_id(
        mw_frame_id=frame.frame_id,
        source_frame_id=str(frame.source_frame_id or ""),
        source_event_id=str(frame.source_event_id or ""),
        sa_index=sa_beats,
    )


def pack_frames_into_clips(
    graph: NarrativeGraphV5,
    *,
    frame_ids: Sequence[str] | None = None,
    max_clip_seconds: float = MAX_CLIP_SECONDS,
    default_segment_seconds: float = DEFAULT_SEGMENT_SECONDS,
    sa_docs: Sequence[Any] | None = None,
    sa_beats: dict[str, Any] | None = None,
    granular_phases: bool = True,
) -> list[VideoClipNode]:
    """Pack ordered frames into Grok-sized ``VideoClipNode`` rows.

    When ``frame_ids`` is omitted, uses story order of all graph frames.

    ``sa_docs`` / ``sa_beats`` (wave-9 parse) deepen the handoff:
    - segment prose prefers SA **event** + **motion** (and phase sub-stamps)
    - frame durations prefer SA ``clip_s`` when timeline has no override
    - continuous packs prefer SA continuous group membership when known
    - each clip stores the covering SA brief on ``source_sa_video_prompt``
    """
    from pipeline.storyatom.sa_video_prompt import (
        index_beats_by_frame,
        index_groups_by_frame,
    )

    docs = list(sa_docs or ())
    beats_index: dict[str, Any] = dict(sa_beats or {})
    if docs and not beats_index:
        beats_index = index_beats_by_frame(docs)
    sa_groups = index_groups_by_frame(docs) if docs else {}

    by_id = {f.frame_id: f for f in graph.frames}
    if frame_ids is None:
        # Story order: scenes ordinal then frames as stored.
        scene_ord = {s.scene_id: s.ordinal for s in graph.scenes}
        ordered = sorted(
            graph.frames,
            key=lambda f: (
                scene_ord.get(f.scene_id, 10**9),
                f.beat_id,
                f.source_ordinal or 0,
                f.frame_id,
            ),
        )
        ordered_ids = [f.frame_id for f in ordered]
    else:
        ordered_ids = [fid for fid in frame_ids if fid in by_id]

    durations = _timeline_durations(graph, ordered_ids)
    for fid in ordered_ids:
        frame = by_id[fid]
        sa_beat = _sa_beat_for_frame(frame, beats_index)
        if sa_beat is not None:
            try:
                sa_dur = float(sa_beat.duration_seconds or 0)
            except (TypeError, ValueError, AttributeError):
                sa_dur = 0.0
            if sa_dur > 0 and (
                fid not in durations
                or abs(durations[fid] - default_segment_seconds) < 1e-9
            ):
                # Prefer SA clip_s when timeline left the default.
                durations[fid] = sa_dur
        if fid not in durations or durations[fid] <= 0:
            durations[fid] = default_segment_seconds

    cast_names = {c.cast_id: (c.name or c.cast_id) for c in graph.cast}
    clips: list[VideoClipNode] = []
    pack: list[str] = []
    pack_duration = 0.0
    prev_frame: FrameNode | None = None
    prev_sa_group_id: tuple[str, int] | None = None

    def _sa_group_key(frame: FrameNode) -> tuple[str, int] | None:
        beat = _sa_beat_for_frame(frame, beats_index)
        if beat is None:
            return None
        # Prefer group from index keyed by SA frame id
        for key in (beat.frame_id, frame.source_frame_id, frame.frame_id):
            g = sa_groups.get(str(key or ""))
            if g is not None:
                return (str(getattr(g, "group_id", "")), id(g))
        return None

    def _flush() -> None:
        nonlocal pack, pack_duration, prev_frame, prev_sa_group_id
        if not pack:
            return
        clips.append(
            _build_clip_node(
                graph,
                pack,
                durations=durations,
                cast_names=cast_names,
                sa_beats=beats_index,
                sa_docs=docs,
                granular_phases=granular_phases,
            )
        )
        pack = []
        pack_duration = 0.0
        prev_frame = None
        prev_sa_group_id = None

    for fid in ordered_ids:
        frame = by_id[fid]
        seg_dur = float(durations.get(fid, default_segment_seconds))
        # Cap single frame to max clip (never ask Grok for >10s on one segment).
        if seg_dur > max_clip_seconds:
            seg_dur = max_clip_seconds
            durations[fid] = seg_dur

        sa_key = _sa_group_key(frame)
        # Video is deliberately one clip per authored frame. Any visual
        # continuity is handled upstream by that frame's position.reuse input
        # still; video groups/continuous_with_prev never merge clips or create
        # video-to-video chaining.
        continuous = False

        would_exceed = pack_duration + seg_dur > max_clip_seconds + 1e-9
        if pack and (not continuous or would_exceed):
            _flush()
            continuous = False
        pack.append(fid)
        pack_duration += seg_dur
        prev_frame = frame
        prev_sa_group_id = sa_key
    _flush()
    return clips


def _build_clip_node(
    graph: NarrativeGraphV5,
    frame_ids: Sequence[str],
    *,
    durations: dict[str, float],
    cast_names: dict[str, str],
    sa_beats: dict[str, Any] | None = None,
    sa_docs: Sequence[Any] | None = None,
    granular_phases: bool = True,
) -> VideoClipNode:
    from pipeline.storyatom.sa_video_prompt import (
        granular_motion_windows,
        sa_raw_for_frames,
    )

    by_id = {f.frame_id: f for f in graph.frames}
    segments: list[VideoClipSegment] = []
    t = 0.0
    all_cast_states: list[EntityStateBinding] = []
    seen_bind: set[tuple[str, str, str]] = set()
    sa_source_ids: list[str] = []

    for fid in frame_ids:
        frame = by_id[fid]
        dur = float(durations.get(fid, DEFAULT_SEGMENT_SECONDS))
        dialogue_text, dialogue_ids = dialogue_for_frame(graph, frame)
        cast_states = _cast_states_for_frame(frame)
        for binding in cast_states:
            key = (binding.entity_id, binding.age_id, binding.state_id)
            if key not in seen_bind:
                seen_bind.add(key)
                all_cast_states.append(binding)

        sa_beat = _sa_beat_for_frame(frame, sa_beats)
        if sa_beat is not None and getattr(sa_beat, "frame_id", None):
            sa_source_ids.append(str(sa_beat.frame_id))

        # Granular phase sub-stamps when SA authored phases for this frame.
        windows: list[tuple[float, float, str]] = []
        if sa_beat is not None and granular_phases:
            windows = granular_motion_windows(sa_beat, clip_t0=t)
            # Only subdivide when phases produced >1 window; else one stamp.
            if len(windows) <= 1:
                windows = []
        if windows:
            for i, (w0, w1, body) in enumerate(windows):
                seg_dialogue = dialogue_text if i == 0 else ""
                seg_dlg_ids = dialogue_ids if i == 0 else []
                segments.append(
                    VideoClipSegment(
                        frame_id=fid,
                        t_start=round(w0, 2),
                        t_end=round(w1, 2),
                        duration_seconds=round(max(0.0, w1 - w0), 2),
                        motion_prompt=body,
                        dialogue_text=seg_dialogue,
                        dialogue_ids=list(seg_dlg_ids),
                        cast_states=cast_states,
                        location_id=str(frame.location_id or ""),
                        sublocation_id=str(frame.sublocation_id or ""),
                    )
                )
            t = windows[-1][1]
        else:
            t0, t1 = t, t + dur
            motion = segment_motion_from_sa(
                frame, sa_beat, cast_names=cast_names
            )
            segments.append(
                VideoClipSegment(
                    frame_id=fid,
                    t_start=round(t0, 2),
                    t_end=round(t1, 2),
                    duration_seconds=round(dur, 2),
                    motion_prompt=motion,
                    dialogue_text=dialogue_text,
                    dialogue_ids=dialogue_ids,
                    cast_states=cast_states,
                    location_id=str(frame.location_id or ""),
                    sublocation_id=str(frame.sublocation_id or ""),
                )
            )
            t = t1

    total = clamp_clip_duration(t if t > 0 else DEFAULT_SEGMENT_SECONDS)
    # If sum slightly under clamp floor for a single short frame, keep arithmetic.
    if t >= MIN_CLIP_SECONDS:
        total = min(MAX_CLIP_SECONDS, round(t, 2))
    hero = frame_ids[0]
    first = by_id[hero]
    prompt = assemble_timed_video_prompt(segments)
    refs = collect_clip_reference_ids(graph, frame_ids)
    clip_id = f"clip_{hero}" if len(frame_ids) == 1 else f"clip_{hero}_x{len(frame_ids)}"
    source_sa = ""
    if sa_docs:
        source_sa = sa_raw_for_frames(sa_docs, sa_source_ids or frame_ids)
    return VideoClipNode(
        clip_id=clip_id,
        beat_id=str(first.beat_id or ""),
        scene_id=str(first.scene_id or ""),
        hero_frame_id=hero,
        frame_ids=list(frame_ids),
        segments=segments,
        duration_seconds=total,
        continuous_pack=len(frame_ids) > 1,
        reference_artifact_ids=refs,
        cast_states=all_cast_states,
        location_id=str(first.location_id or ""),
        sublocation_id=str(first.sublocation_id or ""),
        video_prompt=prompt,
        source_sa_video_prompt=source_sa,
        status="pending",
    )


def apply_clips_to_graph(
    graph: NarrativeGraphV5,
    clips: Sequence[VideoClipNode] | None = None,
) -> NarrativeGraphV5:
    """Return a copy of ``graph`` with ``video_clips`` replaced by the pack plan."""
    planned = list(clips) if clips is not None else pack_frames_into_clips(graph)
    return graph.model_copy(update={"video_clips": planned})


__all__ = [
    "DEFAULT_SEGMENT_SECONDS",
    "MAX_CLIP_SECONDS",
    "MIN_CLIP_SECONDS",
    "FrameTiming",
    "apply_clips_to_graph",
    "assemble_timed_video_prompt",
    "clamp_clip_duration",
    "collect_clip_reference_ids",
    "dialogue_for_frame",
    "format_time_range",
    "pack_frames_into_clips",
    "segment_motion_from_sa",
    "segment_motion_prose",
    "video_request_duration_seconds",
]
