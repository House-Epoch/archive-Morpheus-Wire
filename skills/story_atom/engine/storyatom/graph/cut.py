"""Turn a trailer cut into the scene/beat containers the pipeline reads.

The cut phase produces what a trailer actually is — an ordered selection of
images grouped into movements. Everything downstream, however, reads a story
graph: `coalesce` nests frames under beats under scenes, the wiki renders that
nesting, `story_atom.schema.json` describes it, and the frames phase inherits
six things from a beat (location, sub_location, dialogue, time of day,
atmosphere and cast staging).

So the cut is generated in trailer shape and *then* projected into that
contract, rather than the contract dictating how the trailer is generated.
That projection is deterministic and lives here:

* one **scene** per movement of the cut
* one **beat** per shot, except that a montage run collapses into a single beat
  whose events are its shots — which is exactly what a montage is
* `beat.staging` built from the placements the cut authored, so frame geometry
  resolves normally

Nothing here calls a model.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Any

from storyatom.graph.pacing import PACE_SCALE
from storyatom.policy import RunPolicy

MOVEMENT_ORDER = ("hook", "promise", "escalation", "button")

# Vocabulary that describes a movement's *job* in the cut. A title built only
# from these words ("cold hook", "escalation montage") has echoed the act shape
# back rather than named the image, which tells a reader nothing about what is
# on screen.
_FUNCTION_WORDS = frozenset(
    MOVEMENT_ORDER
    + (
        "act",
        "card",
        "climax",
        "closing",
        "cold",
        "cut",
        "final",
        "intro",
        "montage",
        "open",
        "opening",
        "rising",
        "sequence",
        "stinger",
        "teaser",
        "title",
        "world",
    )
)
_TITLE_STOPWORDS = frozenset(("a", "an", "and", "of", "the"))

# Verbs describing a subject that is not moving. A shot built only from these is
# a held image however it is labelled — "the lighthouse pulses with internal
# light" is a beauty shot, and calling it `breakneck` does not make the cut
# faster. Pace is a claim about the image, so the image has to support it.
_STATIC_VERBS = frozenset(
    (
        "catch",
        "catches",
        "fill",
        "fills",
        "glint",
        "glints",
        "glow",
        "glows",
        "hang",
        "hangs",
        "hold",
        "holds",
        "lie",
        "lies",
        "pulse",
        "pulses",
        "reflect",
        "reflects",
        "remain",
        "remains",
        "rest",
        "rests",
        "rise",
        "rises",
        "scatter",
        "scatters",
        "shimmer",
        "shimmers",
        "sit",
        "sits",
        "stand",
        "stands",
        "stretch",
        "stretches",
        "wait",
        "waits",
        "watch",
        "watches",
    )
    # Participle forms, so that a second static verb cannot rescue the first.
    # "the lighthouse pulses, its staircase winding into brilliance" is two
    # still things, not a moving shot.
    + (
        "catching",
        "filling",
        "gleaming",
        "glinting",
        "glowing",
        "hanging",
        "holding",
        "lying",
        "pulsing",
        "reflecting",
        "remaining",
        "resting",
        "rising",
        "scattering",
        "shimmering",
        "sitting",
        "standing",
        "stretching",
        "waiting",
        "watching",
        "winding",
    )
)
# Finite verbs that put something in motion. A static verb loses to any of
# these — the shot is moving, whatever else is merely standing there.
_ACTIVE_VERBS = frozenset(
    (
        "accelerate", "accelerates", "break", "breaks", "burst", "bursts",
        "charge", "charges", "chase", "chases", "climb", "climbs",
        "collapse", "collapses", "crash", "crashes", "cut", "cuts",
        "dive", "dives", "dodge", "dodges", "drag", "drags", "drive", "drives",
        "drop", "drops", "erupt", "erupts", "explode", "explodes",
        "fall", "falls", "fire", "fires", "flee", "flees", "grab", "grabs",
        "grip", "grips", "hit", "hits", "hurl", "hurls", "jump", "jumps",
        "kick", "kicks", "launch", "launches", "leap", "leaps",
        "lunge", "lunges", "plunge", "plunges", "pull", "pulls",
        "push", "pushes", "race", "races", "reach", "reaches", "rip", "rips",
        "roll", "rolls", "run", "runs", "shatter", "shatters",
        "shoot", "shoots", "skid", "skids", "slam", "slams", "slide", "slides",
        "smash", "smashes", "spin", "spins", "sprint", "sprints",
        "step", "steps", "strike", "strikes", "surge", "surges",
        "swerve", "swerves", "swing", "swings", "tear", "tears",
        "throw", "throws", "tumble", "tumbles", "turn", "turns",
        "veer", "veers", "walk", "walks",
    )
)
# The half of the pace scale that is a claim about motion.
_FAST_PACES = frozenset(("quick", "urgent", "breakneck"))


def _is_static_image(image: str) -> bool:
    """True when nothing in the image is doing anything but existing."""
    words = "".join(c if c.isalnum() else " " for c in image.lower()).split()
    if not words:
        return False
    if not any(w in _STATIC_VERBS for w in words):
        return False
    # A static verb alongside an active one is fine — "she runs as the tower
    # rises behind her" is a moving shot. Only flag when static is all there is.
    #
    # Recognising the active half by suffix alone does not work: an -ing test
    # cannot see a finite verb, and widening it to -s or -ed would read every
    # plural noun in the sentence as motion and the check would never fire. So
    # the active half is a named set, in the same base/-s pairs as the static
    # one, and -ing participles stay a general rescue.
    return not any(
        w in _ACTIVE_VERBS or (w.endswith("ing") and w not in _STATIC_VERBS) for w in words
    )


def _is_function_title(title: str) -> bool:
    words = [w for w in "".join(c if c.isalnum() else " " for c in title.lower()).split()]
    meaningful = [w for w in words if w not in _TITLE_STOPWORDS]
    return bool(meaningful) and all(w in _FUNCTION_WORDS for w in meaningful)


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _placements(shot: dict[str, Any]) -> list[dict[str, Any]]:
    """Cast blocking authored on the shot, in beat.staging's shape."""
    out: list[dict[str, Any]] = []
    for row in shot.get("cast") or []:
        if not isinstance(row, dict) or not row.get("cast_id"):
            continue
        out.append(
            {
                "cast_id": row.get("cast_id"),
                "age_id": row.get("age_id"),
                "state_id": row.get("state_id"),
                "sector": row.get("sector") or "north",
                "depth_ring": row.get("depth_ring") or "mid",
                "facing": row.get("facing") or "south",
                "pose": _clean(row.get("pose")) or "standing",
                "in_room": True,
            }
        )
    return out


