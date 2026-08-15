"""Clip-local, dialogue-safe video prompts (wave 9).

After wave-8 media assemble, each picture has a ``video_`` leaf. Wave 9 reads
the complete scene container, every ordered picture and edge, movement/action
output, atmosphere, sound, cast, and dialogue. It then authors a distinct plan
for each picture:

* ``video_prompt`` — the initial image-to-video clip, locally timed from 0.00;
* ``video_extension_prompts`` — ordered, locally timed continuation clips; and
* ``video_prompt_plan`` — the machine-readable durations and handoff contract.

No generated clip exceeds ten seconds. Dialogue and action that need more time
continue in a new prompt grounded on the preceding clip's tail frame; they are
never hidden behind a scene-total timeline or a provider-unsupported duration.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from storyatom import canon
from storyatom.package.clip import (
    EXTENSION_MAX_SECONDS,
    EXTENSION_MIN_SECONDS,
    PRIMARY_MAX_SECONDS,
    PRIMARY_MIN_SECONDS,
    TAIL_VISIBILITY_WINDOW_S,
    Clip,
    ClipExtension,
    TimelineEntry,
    clip_plan_field,
    validate_plan,
)
from storyatom.store.db import Node, Store

__all__ = [
    "MAX_GROUP_SECONDS",
    "attach_container_clip_prompts",
    "build_container_clips",
    "render_clip_prompts",
    "SECONDS_PER_FRAME",
    "VIDEO_PROMPT_FIELD",
    "attach_container_video_prompts",
    "build_container_video_prompt_plans",
    "build_container_video_prompt",
    "build_frame_video_prompt_plan",
    "frames_for_container",
    "group_continuous_segments",
    "write_video_prompt",
]

VIDEO_PROMPT_FIELD = "video_prompt"
VIDEO_EXTENSION_PROMPTS_FIELD = "video_extension_prompts"
VIDEO_PROMPT_PLAN_FIELD = "video_prompt_plan"
PACKAGE_AGENT = "package_agent"
VIDEO_PROMPT_AGENT = "video_prompt_agent"
VIDEO_PROMPT_WAVE = "9"

# Default seconds of clip time mapped to each delivery-order step.
SECONDS_PER_FRAME = 2.0
# Largest continuous stitch window the agent may hold as one generation unit.
MAX_GROUP_SECONDS = 10.0

# A generated clip must have enough clock time for the words Story Atom places
# on it.  The old package writer applied ``SECONDS_PER_FRAME`` to every frame,
# including dialogue frames; a four-word line and a paragraph both received
# two seconds.  Morpheus then did exactly what the authored cut requested and
# the provider stopped speaking at the cut.  These values mirror the native
# video prompt timing policy: measured speech, punctuation/turn pauses, and a
# short lead-in before the first word. Dialogue beyond the provider's ten-second
# clip limit is split into authored continuation prompts; Whisper verifies which
# one is needed after each rendered segment.
_DIALOGUE_UNITS_PER_SECOND = 2.15
_DIALOGUE_SENTENCE_PAUSE_SECONDS = 0.55
_DIALOGUE_CLAUSE_PAUSE_SECONDS = 0.20
_DIALOGUE_TURN_PAUSE_SECONDS = 0.75
_DIALOGUE_LEAD_IN_SECONDS = 0.90
_DIALOGUE_MULTI_TURN_LEAD_IN_SECONDS = 1.35
_MAX_PRIMARY_CLIP_SECONDS = 10.0
_DIALOGUE_TOKEN_RE = re.compile(r"[A-Za-z0-9']+|[\u3400-\u9fff]")


def frames_for_container(store: Store, container_id: str) -> list[Node]:
    """Picture nodes under a wave-4 container, in delivery order."""
    base = getattr(store, "base", store)
    if container_id.startswith("scene_"):
        frames = [
            n
            for n in base.nodes(prefix="frame_")
            if n.cid.startswith(f"frame_{container_id}_")
            or _frame_belongs(n, container_id)
        ]
    elif container_id.startswith("page_"):
        panels = [
            n
            for n in base.nodes(prefix="panel_")
            if n.cid.startswith(f"panel_{container_id}_")
            or (n.fields or {}).get("page_id") == container_id
        ]
        frames = panels or [
            n
            for n in base.nodes(prefix="frame_")
            if n.cid.startswith(f"frame_{container_id}_")
        ]
    elif container_id.startswith("cut_"):
        frames = [
            n
            for n in base.nodes(prefix="frame_")
            if n.cid.startswith(f"frame_{container_id}_")
            or (n.fields or {}).get("of") == container_id
        ]
    else:
        frames = []

    def order_key(node: Node) -> tuple[int, str]:
        raw = (node.fields or {}).get("delivery_order")
        try:
            return (int(raw), node.cid)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return (10**9, node.cid)

    return sorted(frames, key=order_key)


def _frame_belongs(frame: Node, scene_id: str) -> bool:
    f = frame.fields or {}
    evt_id = f.get("evt_id") or f.get("of")
    return isinstance(evt_id, str) and scene_id in evt_id


# --------------------------------------------------------------------------- #
# Continuous grouping (≤ 10s per segment)
# --------------------------------------------------------------------------- #


@dataclass
class FrameBeat:
    """One picture's package snapshot for grouping + prompt assembly."""

    index: int
    frame: Node
    t0: float
    t1: float
    clip_s: float
    order: int
    loc: str
    cond: str
    place_id: str
    camera_key: str  # shot|angle|view — identity of the camera setup
    transition: str  # open | hold | cut | move (into this beat from previous)
    continuous_with_prev: bool  # True ≈ same continuous camera shot
    dlg_ids: list[str]
    video: dict[str, Any]
    sound_leaf: dict[str, Any]
    image: dict[str, Any]


@dataclass
class ContinuousGroup:
    """One stitchable window: one or more continuous beats, duration ≤ max."""

    group_id: int
    beats: list[FrameBeat] = field(default_factory=list)

    @property
    def t0(self) -> float:
        return self.beats[0].t0 if self.beats else 0.0

    @property
    def t1(self) -> float:
        return self.beats[-1].t1 if self.beats else 0.0

    @property
    def duration_s(self) -> float:
        return max(0.0, self.t1 - self.t0)

    @property
    def frame_ids(self) -> list[str]:
        return [b.frame.cid for b in self.beats]

    @property
    def continuous(self) -> bool:
        return len(self.beats) > 1


@dataclass(frozen=True)
class DialogueCue:
    """One authored line on the frame's full (pre-split) local timeline."""

    start: float
    end: float
    text: str


