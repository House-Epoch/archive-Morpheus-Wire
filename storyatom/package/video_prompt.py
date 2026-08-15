"""Rendering the clip plan `video_prompt_agent` authored (wave 9).

A `frame_` is an authored visual anchor. A **clip** is one continuous
moving-image generation and may own several consecutive frames. Wave 9's agent
partitions the container into clips and authors:

* ``video_prompt`` — the primary generation, locally timed from 0.00;
* ``video_extension_prompts`` — one prospective continuation from the tail;
* ``video_prompt_plan`` — the clip plan (`storyatom.clip_plan.v1`).

**This module does not plan.** It reads the plan the agent declared, checks it
structurally, resolves the upstream context a prompt has to carry, and renders
provider-ready strings by projecting the declared timeline into the declared
windows. Which frames a clip owns, how long it runs, whether it earns an
extension, who the tail establishes, when a line is spoken — every one of those
is the agent's, and there is no fallback that answers them here.

It used to. A deterministic planner lived in this file, described as a scaffold
the agent would supersede, and `render.py` attached its output as the baseline
package path — so invented boundaries and durations became stored production
truth authored as ``package_agent``. Two planners with one contract between them
is one planner too many, and the offline one was the one running. A container
with no authored plan now reports ``waiting_for_video_plan`` and renders
nothing.

The speech arithmetic survives as a **sanity finding** measured against a
declared duration. It can say a clip cannot hold its own authored dialogue. It
is never the source of the number.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import Any

from storyatom import canon
from storyatom.package.clip import (
    EXTENSION_MAX_SECONDS,
    PRIMARY_MAX_SECONDS,
    TAIL_VISIBILITY_WINDOW_S,
    VOICE_FIELDS,
    Clip,
    ClipExtension,
    Finding,
    TimelineEntry,
    VoiceBaseline,
    validate_plan,
)
from storyatom.store.db import Node, Store

__all__ = [
    "attach_container_clip_prompts",
    "clip_for_frame",
    "dialogue_fit_findings",
    "read_container_clips",
    "render_clip_prompts",
    "resolved_context",
    "SECONDS_PER_FRAME",
    "VIDEO_PROMPT_FIELD",
    "VIDEO_PROMPT_PLAN_FIELD",
    "frames_for_container",
    "write_video_prompt",
]

VIDEO_PROMPT_FIELD = "video_prompt"
VIDEO_EXTENSION_PROMPTS_FIELD = "video_extension_prompts"
VIDEO_PROMPT_PLAN_FIELD = "video_prompt_plan"
PACKAGE_AGENT = "package_agent"
VIDEO_PROMPT_AGENT = "video_prompt_agent"
VIDEO_PROMPT_WAVE = "9"

# Seconds a silent picture is assumed to want, used only as the floor of the
# sanity estimate below. Not a duration anything here assigns to a clip.
SECONDS_PER_FRAME = 2.0

# The speech model, kept for one purpose: measuring whether a **declared**
# window can hold the dialogue it carries. It once produced durations, which
# was a runtime deciding pacing — and pacing is performance, so a
# words-per-second constant is a reasonable check and a poor author.
#
# The numbers mirror the native video prompt timing policy: measured speech,
# punctuation and turn pauses, and a short lead-in before the first word.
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
# One picture, as the graph declares it
# --------------------------------------------------------------------------- #


@dataclass
class FrameBeat:
    """One picture's package snapshot, for grounding a prompt.

    Everything here is read from the graph. There is deliberately no `t0`,
    `t1`, `clip_s`, `transition` or `continuous_with_prev`: those were a
    runtime's opinion about when this picture ran and whether it continued the
    one before it, and both are the agent's to declare. What survives is what
    the frame itself says — where it is, who is in it, what camera it names,
    which lines it carries.
    """

    index: int
    frame: Node
    order: int
    loc: str
    cond: str
    place_id: str
    camera_key: str  # shot|angle|view, as the frame declares them
    dlg_ids: list[str]
    video: dict[str, Any]
    sound_leaf: dict[str, Any]
    image: dict[str, Any]


def _collect_beats(
    store: Store,
    frames: list[Node],
    *,
    seconds_per_frame: float,
) -> list[FrameBeat]:
    from storyatom.package.media import package_picture

    beats: list[FrameBeat] = []
    for index, frame in enumerate(frames):
        kind = "panel" if frame.cid.startswith("panel_") else "frame"
        pack = package_picture(store, frame, picture_kind=kind)
        media = pack.get("media") or {}
        video = (media.get("video") or {}).get("fields") or {}
        sound_leaf = (media.get("sound") or {}).get("fields") or {}
        image = (media.get("image") or {}).get("fields") or {}

        order = (frame.fields or {}).get("delivery_order")
        if order is None:
            order = index + 1
        try:
            order_i = int(order)
        except (TypeError, ValueError):
            order_i = index + 1

        loc = _location_token(video, image, frame)
        beats.append(
            FrameBeat(
                index=index,
                frame=frame,
                order=order_i,
                loc=loc,
                cond=_condition_token(image, video),
                place_id=_place_id(loc),
                camera_key=_camera_key(frame, video, image),
                dlg_ids=_dialogue_ids(video, sound_leaf, frame),
                video=video,
                sound_leaf=sound_leaf,
                image=image,
            )
        )
    return beats


def _camera_key(
    frame: Node,
    video: dict[str, Any],
    image: dict[str, Any],
) -> str:
    """The camera setup this frame declares: shot | angle | view.

    A read, not a judgement. It once fed `_same_camera_shot`, which decided
    whether two pictures belonged in one clip — that decision is the agent's and
    is gone. This is grounding: the provider is told what camera the frame names.
    Empty fields are omitted so a missing angle does not read as a declared one.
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
        # No `transition=` line. It used to say open/hold/cut/move, computed by
        # comparing this frame's camera to the previous one's — a runtime
        # deciding where the editorial cuts fall. How the generation moves
        # between anchors is declared on the clip's own timeline.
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
) -> str:
    """One provider invocation, grounded on every frame the clip owns.

    Two things this does **not** do, and both were defects rather than
    omissions.

    It does not ground on the opening frame alone. A clip owns several anchors,
    and a prompt describing only the first hands the provider a window sized
    from all of them and the material of one — the rest paid for in clock and
    never said. Every owned picture contributes its grounding block.

    It does not compute a timeline. The frame, action and dialogue rows are the
    agent's declared timeline projected into this invocation's window: entries
    that fall inside it, rebased to a local clock starting at zero. A renderer
    that recomputed timing would disagree with the plan it is rendering, and the
    provider would be the place that difference surfaced.
    """
    duration = windows[invocation - 1]
    primary = invocation == 1
    entries = clip.timeline if primary else (
        clip.extension.timeline if clip.extension is not None else ()
    )
    opener = owned[0]
    ceiling = PRIMARY_MAX_SECONDS if primary else EXTENSION_MAX_SECONDS
    spoken = [entry for entry in entries if entry.kind == "dialogue"]
    dialogue_token = ",".join(
        dict.fromkeys(e.dialogue_id for e in spoken if e.dialogue_id)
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

    lines.extend(_declared_rows(
        entries,
        block="frame_timeline",
        kinds=("frame_hold", "frame_transition", "frame_reached", "cut"),
        row=lambda e: (
            f"frame_t={_seconds(e.start)}-{_seconds(e.end)}s kind={e.kind} "
            f"frames={','.join(e.frame_ids) or '—'}"
        ),
        empty=(
            f"frame_t=0.00-{duration:.2f}s kind=frame_hold "
            f"frames={opener.frame.cid} declared=false"
        ),
    ))

    lines.extend(_declared_rows(
        entries,
        block="action_timeline",
        kinds=("action", "reaction", "camera_motion"),
        row=lambda e: (
            f"action_t={_seconds(e.start)}-{_seconds(e.end)}s kind={e.kind} "
            f"frames={','.join(e.frame_ids) or '—'} detail={e.text or '—'}"
        ),
        empty=(
            f"action_t=0.00-{duration:.2f}s frame={opener.frame.cid} "
            "detail=hold the authored pose and environment naturally declared=false"
        ),
    ))

    lines.extend(_declared_rows(
        entries,
        block="dialogue_timeline",
        kinds=("dialogue",),
        row=_dialogue_row,
        empty="dialogue=(none)",
    ))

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


def _seconds(value: Any) -> str:
    """A declared timestamp, printed as declared rather than repaired.

    A non-numeric start or end reaches here because the plan declared one, and
    `validate_plan` has already reported it. Printing it verbatim keeps the
    prompt and the finding describing the same document; substituting zero would
    make the prompt look well-formed and leave the finding unexplainable.
    """
    return f"{value:.2f}" if isinstance(value, (int, float)) else str(value)


def _declared_rows(
    entries: tuple[TimelineEntry, ...],
    *,
    block: str,
    kinds: tuple[str, ...],
    row: Any,
    empty: str,
) -> list[str]:
    """One timeline block, rendered from what the agent declared.

    A block with nothing declared says so with `declared=false` rather than
    quietly showing a runtime-invented default as though it were authored. The
    provider still gets something usable, and a reader can tell which it is.
    """
    chosen = [entry for entry in entries if entry.kind in kinds]
    chosen.sort(key=lambda e: (
        e.start if isinstance(e.start, (int, float)) else 0.0,
        e.end if isinstance(e.end, (int, float)) else 0.0,
    ))
    return [block] + [f"  {row(entry)}" for entry in chosen] if chosen else [
        block, f"  {empty}"
    ]


def _dialogue_row(entry: TimelineEntry) -> str:
    bits = [f"dialogue_t={_seconds(entry.start)}-{_seconds(entry.end)}s"]
    if entry.dialogue_id:
        bits.append(f"dlg={entry.dialogue_id}")
    if entry.speaker:
        bits.append(f"speaker={entry.speaker}")
    if entry.frame_ids:
        bits.append(f"frames={','.join(entry.frame_ids)}")
    bits.append(f"text={entry.text}" if entry.text else "text=—")
    return " ".join(bits)


def write_video_prompt(
    store: Store,
    picture_id: str,
    prompt: str,
    *,
    extension_prompts: tuple[str, ...] | list[str] = (),
    run: str = "package",
    author: str = VIDEO_PROMPT_AGENT,
) -> str | None:
    """Write the rendered prompts onto `video_{picture}`. Returns cid or None.

    Prompts only. This took a `prompt_plan` while the package layer had a
    planner, and leaving the parameter in place would leave the door open —
    package code writing a clip plan is the thing that had to stop, and a
    keyword nobody currently passes is how it comes back. The plan is the
    agent's patch.
    """
    video_cid = f"video_{picture_id}"
    node = store.node(video_cid)
    if node is None:
        return None
    fields = dict(node.fields or {})
    fields[VIDEO_PROMPT_FIELD] = prompt
    fields[VIDEO_EXTENSION_PROMPTS_FIELD] = list(extension_prompts)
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
# Clip ownership — read, never chosen
# --------------------------------------------------------------------------- #
#
# The unit of one generation is the **clip**, which may own several consecutive
# authored frames. Every semantic decision about one — which frames it owns, how
# long it runs, whether it earns an extension, who the tail establishes, when the
# camera arrives at an anchor, when a line is spoken — belongs to
# `video_prompt_agent`, and nothing here makes any of them.
#
# This module previously carried a deterministic planner and called it a
# scaffold: a floor the agent would supersede, kept so an offline run produced
# something rather than nothing. That framing was wrong, and the reason is
# structural rather than aesthetic. `render.py` attached its output as the
# baseline package path, so the numbers it invented became stored production
# truth authored as `package_agent` — a second planner with a different answer to
# every question the contract assigns to one authority. A run with no plan
# reporting success on a manufactured one is worse than a run that says the plan
# is missing.
#
# So what is deterministic here is what a runtime may own: **parse, validate,
# serialize, report**. The speech arithmetic survives only as a sanity finding
# measured *against* a declared duration — it can say a clip cannot hold its own
# dialogue; it may never be the source of the number.
#
# Voice, Arc, and Presence are resolved as context for the prompt, through the
# canonical upstream contracts rather than a second reading of them here.


def read_container_clips(
    store: Store,
    container_id: str,
    *,
    _beats_cache: dict[str, list[FrameBeat]] | None = None,
) -> tuple[list[Clip], list[Finding]]:
    """The clips `video_prompt_agent` authored for this container, as declared.

    The plan lands on the `video_` leaf of the frame that opens each clip, so
    this reads every leaf the container delivers and takes the clips it finds.
    Nothing is chosen and nothing is filled in: a clip with no duration is a
    finding, not a duration this function picks.

    Returns the clips in declared sequence together with everything wrong with
    how they were *declared* — malformed payloads, unparseable entries, a
    container with no plan at all. Whether the declared answer is any good is
    `validate_plan`'s question and it is asked separately.
    """
    findings: list[Finding] = []
    payloads: list[tuple[str, dict[str, Any]]] = []
    for frame in frames_for_container(store, container_id):
        node = store.node(f"video_{frame.cid}")
        if node is None:
            continue
        payload = (node.fields or {}).get(VIDEO_PROMPT_PLAN_FIELD)
        if payload in (None, "", {}, []):
            continue
        if not isinstance(payload, dict):
            findings.append(Finding(
                "clip_plan_malformed", frame.cid,
                f"{VIDEO_PROMPT_PLAN_FIELD} is {type(payload).__name__}, not an object",
            ))
            continue
        payloads.append((frame.cid, payload))

    if not payloads:
        findings.append(Finding(
            "waiting_for_video_plan", container_id,
            "no video_prompt_agent clip plan for this container; "
            "the plan is authored, never manufactured",
        ))
        return [], findings

    clips: dict[str, Clip] = {}
    order: dict[str, tuple[int, str]] = {}
    for where, payload in payloads:
        declared = payload.get("clips")
        if not isinstance(declared, list):
            findings.append(Finding(
                "clip_plan_malformed", where, "clips is not a list",
            ))
            continue
        for index, entry in enumerate(declared):
            if not isinstance(entry, dict):
                findings.append(Finding(
                    "clip_plan_malformed", where, f"clip {index} is not an object",
                ))
                continue
            clip, problems = _clip_from_field(entry, container_id, where)
            findings.extend(problems)
            if clip is None:
                continue
            # One plan may be written onto several leaves; a clip declared twice
            # identically is that, not two clips. A clip_id declared twice with
            # different content is a disagreement nothing here may resolve.
            existing = clips.get(clip.clip_id)
            if existing is not None:
                if existing != clip:
                    findings.append(Finding(
                        "clip_declared_twice", clip.clip_id,
                        f"{where} declares it differently from "
                        f"{order[clip.clip_id][1]}",
                    ))
                continue
            clips[clip.clip_id] = clip
            sequence = entry.get("sequence")
            order[clip.clip_id] = (
                sequence if isinstance(sequence, int) else 10**9, where,
            )
    return (
        sorted(clips.values(), key=lambda c: (order[c.clip_id][0], c.clip_id)),
        findings,
    )


def _clip_from_field(
    entry: dict[str, Any], container_id: str, where: str
) -> tuple[Clip | None, list[Finding]]:
    """One declared clip, parsed exactly as written.

    Types are checked and nothing is coerced. A duration written as `"8"` is not
    quietly read as eight seconds: the contract says whole seconds and a string
    that looks like one is a declaration this layer should report rather than
    interpret, because interpreting it is how a plan and its validation end up
    disagreeing about what was declared.
    """
    problems: list[Finding] = []
    clip_id = entry.get("clip_id")
    if not isinstance(clip_id, str) or not clip_id:
        problems.append(Finding("clip_plan_malformed", where, "clip has no clip_id"))
        return None, problems

    frame_ids = entry.get("frame_ids")
    if not isinstance(frame_ids, list) or not all(
        isinstance(cid, str) for cid in frame_ids
    ):
        problems.append(Finding(
            "clip_plan_malformed", clip_id, "frame_ids is not a list of ids",
        ))
        return None, problems

    extension_field = entry.get("extension")
    extension: ClipExtension | None = None
    if isinstance(extension_field, dict):
        extension = ClipExtension(
            required=bool(extension_field.get("required")),
            duration_s=extension_field.get("duration_s"),  # type: ignore[arg-type]
            source=str(extension_field.get("source") or "primary_tail"),
            tail_visibility_window_s=extension_field.get(
                "tail_visibility_window_s", TAIL_VISIBILITY_WINDOW_S
            ),
            required_visible_cast=_str_tuple(
                extension_field.get("required_visible_cast")
            ),
            timeline=_timeline_from_field(extension_field.get("timeline")),
        )
    elif extension_field not in (None, {}):
        problems.append(Finding(
            "clip_plan_malformed", clip_id, "extension is neither an object nor null",
        ))

    return Clip(
        clip_id=clip_id,
        frame_ids=tuple(frame_ids),
        duration_s=entry.get("duration_s"),  # type: ignore[arg-type]
        timeline=_timeline_from_field(entry.get("timeline")),
        extension=extension,
        tail_visible_cast=_str_tuple(entry.get("tail_visible_cast")),
        container_id=str(entry.get("container_id") or container_id),
        represented_chr=_str_tuple(entry.get("represented_chr")),
        voices=_voices_from_field(entry.get("voices")),
        active_arc=_str_tuple(entry.get("active_arc")),
        manifested_presence=_str_tuple(entry.get("manifested_presence")),
    ), problems


def _str_tuple(value: Any) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item) for item in value if isinstance(item, str))


