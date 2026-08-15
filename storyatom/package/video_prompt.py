"""Clip-owned, dialogue-safe video prompts (wave 9).

A `frame_` is an authored visual anchor. A **clip** is one continuous
moving-image generation and may own several consecutive frames. Wave 9
partitions one container into clips, then authors:

* ``video_prompt`` — the primary generation, locally timed from 0.00;
* ``video_extension_prompts`` — one prospective continuation from the tail;
* ``video_prompt_plan`` — the stored clip plan (`storyatom.clip_plan.v1`).

Primary duration is an integer ``2..10``. Extension duration is an integer
``2..15``. Voice, Arc, and Presence ride as resolved context: the four voice
fields are copied from ``cast_`` / ``age_``, active ``arc_`` is attached by
declared ``cast_id`` / ``chr_`` range, and ``xtr_`` / ``crd_`` are inherited
from the owned frames — never rebuilt from ``applies[]``.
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
    VOICE_FIELDS,
    Clip,
    ClipExtension,
    TimelineEntry,
    VoiceBaseline,
    clip_plan_field,
    validate_plan,
)
from storyatom.store.db import Node, Store

__all__ = [
    "MAX_GROUP_SECONDS",
    "attach_container_clip_prompts",
    "clip_for_frame",
    "build_container_clips",
    "render_clip_prompts",
    "SECONDS_PER_FRAME",
    "VIDEO_PROMPT_FIELD",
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
# How long the camera is travelling toward the next authored anchor before it is
# on it. A floor for the scaffold only: which move takes a beat and which takes
# two is the agent's, and this is here so the arrival is marked at all.
_ANCHOR_TRANSITION_SECONDS = 0.75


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
    """One authored line on the clip family's full (pre-split) local timeline.

    Carries its canonical id and speaker, not only its words. A cue that knew
    only its text could still be scheduled and rendered, and nothing downstream
    could then answer *was `dlg_0042` said, once, whole* — which is the single
    guarantee the dialogue chain exists to give.
    """

    start: float
    end: float
    text: str
    dialogue_id: str = ""
    speaker: str = ""
    speaker_name: str = ""
    frame_id: str = ""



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


def _container_beats(
    store: Store,
    container_id: str,
    *,
    seconds_per_frame: float,
    cache: dict[str, list[FrameBeat]] | None = None,
) -> list[FrameBeat]:
    """One container's beats, collected once when a caller offers a cache.

    `package_picture` builds a fresh store-wide resolver per picture, so a beat
    pass costs a resolver build per frame. Attaching a container's prompts needs
    the same beats to partition, to measure dialogue completeness, and once more
    per clip to render — which is `(2 + clips) × frames` resolver builds for one
    answer that cannot change in between, since nothing on this path writes
    anything a beat is read from.

    The cache is a caller's, not a module global: a store that is written
    between two calls must not be answered from a previous one's reading.
    """
    if cache is not None and container_id in cache:
        return cache[container_id]
    frames = frames_for_container(store, container_id)
    beats = _collect_beats(store, frames, seconds_per_frame=seconds_per_frame)
    if cache is not None:
        cache[container_id] = beats
    return beats


def _dialogue_records(
    video: dict[str, Any], sound_leaf: dict[str, Any]
) -> list[dict[str, str]]:
    """Authored turns on one picture, with their canonical ids and speakers.

    The wave-8 sound leaf carries structured line records \u2014 id, speaker cast id,
    resolved name, exact text \u2014 and the rendered ``dialogue`` strings are built
    from those same records in the same order. Reading the records is therefore
    the same words with the identity still attached; parsing ``"Name: text"``
    back apart would be recovering by string surgery what the graph already
    declares. The string path survives only as a fallback for a package variant
    that emitted the lines and not the records.
    """
    out: list[dict[str, str]] = []
    records = sound_leaf.get("lines")
    if isinstance(records, list) and records:
        for record in records:
            if not isinstance(record, dict):
                continue
            text = _one_line(record.get("text") or "")
            if not text:
                continue
            out.append({
                "id": str(record.get("id") or ""),
                "speaker": str(record.get("speaker") or ""),
                "speaker_name": str(record.get("speaker_name") or ""),
                "text": text,
            })
        if out:
            return out

    ids = [
        cid
        for source in (video.get("dialogue_ids"), sound_leaf.get("dialogue_ids"))
        if isinstance(source, (list, tuple))
        for cid in source
        if isinstance(cid, str) and cid.startswith(("dlg_", "dlgx_"))
    ]
    for index, line in enumerate(_dialogue_lines(video, sound_leaf)):
        name, separator, utterance = line.partition(":")
        body = utterance.strip() if separator else line
        out.append({
            "id": ids[index] if index < len(ids) else "",
            "speaker": "",
            "speaker_name": name.strip() if separator else "",
            "text": body,
        })
    return out


def _dialogue_timeline(
    video: dict[str, Any],
    sound_leaf: dict[str, Any],
    *,
    default_seconds: float,
    offset: float = 0.0,
    frame_id: str = "",
) -> tuple[list[DialogueCue], float]:
    """Place authored turns on one local timeline without a 10s clamp.

    ``offset`` shifts the whole turn onto the clip family's clock, so a clip that
    owns three anchors lays all three pictures' lines on one continuous timeline
    rather than restarting at zero for each \u2014 which is what makes the split at
    the primary/extension boundary land at the right word.
    """
    records = _dialogue_records(video, sound_leaf)
    if not records:
        duration = max(1.0, float(default_seconds or SECONDS_PER_FRAME))
        return [], min(_MAX_PRIMARY_CLIP_SECONDS, duration)

    cursor = (
        _DIALOGUE_MULTI_TURN_LEAD_IN_SECONDS
        if len(records) > 1
        else _DIALOGUE_LEAD_IN_SECONDS
    )
    cues: list[DialogueCue] = []
    for index, record in enumerate(records):
        line = record["text"]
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
        cues.append(DialogueCue(
            start=start + offset,
            end=end + offset,
            text=line,
            dialogue_id=record["id"],
            speaker=record["speaker"],
            speaker_name=record["speaker_name"],
            frame_id=frame_id,
        ))
        cursor = end
        if index < len(records) - 1:
            cursor += _DIALOGUE_TURN_PAUSE_SECONDS
    return cues, max(float(default_seconds or SECONDS_PER_FRAME), float(math.ceil(cursor)))


@dataclass(frozen=True)
class ScheduledLine:
    """One authored line, or the part of one, inside a single invocation."""

    start: float
    end: float
    text: str
    dialogue_id: str
    speaker: str
    speaker_name: str
    frame_id: str
    continued: bool


def _dialogue_cues_for_clip(
    cues: list[DialogueCue],
    *,
    clip_start: float,
    clip_end: float,
) -> list[ScheduledLine]:
    """Slice dialogue at invocation boundaries without repeating or losing words.

    A line long enough to cross the primary's tail is split at a **word**
    boundary and continued in the extension \u2014 never compressed to fit, which is
    the failure the two-window duration contract exists to prevent. The chunks
    join back to the authored line exactly, so completeness stays checkable.
    """
    out: list[ScheduledLine] = []
    for cue in cues:
        overlap_start = max(cue.start, clip_start)
        overlap_end = min(cue.end, clip_end)
        if overlap_end <= overlap_start:
            continue
        words = cue.text.split()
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
        scheduled_start = max(cue.start + start_word * word_duration, clip_start)
        scheduled_end = min(cue.start + end_word * word_duration, clip_end)
        out.append(ScheduledLine(
            start=round(scheduled_start - clip_start, 2),
            end=round(scheduled_end - clip_start, 2),
            text=chunk,
            dialogue_id=cue.dialogue_id,
            speaker=cue.speaker,
            speaker_name=cue.speaker_name,
            frame_id=cue.frame_id,
            continued=(start_word, end_word) != (0, len(words)),
        ))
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
    clip: Clip,
    owned: list[FrameBeat],
    beats: list[FrameBeat],
    container_id: str,
    container: Node | None,
    invocation: int,
    windows: tuple[int, ...],
    cues: list[DialogueCue],
    spans: dict[str, tuple[float, float]],
) -> str:
    """One provider invocation of one clip, grounded on **every** frame it owns.

    The per-picture renderer grounded a prompt on one frame because a prompt was
    one frame. A clip owns several, and grounding only the opener would hand the
    provider a nine-second window and the material of the first two — the second
    and third anchors' movement, composition and lines would be paid for in
    clock and never described. So every owned picture contributes its grounding
    block, and the frame timeline says which anchor the generation is on at each
    moment.
    """
    duration = windows[invocation - 1]
    clip_start = float(sum(windows[: invocation - 1]))
    clip_end = clip_start + duration
    dialogue = _dialogue_cues_for_clip(cues, clip_start=clip_start, clip_end=clip_end)
    anchors = _anchor_entries(owned, spans, clip_start=clip_start, clip_end=clip_end)
    opener = owned[0]
    primary = invocation == 1
    ceiling = PRIMARY_MAX_SECONDS if primary else EXTENSION_MAX_SECONDS
    dialogue_token = ",".join(
        dict.fromkeys(line.dialogue_id for line in dialogue if line.dialogue_id)
    ) or "—"
    source = "initial_frame" if primary else "primary_tail"
    header = (
        f"video_prompt format=storyatom.video_prompt.v2 container={container_id} "
        f"clip={clip.clip_id} frames={','.join(clip.frame_ids)} owns={len(clip.frame_ids)} "
        f"invocation={invocation}/{len(windows)} "
        f"{'primary' if primary else 'extension'}_duration_s={duration} "
        f"max_duration_s={ceiling} source={source}"
    )
    lines = [
        header,
        f"t=0.00-{duration}s dlg={dialogue_token}",
        "generation_mode=image_to_video" if primary else "generation_mode=extend_video_from_tail",
        (
            "continuity_contract=animate the supplied Story Atom frame"
            if primary
            else "continuity_contract=begin from the primary tail; preserve identity, wardrobe, camera axis, light, weather, spatial edges, manifested presence, action momentum, vocal identity and performance; continue one semantic performance rather than restarting anticipation/execution/aftermath"
        ),
        "scope_contract=this clip owns the frames named above and is ONE continuous generation; move between owned anchors without cutting, and treat delivery neighbours outside this clip as context that must not become extra shots",
        "grounding_contract=prefer authored event, movement action, performance, and phases over generic motion; invent no dialogue, action, cast, prop, camera, or weather",
    ]
    if clip.extension is not None and clip.extension.required:
        window = clip.extension.tail_visibility_window_s
        needed = ", ".join(clip.extension.required_visible_cast) or "—"
        if primary:
            lines.append(
                f"tail_visibility_contract=in the final {window}s establish {needed} "
                "visibly on camera; the extension continues from this tail and a body "
                "not established here is a body the provider has to invent"
            )
        else:
            lines.append(
                f"tail_visibility_contract={needed} were established in the primary's "
                f"final {window}s; continue those same bodies and do not re-introduce them"
            )

    for index, beat in enumerate(owned):
        role = "opening_anchor" if index == 0 else "owned_anchor"
        lines.append(f"{role} frame={beat.frame.cid} delivery={beat.order}")
        lines.extend(
            f"  {line}"
            for line in _frame_grounding_lines(beat, beats=beats, container=container)
        )

    lines.append("frame_timeline")
    if anchors:
        for entry in anchors:
            lines.append(
                f"  frame_t={entry.start:.2f}-{entry.end:.2f}s kind={entry.kind} "
                f"frames={','.join(entry.frame_ids)}"
            )
    else:
        lines.append(
            f"  frame_t=0.00-{duration:.2f}s kind=frame_hold frames={opener.frame.cid}"
        )

    # Convert anticipation/execution/aftermath into clip-local acting beats. The
    # underlying prose remains verbatim in movement_action_grounding above.
    #
    # The phases are laid on the **clip family's** clock over the anchor's whole
    # span and then projected into this invocation's window — never recomputed
    # against the window. Recomputing is what made an extension replay
    # anticipation → execution → aftermath in its own three seconds while the
    # continuity contract one line above told the provider not to restart them:
    # a prompt arguing with itself, and the provider free to believe either half.
    # Projected, a primary that ends mid-execution hands the extension the
    # aftermath, which is one performance continuing.
    lines.append("action_timeline")
    wrote_action = False
    for beat in owned:
        span = spans.get(beat.frame.cid, (clip_start, clip_end))
        window_start, window_end = _local_span(
            span, clip_start=clip_start, clip_end=clip_end
        )
        if window_end <= window_start:
            continue
        length = max(span[1] - span[0], 1e-9)
        phase_points = (
            span[0],
            span[0] + length * 0.25,
            span[0] + length * 0.75,
            span[1],
        )
        phase_values: dict[str, list[str]] = {
            "anticipation": [], "execution": [], "aftermath": [],
        }
        for movement in beat.video.get("movements") or []:
            phases = movement.get("phases") if isinstance(movement, dict) else None
            if not isinstance(phases, dict):
                continue
            for phase in phase_values:
                if phases.get(phase):
                    phase_values[phase].append(_one_line(phases[phase]))
        if any(phase_values.values()):
            for phase, start, end in zip(phase_values, phase_points, phase_points[1:]):
                detail = "; ".join(phase_values[phase])
                if not detail:
                    continue
                local_start, local_end = _local_span(
                    (start, end), clip_start=clip_start, clip_end=clip_end
                )
                if local_end <= local_start:
                    continue  # this phase belongs to the other invocation
                lines.append(
                    f"  action_t={local_start:.2f}-{local_end:.2f}s "
                    f"frame={beat.frame.cid} phase={phase} detail={detail}"
                )
                wrote_action = True
        else:
            action = _one_line(
                beat.video.get("event")
                or beat.video.get("motion")
                or _movement_summary(beat)
            )
            if action:
                lines.append(
                    f"  action_t={window_start:.2f}-{window_end:.2f}s "
                    f"frame={beat.frame.cid} detail={action}"
                )
                wrote_action = True
    if not wrote_action:
        lines.append(
            f"  action_t=0.00-{duration:.2f}s frame={opener.frame.cid} "
            "detail=hold the authored pose and environment naturally"
        )

    lines.append("dialogue_timeline")
    if dialogue:
        for line in dialogue:
            who = line.speaker_name or line.speaker
            bits = [f"  dialogue_t={line.start:.2f}-{line.end:.2f}s"]
            if line.dialogue_id:
                bits.append(f"dlg={line.dialogue_id}")
            if line.speaker:
                bits.append(f"speaker={line.speaker}")
            if line.continued:
                bits.append("continued=true")
            bits.append(f"text={who}: {line.text}" if who else f"text={line.text}")
            lines.append(" ".join(bits))
    else:
        lines.append("  dialogue=(none)")

    if invocation < len(windows):
        lines.append(
            f"tail_handoff=at {duration}s leave a stable, extendable final frame with "
            f"unresolved authored dialogue/action continuing into the extension"
        )
    else:
        lines.append(
            "tail_handoff=complete the authored dialogue/action and settle naturally; "
            "do not start a new event"
        )
    return "\n".join(lines).strip() + "\n"


def _movement_summary(beat: FrameBeat) -> str:
    """The authored physical performance for one anchor, in a timed line.

    `mov_` is a direct video intake, so a clip whose pictures carry movement but
    no `phases` should still time that movement rather than fall through to
    *hold the pose* — the authored execution is the thing the provider is meant
    to be animating.
    """
    details: list[str] = []
    for movement in beat.video.get("movements") or []:
        if not isinstance(movement, dict):
            details.append(_one_line(movement))
            continue
        text = _one_line(
            movement.get("action")
            or movement.get("description")
            or movement.get("performance")
        )
        if text:
            details.append(text)
    return "; ".join(d for d in details if d)


def _local_span(
    span: tuple[float, float], *, clip_start: float, clip_end: float
) -> tuple[float, float]:
    """One anchor's family-clock span, clipped to this invocation and rebased."""
    start = max(span[0], clip_start)
    end = min(span[1], clip_end)
    return (start - clip_start, max(end - clip_start, start - clip_start))


