"""Clip ownership — the unit of one continuous moving-image generation.

A `frame_` is an authored visual anchor. A **clip** is one continuous generation,
and the two are not the same size. One clip may maintain, transition through, or
arrive at several consecutive authored frames; a new frame does not by itself
mean a new clip. That distinction is the whole of this module, and the reason it
is a model of its own rather than a grouping pass over the old one.

The layer this replaces planned per picture. `FrameVideoPromptPlan` was one plan
per `frame_`, and its `ContinuousGroup` was a stitching window *inside* one
picture's plan rather than an ownership unit — so *what is one generation* had two
answers in the system, and the per-frame one was the answer the store carried.
Grouping on top of that would have left both.

**The runtime validates structure. It does not choose.** Everything here is a
check or a serialization: partition integrity, duration type and range, timestamps
inside their own provider window, refs that resolve, dialogue that survives whole,
and a tail an extension can actually continue from. Which frames belong together,
how long a clip runs, whether a beat earns an extension or a cut, how a line is
delivered — every one of those is the agent's, and a deterministic answer to any
of them would be this layer taking authority the graph gives somebody else.

That boundary is why the duration contract is **checked and never computed**. A
planner in the package layer derived seconds from a speech model and camera
continuity, and `render.py` stored its answers as production truth — a second
authority for every question above. It is gone; `video_prompt.py` now reads the
plan the agent authored and reports what is wrong with it. The same arithmetic
survives only as a sanity finding: a clip whose declared duration cannot hold its
own authored dialogue is something to say, not a number to overwrite.

Voice, Arc, and Presence ride as **resolved context**, never as invented
performance, and they are resolved through the contracts upstream that own them
rather than read a second time here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "EXTENSION_MAX_SECONDS",
    "EXTENSION_MIN_SECONDS",
    "PRIMARY_MAX_SECONDS",
    "PRIMARY_MIN_SECONDS",
    "TAIL_VISIBILITY_WINDOW_S",
    "TIMELINE_KINDS",
    "VOICE_FIELDS",
    "Clip",
    "ClipExtension",
    "Finding",
    "TimelineEntry",
    "VoiceBaseline",
    "clip_plan_field",
    "timeline_field",
    "validate_partition",
    "validate_plan",
]

#: The provider's window for a primary clip, in whole seconds. Ceilings rather
#: than targets: a primary need not reach ten before an extension is used, and
#: the number a clip carries comes from the action, the dialogue, the camera, the
#: emotional timing and the performance — never from the limit.
PRIMARY_MIN_SECONDS = 2
PRIMARY_MAX_SECONDS = 10

#: An extension is a provider continuation from the primary's tail — the same
#: semantic clip family, not a second clip — so it has its own, wider window.
EXTENSION_MIN_SECONDS = 2
EXTENSION_MAX_SECONDS = 15

#: How much of the primary's tail an extension can actually see. Any cast whose
#: identity or performance the extension needs must be visibly established inside
#: this window: a continuation is grounded on the tail, and a body that is not in
#: it is a body the provider has to invent.
TAIL_VISIBILITY_WINDOW_S = 3

#: Canonical vocal identity. Copied from declared `cast_` / `age_` fields;
#: never inferred from line text or scene mood.
VOICE_FIELDS: tuple[str, ...] = ("pitch", "timbre", "tone", "delivery")

#: What one entry on the unified timeline is doing. Exact spellings may evolve;
#: the distinctions must survive, because they are the difference between a clip
#: that holds an authored frame, one that travels toward it, one that arrives at
#: it, and one that cuts.
TIMELINE_KINDS: tuple[str, ...] = (
    "frame_hold",
    "frame_transition",
    "frame_reached",
    "cut",
    "action",
    "dialogue",
    "reaction",
    "camera_motion",
)


@dataclass(frozen=True)
class Finding:
    """One structural problem, named where it is and never repaired.

    A finding is the whole output of this layer when something is wrong.
    Repairing a duration or dropping an unowned frame would be the runtime
    authoring, and the failure it would hide — a picture nothing generates — is
    exactly the kind this system keeps discovering after the fact.
    """

    kind: str
    where: str
    detail: str


@dataclass(frozen=True)
class TimelineEntry:
    """One moment inside a clip's own local clock."""

    kind: str
    start: float
    end: float
    #: The authored frames this moment maintains, travels toward, reaches or cuts
    #: to. Every entry tags them explicitly — a timeline that did not say which
    #: anchor it was on would leave the provider to infer it from ordering.
    frame_ids: tuple[str, ...] = ()
    dialogue_id: str | None = None
    speaker: str | None = None
    text: str = ""