@dataclass(frozen=True)
class FrameVideoPromptPlan:
    """Primary + continuation prompts for exactly one picture."""

    container_id: str
    frame_id: str
    total_duration_s: float
    clip_durations: tuple[float, ...]
    primary_prompt: str
    extension_prompts: tuple[str, ...]

    def as_field(self) -> dict[str, Any]:
        return {
            "format": "storyatom.video_prompt_plan.v2",
            "container_id": self.container_id,
            "frame_id": self.frame_id,
            "max_clip_s": _MAX_PRIMARY_CLIP_SECONDS,
            "total_duration_s": self.total_duration_s,
            "clip_count": len(self.clip_durations),
            "clips": [
                {
                    "index": index,
                    "duration_s": duration,
                    "source": "initial_frame" if index == 1 else "previous_clip_tail",
                }
                for index, duration in enumerate(self.clip_durations, start=1)
            ],
        }


def group_continuous_segments(
    beats: list[FrameBeat],
    *,
    max_group_seconds: float = MAX_GROUP_SECONDS,
) -> list[ContinuousGroup]:
    """Pack beats into continuous **camera-shot** groups, each ≤ max_group_seconds.

    A beat may join the open group only if:
    - it is the same continuous camera shot as the previous beat, and
    - adding its clip would not exceed the allowance.

    Shot changes (view / size / angle) force a new group even if time remains.
    """
    if not beats:
        return []
    groups: list[ContinuousGroup] = []
    current = ContinuousGroup(group_id=1, beats=[beats[0]])
    for beat in beats[1:]:
        can_continue = beat.continuous_with_prev
        would_fit = (current.duration_s + beat.clip_s) <= max_group_seconds + 1e-9
        if can_continue and would_fit:
            current.beats.append(beat)
        else:
            groups.append(current)
            current = ContinuousGroup(group_id=len(groups) + 1, beats=[beat])
    groups.append(current)
    for i, g in enumerate(groups, start=1):
        g.group_id = i
    return groups


def _camera_key(
    frame: Node,
    video: dict[str, Any],
    image: dict[str, Any],
) -> str:
    """Identity of the camera setup: shot | angle | view.

    Continuous means **same camera shot** (or compatible continuation), not
    merely same location. Empty fields are omitted so a missing angle does not
    invent a mismatch.
    """
    ff = frame.fields or {}
    cam = video.get("camera") if isinstance(video.get("camera"), dict) else {}
    shot = str(cam.get("shot") or ff.get("shot") or "").strip().lower()
    angle = str(cam.get("angle") or ff.get("angle") or "").strip().lower()
    view = str(
        cam.get("view") or ff.get("view") or video.get("view") or ""
    ).strip().lower()
    parts = [p for p in (shot, angle, view) if p]
    return "|".join(parts) if parts else ""


def _same_camera_shot(prev_key: str, key: str) -> bool:
    """True when keys describe the same (or continuable) camera setup."""
    if not prev_key or not key:
        return False
    if prev_key == key:
        return True
    # Compatible continuation: same view bearing, shot size may hold if angle matches
    prev_parts = prev_key.split("|")
    parts = key.split("|")
    # Prefer matching view (last token when present)
    prev_view = prev_parts[-1] if prev_parts else ""
    view = parts[-1] if parts else ""
    if prev_view and view and prev_view == view:
        # same view: allow only if shot matches when both set
        prev_shot = prev_parts[0] if len(prev_parts) >= 1 else ""
        shot = parts[0] if len(parts) >= 1 else ""
        if prev_shot and shot and prev_shot != shot:
            return False
        return True
    return False


def _collect_beats(
    store: Store,
    frames: list[Node],
    *,
    seconds_per_frame: float,
) -> list[FrameBeat]:
    from storyatom.package.media import package_picture

    beats: list[FrameBeat] = []
    prev_loc = ""
    prev_cond = ""
    prev_place_id = ""
    prev_camera = ""
    default_clip_s = float(seconds_per_frame)
    cursor = 0.0

    for index, frame in enumerate(frames):
        kind = "panel" if frame.cid.startswith("panel_") else "frame"
        pack = package_picture(store, frame, picture_kind=kind)
        media = pack.get("media") or {}
        video = (media.get("video") or {}).get("fields") or {}
        sound_leaf = (media.get("sound") or {}).get("fields") or {}
        image = (media.get("image") or {}).get("fields") or {}
        clip_s = _clip_seconds_for_dialogue(
            video,
            sound_leaf,
            default_seconds=default_clip_s,
        )
        t0 = cursor
        t1 = t0 + clip_s
        cursor = t1

        order = (frame.fields or {}).get("delivery_order")
        if order is None:
            order = index + 1
        try:
            order_i = int(order)
        except (TypeError, ValueError):
            order_i = index + 1

        dlg_ids = _dialogue_ids(video, sound_leaf, frame)
        loc = _location_token(video, image, frame)
        cond = _condition_token(image, video)
        place_id = _place_id(loc)
        cam_key = _camera_key(frame, video, image)

        if index == 0:
            transition = "open"
            continuous = False
        else:
            same_shot = _same_camera_shot(prev_camera, cam_key)
            if same_shot:
                # Same camera shot — continuous take; place/state may still change
                if place_id and prev_place_id and place_id != prev_place_id:
                    transition = "move"  # camera holds, subject/place shifts in shot
                elif cond and prev_cond and cond != prev_cond:
                    transition = "move"
                else:
                    transition = "hold"
                continuous = True
            else:
                # Camera shot changed → editorial cut, not continuous
                transition = "cut"
                continuous = False

        beats.append(
            FrameBeat(
                index=index,
                frame=frame,
                t0=t0,
                t1=t1,
                clip_s=clip_s,
                order=order_i,
                loc=loc,
                cond=cond,
                place_id=place_id,
                camera_key=cam_key,
                transition=transition,
                continuous_with_prev=continuous,
                dlg_ids=dlg_ids,
                video=video,
                sound_leaf=sound_leaf,
                image=image,
            )
        )
        prev_loc, prev_cond, prev_place_id = loc, cond, place_id
        prev_camera = cam_key

    return beats


def _dialogue_timeline(
    video: dict[str, Any],
    sound_leaf: dict[str, Any],
    *,
    default_seconds: float,
) -> tuple[list[DialogueCue], float]:
    """Place authored turns on one frame-local timeline without a 10s clamp."""
    lines = _dialogue_lines(video, sound_leaf)
    if not lines:
        duration = max(1.0, float(default_seconds or SECONDS_PER_FRAME))
        return [], min(_MAX_PRIMARY_CLIP_SECONDS, duration)

    cursor = (
        _DIALOGUE_MULTI_TURN_LEAD_IN_SECONDS
        if len(lines) > 1
        else _DIALOGUE_LEAD_IN_SECONDS
    )
    cues: list[DialogueCue] = []
    for index, line in enumerate(lines):
        units = max(len(_DIALOGUE_TOKEN_RE.findall(line)), 1)
        sentence_breaks = len(re.findall(r"[.!?]+", line))
        clause_breaks = len(re.findall(r"[,;:\u2014-]", line))
        spoken = units / _DIALOGUE_UNITS_PER_SECOND
        pauses = (
            sentence_breaks * _DIALOGUE_SENTENCE_PAUSE_SECONDS
            + clause_breaks * _DIALOGUE_CLAUSE_PAUSE_SECONDS
        )
        start = cursor
        end = start + spoken + pauses
        cues.append(DialogueCue(start=start, end=end, text=line))
        cursor = end
        if index < len(lines) - 1:
            cursor += _DIALOGUE_TURN_PAUSE_SECONDS
    return cues, max(float(default_seconds or SECONDS_PER_FRAME), float(math.ceil(cursor)))