def _anchor_entries(
    owned: list[FrameBeat],
    spans: dict[str, tuple[float, float]],
    *,
    clip_start: float,
    clip_end: float,
) -> list[TimelineEntry]:
    """Which authored anchor this invocation is on, moment by moment.

    Inside one clip the move between two anchors is a **transition** and never a
    cut: a cut is the thing that would have made them different clips. The
    arrival is marked separately, because *travelling toward* an authored
    composition and *being on* it are different instructions to a provider and
    the contract asks for both.
    """
    entries: list[TimelineEntry] = []
    for index, beat in enumerate(owned):
        start, end = _local_span(
            spans.get(beat.frame.cid, (clip_start, clip_end)),
            clip_start=clip_start, clip_end=clip_end,
        )
        if end <= start:
            continue
        if index == 0 or not entries:
            entries.append(TimelineEntry(
                kind="frame_hold", start=round(start, 2), end=round(end, 2),
                frame_ids=(beat.frame.cid,),
            ))
            continue
        travel = min(_ANCHOR_TRANSITION_SECONDS, (end - start) / 2)
        arrival = round(start + travel, 2)
        entries.append(TimelineEntry(
            kind="frame_transition", start=round(start, 2), end=arrival,
            frame_ids=(owned[index - 1].frame.cid, beat.frame.cid),
        ))
        entries.append(TimelineEntry(
            kind="frame_reached", start=arrival, end=arrival,
            frame_ids=(beat.frame.cid,),
        ))
        if end > arrival:
            entries.append(TimelineEntry(
                kind="frame_hold", start=arrival, end=round(end, 2),
                frame_ids=(beat.frame.cid,),
            ))
    return entries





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