def _timeline_from_field(value: Any) -> tuple[TimelineEntry, ...]:
    """Declared moments, in the order declared.

    Entries that are not objects are dropped rather than guessed at; the
    structural checks then see a timeline shorter than the clip needs, which is
    the finding a reader can act on. An entry whose start or end is not a number
    keeps its declared value so `validate_plan` reports the type rather than this
    parser silently substituting zero.
    """
    if not isinstance(value, list):
        return ()
    entries: list[TimelineEntry] = []
    for row in value:
        if not isinstance(row, dict):
            continue
        entries.append(TimelineEntry(
            kind=str(row.get("kind") or ""),
            start=row.get("start"),  # type: ignore[arg-type]
            end=row.get("end"),  # type: ignore[arg-type]
            frame_ids=_str_tuple(row.get("frame_ids")),
            dialogue_id=(
                row["dialogue_id"] if isinstance(row.get("dialogue_id"), str) else None
            ),
            speaker=row["speaker"] if isinstance(row.get("speaker"), str) else None,
            text=str(row.get("text") or ""),
        ))
    return tuple(entries)


def _voices_from_field(value: Any) -> tuple[VoiceBaseline, ...]:
    if not isinstance(value, list):
        return ()
    voices: list[VoiceBaseline] = []
    for row in value:
        if not isinstance(row, dict):
            continue
        voices.append(VoiceBaseline(
            cast_id=str(row.get("cast_id") or ""),
            pitch=str(row.get("pitch") or ""),
            timbre=str(row.get("timbre") or ""),
            tone=str(row.get("tone") or ""),
            delivery=str(row.get("delivery") or ""),
            age_id=str(row.get("age_id") or ""),
        ))
    return tuple(voices)


