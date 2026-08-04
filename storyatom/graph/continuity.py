"""Pictorial continuity across frames — appearance, props, atmosphere.

`staging.py` already checks *geometric* continuity: eyelines and the 180-degree
rule. Nothing checked whether a character's clothes, a prop's physical mode, or
the light and weather stayed consistent from one shot to the next — the errors
an audience actually notices.

Everything here is deterministic and post-hoc: it runs over already-generated
frames grouped by scene, emits `{code, path, message, severity}` flags in the
same shape as the staging checks, and never mutates the story. Flags land on
`frame["continuity_flags"]` and roll up into `meta.integrity`.
"""

from __future__ import annotations

from typing import Any

_SEV = "warning"


def _cast_rows(frame: dict[str, Any]) -> list[dict[str, Any]]:
    visible = frame.get("visible") if isinstance(frame.get("visible"), dict) else {}
    rows = visible.get("cast_age_state")
    if not isinstance(rows, list) or not rows:
        rows = frame.get("entities_visible")
    return [r for r in (rows or []) if isinstance(r, dict) and r.get("cast_id")]


def _prop_rows(frame: dict[str, Any]) -> list[dict[str, Any]]:
    visible = frame.get("visible") if isinstance(frame.get("visible"), dict) else {}
    rows = visible.get("prop_state")
    if not isinstance(rows, list) or not rows:
        rows = frame.get("props_visible")
    return [r for r in (rows or []) if isinstance(r, dict) and r.get("prop_id")]


def _path(frame: dict[str, Any]) -> str:
    return str(frame.get("event_id") or frame.get("id") or "")


def _beat_of(frame: dict[str, Any]) -> str:
    return str(frame.get("parent_beat_id") or "")


def _declared_state_change(
    beat: dict[str, Any] | None, cast_id: str, event_id: str
) -> str:
    """Where a beat licenses a cast state change, relative to this frame.

    A beat may legitimately change a cast state — but it has to say so, and on a
    beat carrying several events it has to say *where*. A declaration alone is
    not enough to place the change: "she takes the coat off" licenses one flip,
    and a beat of five panels has five places to put it. `during_event_id` is
    that boundary, so the four frames on the wrong side of it are still held to
    the state they were in.

    Returns `"beat"` when the declaration covers the whole beat (a staging
    transition, or a `state_changes` entry with no boundary — the honest reading
    when a beat has one event), `"event"` when a boundary names this very event,
    `"elsewhere"` when every declaration for this cast names a different one, and
    `""` when nothing declares a change at all.
    """
    if not isinstance(beat, dict):
        return ""
    staging = beat.get("staging") if isinstance(beat.get("staging"), dict) else {}
    for transition in staging.get("transitions") or []:
        if isinstance(transition, dict) and str(transition.get("cast_id")) == cast_id:
            return "beat"
    misplaced = ""
    for entry in beat.get("state_changes") or []:
        if not isinstance(entry, dict) or str(entry.get("cast_id")) != cast_id:
            continue
        boundary = str(entry.get("during_event_id") or "")
        if not boundary:
            return "beat"
        if event_id and boundary == event_id:
            return "event"
        misplaced = "elsewhere"
    return misplaced