def _unclamped_seconds_for_dialogue(*args: Any, **kw: Any) -> float:
    """What the material actually asks for, before any provider ceiling.

    `_clip_seconds_for_dialogue` clamps to the primary limit, which is right for
    a per-picture prompt and wrong for deciding whether an extension is owed:
    clamped, the overflow is always zero and a sixty-word line is silently
    truncated to ten seconds. The clip scaffold needs the number before the
    clamp so the remainder can become a continuation from the tail.
    """
    kw = dict(kw)
    kw["_unclamped"] = True
    return _clip_seconds_for_dialogue(*args, **kw)


def _clip_seconds_for_dialogue(
    video: dict[str, Any],
    sound_leaf: dict[str, Any],
    *,
    default_seconds: float,
    _unclamped: bool = False,
) -> float:
    """Return a dialogue-safe authored duration for one primary clip.

    Measured over the **authored line**, not the rendered ``"Name: line"``
    string. A speaker label is a record of who is talking, not something anybody
    says out loud, and counting its tokens — and the colon, as a clause pause —
    inflated every dialogue clip by roughly half a second per turn. The provider
    was then told to fill a window longer than the performance.
    """
    minimum = max(1.0, float(default_seconds or SECONDS_PER_FRAME))
    lines = [record["text"] for record in _dialogue_records(video, sound_leaf)]
    if not lines:
        return minimum if _unclamped else min(_MAX_PRIMARY_CLIP_SECONDS, minimum)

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
    return requested if _unclamped else min(_MAX_PRIMARY_CLIP_SECONDS, requested)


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
# The unit of one generation is the **clip**, which may own several consecutive
# authored frames. `group_continuous_segments` already computed that partition
# and the old planner then discarded it, looping over beats instead — so the
# grouping existed and only the *ownership* did not.
#
# What follows is the deterministic **scaffold**. It produces a defensible clip
# partition for a run with no LLM key, and `video_prompt_agent` supersedes it
# when one is present: partitioning, durations, pacing and performance are the
# agent's, and every number this scaffold picks is a floor to be replaced rather
# than an answer to be kept. The scaffold exists so that an offline run produces
# something honest instead of nothing — a path that silently disappears is how a
# run reports success having generated no video at all.
#
# Voice, Arc, and Presence are resolved here as **context**, not invented. The
# four voice fields are copied from `cast_` / `age_`. Active `arc_` is attached
# by declared `cast_id` and declared `chr_` range. Manifested `xtr_` / `crd_`
# are read off the owned frames. None of them walks `applies[]`.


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
    _beats_cache: dict[str, list[FrameBeat]] | None = None,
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
    beats = _container_beats(
        store, container_id,
        seconds_per_frame=seconds_per_frame, cache=_beats_cache,
    )
    if not beats:
        return []

    clips: list[Clip] = []
    for group in group_continuous_segments(beats, max_group_seconds=MAX_GROUP_SECONDS):
        cues, spans, wanted = _clip_family(
            group.beats, seconds_per_frame=seconds_per_frame
        )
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
                timeline=_invocation_timeline(
                    group.beats, cues, spans,
                    clip_start=float(primary),
                    duration=_whole_seconds(
                        overflow, EXTENSION_MIN_SECONDS, EXTENSION_MAX_SECONDS
                    ),
                ),
            )

        events = _clip_events(group)
        clips.append(Clip(
            clip_id=f"clip_{container_id}_{group.group_id:04d}",
            frame_ids=tuple(group.frame_ids),
            duration_s=primary,
            timeline=_invocation_timeline(
                group.beats, cues, spans, clip_start=0.0, duration=primary
            ),
            extension=extension,
            tail_visible_cast=_clip_cast(group.beats[-1]),
            container_id=container_id,
            represented_chr=events,
            voices=_clip_voices(base, group),
            active_arc=_clip_arcs(base, group, events),
            manifested_presence=_clip_presence(group),
        ))
    del base
    return clips