@dataclass(frozen=True)
class VoiceBaseline:
    """Canonical vocal identity for one speaker, copied from the graph.

    The four fields are identity. Delivery may later be *shaped* by authored
    Arc/Movement context in the prompt; the identity itself is never rewritten
    here, because that would be a different character arriving in the same body.
    """

    cast_id: str
    pitch: str = ""
    timbre: str = ""
    tone: str = ""
    delivery: str = ""
    age_id: str = ""

    def as_field(self) -> dict[str, str]:
        payload = {
            "cast_id": self.cast_id,
            "pitch": self.pitch,
            "timbre": self.timbre,
            "tone": self.tone,
            "delivery": self.delivery,
        }
        if self.age_id:
            payload["age_id"] = self.age_id
        return payload


@dataclass(frozen=True)
class ClipExtension:
    """A provider continuation from the primary tail — same clip family."""

    required: bool
    duration_s: int
    source: str = "primary_tail"
    tail_visibility_window_s: int = TAIL_VISIBILITY_WINDOW_S
    required_visible_cast: tuple[str, ...] = ()
    timeline: tuple[TimelineEntry, ...] = ()


@dataclass(frozen=True)
class Clip:
    """One continuous generation, owning one or more consecutive frames."""

    clip_id: str
    frame_ids: tuple[str, ...]
    duration_s: int
    timeline: tuple[TimelineEntry, ...] = ()
    extension: ClipExtension | None = None
    #: Cast visibly established in the final `TAIL_VISIBILITY_WINDOW_S` seconds of
    #: the primary, as the agent staged it. The runtime checks the extension's
    #: requirement against this; it never populates it, because deciding who the
    #: camera can see at second seven is staging.
    tail_visible_cast: tuple[str, ...] = ()
    container_id: str = ""
    represented_chr: tuple[str, ...] = ()
    #: Voice identity copied from `cast_` / `age_`. Empty when the graph has not
    #: declared the four fields — reported as a gap, never filled from mood.
    voices: tuple[VoiceBaseline, ...] = ()
    #: Arc nodes that already cover this clip's represented `chr_` / cast.
    #: Continuity context only; never a source of new action.
    active_arc: tuple[str, ...] = ()
    #: `xtr_` / `crd_` the owned frames already manifested. Inherited, never
    #: rebuilt from raw `applies[]`.
    manifested_presence: tuple[str, ...] = ()

    @property
    def total_duration_s(self) -> int:
        """Derived, and never authoritative.

        The primary and the extension are two separate provider invocations with
        two separate windows. Storing only a total and splitting it later is how a
        timeline ends up crossing a boundary the provider will not cross.
        """
        return self.duration_s + (self.extension.duration_s if self.extension else 0)


# --------------------------------------------------------------------------- #
# The partition
# --------------------------------------------------------------------------- #

def validate_partition(clips: list[Clip], delivered: list[str]) -> list[Finding]:
    """Every delivered frame owned exactly once, consecutively, in order.

    `delivered` is the container's frames in delivery order — the order the viewer
    meets them and the order wave 6 authored them in. Four ways a partition fails,
    each silent downstream:

    - a frame **owned twice** is a picture generated twice and cut in twice;
    - a frame **owned by nobody** is an authored composition the finished piece
      never shows, and nothing later can tell, because the clips are the only
      account of what gets generated;
    - a clip whose frames are **not consecutive** claims one continuous
      generation across a gap the provider must invent its way over;
    - clips **out of delivery order** reorder the piece.

    Reported, never reconciled. There is no correct repair for two clips claiming
    one frame: picking either is choosing what the viewer sees.
    """
    findings: list[Finding] = []
    position = {cid: index for index, cid in enumerate(delivered)}

    seen: dict[str, str] = {}
    for clip in clips:
        if not clip.frame_ids:
            findings.append(Finding(
                "clip_owns_nothing", clip.clip_id,
                "a clip owning no frame is a generation of nothing",
            ))
            continue
        for cid in clip.frame_ids:
            if cid not in position:
                findings.append(Finding(
                    "frame_not_delivered", clip.clip_id,
                    f"{cid} is not a frame this container delivers",
                ))
            elif cid in seen:
                findings.append(Finding(
                    "frame_owned_twice", clip.clip_id,
                    f"{cid} is already owned by {seen[cid]}",
                ))
            else:
                seen[cid] = clip.clip_id

        indices = [position[cid] for cid in clip.frame_ids if cid in position]
        if indices and indices != sorted(indices):
            findings.append(Finding(
                "frames_out_of_order", clip.clip_id,
                "frame order inside a clip is delivery order",
            ))
        elif indices and indices != list(range(indices[0], indices[0] + len(indices))):
            findings.append(Finding(
                "frames_not_consecutive", clip.clip_id,
                "one continuous generation cannot span a gap in delivery order",
            ))

    unowned = [cid for cid in delivered if cid not in seen]
    if unowned:
        findings.append(Finding(
            "frames_unowned", "",
            f"{len(unowned)} authored frame(s) no clip generates: "
            + ", ".join(unowned[:8]) + (" …" if len(unowned) > 8 else ""),
        ))

    starts = [
        min((position[cid] for cid in clip.frame_ids if cid in position), default=-1)
        for clip in clips
    ]
    if starts != sorted(starts):
        findings.append(Finding(
            "clips_out_of_order", "",
            "clips are delivered in the order their frames are",
        ))
    return findings