# --------------------------------------------------------------------------- #
# Sanity findings — measured against the declaration, never substituted for it
# --------------------------------------------------------------------------- #


def dialogue_fit_findings(
    store: Store,
    clips: list[Clip],
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    _beats_cache: dict[str, list[FrameBeat]] | None = None,
) -> list[Finding]:
    """Report a clip whose declared windows cannot hold its own authored lines.

    This is the whole of what the old speech model is still allowed to do. It
    used to *produce* durations, which is a runtime choosing pacing; a measured
    estimate is a reasonable sanity check and a terrible author, because timing
    is performance — hesitation, interruption, grief, comedy — and none of that
    is in a words-per-second constant.

    So the finding is one-sided on purpose. A clip declared **longer** than the
    arithmetic expects is not reported: an agent holding a silence after a line
    is doing its job. Only a clip too short to say what it is carrying is a
    problem, and even then the fix is the agent's — a different boundary or a
    preplanned extension, never a shorter line.
    """
    findings: list[Finding] = []
    for clip in clips:
        if not isinstance(clip.duration_s, int) or isinstance(clip.duration_s, bool):
            continue  # a non-integer duration is already `_durations`' finding
        beats = _owned_beats(
            store, clip, seconds_per_frame=seconds_per_frame, cache=_beats_cache
        )
        if not beats:
            continue
        wanted = sum(
            _unclamped_seconds_for_dialogue(
                beat.video, beat.sound_leaf, default_seconds=seconds_per_frame
            )
            for beat in beats
        )
        declared = clip.duration_s + (
            clip.extension.duration_s
            if clip.extension is not None
            and isinstance(clip.extension.duration_s, int)
            and not isinstance(clip.extension.duration_s, bool)
            else 0
        )
        if wanted - declared > 1.0:
            findings.append(Finding(
                "declared_duration_may_not_hold_dialogue", clip.clip_id,
                f"the authored material measures about {wanted:.0f}s and the "
                f"declared windows total {declared}s; move the boundary or plan "
                "an extension, never compress the line",
            ))
    return findings