def _clip_family(
    owned: list[FrameBeat], *, seconds_per_frame: float
) -> tuple[list[DialogueCue], dict[str, tuple[float, float]], float]:
    """One clock over everything the clip owns: its cues, its anchors, its length.

    The clip family is planned before either provider window is fixed, which is
    the order the contract asks for — dialogue and performance decide the
    boundaries rather than being cut to fit them. Each owned picture takes the
    span its own material asks for, laid end to end, and the primary/extension
    split is then a cut through *that* clock.

    Measured **unclamped**, deliberately: `beat.clip_s` is already capped at the
    primary ceiling, which is right for a per-picture prompt and wrong here —
    clamped, the overflow is always zero and a sixty-word line is silently
    truncated to ten seconds instead of earning the continuation it needs.
    """
    cues: list[DialogueCue] = []
    spans: dict[str, tuple[float, float]] = {}
    cursor = 0.0
    for beat in owned:
        wanted = _unclamped_seconds_for_dialogue(
            beat.video, beat.sound_leaf, default_seconds=seconds_per_frame
        )
        beat_cues, _ = _dialogue_timeline(
            beat.video, beat.sound_leaf,
            default_seconds=seconds_per_frame,
            offset=cursor,
            frame_id=beat.frame.cid,
        )
        cues.extend(beat_cues)
        spans[beat.frame.cid] = (cursor, cursor + wanted)
        cursor += wanted
    return cues, spans, cursor