# --------------------------------------------------------------------------- #
# Durations, timelines, tail, dialogue, intakes
# --------------------------------------------------------------------------- #

def validate_plan(
    clips: list[Clip],
    delivered: list[str],
    *,
    authored_dialogue: dict[str, str] | None = None,
) -> list[Finding]:
    """Structure only: partition, durations, timelines, tail, dialogue, intakes.

    `authored_dialogue` maps every `dlg_`/`dlgx_` id the container delivers to its
    exact text. Passing it turns on the completeness check — no authored word
    omitted, duplicated, paraphrased or reassigned — which is the one property a
    provider cannot recover and a reader cannot see the loss of.
    """
    findings = list(validate_partition(clips, delivered))
    for clip in clips:
        findings.extend(_durations(clip))
        findings.extend(_timeline(clip))
        findings.extend(_tail(clip))
        findings.extend(_intakes(clip))
    if authored_dialogue is not None:
        findings.extend(_dialogue(clips, authored_dialogue))
    return findings


def _durations(clip: Clip) -> list[Finding]:
    """Integer, inside the window, and the same test for the extension.

    `bool` is refused explicitly because `True` is an `int` in Python and would
    otherwise pass every check here as a one-second clip.
    """
    findings: list[Finding] = []

    def check(value: Any, low: int, high: int, what: str) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            findings.append(Finding(
                "duration_not_integer", clip.clip_id,
                f"{what} duration is {value!r}; provider windows are whole seconds",
            ))
        elif not low <= value <= high:
            findings.append(Finding(
                "duration_out_of_range", clip.clip_id,
                f"{what} duration {value}s is outside {low}..{high}",
            ))

    check(clip.duration_s, PRIMARY_MIN_SECONDS, PRIMARY_MAX_SECONDS, "primary")
    if clip.extension is not None:
        check(
            clip.extension.duration_s,
            EXTENSION_MIN_SECONDS, EXTENSION_MAX_SECONDS, "extension",
        )
    return findings


def _timeline(clip: Clip) -> list[Finding]:
    """Every moment inside the window of the invocation it belongs to.

    A primary timeline ending at 8.5 seconds inside a 7-second primary is the
    failure this catches, and it is invisible until a provider truncates: the
    prompt reads complete and the generation stops mid-line. The extension has its
    **own** local clock for the same reason — it is a separate invocation, not the
    back half of one long one.
    """
    findings: list[Finding] = []

    def walk(entries: tuple[TimelineEntry, ...], window: int, what: str) -> None:
        for entry in entries:
            where = f"{clip.clip_id}:{what}"
            if entry.kind not in TIMELINE_KINDS:
                findings.append(Finding(
                    "timeline_kind_unknown", where,
                    f"{entry.kind!r} is not one of {', '.join(TIMELINE_KINDS)}",
                ))
            if entry.end < entry.start:
                findings.append(Finding(
                    "timeline_runs_backwards", where, f"{entry.start}-{entry.end}s",
                ))
            if entry.start < 0 or entry.end > window:
                findings.append(Finding(
                    "timeline_outside_duration", where,
                    f"{entry.start}-{entry.end}s does not fit inside {window}s",
                ))
            for cid in entry.frame_ids:
                if cid not in clip.frame_ids:
                    findings.append(Finding(
                        "timeline_frame_not_owned", where,
                        f"{cid} is tagged here and owned by another clip",
                    ))

    walk(clip.timeline, clip.duration_s, "primary")
    if clip.extension is not None:
        walk(clip.extension.timeline, clip.extension.duration_s, "extension")
    return findings


