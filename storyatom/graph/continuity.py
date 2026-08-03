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


def _wardrobe_change_declared(beat: dict[str, Any] | None, cast_id: str) -> bool:
    """A beat may legitimately change a cast state — but it has to say so.

    A staging transition or an explicit `state_changes` entry naming the cast
    counts as a declaration.
    """
    if not isinstance(beat, dict):
        return False
    for entry in beat.get("state_changes") or []:
        if isinstance(entry, dict) and str(entry.get("cast_id")) == cast_id:
            return True
    staging = beat.get("staging") if isinstance(beat.get("staging"), dict) else {}
    for transition in staging.get("transitions") or []:
        if isinstance(transition, dict) and str(transition.get("cast_id")) == cast_id:
            return True
    return False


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
                elif (
                    state_id
                    and prev_state
                    and state_id != prev_state
                    and not _wardrobe_change_declared(beat, cast_id)
                ):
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
    """A frame's per-shot appearance note must point at a real character state.

    The cast sheet (`ages[].states[]`) is the character reference every shot is
    supposed to draw from. A `state_id` that exists nowhere in enrich means the
    shot invented its own wardrobe, which is how look drift starts.
    """
    flags: list[dict[str, Any]] = []
    cast_map = (enrichments or {}).get("cast")
    if not isinstance(cast_map, dict) or not cast_map:
        return flags

    known: dict[str, set[str]] = {}
    for cast_id, doc in cast_map.items():
        if not isinstance(doc, dict):
            continue
        states: set[str] = set()
        for age in doc.get("ages") or []:
            if not isinstance(age, dict):
                continue
            for state in age.get("states") or []:
                if isinstance(state, dict) and state.get("id"):
                    states.add(str(state["id"]))
        known[str(cast_id)] = states

    for frame in frames:
        for row in _cast_rows(frame):
            cast_id = str(row.get("cast_id"))
            state_id = str(row.get("state_id") or "")
            if not state_id or cast_id not in known:
                continue
            if known[cast_id] and state_id not in known[cast_id]:
                flags.append(
                    {
                        "code": "appearance_state_unknown",
                        "path": _path(frame),
                        "message": (
                            f"{cast_id} is shot in state {state_id}, which is not on "
                            "the character sheet from enrich"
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
        )
        for flag in collected:
            path = flag.get("path")
            if path:
                out.setdefault(str(path), []).append(flag)
    return out