def _clip_durations(total_seconds: float) -> tuple[float, ...]:
    """Split a frame's required time into ordered provider-safe clips."""
    remaining = max(1.0, float(total_seconds))
    durations: list[float] = []
    while remaining > 1e-9:
        duration = min(_MAX_PRIMARY_CLIP_SECONDS, remaining)
        durations.append(round(duration, 2))
        remaining = max(0.0, remaining - duration)
    return tuple(durations)


def _dialogue_cues_for_clip(
    cues: list[DialogueCue],
    *,
    clip_start: float,
    clip_end: float,
) -> list[tuple[float, float, str]]:
    """Slice dialogue at clip boundaries without repeating already scheduled words."""
    out: list[tuple[float, float, str]] = []
    for cue in cues:
        overlap_start = max(cue.start, clip_start)
        overlap_end = min(cue.end, clip_end)
        if overlap_end <= overlap_start:
            continue
        speaker, separator, utterance = cue.text.partition(":")
        body = utterance.strip() if separator else cue.text
        words = body.split()
        if not words:
            continue
        cue_duration = max(cue.end - cue.start, 1e-6)
        word_duration = cue_duration / len(words)
        assigned = [
            index
            for index in range(len(words))
            if clip_start
            <= cue.start + (index + 0.5) * word_duration
            < clip_end
        ]
        if not assigned:
            continue
        start_word = assigned[0]
        end_word = assigned[-1] + 1
        chunk = " ".join(words[start_word:end_word]).strip()
        if not chunk:
            continue
        rendered = f"{speaker.strip()}: {chunk}" if separator and speaker.strip() else chunk
        scheduled_start = max(cue.start + start_word * word_duration, clip_start)
        scheduled_end = min(cue.start + end_word * word_duration, clip_end)
        out.append((scheduled_start - clip_start, scheduled_end - clip_start, rendered))
    return out