def _tail(clip: Clip) -> list[Finding]:
    """An extension can only continue what the primary's tail actually showed.

    A subset test and deliberately nothing more. Runtime may check that everybody
    the extension needs was visibly established in the final three seconds; it must
    not decide who that is, or stage them there. A required body missing from the
    tail is a planning finding — the fix is a different boundary or different
    staging, and both are the agent's.
    """
    extension = clip.extension
    if extension is None or not extension.required:
        return []
    findings: list[Finding] = []
    if extension.tail_visibility_window_s != TAIL_VISIBILITY_WINDOW_S:
        findings.append(Finding(
            "tail_window_changed", clip.clip_id,
            f"the window is {TAIL_VISIBILITY_WINDOW_S}s and this declares "
            f"{extension.tail_visibility_window_s}s",
        ))
    missing = [
        cid for cid in extension.required_visible_cast
        if cid not in clip.tail_visible_cast
    ]
    if missing:
        findings.append(Finding(
            "extension_cast_not_in_tail", clip.clip_id,
            "the extension needs " + ", ".join(missing)
            + f" and the final {TAIL_VISIBILITY_WINDOW_S}s establishes "
            + (", ".join(clip.tail_visible_cast) or "nobody"),
        ))
    return findings


def _intakes(clip: Clip) -> list[Finding]:
    """Voice / Arc / Presence ids are well-formed. Nothing is invented.

    A voice without a `cast_` id is a voice belonging to nobody. An `arc_` id
    that is not an `arc_` is not character continuity. Presence that is not
    `xtr_` / `crd_` is not inherited frame manifestation.
    """
    findings: list[Finding] = []
    for voice in clip.voices:
        if not str(voice.cast_id).startswith("cast_"):
            findings.append(Finding(
                "voice_cast_unknown", clip.clip_id,
                f"{voice.cast_id!r} is not a cast_ id",
            ))
        if voice.age_id and not str(voice.age_id).startswith("age_"):
            findings.append(Finding(
                "voice_age_unknown", clip.clip_id,
                f"{voice.age_id!r} is not an age_ id",
            ))
    for cid in clip.active_arc:
        if not str(cid).startswith("arc_"):
            findings.append(Finding(
                "arc_ref_unknown", clip.clip_id,
                f"{cid} is attached as arc and is not an arc_ id",
            ))
    for cid in clip.manifested_presence:
        if not (str(cid).startswith("xtr_") or str(cid).startswith("crd_")):
            findings.append(Finding(
                "presence_ref_unknown", clip.clip_id,
                f"{cid} is attached as manifested presence and is not xtr_/crd_",
            ))
    return findings


def _words(text: str) -> str:
    return " ".join(str(text).split())