def _invocation_timeline(
    owned: list[FrameBeat],
    cues: list[DialogueCue],
    spans: dict[str, tuple[float, float]],
    *,
    clip_start: float,
    duration: int,
) -> tuple[TimelineEntry, ...]:
    """The unified timeline for one provider invocation, on its own local clock.

    Frames and dialogue are projected from the one clip-family clock rather than
    built independently — two timelines authored separately disagree, and the
    provider is not the place to discover it. Everything here lands inside
    `duration` by construction, which is what `validate_plan` then checks
    independently.
    """
    clip_end = clip_start + duration
    entries: list[TimelineEntry] = list(
        _anchor_entries(owned, spans, clip_start=clip_start, clip_end=clip_end)
    )
    for line in _dialogue_cues_for_clip(cues, clip_start=clip_start, clip_end=clip_end):
        entries.append(TimelineEntry(
            kind="dialogue",
            start=line.start,
            end=line.end,
            frame_ids=(line.frame_id,) if line.frame_id else (),
            dialogue_id=line.dialogue_id or None,
            speaker=line.speaker or None,
            text=line.text,
        ))
    return tuple(sorted(entries, key=lambda e: (e.start, e.end, e.kind)))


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


def _subject_cids(group: ContinuousGroup) -> list[str]:
    """Ids the owned frames put in shot, in encounter order.

    Read off `subjects` on the picture and the image leaf. That is the
    manifestation. Walking `applies[]` on an `xtr_` / `crd_` node would restage
    the room from event applicability, which is exactly the hop this layer
    must not take.
    """
    found: list[str] = []
    for beat in group.beats:
        for value in (
            beat.image.get("subjects"),
            (beat.frame.fields or {}).get("subjects"),
        ):
            for text in _values_of(value):
                for _, _, cid in canon.find_cids(str(text)):
                    if cid not in found:
                        found.append(cid)
    return found