# --------------------------------------------------------------------------- #
# Resolved context — consumed from upstream, not re-derived
# --------------------------------------------------------------------------- #


def _owned_beats(
    store: Store,
    clip: Clip,
    *,
    seconds_per_frame: float,
    cache: dict[str, list[FrameBeat]] | None = None,
) -> list[FrameBeat]:
    """The clip's own pictures, in the order the clip declares owning them."""
    beats = _container_beats(
        store, clip.container_id, seconds_per_frame=seconds_per_frame, cache=cache
    )
    order = {cid: index for index, cid in enumerate(clip.frame_ids)}
    return sorted(
        (beat for beat in beats if beat.frame.cid in order),
        key=lambda beat: order[beat.frame.cid],
    )


def _cast_at_age(beats: list[FrameBeat]) -> dict[str, str]:
    """Which `age_` each `cast_` is shown at, from the resolved binding.

    Read off the package leaf's `cast` tags — `"cast_x at age_y · state_z"` —
    which `_resolve_subjects` produced by binding the two explicitly, per subject
    entry, from what the frame declared.

    The previous reading walked the raw `subjects` strings and paired an `age_`
    with whichever `cast_` it had seen most recently. That is adjacency standing
    in for a relation: reorder the list, or write a bare `age_` beside two cast
    members, and somebody is shown at somebody else's stage. The binding already
    exists upstream and is not this layer's to infer.
    """
    pairs: dict[str, str] = {}
    for beat in beats:
        for tag in (beat.video.get("cast") or beat.image.get("cast") or []):
            text = str(tag)
            cast_part, separator, rest = text.partition(" at ")
            if not separator:
                continue
            cast_id = cast_part.strip().split()[0] if cast_part.strip() else ""
            age_id = rest.split("·")[0].strip().split()[0] if rest.strip() else ""
            if cast_id.startswith("cast_") and age_id.startswith("age_"):
                pairs.setdefault(cast_id, age_id)
    return pairs


