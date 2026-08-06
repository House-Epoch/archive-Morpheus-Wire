"""Atmosphere as a first-class graph channel, resolved like camera facing.

Atmosphere used to exist only as prose advice. The graph carried `time_of_day`
and `beat.tension` and nothing else — no genre, tone, weather, light state,
palette, or sound — and the world's aesthetic register (`era`, `advancements`,
`principles`) stopped travelling after the enrich phase, so the half of the
pipeline that actually writes shots never saw it.

Two rules make this work without breaking the existing design:

1. **Location views stay neutral base state.** A sub_location's six directional
   views describe permanent fixtures and lasting geography. Atmosphere is an
   *overlay* applied per frame, never baked into the set description.
2. **Frames inherit, they do not invent.** Exactly like `camera_facing_direction`,
   a frame's atmosphere is resolved by cascade — beat, then scene, then world
   baseline — so consecutive shots agree by construction rather than by luck.
"""

from __future__ import annotations

from typing import Any

# The world-level aesthetic register, authored once in phase 1.
WORLD_ATMOSPHERE_FIELDS = (
    "genre",
    "tone",
    "register",
    "palette",
    "light_signature",
    "sound_signature",
    "weather_baseline",
    "season",
    # How peopled this world's spaces are as a rule — the baseline every scene
    # inherits before it says anything of its own.
    "population",
)

# The telling's own register, authored by the story phase.
#
# `genre` is the one channel that is a property of *this story* rather than of
# the place it happens in: one world can host a romance, a noir and a comedy,
# and none of them changes its weather baseline or its light signature. World
# keeps the rest and remains the fallback, so a run whose story declares no
# genre resolves exactly as it did before.
STORY_ATMOSPHERE_FIELDS = ("genre",)

# Per-scene overlay. Absent keys fall through to the world baseline.
SCENE_ATMOSPHERE_FIELDS = ("mood", "weather", "light", "palette", "sound", "tone", "life")

# Per-beat overlay. Absent keys fall through to the scene.
BEAT_ATMOSPHERE_FIELDS = ("light_state", "weather", "sound", "mood_shift", "life")

# What a resolved frame carries.
FRAME_ATMOSPHERE_FIELDS = (
    "genre",
    "tone",
    "register",
    "mood",
    "time_of_day",
    "weather",
    "light",
    "palette",
    "sound",
    "season",
    # What else is happening in this space. Without it a shot contains only the
    # named cast, so a party is an empty room with two people in it.
    "life",
)

_PLACEHOLDERS = {"", "unknown", "n/a", "na", "none", "tbd", "unspecified", "null"}


def _clean(value: Any) -> str | None:
    """Reject the placeholder strings the output mandate already forbids."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or text.lower() in _PLACEHOLDERS:
        return None
    return text


def _clean_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = _clean(item)
        if text and text not in out:
            out.append(text)
    return out


def normalize_atmosphere(raw: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    """Keep the known fields plus `sensory_motifs`, dropping placeholders."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for key in fields:
        text = _clean(raw.get(key))
        if text:
            out[key] = text
    motifs = _clean_list(raw.get("sensory_motifs") or raw.get("sensory"))
    if motifs:
        out["sensory_motifs"] = motifs
    return out


def world_atmosphere(world_doc: dict[str, Any] | None) -> dict[str, Any]:
    """Pull the baseline out of a world doc, tolerating both nestings."""
    if not isinstance(world_doc, dict):
        return {}
    inner = world_doc.get("world") if isinstance(world_doc.get("world"), dict) else {}
    raw = inner.get("atmosphere") if isinstance(inner.get("atmosphere"), dict) else None
    if raw is None and isinstance(world_doc.get("atmosphere"), dict):
        raw = world_doc.get("atmosphere")
    resolved = normalize_atmosphere(raw, WORLD_ATMOSPHERE_FIELDS)
    # `era` and `advancements` are aesthetic register too — carry them so the
    # back half of the pipeline stops flying blind on period and texture.
    for key in ("era", "advancements"):
        text = _clean(inner.get(key) if inner else world_doc.get(key))
        if text:
            resolved.setdefault(key, text)
    return resolved


def story_atmosphere(story_doc: dict[str, Any] | None) -> dict[str, Any]:
    """The telling's register, from either `story.genre` or `story.atmosphere`.

    Both spellings are read because the field is new: a story graph written
    before it existed simply resolves to `{}` and the world stays authoritative.
    """
    if not isinstance(story_doc, dict):
        return {}
    raw = story_doc.get("atmosphere") if isinstance(story_doc.get("atmosphere"), dict) else {}
    # Clean before choosing, so a blank or placeholder top-level spelling does
    # not shadow a real nested one — the two spellings must stay equivalent.
    merged = {
        field: _clean(story_doc.get(field)) or raw.get(field)
        for field in STORY_ATMOSPHERE_FIELDS
    }
    return normalize_atmosphere(merged, STORY_ATMOSPHERE_FIELDS)