def _clip_voices(store: Store, group: ContinuousGroup) -> tuple[VoiceBaseline, ...]:
    """Canonical voice per speaker, copied from `cast_` and overlaid by `age_`.

    The four fields are identity. An `age_` that declares its own pitch / timbre
    / tone / delivery is the legitimate stage variation; fields it leaves empty
    stay on the `cast_` baseline. Nothing here invents a voice from mood or
    line text.
    """
    subjects = _subject_cids(group)
    pairings: dict[str, str] = {}
    last_cast = ""
    for cid in subjects:
        if cid.startswith("cast_"):
            last_cast = cid
        elif cid.startswith("age_") and last_cast and last_cast not in pairings:
            pairings[last_cast] = cid
    voices: list[VoiceBaseline] = []
    for cast_id in (cid for cid in subjects if cid.startswith("cast_")):
        node = store.node(cast_id)
        fields = dict((node.fields or {}) if node is not None else {})
        age_id = pairings.get(cast_id, "")
        if age_id:
            age = store.node(age_id)
            if age is not None:
                age_fields = age.fields or {}
                for key in VOICE_FIELDS:
                    overlay = str(age_fields.get(key) or "").strip()
                    if overlay:
                        fields[key] = overlay
        voices.append(VoiceBaseline(
            cast_id=cast_id,
            pitch=str(fields.get("pitch") or ""),
            timbre=str(fields.get("timbre") or ""),
            tone=str(fields.get("tone") or ""),
            delivery=str(fields.get("delivery") or ""),
            age_id=age_id,
        ))
    return tuple(voices)