def _present(shot: dict[str, Any]) -> dict[str, Any]:
    return {
        "cast_age_state": [
            {"cast_id": r.get("cast_id"), "age_id": r.get("age_id"), "state_id": r.get("state_id")}
            for r in (shot.get("cast") or [])
            if isinstance(r, dict) and r.get("cast_id")
        ],
        "prop_state": [
            {"prop_id": r.get("prop_id"), "state_id": r.get("state_id")}
            for r in (shot.get("props") or [])
            if isinstance(r, dict) and r.get("prop_id")
        ],
    }


def _space(shot: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """The shot's sub_location, filed under the zone it is actually in.

    A beat's event sets `interior` **or** `exterior`, and the beat agent is told
    so explicitly. The cut had no way to say which: every shot it authored was
    filed as interior, so a trailer of a pier at dawn, a wheat field and a level
    crossing arrived in the graph as three interiors. Nothing downstream can
    recover the zone from a sub_location id, so the mistake is permanent.

    The cut declares it on the sub_location, in the same `zone` vocabulary the
    scene phase uses for its own sub_locations. Interior stays the default for a
    shot that does not say, which is what the projection did before this existed.
    """
    sub = shot.get("sub_location")
    if not sub:
        return None, None
    space = {"sub_location": sub}
    zone = _clean(sub.get("zone") if isinstance(sub, dict) else "").lower()
    if zone in ("exterior", "ext", "outside", "outdoor", "outdoors"):
        return None, space
    return space, None


def _licensed_jump(source: str, prev_source: str, known: frozenset[str]) -> bool:
    """Whether these two shots are provably drawn from different key events.

    The whole licence rests on this, so it is granted on **positive evidence
    only**. Absence of a `source_event_id`, or an id that names no key event in
    the story, is not evidence of a jump — and treating it as one is worse than
    useless, because it suppresses the very `appearance_state_jump` the missing
    provenance should have left exposed. An untraced shot could otherwise launder
    a genuine wardrobe inconsistency past the sweep simply by omitting a field.

    `known` is the story's key event ids. Empty means the projection was called
    without story order and membership cannot be checked; two distinct declared
    ids are then the most that can be established, and that is what is required.
    """
    if not source or not prev_source or source == prev_source:
        return False
    if known and (source not in known or prev_source not in known):
        return False
    return True


def _state_changes(
    shot: dict[str, Any],
    event_id: str,
    source: str,
    wardrobe: dict[str, tuple[str, str]],
    known: frozenset[str],
) -> list[dict[str, Any]]:
    """Declare the wardrobe flips a cut makes *by cutting*, and only those.

    `appearance_continuity_flags` holds a character's `state_id` across a scene
    unless the beat declares a change, because inside a continuous scene a silent
    flip means somebody changed clothes between two shots. A movement is not a
    continuous scene: its two halves are routinely drawn from different weeks of
    the story, and that is the entire form. So the sweep fired on the trailer's
    defining move, and the cut had no `state_changes` field to answer with —
    every reordered movement reported wardrobe breaks it had not committed.

    Asking the agent to declare them would be asking it to re-derive something
    already determinate, which is the same mistake the dialogue index exists to
    undo. `source_event_id` already says which key event each image came from,
    so the boundary is computable: a state that changes **across a verified jump**
    to a different key event is licensed by the cut itself and declared here.

    Everything else is left to fire. A state that changes while `source_event_id`
    stays put is one story moment with two wardrobes, which is the real defect
    the sweep was written to catch. So is a state that changes across shots whose
    provenance cannot be established — see `_licensed_jump`.

    Mutates `wardrobe` in place: `{cast_id: (state_id, source_event_id)}`, the
    last state each character was seen in and the key event it came from.
    """
    declared: list[dict[str, Any]] = []
    for row in shot.get("cast") or []:
        if not isinstance(row, dict) or not row.get("cast_id"):
            continue
        cast_id = str(row.get("cast_id"))
        state_id = _clean(row.get("state_id"))
        if not state_id:
            continue
        previous = wardrobe.get(cast_id)
        wardrobe[cast_id] = (state_id, source)
        if not previous:
            continue
        prev_state, prev_source = previous
        if prev_state == state_id:
            continue
        if not _licensed_jump(source, prev_source, known):
            continue
        declared.append(
            {
                "cast_id": cast_id,
                "from_state_id": prev_state,
                "to_state_id": state_id,
                "during_event_id": event_id,
                "reason": f"the cut moves from {prev_source} to {source}",
            }
        )
    return declared


def pointer_only(cut: dict[str, Any]) -> dict[str, Any]:
    """The cut with every quoted line reduced back to the pointer that names it.

    Two jobs, one rule — **where a line carries a pointer, the pointer is the
    line** — applied at the two moments the text and the id can drift apart:

    * On the way in, so a response that sends `dlg_id` *and* text has its text
      dropped and re-derived from the grid. The contract says send one or the
      other; this is what makes the id actually authoritative rather than merely
      preferred.
    * On the way back out to a revision pass. The resolver fills `line` in place,
      so the cut echoed into the next prompt as YOUR OWN CUT held both the id and
      the words — handing the model the exact pair the prompt tells it never to
      send, and inviting it to edit the copy. A reworded line then survives,
      because `fill_dialogue_lines` only fills text that is missing. Measured:
      "Get him off the track." came back as "…the tracks." and re-resolution
      corrected nothing.

    A line the agent authored itself has no pointer and is left exactly as it is;
    that text is the record and there is nothing to re-derive it from.
    """
    def strip(line: Any) -> Any:
        if not isinstance(line, dict):
            return line
        if not (line.get("dlg_id") or line.get("dialogue_id")):
            return line
        # `excerpt` is what the resolver expands the id into, so it is the same
        # redundancy one layer down and goes with the text.
        return {k: v for k, v in line.items() if k not in ("line", "excerpt", "source_excerpt")}

    movements = []
    for movement in cut.get("movements") or []:
        if not isinstance(movement, dict):
            movements.append(movement)
            continue
        shots = []
        for shot in movement.get("shots") or []:
            if not isinstance(shot, dict) or "line" not in shot:
                shots.append(shot)
                continue
            shots.append({**shot, "line": strip(shot.get("line"))})
        movements.append({**movement, "shots": shots})
    return {**cut, "movements": movements}


def _dialogue(shot: dict[str, Any]) -> list[dict[str, Any]]:
    line = shot.get("line")
    if not isinstance(line, dict) or not _clean(line.get("line")):
        return []
    row = {
        "order": 1,
        "speaker_id": line.get("speaker_id"),
        "speaker_name": line.get("speaker_name"),
        "cast_age_state": {
            "cast_id": line.get("speaker_id"),
            "age_id": line.get("age_id"),
            "state_id": line.get("state_id"),
        },
        "line": _clean(line.get("line")),
    }
    # A stinger is quoted from somewhere. The scene phase edges every spoken line
    # to a `dg` coordinate; a cut carried none, because this builder had no slot
    # for one. Carry whatever the agent authored rather than dropping it.
    excerpt = line.get("excerpt") or line.get("source_excerpt")
    if excerpt:
        row["excerpt"] = excerpt
    return [row]


def _group_shots(shots: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Consecutive `montage_run` shots at one tempo become a beat; others stand alone.

    A montage is a run of images read as a single moment, so the run is the beat
    and its shots are that beat's events.

    But a beat carries one `tension.pace`, and a trailer's escalation is usually
    marked as one long montage that speeds up inside itself — building, quick,
    urgent, breakneck. Collapsing all of that into a single beat would keep only
    the first term and delete the acceleration from the graph, which is the one
    property the form is built on. So a change of pace closes the run: an
    accelerating montage is a series of runs, each faster than the last.
    """
    groups: list[list[dict[str, Any]]] = []
    run: list[dict[str, Any]] = []
    run_pace = ""
    for shot in shots:
        pace = _clean(shot.get("pace")).lower()
        if shot.get("montage_run"):
            if run and pace != run_pace:
                groups.append(run)
                run = []
            if not run:
                run_pace = pace
            run.append(shot)
            continue
        if run:
            groups.append(run)
            run = []
        groups.append([shot])
    if run:
        groups.append(run)
    return groups


def order_movements(movements: list[Any]) -> list[dict[str, Any]]:
    """Put the movements back into act-shape order after a merge.

    The cut's *shot* order is authorial and untouched here. The *movement*
    sequence is not: hook → promise → escalation → button is the form, stated as
    a binding rule, so a continuation pass that returns escalation shots must not
    leave them sitting after the button. Sorting is stable, so order inside a
    movement — and between two runs of the same movement — is preserved exactly
    as authored. A movement name off the act shape keeps the rank of whatever
    preceded it, so it stays where it arrived instead of being flung to one end.
    """
    ranked: list[tuple[int, int, dict[str, Any]]] = []
    last = 0
    for index, movement in enumerate(movements):
        if not isinstance(movement, dict):
            continue
        name = _clean(movement.get("movement")).lower()
        if name in MOVEMENT_ORDER:
            last = MOVEMENT_ORDER.index(name)
        ranked.append((last, index, movement))
    ranked.sort(key=lambda row: (row[0], row[1]))
    return [movement for _, _, movement in ranked]


_IMAGE_STOPWORDS = frozenset(
    (
        "a", "an", "and", "as", "at", "away", "behind", "beneath", "between", "but", "by",
        "down", "for", "from", "her", "his", "in", "into", "is", "it", "its", "of", "off",
        "on", "onto", "one", "out", "over", "the", "their", "then", "through", "to",
        "under", "up", "while", "with",
    )
)


def _image_key(image: str) -> frozenset[str]:
    words = "".join(c if c.isalnum() else " " for c in image.lower()).split()
    return frozenset(w for w in words if w not in _IMAGE_STOPWORDS and len(w) > 2)


# How much two images may share before they are one image. Two shots drawn from
# the *same* key event are already describing one moment, so a much weaker
# overlap is enough to call them a restatement — while two shots from different
# parts of the story have to look almost identical before we merge them.
_ALIKE_ACROSS_EVENTS = 0.45
_ALIKE_WITHIN_EVENT = 0.28


def _too_alike(a: frozenset[str], b: frozenset[str], threshold: float) -> bool:
    """Two images that share most of their content words are one image.

    Exact-match dedup is not enough. A revision asked to deepen a cut will
    happily hand back "the door swings inward without resistance" beside "the
    door swings inward on dry stone" — different strings, one shot. Left in,
    they satisfy the shot band by padding, which is exactly what the band exists
    to prevent.
    """
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= threshold


def dedupe_shots(cut: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Drop shots that restate one already in the cut. Returns `(cut, dropped)`."""
    kept: list[tuple[frozenset[str], str]] = []
    dropped = 0
    movements: list[dict[str, Any]] = []
    for movement in cut.get("movements") or []:
        if not isinstance(movement, dict):
            continue
        shots: list[dict[str, Any]] = []
        for shot in movement.get("shots") or []:
            if not isinstance(shot, dict):
                continue
            key = _image_key(_clean(shot.get("image")))
            source = _clean(shot.get("source_event_id"))
            if key and any(
                _too_alike(
                    key,
                    seen,
                    _ALIKE_WITHIN_EVENT
                    if source and source == seen_source
                    else _ALIKE_ACROSS_EVENTS,
                )
                for seen, seen_source in kept
            ):
                dropped += 1
                continue
            kept.append((key, source))
            shots.append(shot)
        if not shots:
            continue
        trimmed = dict(movement)
        trimmed["shots"] = shots
        movements.append(trimmed)
    out = dict(cut)
    out["movements"] = movements
    return out, dropped


def chronology_profile(
    source_ids: list[str],
    story_order: list[str],
) -> dict[str, Any]:
    """How much the cut's order still follows the story's order.

    A trailer's defining structural move is that it reorders. A cut that walks
    the key events top to bottom is a synopsis with trailer vocabulary on it, and
    that reads identically to a real trailer in every other measure — the act
    shape is there, the pace accelerates, the montage exists. So it needs its own
    number.

    `forward_ratio` is the share of consecutive shot pairs that move forward
    through the story. 1.0 means the cut never once looked backwards.
    `hook_position` is where in the story the opening image was drawn from, on
    0..1 — a hook taken from the story's own opening is the specific tell.
    """
    rank = {event_id: i for i, event_id in enumerate(story_order) if event_id}
    ranks = [rank[s] for s in source_ids if s in rank]
    pairs = list(pairwise(ranks))
    forward = sum(1 for a, b in pairs if b > a)
    span = max(1, len(story_order) - 1)
    return {
        "shots_traced": len(ranks),
        "shots_total": len(source_ids),
        "forward_ratio": round(forward / len(pairs), 3) if pairs else None,
        "backward_jumps": sum(1 for a, b in pairs if b < a),
        "hook_position": round(ranks[0] / span, 3) if ranks else None,
    }


def chronology_flags(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn the chronology profile into remarks the run reports as drift."""
    flags: list[dict[str, Any]] = []
    traced, total = profile.get("shots_traced") or 0, profile.get("shots_total") or 0
    if total and traced < total * 0.6:
        flags.append(
            {
                "code": "cut_untraced_shots",
                "path": "cut",
                "message": (
                    f"only {traced}/{total} shots name a key event they were drawn from, "
                    "so the cut's ordering cannot be checked"
                ),
                "severity": "warning",
            }
        )
        return flags
    ratio = profile.get("forward_ratio")
    if ratio is not None and ratio >= 0.9:
        flags.append(
            {
                "code": "cut_follows_chronology",
                "path": "cut",
                "message": (
                    f"{ratio:.0%} of consecutive shots move forward through the story — the cut "
                    "is running the story in order rather than reordering it for effect"
                ),
                "severity": "warning",
            }
        )
    hook = profile.get("hook_position")
    if hook is not None and hook <= 0.15:
        flags.append(
            {
                "code": "cut_hook_from_opening",
                "path": "cut",
                "message": (
                    "the opening image is drawn from the story's own opening, where nothing is "
                    "unanswerable yet — a hook should come from the middle or the end"
                ),
                "severity": "warning",
            }
        )
    return flags


def rhythm_flags(cut: dict[str, Any]) -> list[dict[str, Any]]:
    """Rhythm findings on the roles a movement's shots declare.

    The trailer reuses the same role vocabulary the other scopes put on their
    units, so this is the same check `pages` and `beats` get, applied per
    movement. Worth having here specifically: a cut is the scope most able to
    string together images that each work alone and have no rhythm together,
    because nothing in it is anchored to a continuous scene.

    Silent for a cut that declares no roles — the field is optional and its
    absence is not a defect.
    """
    from storyatom.graph.units import unit_flags

    flags: list[dict[str, Any]] = []
    for index, movement in enumerate(cut.get("movements") or []):
        if not isinstance(movement, dict):
            continue
        shots = [s for s in (movement.get("shots") or []) if isinstance(s, dict)]
        roled = [
            {"order": position + 1, "image": s.get("image") or "", "role": s.get("role")}
            for position, s in enumerate(shots)
            if s.get("role")
        ]
        if not roled:
            continue
        movement_id = movement.get("title") or f"movement {index + 1}"
        for flag in unit_flags(roled, container_id=movement_id, scope_key="trailer"):
            flags.append(
                {
                    "code": flag["code"],
                    "path": f"movements[{index}]",
                    "message": f"{movement_id}: {flag['message']}",
                    "severity": flag["severity"],
                }
            )
    return flags


def disclosure_flags(cut: dict[str, Any]) -> list[dict[str, Any]]:
    """Whether the cut's information decision was made at all, and held.

    A trailer is an information decision before it is anything else: what the
    viewer walks away holding, and what the piece keeps. The other scopes track
    that per character across scenes; a trailer has one party who matters and
    one boundary, so it declares the pair directly.

    Two failures are worth naming, and they are opposites — showing the turn,
    and promising nothing. Both are reported rather than corrected, because
    which facts belong on which side is the authorial decision this phase exists
    to make.
    """
    block = cut.get("knowledge")
    if not isinstance(block, dict) or not block:
        return []

    discloses = [f for f in (block.get("discloses") or []) if isinstance(f, str) and f.strip()]
    withholds = [f for f in (block.get("withholds") or []) if isinstance(f, str) and f.strip()]
    flags: list[dict[str, Any]] = []

    both = sorted({f.strip() for f in discloses} & {f.strip() for f in withholds})
    if both:
        flags.append(
            {
                "code": "cut_discloses_what_it_withholds",
                "path": "knowledge",
                "message": (
                    "the cut claims to both give and keep: "
                    + ", ".join(both)
                    + " — a fact cannot be on both sides of the decision"
                ),
                "severity": "error",
            }
        )
    if discloses and not withholds:
        flags.append(
            {
                "code": "cut_withholds_nothing",
                "path": "knowledge",
                "message": (
                    "the cut names what it gives away and nothing it keeps back — a trailer "
                    "that withholds nothing has shown the piece, and there is no reason left "
                    "to watch it"
                ),
                "severity": "warning",
            }
        )
    if withholds and not discloses:
        flags.append(
            {
                "code": "cut_promises_nothing",
                "path": "knowledge",
                "message": (
                    "the cut names what it keeps back and nothing it gives — withholding is "
                    "only tension when something was promised first"
                ),
                "severity": "warning",
            }
        )
    return flags


def synthesise_containers(
    cut: dict[str, Any],
    policy: RunPolicy,
    story_order: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Project a cut onto `(scenes_doc, beats_doc, remarks)`."""
    remarks: list[dict[str, Any]] = []
    movements = [m for m in (cut.get("movements") or []) if isinstance(m, dict)]
    if not movements:
        remarks.append(
            {
                "code": "cut_empty",
                "path": "cut",
                "message": "the cut returned no movements",
                "severity": "error",
            }
        )
        return {"scenes": [], "assumptions": []}, {"by_scene": {}}, remarks

    # The key events a `source_event_id` may name. A wardrobe change is licensed
    # by a jump between two of *these* — an id naming nothing is not provenance.
    known_events = frozenset(e for e in (story_order or []) if e)

    scenes: list[dict[str, Any]] = []
    by_scene: dict[str, Any] = {}

    for index, movement in enumerate(movements, start=1):
        scene_id = f"scene_{index:03d}"
        name = _clean(movement.get("movement")).lower()
        if name and name not in MOVEMENT_ORDER:
            remarks.append(
                {
                    "code": "cut_unknown_movement",
                    "path": scene_id,
                    "message": f"movement {name!r} is not part of the trailer act shape",
                    "severity": "warning",
                }
            )
        shots = [s for s in (movement.get("shots") or []) if isinstance(s, dict)]
        for position, shot in enumerate(shots, start=1):
            path = f"{scene_id}.shots[{position}]"
            if not _clean(shot.get("image")):
                remarks.append(
                    {
                        "code": "cut_shot_without_image",
                        "path": path,
                        "message": "shot carries no image — a shot is one concrete visual moment",
                        "severity": "error",
                    }
                )
            if not _clean(shot.get("source_event_id")):
                remarks.append(
                    {
                        "code": "cut_shot_untraced",
                        "path": path,
                        "message": (
                            "shot names no source_event_id, so its place in the story is unknown "
                            "and the cut's ordering cannot be checked"
                        ),
                        "severity": "warning",
                    }
                )
            pace = _clean(shot.get("pace")).lower()
            if pace in _FAST_PACES and _is_static_image(_clean(shot.get("image"))):
                remarks.append(
                    {
                        "code": "cut_static_image_at_speed",
                        "path": path,
                        "message": (
                            f"shot is marked {pace!r} but nothing in it moves — a held image does "
                            "not cut faster because it is labelled faster"
                        ),
                        "severity": "warning",
                    }
                )
            if pace and pace not in PACE_SCALE:
                remarks.append(
                    {
                        "code": "cut_pace_unreadable",
                        "path": path,
                        "message": f"pace {pace!r} is not on the scale, so its rhythm cannot be compared",
                        "severity": "warning",
                    }
                )
        if not shots:
            remarks.append(
                {
                    "code": "cut_movement_empty",
                    "path": scene_id,
                    "message": "movement carries no shots",
                    "severity": "warning",
                }
            )
            continue

        title = _clean(movement.get("title"))
        if not title or _is_function_title(title):
            # Titling by function tells a reader nothing about the cut.
            remarks.append(
                {
                    "code": "cut_title_is_function",
                    "path": scene_id,
                    "message": f"movement title {title!r} names the function, not the image",
                    "severity": "warning",
                }
            )

        locations = [
            s.get("main_location_id") for s in shots if _clean(s.get("main_location_id"))
        ]
        scene: dict[str, Any] = {
            "id": scene_id,
            "number": index,
            "title": title or f"movement {index}",
            "summary": " ".join(_clean(s.get("image")) for s in shots)[:1200],
            "movement": name or None,
            "entities": {
                "main_locations": sorted({loc for loc in locations if loc}),
                "cast_age_state": [
                    row
                    for shot in shots
                    for row in _present(shot)["cast_age_state"]
                ],
                "prop_state": [
                    row for shot in shots for row in _present(shot)["prop_state"]
                ],
            },
        }
        atmosphere = movement.get("atmosphere")
        if isinstance(atmosphere, dict) and atmosphere:
            scene["atmosphere"] = atmosphere
        scenes.append(scene)

        beats: list[dict[str, Any]] = []
        # What each character was last wearing in this movement, and the shot it
        # was seen in. Carried across beats because the appearance sweep runs per
        # *scene*, which is what a movement projects to.
        wardrobe: dict[str, tuple[str, str]] = {}
        for order, group in enumerate(_group_shots(shots), start=1):
            beat_id = f"beat_{scene_id}_{order:03d}"
            lead = group[0]
            events = []
            changes: list[dict[str, Any]] = []
            for position, shot in enumerate(group, start=1):
                event_id = f"evt_{beat_id}_{position:03d}"
                source = _clean(shot.get("source_event_id"))
                changes.extend(_state_changes(shot, event_id, source, wardrobe, known_events))
                interior, exterior = _space(shot)
                events.append(
                    {
                        "id": event_id,
                        "description": _clean(shot.get("image")),
                        "interior": interior,
                        "exterior": exterior,
                        "entities": {"present": _present(shot)},
                        "dialogue_block": _dialogue(shot),
                        "edges": {"dialogue": _dialogue(shot)},
                        # Where in the story this image came from, which is not
                        # where it sits in the cut. Kept on the event so the
                        # reordering survives into the finished graph.
                        "source_event_id": source or None,
                    }
                )
            beat_dialogue = [line for shot in group for line in _dialogue(shot)]
            for position, line in enumerate(beat_dialogue, start=1):
                line["order"] = position
            beats.append(
                {
                    "id": beat_id,
                    "order": order,
                    "parent_scene_id": scene_id,
                    "main_location_id": _clean(lead.get("main_location_id")) or None,
                    "time_of_day": _clean(lead.get("time_of_day")) or "night",
                    "tension": {
                        "emotional": _clean((movement.get("atmosphere") or {}).get("mood")),
                        "pace": _clean(lead.get("pace")) or "measured",
                    },
                    "staging": {
                        "sub_location_id": (lead.get("sub_location") or {}).get("id"),
                        "placements": _placements(lead),
                        "transitions": [],
                    },
                    "state_changes": changes,
                    "dialogue_present": bool(beat_dialogue),
                    "dialogue_block": beat_dialogue,
                    "events": events,
                }
            )
        by_scene[scene_id] = {"parent_scene_id": scene_id, "beats": beats}

    profile = chronology_profile(
        [
            _clean(shot.get("source_event_id"))
            for movement in movements
            for shot in (movement.get("shots") or [])
            if isinstance(shot, dict)
        ],
        [e for e in (story_order or []) if e],
    )
    if story_order:
        remarks.extend(chronology_flags(profile))
    # Both are silent unless the cut declared the optional fields they read, so
    # a trailer authored before these existed reports exactly what it did before.
    remarks.extend(rhythm_flags(cut))
    remarks.extend(disclosure_flags(cut))

    return (
        {
            "scenes": scenes,
            "assumptions": cut.get("assumptions") or [],
            "chronology": profile,
        },
        {"by_scene": by_scene},
        remarks,
    )