def _json_line(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _frame_grounding_lines(
    beat: FrameBeat,
    *,
    beats: list[FrameBeat],
    container: Node | None,
) -> list[str]:
    """Full scene/frame context plus current-shot action and acting constraints."""
    frame_fields = dict(beat.frame.fields or {})
    lines = [
        f"scene_container={_json_line(dict((container.fields or {}) if container else {}))}",
        f"frame_fields={_json_line(frame_fields)}",
        f"camera_shot={beat.camera_key or '—'}",
        f"transition={beat.transition}",
        f"location={_one_line(beat.loc) or '—'}",
        f"condition={_one_line(beat.cond) or '—'}",
    ]
    # Delivery neighbours are continuity context, not extra shots to generate.
    lines.append("scene_order_context")
    for other in beats:
        relation = "current"
        if other.index < beat.index:
            relation = "before"
        elif other.index > beat.index:
            relation = "after"
        event = _one_line(other.video.get("event"))
        edges = other.video.get("edges") or (other.frame.fields or {}).get("edges") or []
        lines.append(
            f"  {relation} delivery={other.order} frame={other.frame.cid} "
            f"camera={other.camera_key or '—'} event={event or '—'} edges={_json_line(edges)}"
        )

    video = beat.video
    image = beat.image
    if video.get("evt_id"):
        lines.append(f"evt_id={video['evt_id']}")
    if video.get("event"):
        lines.append(f"event={_one_line(video['event'])}")
    if video.get("motion"):
        lines.append(f"motion={_one_line(video['motion'])}")
    movements = video.get("movements") or []
    if movements:
        lines.append("movement_action_grounding")
        for movement in movements:
            if isinstance(movement, dict):
                lines.extend(_format_mov_lines(movement, indent="  "))
            else:
                lines.append(f"  {_one_line(movement)}")
    for key in ("composition", "focus", "staging", "place"):
        if video.get(key):
            lines.append(f"{key}={_one_line(video[key])}")
    camera = video.get("camera") if isinstance(video.get("camera"), dict) else {}
    if camera:
        lines.append(f"camera={_json_line(camera)}")
    light = video.get("light") or image.get("light")
    weather = video.get("weather") or image.get("weather")
    if light:
        lines.append(f"light={_one_line(light)}")
    if weather:
        lines.append(f"weather={_one_line(weather)}")
    sound = video.get("sound") if isinstance(video.get("sound"), dict) else {}
    if not sound:
        sound = dict(beat.sound_leaf)
    else:
        sound = dict(sound)
    # Exact words belong only in this clip's dialogue_timeline. Carrying the
    # package's full line records in every extension prompt would ask the model
    # to repeat already-spoken dialogue even though the local schedule is split.
    sound.pop("dialogue", None)
    sound.pop("lines", None)
    speakers = sound.get("speakers")
    if isinstance(speakers, list):
        sound["speakers"] = [
            {key: value for key, value in speaker.items() if key != "lines"}
            if isinstance(speaker, dict)
            else speaker
            for speaker in speakers
        ]
    lines.append(f"sound_grounding={_json_line(sound)}")
    cast = video.get("cast") or image.get("cast") or []
    lines.append(f"cast_grounding={_json_line(cast)}")
    edges = video.get("edges") or frame_fields.get("edges") or []
    lines.append(f"frame_edges={_json_line(edges)}")
    return lines


def _render_clip_prompt(
    *,
    beat: FrameBeat,
    beats: list[FrameBeat],
    container_id: str,
    container: Node | None,
    clip_index: int,
    clip_durations: tuple[float, ...],
    cues: list[DialogueCue],
) -> str:
    duration = clip_durations[clip_index - 1]
    clip_start = sum(clip_durations[: clip_index - 1])
    clip_end = clip_start + duration
    dialogue = _dialogue_cues_for_clip(cues, clip_start=clip_start, clip_end=clip_end)
    dialogue_token = ",".join(beat.dlg_ids) if beat.dlg_ids else "—"
    source = "initial_frame" if clip_index == 1 else "previous_clip_tail"
    header = (
        f"video_prompt format=storyatom.video_prompt.v2 container={container_id} "
        f"frame={beat.frame.cid} delivery={beat.order} clip={clip_index}/{len(clip_durations)} "
        f"duration_s={duration:.2f} total_duration_s={sum(clip_durations):.2f} "
        f"clip_s={duration:.2f} max_clip_s={_MAX_PRIMARY_CLIP_SECONDS:.2f} source={source}"
    )
    lines = [
        header,
        f"t=0.00-{duration:.2f}s clip_s={duration:.2f} frame={beat.frame.cid} "
        f"delivery={beat.order} dlg={dialogue_token}",
        "generation_mode=image_to_video" if clip_index == 1 else "generation_mode=extend_video_from_tail",
        (
            "continuity_contract=animate the supplied Story Atom frame"
            if clip_index == 1
            else "continuity_contract=begin from the preceding clip tail; preserve identity, wardrobe, camera axis, light, weather, spatial edges, action momentum, and vocal performance"
        ),
        "scope_contract=generate only this frame/shot; scene-order rows are context and must not become extra cuts",
        "grounding_contract=prefer authored event, movement action, performance, and phases over generic motion; invent no dialogue, action, cast, prop, camera, or weather",
    ]
    lines.extend(_frame_grounding_lines(beat, beats=beats, container=container))

    # Convert anticipation/execution/aftermath into clip-local acting beats. The
    # underlying prose remains verbatim in movement_action_grounding above.
    phase_points = (0.0, duration * 0.25, duration * 0.75, duration)
    lines.append("action_timeline")
    phase_values: dict[str, list[str]] = {"anticipation": [], "execution": [], "aftermath": []}
    for movement in beat.video.get("movements") or []:
        phases = movement.get("phases") if isinstance(movement, dict) else None
        if not isinstance(phases, dict):
            continue
        for phase in phase_values:
            if phases.get(phase):
                phase_values[phase].append(_one_line(phases[phase]))
    for phase, start, end in zip(phase_values, phase_points, phase_points[1:]):
        detail = "; ".join(phase_values[phase])
        if detail:
            lines.append(f"  action_t={start:.2f}-{end:.2f}s phase={phase} detail={detail}")
    if not any(phase_values.values()):
        action = _one_line(beat.video.get("event") or beat.video.get("motion"))
        lines.append(f"  action_t=0.00-{duration:.2f}s detail={action or 'hold the authored pose and environment naturally'}")

    lines.append("dialogue_timeline")
    if dialogue:
        for start, end, text in dialogue:
            lines.append(f"  dialogue_t={start:.2f}-{end:.2f}s text={text}")
    else:
        lines.append("  dialogue=(none)")
    if clip_index < len(clip_durations):
        lines.append(
            f"tail_handoff=at {duration:.2f}s leave a stable, extendable final frame with unresolved authored dialogue/action continuing into clip {clip_index + 1}"
        )
    else:
        lines.append("tail_handoff=complete the authored dialogue/action and settle naturally; do not start a new event")
    return "\n".join(lines).strip() + "\n"


def build_container_video_prompt_plans(
    store: Store,
    container_id: str,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
) -> dict[str, FrameVideoPromptPlan]:
    """Author a distinct clip-local plan for every picture in one container."""
    base = getattr(store, "base", store)
    frames = frames_for_container(store, container_id)
    beats = _collect_beats(store, frames, seconds_per_frame=seconds_per_frame)
    container = base.node(container_id)
    plans: dict[str, FrameVideoPromptPlan] = {}
    for beat in beats:
        cues, total_duration = _dialogue_timeline(
            beat.video,
            beat.sound_leaf,
            default_seconds=seconds_per_frame,
        )
        durations = _clip_durations(total_duration)
        prompts = tuple(
            _render_clip_prompt(
                beat=beat,
                beats=beats,
                container_id=container_id,
                container=container,
                clip_index=index,
                clip_durations=durations,
                cues=cues,
            )
            for index in range(1, len(durations) + 1)
        )
        plans[beat.frame.cid] = FrameVideoPromptPlan(
            container_id=container_id,
            frame_id=beat.frame.cid,
            total_duration_s=round(sum(durations), 2),
            clip_durations=durations,
            primary_prompt=prompts[0],
            extension_prompts=prompts[1:],
        )
    return plans


def build_frame_video_prompt_plan(
    store: Store,
    container_id: str,
    frame_id: str,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
) -> FrameVideoPromptPlan | None:
    """Return one picture's primary/extension contract."""
    return build_container_video_prompt_plans(
        store,
        container_id,
        seconds_per_frame=seconds_per_frame,
    ).get(frame_id)


def _build_scene_video_prompt_audit(
    store: Store,
    container_id: str,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    max_group_seconds: float = MAX_GROUP_SECONDS,
) -> str:
    """Timestamped multi-shot video prompt with continuous ≤10s groups.

    Machine-readable::

        video_prompt container=scene_0003 frames=12 duration_s=24.00
          clip_s=2.00 max_group_s=10.00 groups=3

        group=1 continuous=true t=0.00-6.00s duration_s=6.00 frames=3
        frames=frame_a,frame_b,frame_c delivery=1-3
        dlg=dlg_1,dlg_2
        location=loc_…
        continuous_ok=true

          t=0.00-2.00s clip_s=2.00 frame=frame_a delivery=1 dlg=dlg_1
          …
          t=2.00-4.00s …
    """
    base = getattr(store, "base", store)
    frames = frames_for_container(store, container_id)
    if not frames:
        return (
            f"video_prompt container={container_id} frames=0 duration_s=0.00\n"
            f"(no pictures under this container)\n"
        )

    container = base.node(container_id)
    title = ""
    if container is not None:
        title = str((container.fields or {}).get("title") or "")

    beats = _collect_beats(store, frames, seconds_per_frame=seconds_per_frame)
    groups = group_continuous_segments(beats, max_group_seconds=max_group_seconds)

    n = len(frames)
    clip_s = float(seconds_per_frame)
    duration_s = sum(beat.clip_s for beat in beats)
    header = [
        f"video_prompt container={container_id}"
        + (f" title={_slug(title)}" if title else "")
        + f" frames={n} duration_s={duration_s:.2f}"
        + f" clip_s={clip_s:.2f} max_group_s={max_group_seconds:.2f}"
        + f" groups={len(groups)}",
        "# t=START-ENDs clip_s=DUR frame=ID delivery=N dlg=dlg_…",
        "# group= continuous **camera shots** ≤ max_group_s (same shot|angle|view)",
        "# continuous ≠ same location alone — shot change = cut; multi-event keeps sub-stamps",
        "# transition open|hold|cut|move · continuous_ok = same continuous camera take",
        "# inputs: container frames · mov_ (action/performance/phases) · atmosphere · sound_",
        "",
    ]

    body: list[str] = []
    for group in groups:
        g_dlg: list[str] = []
        for b in group.beats:
            for d in b.dlg_ids:
                if d not in g_dlg:
                    g_dlg.append(d)
        deliveries = [b.order for b in group.beats]
        deliv_span = (
            f"{deliveries[0]}-{deliveries[-1]}"
            if len(deliveries) > 1
            else str(deliveries[0])
        )
        loc = group.beats[-1].loc or "—"
        cond = group.beats[-1].cond or "—"
        continuous = "true" if group.continuous else "false"

        body.append(
            f"group={group.group_id} continuous={continuous} "
            f"t={group.t0:.2f}-{group.t1:.2f}s duration_s={group.duration_s:.2f} "
            f"frames={len(group.beats)}"
        )
        body.append(
            f"frames={','.join(group.frame_ids)} delivery={deliv_span}"
        )
        body.append(f"dlg={','.join(g_dlg) if g_dlg else '—'}")
        body.append(f"location={loc}")
        body.append(f"condition={cond}")
        # Camera identity for the group (first beat's setup)
        cam0 = group.beats[0].camera_key or "—"
        body.append(f"camera_shot={cam0}")
        body.append(f"continuous_ok={continuous}")
        body.append(f"enter_transition={group.beats[0].transition}")
        body.append("")

        prev_loc = "—"
        prev_cond = "—"
        for beat in group.beats:
            if beat.index == 0 or beat is group.beats[0]:
                loc_from, cond_from = (
                    ("—", "—")
                    if beat.transition == "open"
                    else (prev_loc, prev_cond)
                )
            else:
                loc_from, cond_from = prev_loc, prev_cond

            dlg_token = ",".join(beat.dlg_ids) if beat.dlg_ids else "—"
            body.append(
                f"  t={beat.t0:.2f}-{beat.t1:.2f}s clip_s={beat.clip_s:.2f} "
                f"frame={beat.frame.cid} delivery={beat.order} dlg={dlg_token}"
            )
            body.append(
                f"  continuous_with_prev={'true' if beat.continuous_with_prev else 'false'}"
            )
            body.append(f"  camera_shot={beat.camera_key or '—'}")
            body.append(
                f"  location_from={loc_from or '—'} location_to={beat.loc or '—'}"
            )
            body.append(
                f"  condition_from={cond_from or '—'} condition_to={beat.cond or '—'}"
            )
            body.append(f"  transition={beat.transition}")

            video = beat.video
            sound_leaf = beat.sound_leaf
            image = beat.image
            if video.get("evt_id"):
                body.append(f"  evt_id={video['evt_id']}")
            if video.get("event"):
                body.append(f"  event={_one_line(video['event'])}")

            # Motion sample + full movement_action_agent (mov_) output
            if video.get("motion"):
                body.append(f"  motion={_one_line(video['motion'])}")
            movements = video.get("movements") or []
            if isinstance(movements, list) and movements:
                body.append("  movements")
                for mov in movements:
                    if not isinstance(mov, dict):
                        body.append(f"    {_one_line(mov)}")
                        continue
                    body.extend(_format_mov_lines(mov, indent="    "))

            if video.get("composition"):
                body.append("  composition")
                body.append(f"  {video['composition']}")
            if video.get("focus"):
                body.append(f"  focus={_one_line(video['focus'])}")
            if video.get("staging"):
                body.append("  position / staging")
                body.append(f"  {video['staging']}")
            cam = video.get("camera") if isinstance(video.get("camera"), dict) else {}
            if cam:
                bits = " ".join(
                    f"{k}={cam[k]}" for k in ("shot", "angle", "view") if cam.get(k)
                )
                if bits:
                    body.append(f"  camera {bits}")
            if video.get("place"):
                body.append(f"  place={_one_line(video['place'])}")

            # Atmosphere (atmosphere_agent → light / weather on picture / image leaf)
            light = video.get("light") or image.get("light") or ""
            weather = video.get("weather") or image.get("weather") or ""
            if light or weather:
                body.append("  atmosphere")
                if light:
                    body.append(f"    light={_one_line(light)}")
                if weather:
                    body.append(f"    weather={_one_line(weather)}")

            # Full sound_ node details
            sound = video.get("sound") if isinstance(video.get("sound"), dict) else {}
            if not sound:
                sound = {
                    "ambience": sound_leaf.get("ambience") or "",
                    "perspective": sound_leaf.get("perspective") or "",
                    "effects": sound_leaf.get("effects") or [],
                    "silence": sound_leaf.get("silence") or "",
                    "voice_treatment": sound_leaf.get("voice_treatment") or "",
                    "speakers": sound_leaf.get("speakers") or [],
                    "dialogue_ids": sound_leaf.get("dialogue_ids") or [],
                }
            else:
                # Merge missing keys from sound leaf
                for key in (
                    "ambience",
                    "perspective",
                    "effects",
                    "silence",
                    "voice_treatment",
                    "speakers",
                    "dialogue_ids",
                ):
                    if not sound.get(key) and sound_leaf.get(key):
                        sound[key] = sound_leaf[key]
            if any(
                sound.get(k)
                for k in (
                    "ambience",
                    "perspective",
                    "effects",
                    "silence",
                    "voice_treatment",
                    "speakers",
                )
            ):
                body.append("  sound")
                if sound.get("ambience"):
                    body.append(f"    ambience={_one_line(sound['ambience'])}")
                if sound.get("perspective"):
                    body.append(f"    perspective={_one_line(sound['perspective'])}")
                for fx in sound.get("effects") or []:
                    body.append(f"    effect={_one_line(fx)}")
                if sound.get("silence"):
                    body.append(f"    silence={_one_line(sound['silence'])}")
                if sound.get("voice_treatment"):
                    body.append(
                        f"    voice_treatment={_one_line(sound['voice_treatment'])}"
                    )
                for sp in sound.get("speakers") or []:
                    if not isinstance(sp, dict):
                        continue
                    name = sp.get("name") or sp.get("cast_id") or ""
                    voice = sp.get("voice") if isinstance(sp.get("voice"), dict) else {}
                    voice_bits = ", ".join(
                        f"{k}={v}" for k, v in voice.items() if v
                    )
                    head = name
                    if voice_bits:
                        head = f"{name} ({voice_bits})" if name else voice_bits
                    if head:
                        body.append(f"    speaker={_one_line(head)}")

            if beat.dlg_ids:
                body.append(f"  dlg_ids={','.join(beat.dlg_ids)}")
            dialogue = video.get("dialogue") or sound_leaf.get("dialogue") or []
            if dialogue:
                body.append("  dialogue")
                for line in dialogue:
                    body.append(f"    {_one_line(line)}")
            else:
                body.append("  dialogue=(none)")

            cast = video.get("cast") or beat.image.get("cast") or []
            if cast:
                body.append("  cast=" + "; ".join(str(c) for c in cast))
            edges = video.get("edges") or []
            if edges:
                body.append("  edges")
                for edge in edges:
                    body.append(f"    {_one_line(edge)}")
            body.append("")
            prev_loc, prev_cond = beat.loc or "—", beat.cond or "—"

        body.append("")  # blank between groups

    return "\n".join(header + body).strip() + "\n"


def build_container_video_prompt(
    store: Store,
    container_id: str,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    max_group_seconds: float = MAX_GROUP_SECONDS,
) -> str:
    """Compatibility API returning the container's distinct primary prompts.

    Active package/runtime code consumes :func:`build_container_video_prompt_plans`.
    This text bundle deliberately contains no scene-total timing contract and is
    never written onto a ``video_`` leaf.
    """
    del max_group_seconds
    plans = build_container_video_prompt_plans(
        store,
        container_id,
        seconds_per_frame=seconds_per_frame,
    )
    return "\n\n".join(plan.primary_prompt.strip() for plan in plans.values()).strip() + "\n"


def write_video_prompt(
    store: Store,
    picture_id: str,
    prompt: str,
    *,
    extension_prompts: tuple[str, ...] | list[str] = (),
    prompt_plan: dict[str, Any] | None = None,
    run: str = "package",
    author: str = VIDEO_PROMPT_AGENT,
) -> str | None:
    """Write `video_prompt` onto `video_{picture}`. Returns cid or None."""
    video_cid = f"video_{picture_id}"
    node = store.node(video_cid)
    if node is None:
        return None
    fields = dict(node.fields or {})
    fields[VIDEO_PROMPT_FIELD] = prompt
    fields[VIDEO_EXTENSION_PROMPTS_FIELD] = list(extension_prompts)
    if prompt_plan is not None:
        fields[VIDEO_PROMPT_PLAN_FIELD] = prompt_plan
    store.write_node(
        cid=video_cid,
        type=node.type or "video",
        wave=VIDEO_PROMPT_WAVE,
        authored_by=author,
        run=run,
        fields=fields,
        scope=node.scope,
        tags={
            "wave": VIDEO_PROMPT_WAVE,
            "kind": "render",
            "authored_by": author,
        },
    )
    return video_cid


def attach_container_video_prompts(
    store: Store,
    *,
    run: str = "package",
    author: str = PACKAGE_AGENT,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    max_group_seconds: float = MAX_GROUP_SECONDS,
    containers: list[str] | None = None,
) -> dict[str, Any]:
    """Mechanical wave-9 baseline: one clip-local plan per ``video_`` leaf."""
    base = getattr(store, "base", store)
    if containers is None:
        containers = []
        for prefix in ("scene_", "page_", "cut_"):
            containers.extend(n.cid for n in base.nodes(prefix=prefix))
        containers = sorted(set(containers))

    written = 0
    by_container: dict[str, Any] = {}
    for cid in containers:
        plans = build_container_video_prompt_plans(
            store,
            cid,
            seconds_per_frame=seconds_per_frame,
        )
        frames = frames_for_container(store, cid)
        targets: list[str] = []
        for frame in frames:
            frame_plan = plans.get(frame.cid)
            if frame_plan is None:
                continue
            out = write_video_prompt(
                store,
                frame.cid,
                frame_plan.primary_prompt,
                extension_prompts=frame_plan.extension_prompts,
                prompt_plan=frame_plan.as_field(),
                run=run,
                author=author,
            )
            if out:
                written += 1
                targets.append(out)
        by_container[cid] = {
            "frames": len(frames),
            "video_nodes": targets,
            "by_frame": {
                frame_id: {
                    "prompt_chars": len(frame_plan.primary_prompt),
                    "total_duration_s": frame_plan.total_duration_s,
                    "clip_durations": list(frame_plan.clip_durations),
                    "primary_prompt": frame_plan.primary_prompt,
                    "extension_prompts": list(frame_plan.extension_prompts),
                }
                for frame_id, frame_plan in plans.items()
            },
        }

    return {
        "format": "storyatom.video_prompt.v2",
        "containers": len(by_container),
        "video_nodes_written": written,
        "max_clip_s": min(float(max_group_seconds), _MAX_PRIMARY_CLIP_SECONDS),
        "by_container": by_container,
    }


# --------------------------------------------------------------------------- #
# Internals
# --------------------------------------------------------------------------- #


def _dialogue_ids(
    video: dict[str, Any], sound_leaf: dict[str, Any], frame: Node
) -> list[str]:
    ids: list[str] = []
    for source in (
        video.get("dialogue_ids"),
        sound_leaf.get("dialogue_ids"),
        (frame.fields or {}).get("dialogue"),
    ):
        if isinstance(source, str) and source.startswith(("dlg_", "dlgx_")):
            if source not in ids:
                ids.append(source)
        elif isinstance(source, (list, tuple)):
            for item in source:
                if isinstance(item, str) and item.startswith(("dlg_", "dlgx_")):
                    if item not in ids:
                        ids.append(item)
    for line in video.get("dialogue") or sound_leaf.get("dialogue") or []:
        text = str(line)
        for token in text.replace(",", " ").split():
            if token.startswith(("dlg_", "dlgx_")) and token not in ids:
                ids.append(token)
    return ids


def _dialogue_lines(
    video: dict[str, Any], sound_leaf: dict[str, Any]
) -> list[str]:
    """Spoken lines on one picture, preserving authored turn boundaries."""
    source = video.get("dialogue") or sound_leaf.get("dialogue") or []
    if isinstance(source, str):
        source = [source]
    lines = [" ".join(str(item).split()) for item in source if str(item).strip()]
    if lines:
        return lines

    # Wave-8 sound leaves also carry structured line records.  This fallback
    # keeps timing correct if a package variant omitted the rendered dialogue
    # strings from its video leaf.
    records = sound_leaf.get("lines") or []
    if not isinstance(records, list):
        return []
    for record in records:
        if isinstance(record, dict):
            text = record.get("text") or record.get("line") or ""
            speaker = record.get("speaker_name") or record.get("speaker") or ""
            rendered = f"{speaker}: {text}" if speaker and text else text
        else:
            rendered = record
        cleaned = " ".join(str(rendered or "").split())
        if cleaned:
            lines.append(cleaned)
    return lines


def _clip_seconds_for_dialogue(
    video: dict[str, Any],
    sound_leaf: dict[str, Any],
    *,
    default_seconds: float,
) -> float:
    """Return a dialogue-safe authored duration for one primary clip."""
    minimum = max(1.0, float(default_seconds or SECONDS_PER_FRAME))
    lines = _dialogue_lines(video, sound_leaf)
    if not lines:
        return min(_MAX_PRIMARY_CLIP_SECONDS, minimum)

    combined = " ".join(lines)
    units = max(len(_DIALOGUE_TOKEN_RE.findall(combined)), 1)
    sentence_breaks = len(re.findall(r"[.!?]+", combined))
    clause_breaks = len(re.findall(r"[,;:\u2014-]", combined))
    speaker_turns = max(len(lines) - 1, 0)
    lead_in = (
        _DIALOGUE_MULTI_TURN_LEAD_IN_SECONDS
        if speaker_turns
        else _DIALOGUE_LEAD_IN_SECONDS
    )
    speech_seconds = units / _DIALOGUE_UNITS_PER_SECOND
    pause_seconds = (
        sentence_breaks * _DIALOGUE_SENTENCE_PAUSE_SECONDS
        + clause_breaks * _DIALOGUE_CLAUSE_PAUSE_SECONDS
        + speaker_turns * _DIALOGUE_TURN_PAUSE_SECONDS
        + lead_in
    )
    requested = max(minimum, float(math.ceil(speech_seconds + pause_seconds)))
    return min(_MAX_PRIMARY_CLIP_SECONDS, requested)


def _location_token(
    video: dict[str, Any], image: dict[str, Any], frame: Node
) -> str:
    for source in (
        video.get("place"),
        image.get("place"),
        image.get("location"),
        (frame.fields or {}).get("location"),
    ):
        if isinstance(source, str) and source.strip():
            return source.strip()
        if isinstance(source, dict) and source.get("id"):
            name = source.get("name") or ""
            cid = source.get("id")
            return f"{name} ({cid})" if name else str(cid)
    return ""


def _condition_token(image: dict[str, Any], video: dict[str, Any]) -> str:
    for tag in image.get("cast") or video.get("cast") or []:
        text = str(tag)
        if " · state_" in text:
            return text.split(" · ", 1)[-1].strip()
        if "state_" in text:
            for part in text.replace("·", " ").split():
                if part.startswith("state_"):
                    return part
    return ""


def _place_id(token: str) -> str:
    if not token or token == "—":
        return ""
    for part in token.replace("(", " ").replace(")", " ").replace("·", " ").split():
        if part.startswith(("loc_", "subloc_")):
            return part
    return token.strip()


def _one_line(value: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    return " ".join(str(value).split())


def _slug(text: str) -> str:
    return "_".join(text.strip().split())[:80]


def _format_mov_lines(mov: dict[str, Any], *, indent: str = "    ") -> list[str]:
    """Render full movement_action_agent output into the scene video_prompt."""
    lines: list[str] = []
    cid = mov.get("cid") or "mov"
    kind = mov.get("kind") or ""
    head = f"{indent}{cid}"
    if kind:
        head = f"{head} kind={kind}"
    lines.append(head)
    for key in ("actors", "objects"):
        raw = mov.get(key)
        if isinstance(raw, (list, tuple)) and raw:
            lines.append(f"{indent}  {key}={','.join(str(x) for x in raw)}")
        elif isinstance(raw, str) and raw.strip():
            lines.append(f"{indent}  {key}={raw.strip()}")
    for key in ("from", "to", "means", "duration", "attested"):
        val = mov.get(key)
        if val not in (None, "", [], {}):
            lines.append(f"{indent}  {key}={_one_line(val)}")
    for key in ("description", "action", "performance"):
        val = mov.get(key)
        if val not in (None, "", [], {}):
            lines.append(f"{indent}  {key}={_one_line(val)}")
    phases = mov.get("phases")
    if isinstance(phases, dict) and phases:
        lines.append(f"{indent}  phases")
        for phase in ("anticipation", "execution", "aftermath"):
            pval = phases.get(phase)
            if pval not in (None, "", [], {}):
                lines.append(f"{indent}    {phase}={_one_line(pval)}")
        for phase, pval in phases.items():
            if phase in ("anticipation", "execution", "aftermath"):
                continue
            if pval not in (None, "", [], {}):
                lines.append(f"{indent}    {phase}={_one_line(pval)}")
    elif isinstance(phases, str) and phases.strip():
        lines.append(f"{indent}  phases={_one_line(phases)}")
    return lines


# --------------------------------------------------------------------------- #
# Clip ownership — the operative model
# --------------------------------------------------------------------------- #
#
# Everything above this line planned per picture, and `FrameVideoPromptPlan` is
# that model. It is superseded: the unit of one generation is the **clip**, which
# may own several consecutive authored frames. `group_continuous_segments`
# already computed that partition and the old planner then discarded it, looping
# over beats instead — so the grouping existed and only the *ownership* did not.
#
# What follows is the deterministic **scaffold**. It produces a defensible clip
# partition for a run with no LLM key, and `video_prompt_agent` supersedes it
# when one is present: partitioning, durations, pacing and performance are the
# agent's, and every number this scaffold picks is a floor to be replaced rather
# than an answer to be kept. The scaffold exists so that an offline run produces
# something honest instead of nothing — a path that silently disappears is how a
# run reports success having generated no video at all.


def _whole_seconds(value: float, low: int, high: int) -> int:
    """A float duration as the integer provider window nearest it, inside bounds.

    Rounded up rather than to nearest: a clip cut a half-second short of its own
    action is a clip the provider truncates, and the ceiling is the cheaper
    error. Clamped, because the window is the provider's and no arithmetic here
    may leave it.
    """
    return max(low, min(high, math.ceil(value - 1e-9)))


def build_container_clips(
    store: Store,
    container_id: str,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
) -> list[Clip]:
    """A deterministic clip partition over one container's frames.

    The partition is `group_continuous_segments`' — beats join the open clip
    while the camera setup continues and the window has room — which is exactly
    the rule the PR asks for stated the other way round: **a new frame does not
    start a clip; a discontinuity does.**

    Durations are whole seconds inside the provider windows. Where the material
    a clip carries exceeds the primary ceiling, the remainder becomes a
    prospective extension rather than a second clip, because a continuation from
    the tail is the same semantic performance and a new clip is an editorial cut.
    Beyond both ceilings the excess is **reported by `validate_plan`, not
    silently dropped** — a scaffold that quietly truncates authored dialogue is
    the failure this module was written around in the first place.
    """
    base = getattr(store, "base", store)
    frames = frames_for_container(store, container_id)
    beats = _collect_beats(store, frames, seconds_per_frame=seconds_per_frame)
    if not beats:
        return []

    clips: list[Clip] = []
    for group in group_continuous_segments(beats, max_group_seconds=MAX_GROUP_SECONDS):
        wanted = sum(beat.clip_s for beat in group.beats)
        primary = _whole_seconds(wanted, PRIMARY_MIN_SECONDS, PRIMARY_MAX_SECONDS)
        overflow = wanted - primary

        extension: ClipExtension | None = None
        if overflow > 1e-9:
            # Cast the tail establishes is what an extension may continue, and
            # the scaffold reads it off the last beat rather than deciding it:
            # who the camera can see at second seven is staging.
            tail = _clip_cast(group.beats[-1])
            extension = ClipExtension(
                required=True,
                duration_s=_whole_seconds(
                    overflow, EXTENSION_MIN_SECONDS, EXTENSION_MAX_SECONDS
                ),
                tail_visibility_window_s=TAIL_VISIBILITY_WINDOW_S,
                required_visible_cast=tail,
            )

        clips.append(Clip(
            clip_id=f"clip_{container_id}_{group.group_id:04d}",
            frame_ids=tuple(group.frame_ids),
            duration_s=primary,
            timeline=_clip_timeline(group, primary),
            extension=extension,
            tail_visible_cast=_clip_cast(group.beats[-1]),
            container_id=container_id,
            represented_chr=_clip_events(group),
        ))
    del base
    return clips


def _clip_cast(beat: FrameBeat) -> tuple[str, ...]:
    """Cast the frame puts in shot, read off the picture and never inferred."""
    found: list[str] = []
    for value in (beat.image.get("subjects"), (beat.frame.fields or {}).get("subjects")):
        for text in _values_of(value):
            for _, _, cid in canon.find_cids(text):
                if cid.startswith("cast_") and cid not in found:
                    found.append(cid)
    return tuple(found)


def _clip_events(group: ContinuousGroup) -> tuple[str, ...]:
    """The `chr_` this clip represents, in the order its frames meet them."""
    found: list[str] = []
    for beat in group.beats:
        evt = (beat.frame.fields or {}).get("evt_id")
        for _, _, cid in canon.find_cids(str(evt or "")):
            if cid.startswith("chr_") and cid not in found:
                found.append(cid)
    return tuple(found)


def _values_of(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _values_of(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _values_of(item)


def _clip_timeline(group: ContinuousGroup, primary: int) -> tuple[TimelineEntry, ...]:
    """One timeline over the clip's own clock, tagging the anchor at each moment.

    The scaffold's reading is the plain one: each owned frame is held for its
    share of the window, and the move between two of them is a transition rather
    than a cut, because they are inside one continuous generation by
    construction. An agent that knows the material will say something better —
    which reaction lands, where the camera travels — and this is the floor.
    """
    entries: list[TimelineEntry] = []
    total = sum(beat.clip_s for beat in group.beats) or 1.0
    at = 0.0
    for index, beat in enumerate(group.beats):
        share = primary * (beat.clip_s / total)
        end = min(float(primary), at + share)
        entries.append(TimelineEntry(
            kind="frame_hold" if index == 0 else "frame_transition",
            start=round(at, 2),
            end=round(end, 2),
            frame_ids=(beat.frame.cid,),
        ))
        at = end
    return tuple(entries)


def render_clip_prompts(
    store: Store,
    clip: Clip,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
) -> tuple[str, tuple[str, ...]]:
    """One provider-ready primary prompt, and its extension where one is planned.

    The grammar is the one already in this module, with the header naming the
    clip and the frames it owns rather than a single picture — which is the whole
    difference a reader of the output will see, and the reason a clip that owns
    three anchors no longer arrives as three unrelated generations.
    """
    base = getattr(store, "base", store)
    frames = frames_for_container(store, clip.container_id)
    beats = _collect_beats(store, frames, seconds_per_frame=seconds_per_frame)
    owned = [beat for beat in beats if beat.frame.cid in set(clip.frame_ids)]
    if not owned:
        return "", ()
    container = base.node(clip.container_id)

    windows: list[float] = [float(clip.duration_s)]
    if clip.extension is not None:
        windows.append(float(clip.extension.duration_s))

    rendered: list[str] = []
    for index, window in enumerate(windows, start=1):
        cues, _ = _dialogue_timeline(
            owned[0].video, owned[0].sound_leaf, default_seconds=seconds_per_frame
        )
        body = _render_clip_prompt(
            beat=owned[0],
            beats=beats,
            container_id=clip.container_id,
            container=container,
            clip_index=index,
            clip_durations=tuple(windows),
            cues=cues,
        )
        header = (
            f"clip={clip.clip_id} frames={','.join(clip.frame_ids)} "
            f"owns={len(clip.frame_ids)} "
            f"{'primary' if index == 1 else 'extension'}_duration_s={int(window)}"
        )
        rendered.append(f"{header}\n{body}")
    return rendered[0], tuple(rendered[1:])


def attach_container_clip_prompts(
    store: Store,
    *,
    run: str = "package",
    author: str = PACKAGE_AGENT,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    containers: list[str] | None = None,
) -> dict[str, Any]:
    """Write one clip's plan onto the `video_` leaf of the frame that opens it.

    Wave 8 mints a `video_` leaf per picture, and a clip owns several — so the
    plan lands on the leaf of the clip's **first** frame, and every other leaf it
    covers records which clip generates it. Leaving those silent would make a
    frame inside a multi-frame clip indistinguishable from a frame nothing
    generates, which is the exact ambiguity the partition check exists to catch.

    Findings are returned rather than raised, and nothing is repaired.
    """
    base = getattr(store, "base", store)
    names = containers if containers is not None else _containers_with_frames(base)
    written: list[str] = []
    findings: list[dict[str, str]] = []

    for container_id in names:
        clips = build_container_clips(
            store, container_id, seconds_per_frame=seconds_per_frame
        )
        if not clips:
            continue
        delivered = [f.cid for f in frames_for_container(store, container_id)]
        for finding in validate_plan(clips, delivered):
            findings.append({
                "kind": finding.kind, "where": finding.where, "detail": finding.detail,
            })
        plan = clip_plan_field(clips)
        for clip in clips:
            primary, extensions = render_clip_prompts(
                store, clip, seconds_per_frame=seconds_per_frame
            )
            owner = write_video_prompt(
                store, clip.frame_ids[0], primary,
                extension_prompts=extensions, prompt_plan=plan,
                run=run, author=author,
            )
            if owner is not None:
                written.append(owner)
            for covered in clip.frame_ids[1:]:
                marked = _mark_covered(store, covered, clip, run=run, author=author)
                if marked is not None:
                    written.append(marked)

    return {"written": written, "findings": findings}


def _mark_covered(
    store: Store, picture_id: str, clip: Clip, *, run: str, author: str
) -> str | None:
    """Record on a covered picture's leaf which clip generates it.

    Not a prompt. A leaf inside a multi-frame clip has no generation of its own,
    and writing one would be the second answer to *what is one generation* that
    this whole model exists to remove.
    """
    video_cid = f"video_{picture_id}"
    node = store.node(video_cid)
    if node is None:
        return None
    fields = dict(node.fields or {})
    fields["generated_by_clip"] = clip.clip_id
    fields["clip_frame_index"] = clip.frame_ids.index(picture_id) + 1
    store.write_node(
        cid=video_cid, type=node.type or "video", wave=VIDEO_PROMPT_WAVE,
        authored_by=author, run=run, fields=fields, scope=node.scope,
        tags={"wave": VIDEO_PROMPT_WAVE, "kind": "render", "authored_by": author},
    )
    return video_cid


def _containers_with_frames(base: Any) -> list[str]:
    """Every wave-4 container this store holds a picture for, in id order."""
    found: set[str] = set()
    for node in base.nodes(prefix="frame_"):
        parsed = (node.fields or {}).get("container_id")
        if isinstance(parsed, str) and parsed:
            found.add(parsed)
            continue
        body = node.cid[len("frame_"):]
        if "_" in body:
            found.add(body.rsplit("_", 1)[0])
    return sorted(found)