def _declared_chr_ids(fields: dict[str, Any]) -> tuple[set[str], list[tuple[int, int]]]:
    """Declared `chr_` coverage. Never scans prose, never uses `turns[]`.

    `turns[]` names where a person *changed*, not the stretch they occupy.
    Coverage is `progression[]` / `chr_ids[]` / `chr_start` / `chr_end`.
    `from` / `to` are prose on the thin arc and are ignored unless they are
    already a `chr_` id.
    """
    ids: set[str] = set()
    ranges: list[tuple[int, int]] = []

    def take(value: Any) -> None:
        if isinstance(value, str) and value.startswith("chr_"):
            ids.add(value)

    for key in ("chr_ids", "chr_start", "chr_end"):
        value = fields.get(key)
        if isinstance(value, (list, tuple)):
            for item in value:
                take(item)
        else:
            take(value)
    for key in ("from", "to"):
        take(fields.get(key))
    for entry in fields.get("progression") or []:
        if not isinstance(entry, dict):
            take(entry)
            continue
        start = entry.get("chr_start")
        end = entry.get("chr_end")
        take(start)
        take(end)
        for item in entry.get("chr_ids") or []:
            take(item)
        start_n = _chr_ordinal(start) if isinstance(start, str) else None
        end_n = _chr_ordinal(end) if isinstance(end, str) else None
        if start_n is not None and end_n is not None:
            lo, hi = (start_n, end_n) if start_n <= end_n else (end_n, start_n)
            ranges.append((lo, hi))
    return ids, ranges


def _chr_ordinal(cid: str) -> int | None:
    if not isinstance(cid, str) or not cid.startswith("chr_"):
        return None
    digits = "".join(ch for ch in cid[4:] if ch.isdigit())
    return int(digits) if digits else None


def _clip_arcs(
    store: Store,
    group: ContinuousGroup,
    represented_chr: tuple[str, ...],
) -> tuple[str, ...]:
    """Active `arc_` for the cast this clip actually carries.

    Attached by declared `cast_id` and, when the node names a `chr_` range,
    by intersection with the clip's represented events. Prose in `from` / `to`
    is never scanned. An arc whose declared range does not cover this clip is
    not this clip's continuity context.
    """
    subject_casts = {cid for cid in _subject_cids(group) if cid.startswith("cast_")}
    represented = set(represented_chr)
    represented_ord = {
        n for n in (_chr_ordinal(cid) for cid in represented_chr) if n is not None
    }
    found: list[str] = []
    for node in store.nodes(prefix="arc_"):
        fields = node.fields or {}
        owner = str(fields.get("cast_id") or "")
        if not owner.startswith("cast_") or owner not in subject_casts:
            continue
        ids, ranges = _declared_chr_ids(fields)
        if ids or ranges:
            hit = bool(ids & represented)
            if not hit and ranges and represented_ord:
                hit = any(
                    lo <= n <= hi for lo, hi in ranges for n in represented_ord
                )
            if not hit:
                continue
        if node.cid not in found:
            found.append(node.cid)
    return tuple(found)


def _clip_presence(group: ContinuousGroup) -> tuple[str, ...]:
    """`xtr_` / `crd_` the owned frames already put in shot."""
    return tuple(
        cid for cid in _subject_cids(group)
        if cid.startswith("xtr_") or cid.startswith("crd_")
    )