def appearance_continuity_flags(
    frames: list[dict[str, Any]],
    *,
    beats_by_id: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """A cast member's age/state must hold across a scene unless a beat changes it.

    `state_id` is the wardrobe/condition pointer, so a silent flip between two
    consecutive shots means the character changed clothes mid-cut.
    """
    flags: list[dict[str, Any]] = []
    beats_by_id = beats_by_id or {}
    last: dict[str, tuple[str, str, str]] = {}

    for frame in frames:
        beat_id = _beat_of(frame)
        beat = beats_by_id.get(beat_id)
        for row in _cast_rows(frame):
            cast_id = str(row.get("cast_id"))
            age_id = str(row.get("age_id") or "")
            state_id = str(row.get("state_id") or "")
            previous = last.get(cast_id)
            if previous:
                prev_age, prev_state, prev_path = previous
                if age_id and prev_age and age_id != prev_age:
                    flags.append(
                        {
                            "code": "appearance_age_jump",
                            "path": _path(frame),
                            "message": (
                                f"{cast_id} appears as {prev_age} in {prev_path} and "
                                f"{age_id} here, inside one scene"
                            ),
                            "severity": "error",
                        }
                    )
                elif state_id and prev_state and state_id != prev_state:
                    declared = _declared_state_change(
                        beat, cast_id, str(frame.get("event_id") or "")
                    )
                    if declared == "elsewhere":
                        # The intent is on the graph and only its position is
                        # wrong, which is a different repair from an undeclared
                        # flip: the beat says where the change lands, and the
                        # frames disagree. Naming that separately keeps a
                        # mis-stamped boundary from reading as no boundary.
                        flags.append(
                            {
                                "code": "appearance_state_change_misplaced",
                                "path": _path(frame),
                                "message": (
                                    f"{cast_id} changes from {prev_state} to {state_id} "
                                    f"since {prev_path}, but {beat_id or 'the beat'} declares "
                                    f"that change on a different event"
                                ),
                                "severity": _SEV,
                            }
                        )
                    elif not declared:
                        flags.append(
                            {
                                "code": "appearance_state_jump",
                                "path": _path(frame),
                                "message": (
                                    f"{cast_id} changes from {prev_state} to {state_id} "
                                    f"since {prev_path} with no declared state change on {beat_id or 'the beat'}"
                                ),
                                "severity": _SEV,
                            }
                        )
            last[cast_id] = (
                age_id or (previous[0] if previous else ""),
                state_id or (previous[1] if previous else ""),
                _path(frame),
            )
    return flags


def prop_continuity_flags(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A prop's physical mode may progress, but it must not flicker.

    Props carry `appearance.states[]` for exactly this (phone open / closed,
    suitcase packed / unpacked). A phone opening between two shots is the story
    happening. A phone that is open, then closed, then open again inside one
    scene is a continuity error — so only reversion is flagged, not change.
    """
    flags: list[dict[str, Any]] = []
    current: dict[str, tuple[str, str]] = {}
    seen: dict[str, set[str]] = {}
    for frame in frames:
        for row in _prop_rows(frame):
            prop_id = str(row.get("prop_id"))
            state_id = str(row.get("state_id") or "")
            if not state_id:
                continue
            previous = current.get(prop_id)
            if (
                previous
                and state_id != previous[0]
                and state_id in seen.get(prop_id, set())
            ):
                flags.append(
                    {
                        "code": "prop_state_flicker",
                        "path": _path(frame),
                        "message": (
                            f"{prop_id} reverts to {state_id} after being {previous[0]} "
                            f"in {previous[1]}; its physical mode oscillates inside one scene"
                        ),
                        "severity": _SEV,
                    }
                )
            current[prop_id] = (state_id, _path(frame))
            seen.setdefault(prop_id, set()).add(state_id)
    return flags


# Which beat field authors each resolved frame atmosphere channel.
_BEAT_ATMOSPHERE_SOURCE = {
    "time_of_day": "time_of_day",
    "weather": "weather",
    "light": "light_state",
}


def _beat_declares_atmosphere(beat: dict[str, Any] | None, field: str) -> bool:
    """Did this beat deliberately author this channel?

    The beat prompt asks for `atmosphere` exactly where a moment bends the
    scene's register, so a declared bend is intent, not a break.
    """
    if not isinstance(beat, dict):
        return False
    key = _BEAT_ATMOSPHERE_SOURCE.get(field, field)
    if key == "time_of_day":
        return bool(str(beat.get("time_of_day") or "").strip())
    overlay = beat.get("atmosphere") if isinstance(beat.get("atmosphere"), dict) else {}
    return bool(str(overlay.get(key) or "").strip())


def atmosphere_continuity_flags(
    frames: list[dict[str, Any]],
    *,
    beats_by_id: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Light, weather and time-of-day should not drift inside a scene.

    A scene shot at dusk in fog does not cut to a clear midday exterior. But a
    beat is allowed to *bend* the register — lights failing, rain starting — and
    the prompt asks it to. So a change is only a break when the beat it lands on
    did not declare that channel: then the value moved because an overlay
    silently lapsed, not because anyone chose it.
    """
    flags: list[dict[str, Any]] = []
    beats_by_id = beats_by_id or {}
    last: dict[str, tuple[str, str]] = {}
    for frame in frames:
        atmosphere = frame.get("atmosphere") if isinstance(frame.get("atmosphere"), dict) else {}
        beat = beats_by_id.get(_beat_of(frame))
        for field in _BEAT_ATMOSPHERE_SOURCE:
            value = atmosphere.get(field) or (frame.get(field) if field == "time_of_day" else None)
            if not isinstance(value, str) or not value.strip():
                continue
            value = value.strip()
            previous = last.get(field)
            if (
                previous
                and previous[0] != value
                and not _beat_declares_atmosphere(beat, field)
            ):
                flags.append(
                    {
                        "code": f"atmosphere_{field}_jump",
                        "path": _path(frame),
                        "message": (
                            f"{field} changes from '{previous[0]}' ({previous[1]}) to "
                            f"'{value}' inside one scene, and {_beat_of(frame) or 'the beat'} "
                            "does not declare it"
                        ),
                        "severity": _SEV,
                    }
                )
            last[field] = (value, _path(frame))
    return flags


def wardrobe_reference_flags(
    frames: list[dict[str, Any]],
    *,
    enrichments: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Every visible character must resolve to a real `{cast_id, age_id, state_id}`.

    The cast sheet (`ages[].states[]`) is the character reference every shot is
    supposed to draw from, and the whole triple has to land — a state belongs to
    one age, so a state id alone is not enough to say what the character looks
    like. Four ways the pointer fails, each drawn differently:

    - the shot names someone enrich never described,
    - the shot names nobody in particular (no `state_id`, so no wardrobe),
    - the state is invented, which is how look drift starts,
    - the state is real but belongs to another age, so a grown woman is drawn
      in the dress she wore as a child.
    """
    flags: list[dict[str, Any]] = []
    cast_map = (enrichments or {}).get("cast")
    if not isinstance(cast_map, dict) or not cast_map:
        return flags

    # cast_id -> age_id -> {state_id}. Keeping the ages apart is what lets the
    # age mismatch be seen at all; flattening them hides it.
    known: dict[str, dict[str, set[str]]] = {}
    for cast_id, doc in cast_map.items():
        if not isinstance(doc, dict):
            continue
        by_age: dict[str, set[str]] = {}
        for age in doc.get("ages") or []:
            if not isinstance(age, dict):
                continue
            states = {
                str(state["id"])
                for state in age.get("states") or []
                if isinstance(state, dict) and state.get("id")
            }
            by_age[str(age.get("age_id") or "")] = states
        known[str(cast_id)] = by_age

    def _flag(code: str, frame: dict[str, Any], message: str) -> None:
        flags.append(
            {"code": code, "path": _path(frame), "message": message, "severity": _SEV}
        )

    for frame in frames:
        for row in _cast_rows(frame):
            cast_id = str(row.get("cast_id"))
            age_id = str(row.get("age_id") or "")
            state_id = str(row.get("state_id") or "")

            if cast_id not in known:
                _flag(
                    "appearance_cast_unknown",
                    frame,
                    f"{cast_id} is shot but has no character sheet from enrich",
                )
                continue

            by_age = known[cast_id]
            all_states = {state for states in by_age.values() for state in states}
            if not all_states:
                # This used to `continue`, on the reasoning that an empty cast
                # sheet is an enrich gap reported there rather than a fault of
                # the shot. Nothing reports it there: `state_flags` walks
                # `ages[]`, and an empty list yields no flags. So the deferral
                # was to a report that does not exist, and a shot pointing at
                # ids that resolve to nothing passed clean.
                #
                # Not yet seen live — no sandbox has a cast sheet with zero
                # states. The neighbouring case does happen and is already
                # caught: a shot naming a cast_id absent from the enrich map
                # entirely is `appearance_cast_unknown`, which fired once on a
                # trailer run. This closes the gap beside it rather than one
                # anybody has hit.
                _flag(
                    "appearance_cast_unenriched",
                    frame,
                    f"{cast_id} is shot"
                    + (f" as {age_id or '?'}/{state_id}" if state_id or age_id else "")
                    + ", but enrich produced no states for them — the pointer "
                    "resolves to nothing and the shot has no reference to draw from",
                )
                continue

            if not state_id:
                _flag(
                    "appearance_state_missing",
                    frame,
                    f"{cast_id} is shot without a state_id, so the shot has no "
                    "wardrobe reference to draw from",
                )
                continue

            if state_id not in all_states:
                _flag(
                    "appearance_state_unknown",
                    frame,
                    f"{cast_id} is shot in state {state_id}, which is not on "
                    "the character sheet from enrich",
                )
                continue

            if age_id and age_id in by_age and state_id not in by_age[age_id]:
                owner = next(
                    (age for age, states in by_age.items() if state_id in states), ""
                )
                _flag(
                    "appearance_state_age_mismatch",
                    frame,
                    f"{cast_id} is shot at {age_id} in state {state_id}, which "
                    f"belongs to {owner or 'another age'}",
                )
    return flags


# Lettering that does not need its speaker drawn. A caption is narration in a
# box and an `off_panel` line is explicitly from off-stage. `thought` belongs
# here too, and less obviously: a thought balloon riding an insert of what the
# character is looking at is ordinary comic grammar — the shipped example does
# exactly this, holding Aud's "He never left it open" over the open logbook she
# is staring at, with Aud herself out of frame.
#
# What is left is the lettering with a tail that has to land on a mouth. A
# balloon, whisper or burst drawn in a panel its speaker is absent from asks the
# letterer to point the tail at nobody.
_SPEAKER_OPTIONAL_STYLES = {"caption", "off_panel", "thought"}

# Kept local rather than imported from `pages`, which imports this module.
LETTERING_STYLES = {"balloon", "caption", "thought", "whisper", "burst", "off_panel"}


def _event_declares_cast(beat: dict[str, Any] | None, event_id: str) -> bool:
    """Does this frame's own event say people are present?

    The discriminator between a lost pointer and a deliberate empty shot. A
    voice-over riding B-roll, an establishing plate, a prop insert — all have an
    event with no cast, so silence there is intended. An event that names three
    people whose frame draws none is a pointer that went missing.
    """
    if not isinstance(beat, dict) or not event_id:
        return False
    for event in beat.get("events") or []:
        if not isinstance(event, dict) or str(event.get("id") or "") != event_id:
            continue
        entities = event.get("entities") if isinstance(event.get("entities"), dict) else {}
        present = entities.get("present")
        if isinstance(present, dict):
            rows = present.get("cast_age_state") or []
        elif isinstance(present, list):
            rows = present
        else:
            rows = entities.get("cast_age_state") or []
        return any(isinstance(r, dict) and r.get("cast_id") for r in rows)
    return False


def dialogue_speaker_flags(
    frames: list[dict[str, Any]],
    *,
    beats_by_id: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Whether a spoken line can be traced to somebody.

    Two media, two different rules, because off-stage speech means different
    things in each:

    - **A comic declares it.** A balloon, whisper or burst has a tail that must
      land on a mouth in that panel; a voice from outside is lettered
      `off_panel`. Styling such a line `whisper` is a tail pointing at nobody.
    - **A film does not.** Off-screen dialogue over a reaction shot is ordinary
      craft — a close-up of a daughter hearing her father's offer, with only the
      daughter in frame, is correct and needs no marker. Flagging it produced a
      false positive for every one of those, so a frame with *some* cast visible
      is left alone.

    What is wrong in both media is a frame that carries dialogue, points at
    nobody, **and sits on an event that says people are there**. That last
    clause is what separates a lost pointer from a directorial choice: film has
    no `off_panel` to declare a voice-over with, so without it every VO over
    B-roll and every establishing plate with dialogue running under it would be
    flagged. A live short film described "Kirya arrives with two glowing blue
    drinks and hands one to Lyra", gave both of them lines, and listed no
    visible cast — while its event named them both.
    """
    beats_by_id = beats_by_id or {}
    flags: list[dict[str, Any]] = []
    for frame in frames:
        block = frame.get("dialogue_block")
        if not isinstance(block, list) or not block:
            continue
        spoken = [
            line for line in block
            if isinstance(line, dict) and str(line.get("line") or "").strip()
        ]
        if not spoken:
            continue
        visible = {str(r.get("cast_id")) for r in _cast_rows(frame)}
        # A comic panel is identifiable by its lettering vocabulary.
        lettered = any(
            str(line.get("style") or "").strip().lower() in LETTERING_STYLES for line in spoken
        )

        # Lines that need nobody on screen: narration in a caption box, a voice
        # declared off_panel, interiority in a thought over an insert. A splash
        # page carrying only a caption is an establishing image, not a fault.
        needs_a_body = [
            line for line in spoken
            if str(line.get("style") or "").strip().lower() not in _SPEAKER_OPTIONAL_STYLES
        ]
        # A comic states its own rule, so it needs no inference: a balloon points
        # at a mouth in this panel or it is `off_panel`. Deciding that from the
        # event instead let a panel with an empty cast and a balloon pass, because
        # the event declared nobody either — the tail pointed at nothing and the
        # sweep said nothing. Only the unlettered media fall through to the
        # weaker signal below.
        declared = _event_declares_cast(beats_by_id.get(_beat_of(frame)), _path(frame))
        if not lettered and not visible and needs_a_body and declared:
            names = ", ".join(
                sorted({
                    str(line.get("speaker_name") or line.get("speaker_id") or "?")
                    for line in needs_a_body
                })
            )
            flags.append(
                {
                    "code": "dialogue_without_cast",
                    "path": _path(frame),
                    "message": (
                        f"{len(needs_a_body)} line(s) are spoken here ({names}) and no cast is "
                        "visible at all — the shot points at nobody, so nothing downstream knows "
                        "who is on screen"
                    ),
                    "severity": _SEV,
                }
            )
            continue
        if not visible and not lettered:
            continue

        for line in spoken:
            style = str(line.get("style") or "").strip().lower()
            speaker = str(line.get("speaker_id") or "").strip()
            name = str(line.get("speaker_name") or speaker or "someone")
            if not speaker:
                flags.append(
                    {
                        "code": "dialogue_speaker_unnamed",
                        "path": _path(frame),
                        "message": (
                            f"a {style or 'spoken'} line carries no speaker_id, so nothing says "
                            "whose mouth it comes out of"
                        ),
                        "severity": _SEV,
                    }
                )
            elif lettered and style not in _SPEAKER_OPTIONAL_STYLES and speaker not in visible:
                flags.append(
                    {
                        "code": "dialogue_speaker_absent",
                        "path": _path(frame),
                        "message": (
                            f"{name} speaks a {style or 'spoken'} line but is not visible in this "
                            "panel — a line from outside the frame has to be lettered `off_panel`"
                        ),
                        "severity": _SEV,
                    }
                )
    return flags


def visual_continuity_flags(
    frames: list[dict[str, Any]],
    *,
    beats_by_id: dict[str, dict[str, Any]] | None = None,
    enrichments: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Run every pictorial check, scene by scene, keyed by event id.

    Scene is the right window: continuity is expected to hold within a scene and
    is allowed to change between them.
    """
    by_scene: dict[str, list[dict[str, Any]]] = {}
    for frame in frames:
        by_scene.setdefault(str(frame.get("parent_scene_id") or ""), []).append(frame)

    out: dict[str, list[dict[str, Any]]] = {}
    for scene_frames in by_scene.values():
        collected = (
            appearance_continuity_flags(scene_frames, beats_by_id=beats_by_id)
            + prop_continuity_flags(scene_frames)
            + atmosphere_continuity_flags(scene_frames, beats_by_id=beats_by_id)
            + wardrobe_reference_flags(scene_frames, enrichments=enrichments)
            + dialogue_speaker_flags(scene_frames, beats_by_id=beats_by_id)
        )
        for flag in collected:
            path = flag.get("path")
            if path:
                out.setdefault(str(path), []).append(flag)
    return out