def _dialogue(clips: list[Clip], authored: dict[str, str]) -> list[Finding]:
    """Every authored line said once, whole, and by one clip.

    Three failures, and the third is the one nothing downstream can see. A line
    **dropped** is a word the piece spends time on and never says. A line **placed
    twice** is heard twice. A line whose **text was rewritten** still reads
    fluently, still has a speaker and a timestamp, and is no longer what the source
    said or what `dlgx_agent` authored — so the one guarantee the dialogue chain
    exists to give is gone, silently.

    A line **continued from the primary into its own extension is not any of
    those.** The extension is a provider continuation of the same performance, and
    a line long enough to cross the tail is split at a word boundary rather than
    compressed to fit — which is the behaviour the duration contract exists to
    make possible. So the same id may appear once in the primary and once in that
    clip's extension, and completeness is measured over the **joined** chunks:
    twice inside one invocation is duplication, in two different clips is
    duplication, and a join that does not reproduce the authored line is a
    rewrite.
    """
    findings: list[Finding] = []
    owner: dict[str, str] = {}
    seen: set[tuple[str, str, str]] = set()
    chunks: dict[str, list[str]] = {}
    for clip in clips:
        invocations = [("primary", clip.timeline)]
        if clip.extension is not None:
            invocations.append(("extension", clip.extension.timeline))
        for invocation, entries in invocations:
            for entry in entries:
                cid = entry.dialogue_id
                if cid is None:
                    continue
                if cid not in authored:
                    findings.append(Finding(
                        "dialogue_not_authored", clip.clip_id,
                        f"{cid} is spoken here and no node declares it",
                    ))
                    continue
                held = owner.setdefault(cid, clip.clip_id)
                if held != clip.clip_id:
                    findings.append(Finding(
                        "dialogue_placed_twice", clip.clip_id,
                        f"{cid} is already spoken in {held}",
                    ))
                elif (cid, clip.clip_id, invocation) in seen:
                    findings.append(Finding(
                        "dialogue_placed_twice", clip.clip_id,
                        f"{cid} is scheduled twice inside the same {invocation}",
                    ))
                seen.add((cid, clip.clip_id, invocation))
                if entry.text:
                    chunks.setdefault(cid, []).append(entry.text)
    for cid, parts in chunks.items():
        joined = _words(" ".join(parts))
        line = _words(authored[cid])
        if joined == line:
            continue
        # A join that is a strict *prefix* of the authored line was not rewritten
        # — it ran out of window. The two failures read the same in a diff and
        # want opposite fixes: a rewrite is the agent paraphrasing, a truncation
        # is material that will not fit two provider invocations and needs a
        # different boundary. Never a shorter line.
        if line.startswith(joined):
            findings.append(Finding(
                "dialogue_truncated", owner.get(cid, ""),
                f"{cid} runs past the declared windows and loses "
                f"{len(line.split()) - len(joined.split())} word(s); "
                "change the boundary or the extension plan, never the line",
            ))
        else:
            findings.append(Finding(
                "dialogue_text_changed", owner.get(cid, ""),
                f"{cid} is not the authored line, verbatim",
            ))
    for cid in authored:
        if cid not in owner:
            findings.append(Finding(
                "dialogue_dropped", "", f"{cid} is authored and no clip speaks it",
            ))
    return findings


# --------------------------------------------------------------------------- #
# Serialization
# --------------------------------------------------------------------------- #

def timeline_field(entries: tuple[TimelineEntry, ...]) -> list[dict[str, Any]]:
    """The unified timeline as stored, on the invocation's own local clock.

    Written rather than left to the prompt string, because the prompt is prose to
    a provider and this is the record. A dialogue moment keeps its canonical id,
    its speaker, its local start and end, and which invocation it belongs to — the
    five things a reader needs to answer *was every authored word said, once* long
    after the generation is gone. Recovering that by parsing a rendered prompt is
    the kind of round-trip that quietly stops working.
    """
    out: list[dict[str, Any]] = []
    for entry in entries:
        row: dict[str, Any] = {
            "kind": entry.kind,
            "start": round(float(entry.start), 2),
            "end": round(float(entry.end), 2),
        }
        if entry.frame_ids:
            row["frame_ids"] = list(entry.frame_ids)
        if entry.dialogue_id:
            row["dialogue_id"] = entry.dialogue_id
        if entry.speaker:
            row["speaker"] = entry.speaker
        if entry.text:
            row["text"] = entry.text
        out.append(row)
    return out


def clip_plan_field(clips: list[Clip]) -> dict[str, Any]:
    """The stored plan, in an order two runs of one project both produce.

    Durations are written **separately** and the total is derived on read. A
    stored total is a number somebody splits later, and the split is the pair of
    provider decisions this whole model exists to keep explicit.
    """
    return {
        "format": "storyatom.clip_plan.v1",
        "max_primary_s": PRIMARY_MAX_SECONDS,
        "max_extension_s": EXTENSION_MAX_SECONDS,
        "clip_count": len(clips),
        "clips": [
            {
                "sequence": index,
                "clip_id": clip.clip_id,
                "container_id": clip.container_id,
                "frame_ids": list(clip.frame_ids),
                "represented_chr": list(clip.represented_chr),
                "duration_s": clip.duration_s,
                "total_duration_s": clip.total_duration_s,
                "timeline": timeline_field(clip.timeline),
                "tail_visible_cast": list(clip.tail_visible_cast),
                "voices": [voice.as_field() for voice in clip.voices],
                "active_arc": list(clip.active_arc),
                "manifested_presence": list(clip.manifested_presence),
                "extension": None if clip.extension is None else {
                    "required": clip.extension.required,
                    "duration_s": clip.extension.duration_s,
                    "source": clip.extension.source,
                    "tail_visibility_window_s": clip.extension.tail_visibility_window_s,
                    "required_visible_cast": list(clip.extension.required_visible_cast),
                    "timeline": timeline_field(clip.extension.timeline),
                },
            }
            for index, clip in enumerate(clips, start=1)
        ],
    }