def _values_of(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _values_of(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _values_of(item)


def _intake_header(clip: Clip) -> str:
    """Voice / Arc / Presence lines the provider prompt must not invent."""
    lines: list[str] = []
    for voice in clip.voices:
        bits = [f"voice={voice.cast_id}"]
        for key in VOICE_FIELDS:
            value = getattr(voice, key)
            if value:
                bits.append(f"{key}={_one_line(value)}")
        if voice.age_id:
            bits.append(f"age={voice.age_id}")
        lines.append(" ".join(bits))
    if clip.active_arc:
        lines.append("active_arc=" + ",".join(clip.active_arc))
    if clip.manifested_presence:
        lines.append("manifested_presence=" + ",".join(clip.manifested_presence))
    return (chr(10).join(lines) + chr(10)) if lines else ""


def render_clip_prompts(
    store: Store,
    clip: Clip,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    _beats_cache: dict[str, list[FrameBeat]] | None = None,
) -> tuple[str, tuple[str, ...]]:
    """One provider-ready primary prompt, and its extension where one is planned.

    The grammar is the one already in this module, with the header naming the
    clip and the frames it owns rather than a single picture — which is the whole
    difference a reader of the output will see, and the reason a clip that owns
    three anchors no longer arrives as three unrelated generations.
    """
    base = getattr(store, "base", store)
    beats = _container_beats(
        store, clip.container_id,
        seconds_per_frame=seconds_per_frame, cache=_beats_cache,
    )
    order = {cid: index for index, cid in enumerate(clip.frame_ids)}
    owned = sorted(
        (beat for beat in beats if beat.frame.cid in order),
        key=lambda beat: order[beat.frame.cid],
    )
    if not owned:
        return "", ()
    container = base.node(clip.container_id)

    windows: list[int] = [clip.duration_s]
    if clip.extension is not None:
        windows.append(clip.extension.duration_s)
    cues, spans, _ = _clip_family(owned, seconds_per_frame=seconds_per_frame)

    rendered: list[str] = []
    for index, window in enumerate(windows, start=1):
        body = _render_clip_prompt(
            clip=clip,
            owned=owned,
            beats=beats,
            container_id=clip.container_id,
            container=container,
            invocation=index,
            windows=tuple(windows),
            cues=cues,
            spans=spans,
        )
        header = (
            f"clip={clip.clip_id} frames={','.join(clip.frame_ids)} "
            f"owns={len(clip.frame_ids)} "
            f"{'primary' if index == 1 else 'extension'}_duration_s={window}"
        )
        extra = _intake_header(clip)
        rendered.append(f"{header}\n{extra}{body}" if extra else f"{header}\n{body}")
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
        # One reading of this container's pictures serves the partition, the
        # completeness check and every clip's render. Nothing on this path writes
        # anything a beat is read from, so re-reading would only cost a
        # store-wide resolver build per picture per clip.
        beats_cache: dict[str, list[FrameBeat]] = {}
        clips = build_container_clips(
            store, container_id,
            seconds_per_frame=seconds_per_frame, _beats_cache=beats_cache,
        )
        if not clips:
            continue
        delivered = [f.cid for f in frames_for_container(store, container_id)]
        authored = _authored_dialogue(
            store, container_id, seconds_per_frame, _beats_cache=beats_cache,
        )
        for finding in validate_plan(clips, delivered, authored_dialogue=authored):
            findings.append({
                "kind": finding.kind, "where": finding.where, "detail": finding.detail,
            })
        plan = clip_plan_field(clips)
        for clip in clips:
            primary, extensions = render_clip_prompts(
                store, clip,
                seconds_per_frame=seconds_per_frame, _beats_cache=beats_cache,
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


def _authored_dialogue(
    store: Store,
    container_id: str,
    seconds_per_frame: float,
    *,
    _beats_cache: dict[str, list[FrameBeat]] | None = None,
) -> dict[str, str]:
    """Every line this container delivers, by canonical id, exactly as authored.

    The completeness check is opt-in because inventing a denominator would be
    worse than not checking — but the production path *has* the denominator, and
    running without it meant the one property a provider cannot recover and a
    reader cannot see the loss of was never actually measured on a real run.
    """
    authored: dict[str, str] = {}
    for beat in _container_beats(
        store, container_id,
        seconds_per_frame=seconds_per_frame, cache=_beats_cache,
    ):
        for record in _dialogue_records(beat.video, beat.sound_leaf):
            cid = record["id"]
            if cid and cid not in authored:
                authored[cid] = record["text"]
    return authored


def clip_for_frame(store: Store, container_id: str, frame_id: str) -> Clip | None:
    """The clip that generates this picture, or None if nothing owns it.

    The question a per-frame reader actually has, asked the right way round. It
    used to be *what is this frame's plan*, which presumed one generation per
    picture; the honest form is *which generation covers it*, and the answer may
    be shared with the frames either side.
    """
    for clip in build_container_clips(store, container_id):
        if frame_id in clip.frame_ids:
            return clip
    return None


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