def scene_atmosphere(scene: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(scene, dict):
        return {}
    return normalize_atmosphere(scene.get("atmosphere"), SCENE_ATMOSPHERE_FIELDS)


def beat_atmosphere(beat: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(beat, dict):
        return {}
    return normalize_atmosphere(beat.get("atmosphere"), BEAT_ATMOSPHERE_FIELDS)


def _first(*candidates: Any) -> str | None:
    for candidate in candidates:
        text = _clean(candidate)
        if text:
            return text
    return None


def effective_atmosphere(
    *,
    world: dict[str, Any] | None,
    scene: dict[str, Any] | None = None,
    beat: dict[str, Any] | None = None,
    story: dict[str, Any] | None = None,
    time_of_day: str | None = None,
) -> dict[str, Any]:
    """The resolved cascade as a value, with no frame to mutate.

    Split out of `resolve_frame_atmosphere` so the *same* record can be read by
    anything that needs to know what a shot's register will be — a projection, a
    prompt slice, a checker — instead of each caller re-walking the layers and
    reaching a slightly different answer. `resolve_frame_atmosphere` is now a
    thin stamp over this, so there is one cascade and one place it can be wrong.

    Returns the resolved channels plus `inherited_from`, which records the level
    that supplied each one — a shot's light being a deliberate beat choice and a
    shot's light being a world default are different facts, and only this says
    which happened.
    """
    wa = world if isinstance(world, dict) else {}
    to = story_atmosphere(story)
    sa = scene_atmosphere(scene)
    ba = beat_atmosphere(beat)

    beat_tod = _clean((beat or {}).get("time_of_day"))
    frame_tod = _clean(time_of_day)

    resolved: dict[str, Any] = {}
    sources: dict[str, str] = {}

    def take(field: str, *pairs: tuple[str, Any]) -> None:
        for level, value in pairs:
            text = _clean(value)
            if text:
                resolved[field] = text
                sources[field] = level
                return

    take("time_of_day", ("beat", beat_tod), ("frame", frame_tod))
    take("weather", ("beat", ba.get("weather")), ("scene", sa.get("weather")), ("world", wa.get("weather_baseline")))
    take("light", ("beat", ba.get("light_state")), ("scene", sa.get("light")), ("world", wa.get("light_signature")))
    take("sound", ("beat", ba.get("sound")), ("scene", sa.get("sound")), ("world", wa.get("sound_signature")))
    take("mood", ("beat", ba.get("mood_shift")), ("scene", sa.get("mood")), ("world", wa.get("tone")))
    # Who else is here and what they are doing. The narrowest layer wins, as
    # everywhere else in the cascade: a beat can empty a room the scene filled.
    take("life", ("beat", ba.get("life")), ("scene", sa.get("life")), ("world", wa.get("population")))
    take("palette", ("scene", sa.get("palette")), ("world", wa.get("palette")))
    take("tone", ("scene", sa.get("tone")), ("world", wa.get("tone")))
    # Genre is the telling's, not the place's. World stays the fallback, so a
    # story that declares none resolves exactly as it did before this existed.
    take("genre", ("story", to.get("genre")), ("world", wa.get("genre")))
    take("register", ("world", wa.get("register")))
    take("season", ("world", wa.get("season")))

    motifs = (
        _clean_list(ba.get("sensory_motifs"))
        or _clean_list(sa.get("sensory_motifs"))
        or _clean_list(wa.get("sensory_motifs"))
    )
    if motifs:
        resolved["sensory_motifs"] = motifs
        sources["sensory_motifs"] = (
            "beat" if ba.get("sensory_motifs")
            else "scene" if sa.get("sensory_motifs")
            else "world"
        )

    tension = (beat or {}).get("tension")
    if isinstance(tension, dict):
        emotional = _clean(tension.get("emotional"))
        pace = _clean(tension.get("pace"))
        if emotional or pace:
            resolved["tension"] = {
                key: value
                for key, value in (("emotional", emotional), ("pace", pace))
                if value
            }
            sources["tension"] = "beat"

    if resolved:
        resolved["inherited_from"] = sources
    return resolved


def resolve_frame_atmosphere(
    frame: dict[str, Any],
    *,
    beat: dict[str, Any] | None,
    scene: dict[str, Any] | None,
    world: dict[str, Any] | None,
    story: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stamp the resolved cascade onto one frame.

    All the deciding is in `effective_atmosphere`; this only writes the answer
    down. `story` is optional so every existing caller keeps working unchanged —
    without it the cascade is beat → scene → world exactly as before.
    """
    resolved = effective_atmosphere(
        world=world,
        scene=scene,
        beat=beat,
        story=story,
        time_of_day=frame.get("time_of_day"),
    )
    if resolved:
        frame["atmosphere"] = resolved
        # Keep the legacy scalar in step so existing consumers stay correct.
        if resolved.get("time_of_day"):
            frame["time_of_day"] = resolved["time_of_day"]
    return frame


def atmosphere_prompt_block(
    *,
    world: dict[str, Any] | None,
    scene: dict[str, Any] | None = None,
    beat: dict[str, Any] | None = None,
    story: dict[str, Any] | None = None,
) -> str:
    """Render the inherited atmosphere for a prompt slice.

    This is what closes the leak: the aesthetic register now travels all the
    way to the phases that write shots.
    """
    import json

    layers: dict[str, Any] = {}
    wa = world if isinstance(world, dict) else {}
    if wa:
        layers["world_baseline"] = wa
    # Between the world baseline and the scene overlay, because that is where it
    # sits in the cascade: the telling's register narrows the place's.
    to = story_atmosphere(story)
    if to:
        layers["story_register"] = to
    sa = scene_atmosphere(scene)
    if sa:
        layers["scene_overlay"] = sa
    ba = beat_atmosphere(beat)
    if ba:
        layers["beat_overlay"] = ba
    if not layers:
        return ""
    return (
        "## ATMOSPHERE (inherited — overlay, never re-baseline)\n"
        + json.dumps(layers, ensure_ascii=False)
        + "\nNarrower layers win. Describe this register; do not replace it, and do not "
        "write it into location view prose (views stay neutral base state).\n"
    )