def _clip_voices(
    store: Store, beats: list[FrameBeat]
) -> tuple[VoiceBaseline, ...]:
    """Canonical voice per speaker, from the resolved voice cards.

    The baseline is the `voice` block the sound leaf already resolved off
    `cast_` — four declared fields, nothing parsed from prose. An `age_` the
    frame bound this person to overlays only the fields it actually declares;
    the rest stay on the baseline, because a stage variation is a variation and
    not a new voice.
    """
    at_age = _cast_at_age(beats)
    voices: list[VoiceBaseline] = []
    seen: set[str] = set()
    for beat in beats:
        for card in beat.sound_leaf.get("speakers") or []:
            if not isinstance(card, dict):
                continue
            cast_id = str(card.get("cast_id") or "")
            if not cast_id.startswith("cast_") or cast_id in seen:
                continue
            seen.add(cast_id)
            fields = dict(card.get("voice") or {})
            age_id = at_age.get(cast_id, "")
            if age_id:
                age = store.node(age_id)
                if age is not None:
                    declared = age.fields or {}
                    for key in VOICE_FIELDS:
                        overlay = str(declared.get(key) or "").strip()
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


def _clip_events(beats: list[FrameBeat]) -> tuple[str, ...]:
    """The `chr_` this clip represents, in the order its frames meet them."""
    found: list[str] = []
    for beat in beats:
        evt = (beat.frame.fields or {}).get("evt_id")
        for _, _, cid in canon.find_cids(str(evt or "")):
            if cid.startswith("chr_") and cid not in found:
                found.append(cid)
    return tuple(found)


def _clip_arcs(
    store: Store, beats: list[FrameBeat], represented_chr: tuple[str, ...]
) -> tuple[tuple[str, ...], list[Finding]]:
    """Active `arc_` for this clip's cast, through the canonical range API.

    Arc phases declare a `chr_` span, and asking whether an event falls inside
    one is a containment test that lives in `graph.navigate.active_progression`
    — the other direction of the relation `arc_.progression` declares, computed
    once, in the layer that owns it.

    This used to be re-implemented here: local field-name guessing plus digit
    extraction from a `chr_` id. Two things were wrong with it beyond the
    duplication. It read `chr_start` / `chr_end` where the Arc contract declares
    `from_chr` / `to_chr`, so against real Arc data it attached nothing at all.
    And stripping digits out of a cid is not the padded-ordinal comparison the
    canon rule exists to make safe — it silently widens across namespaces and
    compound ids.

    Where the canonical API is not present, this **reports** rather than falls
    back. A second interpretation of range semantics is the thing the review
    asked to remove, and an approximate one that disagrees with upstream is worse
    than an honest gap.
    """
    cast_ids = sorted({
        voice.cast_id for voice in _clip_voices(store, beats) if voice.cast_id
    })
    try:
        from storyatom.graph.navigate import active_progression
    except ImportError:
        return (), [Finding(
            "arc_resolution_unavailable", "",
            "graph.navigate.active_progression is not present in this tree; "
            "active arc_ continuity needs the canonical range API rather than a "
            "second reading of progression ranges here",
        )]
    found: list[str] = []
    for cid in represented_chr:
        for arc, _bullet in active_progression(store, cid, cast_ids=cast_ids):
            if arc.cid not in found:
                found.append(arc.cid)
    return tuple(found), []


def _clip_presence(beats: list[FrameBeat]) -> tuple[str, ...]:
    """`xtr_` / `crd_` the owned frames already put in shot.

    Read off the resolved leaf, where the picture's extras and crowds are
    already separated from its cast. Never a walk of `applies[]`: applicability
    is who *could* be in the room, manifestation is who the frame put there, and
    a crowd wave 6 left off-camera stays off-camera.
    """
    found: list[str] = []
    for beat in beats:
        for key in ("extras", "crowds"):
            for cid in beat.video.get(key) or beat.image.get(key) or []:
                text = str(cid).split()[0] if str(cid).strip() else ""
                if text.startswith(("xtr_", "crd_")) and text not in found:
                    found.append(text)
    return tuple(found)


def resolved_context(
    store: Store,
    clip: Clip,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    _beats_cache: dict[str, list[FrameBeat]] | None = None,
) -> tuple[Clip, list[Finding]]:
    """The declared clip with its upstream context attached for rendering.

    Voice, Arc and Presence are **context the prompt carries**, not decisions —
    so they are resolved from the graph rather than taken on trust, and they fill
    only what the plan left empty. Where the agent declared them, the
    declaration stands and `validate_plan` is what checks it.
    """
    beats = _owned_beats(
        store, clip, seconds_per_frame=seconds_per_frame, cache=_beats_cache
    )
    if not beats:
        return clip, []
    represented = clip.represented_chr or _clip_events(beats)
    arcs, findings = (
        (clip.active_arc, []) if clip.active_arc
        else _clip_arcs(store, beats, represented)
    )
    return replace(
        clip,
        represented_chr=represented,
        voices=clip.voices or _clip_voices(store, beats),
        active_arc=arcs,
        manifested_presence=clip.manifested_presence or _clip_presence(beats),
    ), findings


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
    """The provider prompts for one **already-authored** clip.

    Both invocations are projections of the agent's declared timeline into the
    windows the agent declared. Nothing here decides when a line is spoken, when
    the camera arrives at an anchor, or how long anything runs — a renderer that
    recomputed any of those would be a second planner wearing a serializer's
    clothes, and the two answers would differ precisely where the material is
    hardest.

    What is deterministic is the grounding: the container, every frame the clip
    owns, its `mov_`, its sound and edges, and the resolved voice/arc/presence
    context. That is serialization of authored graph content, which is what a
    runtime may do.
    """
    base = getattr(store, "base", store)
    beats = _container_beats(
        store, clip.container_id,
        seconds_per_frame=seconds_per_frame, cache=_beats_cache,
    )
    owned = _owned_beats(
        store, clip, seconds_per_frame=seconds_per_frame, cache=_beats_cache
    )
    if not owned:
        return "", ()
    container = base.node(clip.container_id)

    windows: list[int] = [clip.duration_s]
    if clip.extension is not None:
        windows.append(clip.extension.duration_s)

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
    """Render provider prompts for the clips the Video agent authored.

    **This path never manufactures a plan.** A container the agent has not
    planned yet produces `waiting_for_video_plan` and no prompt at all, which is
    the honest answer: a run that reports success on a runtime-invented partition
    has stored a second planner's output as production truth, authored under
    somebody else's name, and nothing downstream can tell.

    The plan itself is left exactly as the agent wrote it. Only `video_prompt`
    and `video_extension_prompts` are written, both onto the leaf of the frame
    that opens each clip. Which clip covers a frame is a question the plan
    already answers, so no covered leaf carries a second copy of that truth.

    Findings are returned rather than raised, and nothing is repaired.
    """
    base = getattr(store, "base", store)
    names = containers if containers is not None else _containers_with_frames(base)
    written: list[str] = []
    findings: list[dict[str, str]] = []

    def report(items: list[Finding]) -> None:
        for finding in items:
            findings.append({
                "kind": finding.kind, "where": finding.where, "detail": finding.detail,
            })

    for container_id in names:
        # One reading of this container's pictures serves the fit check and every
        # clip's render. Nothing on this path writes anything a beat is read
        # from, so re-reading would only cost a store-wide resolver build per
        # picture per clip.
        beats_cache: dict[str, list[FrameBeat]] = {}
        clips, problems = read_container_clips(
            store, container_id, _beats_cache=beats_cache
        )
        report(problems)
        if not clips:
            continue

        delivered = [f.cid for f in frames_for_container(store, container_id)]
        authored = _authored_dialogue(
            store, container_id, seconds_per_frame, _beats_cache=beats_cache,
        )
        report(validate_plan(clips, delivered, authored_dialogue=authored))
        report(dialogue_fit_findings(
            store, clips,
            seconds_per_frame=seconds_per_frame, _beats_cache=beats_cache,
        ))

        for clip in clips:
            if not clip.frame_ids:
                continue
            resolved, gaps = resolved_context(
                store, clip,
                seconds_per_frame=seconds_per_frame, _beats_cache=beats_cache,
            )
            report(gaps)
            primary, extensions = render_clip_prompts(
                store, resolved,
                seconds_per_frame=seconds_per_frame, _beats_cache=beats_cache,
            )
            if not primary:
                continue
            owner = write_video_prompt(
                store, clip.frame_ids[0], primary,
                extension_prompts=extensions,
                run=run, author=author,
            )
            if owner is not None:
                written.append(owner)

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

    Answered from the authored plan, which is the single account of what gets
    generated. Coverage was briefly also written onto each covered leaf as
    `generated_by_clip`; two records of one truth is one record too many, and
    that one was an undeclared field besides.
    """
    clips, _ = read_container_clips(store, container_id)
    for clip in clips:
        if frame_id in clip.frame_ids:
            return clip
    return None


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
