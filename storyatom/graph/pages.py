"""Turn an authored comic issue into the containers the pipeline reads.

A comic page is composed as a whole. Panel count, shape and size are one design
decision — a splash *is* the page, so nothing else can be on it — and the page
turn only works if you know which side you are printing on. None of that is
decidable one panel at a time.

The old pipeline decided it exactly that way: the beat phase chose how many
panels a page had, and the frame phase chose each panel's shape in its own call,
in parallel, blind to the others. Live output was 49% impossible — 22 of 45 pages
claimed a full-page panel alongside other panels, one page claiming three
splashes across three panels.

So a comic is authored as pages, in one pass over the whole issue, and projected
here onto the scene/beat/event/frame contract everything downstream reads:

* one **beat** per page, carrying `layout` (page, side, spread, turn)
* one **event** per panel
* one **frame** per panel, synthesised from the panel itself — a page authors at
  concept level, so the panel's own visual *is* the shot description

Nothing here calls a model.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from storyatom.graph.atmosphere import resolve_frame_atmosphere
from storyatom.graph.layout import FLAT_RUN, RECTO, flat_runs, page_side, spread_of
from storyatom.graph.normalize import (
    normalize_facing_direction,
    resolve_frame_camera_sublocation_view,
)

# A page is tiled from a template, not from free-form sizes. Asking for sizes
# that "add up to about one page" is an arithmetic constraint, and three live
# runs showed it does not hold: pages came back at 1.33, 1.50 and 2.00 of a page
# even with the fractions written into the prompt. A template makes the overflow
# impossible to express rather than merely discouraged — and it is how page
# layout actually works, since artists compose against a grid.
PAGE_TEMPLATES: dict[str, tuple[str, ...]] = {
    # One image, two pages. The apex — the reader turns and the whole opening is
    # a single picture. It consumes a verso and the recto beside it, because that
    # pair is what the eye sees at once; a "spread" across a fold is not one.
    "spread": ("spread",),
    "splash": ("splash",),
    "two_stack": ("half", "half"),
    "three_tier": ("wide_tier", "wide_tier", "wide_tier"),
    "feature_pair": ("half", "quarter", "quarter"),
    "four_grid": ("quarter", "quarter", "quarter", "quarter"),
    "feature_row": ("half", "sixth", "sixth", "sixth"),
    "five_beat": ("half", "sixth", "sixth", "sixth", "sixth"),
    "six_grid": ("sixth",) * 6,
    "seven_beat": ("half", "fourteenth", "fourteenth", "fourteenth", "fourteenth", "fourteenth", "fourteenth"),
}
# Seven panels is the ceiling. Past that a page stops reading as drawn moments
# and starts reading as a contact sheet — and the pressure to go denser is
# usually a page count that wants padding, not a scene that wants detail.
MAX_PANELS = 7
# Templates that consume more than one page of the issue.
TEMPLATE_SPAN = {"spread": 2}

DEFAULT_TEMPLATE = "four_grid"

LETTERING_STYLES = ("balloon", "caption", "thought", "whisper", "burst", "off_panel")

# Below this an issue is too short for one direction to mean anything: a
# four-panel sequence can honestly hold a single angle.
VIEW_MONOTONY_FLOOR = 8

# Share of panels one direction may hold before the camera has stopped turning.
# Six directions spread evenly is 17% each; an issue that varied its angles
# honestly ran 35% on its most-used one. Checking for a *single* direction
# instead let 93% through — three directions used, 62 of 66 panels facing north,
# and a check that reported clean.
VIEW_DOMINANCE_MAX = 0.70


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def template_span(page: dict[str, Any]) -> int:
    """How many pages of the issue this page consumes."""
    return TEMPLATE_SPAN.get(_clean(page.get("layout")).lower(), 1)


def template_slots(page: dict[str, Any]) -> tuple[str, ...] | None:
    """The panel sizes this page's template provides, or None if unrecognised."""
    return PAGE_TEMPLATES.get(_clean(page.get("layout")).lower())


def _normalise_style(raw: Any) -> str | None:
    """A lettering style, or None when the token is not one of the six.

    Case is not meaning, so `BALLOON` is a balloon. Nothing else is repaired.
    An earlier version folded separators so `off-panel` resolved to `off_panel`,
    which is the wrong shape of fix: the set of ways a model can misspell a token
    is open, a rewrite table can only ever chase the variants already seen, and
    every entry hides an authoring fault the agent should have been told about.
    The prompt names the six tokens; anything else is reported.
    """
    style = _clean(raw).lower()
    return style if style in LETTERING_STYLES else None


def _dialogue(panel: dict[str, Any]) -> list[dict[str, Any]]:
    """Lettering on this panel, in reading order."""
    out: list[dict[str, Any]] = []
    for order, line in enumerate(panel.get("dialogue") or [], start=1):
        if not isinstance(line, dict) or not _clean(line.get("line")):
            continue
        row = {
            "order": order,
            "speaker_id": line.get("speaker_id"),
            "speaker_name": line.get("speaker_name"),
            "cast_age_state": {
                "cast_id": line.get("speaker_id"),
                "age_id": line.get("age_id"),
                "state_id": line.get("state_id"),
            },
            "line": _clean(line.get("line")),
            "style": _normalise_style(line.get("style")) or "balloon",
        }
        # Where the line came from in the source, as the page authored it. The
        # scene phase edges every spoken line to a `dg` coordinate and a comic
        # issue carried none at all — not because the agent refused, but because
        # this builder emitted a fixed shape and had nowhere to put one.
        excerpt = line.get("excerpt") or line.get("source_excerpt")
        if excerpt:
            row["excerpt"] = excerpt
        out.append(row)
    return out


def lettering_flags(page: dict[str, Any], number: int) -> list[dict[str, Any]]:
    """Say so when a style was not understood, instead of quietly relettering.

    Falling back to `balloon` is the safe default and also the loudest one: it
    puts a tail on a mouth. A run that silently relettered every `off-panel` as
    a balloon looked, from every artifact, like an agent that never used the
    style at all.
    """
    flags: list[dict[str, Any]] = []
    for position, panel in enumerate(page.get("panels") or [], start=1):
        if not isinstance(panel, dict):
            continue
        for line in panel.get("dialogue") or []:
            if not isinstance(line, dict) or not _clean(line.get("line")):
                continue
            raw = _clean(line.get("style"))
            if raw and _normalise_style(raw) is None:
                flags.append(
                    {
                        "code": "lettering_style_unknown",
                        "path": f"page_{number:03d}.panel_{position}",
                        "message": (
                            f"lettering style {raw!r} is not one of "
                            f"{', '.join(LETTERING_STYLES)} — lettered as a balloon, which "
                            "asserts the speaker is in the panel"
                        ),
                        "severity": "warning",
                    }
                )
    return flags


def _present(panel: dict[str, Any]) -> dict[str, Any]:
    return {
        "cast_age_state": [
            {"cast_id": r.get("cast_id"), "age_id": r.get("age_id"), "state_id": r.get("state_id")}
            for r in (panel.get("cast") or [])
            if isinstance(r, dict) and r.get("cast_id")
        ],
        "prop_state": [
            {"prop_id": r.get("prop_id"), "state_id": r.get("state_id")}
            for r in (panel.get("props") or [])
            if isinstance(r, dict) and r.get("prop_id")
        ],
    }


# Consecutive panels framing the same people before it reads as one locked-off
# setup. Three is ordinary — a two-shot, a reverse, a return — so the run has to
# be longer than the panel-count threshold before it means anything.
FLAT_FRAMING_RUN = 4


def framing_runs(sets: list[frozenset[str]]) -> list[dict[str, Any]]:
    """Runs of consecutive panels that frame exactly the same cast.

    Read straight across pages, because the reader does not see page boundaries
    either — the same reason `flat_runs` does. Empty sets are skipped rather than
    grouped: a sequence of objects and details is a device, not a locked camera.
    """
    runs: list[dict[str, Any]] = []
    start = 0
    for i in range(1, len(sets) + 1):
        if i < len(sets) and sets[i] == sets[start]:
            continue
        if sets[start] and i - start >= FLAT_FRAMING_RUN:
            runs.append({"from_panel": start + 1, "to_panel": i, "cast": sorted(sets[start])})
        start = i
    return runs


def _view_edge(
    panel: dict[str, Any],
    page: dict[str, Any],
    location_enrichments: dict[str, Any] | None,
) -> dict[str, Any]:
    """Resolve the panel's `view` to the sub_location view text enrich wrote.

    A film frame gets this from `camera_facing_direction`, resolved by the frames
    phase. A comic has no camera to face, but it has the same question — which
    wall of the room is this panel looking at — and the same answer waiting in
    `sub_location.*_view`. The page phase is already handed that geography in its
    context; until now it had nowhere to point back with, so the views reached
    the prompt and never reached the graph.
    """
    sub = panel.get("sub_location")
    direction = normalize_facing_direction(_clean(panel.get("view")))
    if not isinstance(sub, dict) or not direction:
        return {}
    # The resolver takes one location's enrichment, not the map of all of them,
    # so the page's main location is what selects it. Passing the map hands it a
    # document with no interior/exterior and the view text resolves to "".
    main_location_id = _clean(page.get("main_location_id"))
    enrichment = (location_enrichments or {}).get(main_location_id)
    resolved = resolve_frame_camera_sublocation_view(
        {
            "interior": {"sub_location": sub},
            "camera_facing_direction": {"direction": direction, "sub_location": sub},
            "main_location_id": main_location_id or None,
        },
        location_enrichment=enrichment if isinstance(enrichment, dict) else {},
        default_facing=direction,
    )
    edge = resolved.get("camera_facing_direction")
    return {"camera_facing_direction": edge} if isinstance(edge, dict) else {}


def view_flags(page: dict[str, Any], number: int) -> list[dict[str, Any]]:
    """A panel placed in a space should say which way it looks.

    Not an error: a close-up of a hand is in no particular direction, and forcing
    one would be inventing geography rather than pointing at it.
    """
    flags: list[dict[str, Any]] = []
    for position, panel in enumerate(page.get("panels") or [], start=1):
        if not isinstance(panel, dict):
            continue
        sub = panel.get("sub_location")
        if not isinstance(sub, dict) or not (sub.get("id") or sub.get("name")):
            continue
        raw = _clean(panel.get("view"))
        if not raw:
            flags.append(
                {
                    "code": "panel_view_unset",
                    "path": f"page_{number:03d}/panel_{position:03d}",
                    "message": (
                        f"panel {position} is set in {sub.get('name') or sub.get('id')} but does "
                        "not say which way it looks, so the sub_location's directional views "
                        "cannot reach the shot"
                    ),
                    "severity": "warning",
                }
            )
        elif not normalize_facing_direction(raw):
            flags.append(
                {
                    "code": "panel_view_unknown",
                    "path": f"page_{number:03d}/panel_{position:03d}",
                    "message": (
                        f"panel {position} looks {raw!r}, which is not one of the six directions "
                        "the graph resolves views against"
                    ),
                    "severity": "warning",
                }
            )
    return flags


def page_cast(page: dict[str, Any]) -> list[dict[str, Any]]:
    """Who appears on this page, and in what state.

    The page is the unit of composition, so it is also the unit of declaration:
    a panel inherits the roster rather than re-deciding who is present, exactly
    as a frame inherits a beat's staging instead of re-blocking the room.

    An issue authored before the roster existed falls back to the union of its
    panels, in first-appearance order, so an older graph still projects. That is
    a recovery, not the contract — `cast_roster_missing` says so.
    """
    # Key presence, not truthiness: a landscape splash or an empty room declares
    # `"cast": []` and means it. Recovering a roster from the panels there would
    # turn a deliberate "nobody" into "whatever the panels happened to draw".
    if isinstance(page.get("cast"), list):
        return [
            {"cast_id": r.get("cast_id"), "age_id": r.get("age_id"), "state_id": r.get("state_id")}
            for r in page["cast"]
            if isinstance(r, dict) and r.get("cast_id")
        ]
    seen: set[str] = set()
    recovered: list[dict[str, Any]] = []
    for panel in page.get("panels") or []:
        if not isinstance(panel, dict):
            continue
        for row in _present(panel)["cast_age_state"]:
            if row["cast_id"] in seen:
                continue
            seen.add(row["cast_id"])
            recovered.append(row)
    return recovered


def _placements(page: dict[str, Any]) -> list[dict[str, Any]]:
    """The page roster in `beat.staging`'s shape.

    A comic has no camera and no floor geometry — the panel is the shot and the
    page template is the frame — so the spatial fields carry the neutral values
    the rest of the graph expects rather than blocking nobody authored.
    """
    return [
        {
            **row,
            "sector": "north",
            "depth_ring": "mid",
            "facing": "south",
            "pose": "standing",
            "in_room": True,
        }
        for row in page_cast(page)
    ]


def _state_changes(page: dict[str, Any], beat_id: str, panels: int) -> list[dict[str, Any]]:
    """Declared changes, with the authored panel index resolved to an event id.

    A page author cannot name `evt_*` — the ids are minted here — so the page
    contract says `during_panel`, a 1-based index into its own panels, and this
    turns it into the boundary `continuity.py` already reads.
    """
    out: list[dict[str, Any]] = []
    for entry in page.get("state_changes") or []:
        if not isinstance(entry, dict) or not entry.get("cast_id"):
            continue
        change = {
            "cast_id": entry.get("cast_id"),
            "from_state_id": entry.get("from_state_id"),
            "to_state_id": entry.get("to_state_id"),
            "reason": _clean(entry.get("reason")),
        }
        panel_index = entry.get("during_panel")
        if isinstance(panel_index, int) and 1 <= panel_index <= panels:
            change["during_event_id"] = f"evt_{beat_id}_{panel_index:03d}"
        out.append(change)
    return out


def cast_flags(
    page: dict[str, Any], number: int, sequence_cast: set[str] | None = None
) -> list[dict[str, Any]]:
    """Whether the page's panels agree with the page's own declaration.

    Three ways they can disagree, and they are different faults: a panel showing
    somebody the page never declared, a page declaring somebody the sequence
    never had, and a panel dressing a declared character differently without the
    page saying so.
    """
    flags: list[dict[str, Any]] = []
    path = f"page_{number:03d}"
    panels = [p for p in (page.get("panels") or []) if isinstance(p, dict)]
    if not panels:
        return flags

    if not isinstance(page.get("cast"), list):
        flags.append(
            {
                "code": "cast_roster_missing",
                "path": path,
                "message": (
                    "the page does not declare who appears on it — the roster was recovered "
                    "from its panels, so nothing states who the page is about"
                ),
                "severity": "warning",
            }
        )

    roster = {row["cast_id"]: row for row in page_cast(page)}
    changed_to = {
        (str(c.get("cast_id")), str(c.get("to_state_id") or ""))
        for c in (page.get("state_changes") or [])
        if isinstance(c, dict)
    }
    for position, panel in enumerate(panels, start=1):
        for row in _present(panel)["cast_age_state"]:
            cast_id = str(row["cast_id"])
            declared = roster.get(cast_id)
            if declared is None:
                flags.append(
                    {
                        "code": "cast_undeclared_on_page",
                        "path": f"{path}/panel_{position:03d}",
                        "message": (
                            f"{cast_id} is drawn in panel {position} but the page does not "
                            "declare them present"
                        ),
                        "severity": "error",
                    }
                )
                continue
            state = str(row.get("state_id") or "")
            expected = str(declared.get("state_id") or "")
            if state and expected and state != expected and (cast_id, state) not in changed_to:
                flags.append(
                    {
                        "code": "cast_state_undeclared_on_page",
                        "path": f"{path}/panel_{position:03d}",
                        "message": (
                            f"{cast_id} is {expected} on the page roster and {state} in panel "
                            f"{position}, with no state_changes entry for it"
                        ),
                        "severity": "warning",
                    }
                )

    drawn = {
        str(row["cast_id"])
        for panel in panels
        for row in _present(panel)["cast_age_state"]
    }
    for cast_id in roster:
        if cast_id not in drawn:
            flags.append(
                {
                    "code": "cast_declared_but_unseen",
                    "path": path,
                    "message": (
                        f"{cast_id} is declared on this page but drawn in none of its panels — "
                        "a comic has no off-camera, so the roster is who is seen, not who is near"
                    ),
                    "severity": "warning",
                }
            )

    if sequence_cast:
        for cast_id in roster:
            if cast_id not in sequence_cast:
                flags.append(
                    {
                        "code": "cast_absent_from_sequence",
                        "path": path,
                        "message": (
                            f"{cast_id} appears on this page but the sequence does not list them "
                            "among its present cast"
                        ),
                        "severity": "warning",
                    }
                )
    return flags


def geometry_flags(page: dict[str, Any], number: int) -> list[dict[str, Any]]:
    """Whether this page can be drawn as the template it claims."""
    flags: list[dict[str, Any]] = []
    panels = [p for p in (page.get("panels") or []) if isinstance(p, dict)]
    path = f"page_{number:03d}"
    if not panels:
        flags.append(
            {
                "code": "page_empty",
                "path": path,
                "message": "page carries no panels",
                "severity": "error",
            }
        )
        return flags

    name = _clean(page.get("layout")).lower()
    slots = PAGE_TEMPLATES.get(name)
    if slots is None:
        flags.append(
            {
                "code": "page_template_unknown",
                "path": path,
                "message": (
                    f"layout {name or '(missing)'!r} is not a page template — one of "
                    f"{sorted(PAGE_TEMPLATES)}"
                ),
                "severity": "error",
            }
        )
        return flags

    span = TEMPLATE_SPAN.get(name, 1)
    if span > 1 and number % 2:
        flags.append(
            {
                "code": "page_spread_off_fold",
                "path": path,
                "message": (
                    f"a spread opens on page {number}, a recto — the two pages a reader sees at "
                    "once are a verso and the recto after it, so a spread must start on an even page"
                ),
                "severity": "error",
            }
        )

    if len(panels) > MAX_PANELS:
        flags.append(
            {
                "code": "page_overcrowded",
                "path": path,
                "message": (
                    f"{len(panels)} panels on one page — {MAX_PANELS} is the ceiling, past which a "
                    "page reads as a contact sheet rather than drawn moments"
                ),
                "severity": "warning",
            }
        )

    if len(panels) != len(slots):
        flags.append(
            {
                "code": "page_panel_count_mismatch",
                "path": path,
                "message": (
                    f"template {name!r} has {len(slots)} panel slots but the page supplied "
                    f"{len(panels)} — the page does not tile"
                ),
                "severity": "error",
            }
        )
    return flags


def synthesise_containers(
    issue: dict[str, Any],
    scenes_doc: dict[str, Any] | None = None,
    world_atmosphere: dict[str, Any] | None = None,
    location_enrichments: dict[str, Any] | None = None,
    enrichments: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Project an authored issue onto `(scenes, beats, frames, remarks)`.

    Scenes come from the scene phase when it ran; otherwise a page's declared
    `scene_id` groups pages into scenes, so the graph always has the container
    the wiki and coalesce expect.
    """
    remarks: list[dict[str, Any]] = []
    pages = [p for p in (issue.get("pages") or []) if isinstance(p, dict)]
    if not pages:
        remarks.append(
            {
                "code": "issue_empty",
                "path": "pages",
                "message": "the page phase returned no pages",
                "severity": "error",
            }
        )
        return {"scenes": []}, {"by_scene": {}}, {"frames": []}, remarks

    existing = {
        str(s.get("id")): s
        for s in ((scenes_doc or {}).get("scenes") or [])
        if isinstance(s, dict) and s.get("id")
    }

    by_scene: dict[str, Any] = {}
    frames: list[dict[str, Any]] = []
    order_in_scene: dict[str, int] = {}
    scene_order: list[str] = []

    # Who each sequence declared present, so a page can be held to it.
    sequence_cast = {
        sid: {
            str(r.get("cast_id"))
            for r in ((scene.get("entities") or {}).get("cast_age_state") or [])
            if isinstance(r, dict) and r.get("cast_id")
        }
        for sid, scene in existing.items()
    }

    number = 0
    misnumbered = False
    for page in pages:
        number += 1
        remarks.extend(geometry_flags(page, number))
        remarks.extend(
            cast_flags(page, number, sequence_cast.get(_clean(page.get("scene_id"))))
        )
        remarks.extend(view_flags(page, number))
        remarks.extend(lettering_flags(page, number))
        # The projection paginates positionally, so an authored gap or a page
        # number that ignores a spread's second side is absorbed silently and the
        # issue reads as if it had been numbered correctly. Say so once — a run
        # of these is one authoring fault, not one per page.
        authored = page.get("page")
        if isinstance(authored, int) and authored != number and not misnumbered:
            misnumbered = True
            remarks.append(
                {
                    "code": "page_number_renumbered",
                    "path": f"page_{number:03d}",
                    "message": (
                        f"the issue numbers this page {authored} and it paginates to {number} — "
                        "pagination follows position and spread span, so the authored numbers "
                        "were not used"
                    ),
                    "severity": "warning",
                }
            )
        panels = [p for p in (page.get("panels") or []) if isinstance(p, dict)]
        if not panels:
            # An empty page still occupies its template's span. Skipping without
            # advancing would shift every page after it, and a page moving by one
            # flips recto to verso — the whole issue's turn arithmetic, thrown off
            # by a page that only failed to carry panels.
            number += template_span(page) - 1
            continue
        # Panel area comes from the template, never from the panel, so a page
        # cannot claim more room than it has.
        slots = template_slots(page) or PAGE_TEMPLATES[DEFAULT_TEMPLATE]
        sizes = [
            slots[i] if i < len(slots) else slots[-1] for i in range(len(panels))
        ]

        sid = _clean(page.get("scene_id")) or "scene_001"
        if sid not in order_in_scene:
            order_in_scene[sid] = 0
            scene_order.append(sid)
        order_in_scene[sid] += 1
        order = order_in_scene[sid]

        beat_id = f"beat_{sid}_{order:03d}"
        scene_for_atmosphere = existing.get(sid) or {}
        span = template_span(page)
        spread = list(spread_of(number) or ()) if span == 1 else [number, number + 1]
        lead = panels[0]
        beat_dialogue = [line for panel in panels for line in _dialogue(panel)]
        for position, line in enumerate(beat_dialogue, start=1):
            line["order"] = position

        events: list[dict[str, Any]] = []
        for position, panel in enumerate(panels, start=1):
            event_id = f"evt_{beat_id}_{position:03d}"
            sub = panel.get("sub_location")
            events.append(
                {
                    "id": event_id,
                    "description": _clean(panel.get("image")),
                    "interior": {"sub_location": sub} if sub else None,
                    "exterior": None,
                    "entities": {"present": _present(panel)},
                    # Each consumer gets its own lines rather than a shared list:
                    # `beat_dialogue` renumbers `order` in place across the page,
                    # so an alias here would rewrite the panel's own lettering.
                    "dialogue_block": _dialogue(panel),
                    "edges": {"dialogue": _dialogue(panel)},
                }
            )
            # A page authors at concept level, so the panel's own visual is the
            # shot. Synthesising the frame here keeps the graph contract whole
            # without a second model pass re-describing what the page decided.
            # Frames are synthesised here rather than written by a frame phase,
            # so the atmosphere cascade has to be run here too — otherwise a
            # comic is the one format whose shots carry no resolved register at
            # all, and the `life` a page authored never reaches its panels.
            #
            # Resolved per panel although the inputs are per page: the result is
            # spread into the frame, and its nested `atmosphere` would otherwise
            # be one object shared by every panel on the page.
            resolved = resolve_frame_atmosphere(
                world=world_atmosphere or {},
                scene=scene_for_atmosphere,
                beat={"atmosphere": page.get("atmosphere"), "time_of_day": page.get("time_of_day")},
                frame={},
            )
            frames.append(
                {
                    "id": f"frame_{event_id}_001",
                    **resolved,
                    "event_id": event_id,
                    "parent_beat_id": beat_id,
                    "parent_scene_id": sid,
                    "shot_description": _clean(panel.get("image")),
                    "panel": {
                        "number": position,
                        "of": len(panels),
                        "size": sizes[position - 1],
                        "shape_note": _clean(panel.get("shape_note")),
                        "silent": not _dialogue(panel),
                        "sfx": _clean(panel.get("sfx")),
                    },
                    "visible": _present(panel),
                    # A film frame carries its own lines (`normalize_frame` sets
                    # `frame.dialogue_block`); a comic frame did not, so every
                    # check that reads dialogue off a frame saw a silent issue.
                    # Its own list, not an alias — see the note on the event above.
                    "dialogue_block": _dialogue(panel),
                    "main_location_id": _clean(page.get("main_location_id")) or None,
                    # The panel's space, carried on the frame and not only on the
                    # event. Without it a comic frame named a main location and
                    # nothing else, so the sub_location geography enrich authored
                    # — the six directional views the page phase is handed in its
                    # own context — could not be reached from the shot at all.
                    "interior": {"sub_location": sub} if sub else None,
                    "exterior": None,
                    **_view_edge(panel, page, location_enrichments),
                }
            )

        beat = {
            "id": beat_id,
            "order": order,
            "parent_scene_id": sid,
            "main_location_id": _clean(page.get("main_location_id")) or None,
            "time_of_day": _clean(page.get("time_of_day")) or "day",
            "tension": {
                "emotional": _clean((page.get("atmosphere") or {}).get("mood")),
                "pace": _clean(page.get("pace")) or "measured",
            },
            # The page declares its cast, so the beat carries a real roster
            # rather than an empty one. Without it a comic beat could not declare
            # anything at all, and every state change between panels read as an
            # undeclared continuity break — the one format with no way to say
            # "she is soaked now".
            "staging": {
                "sub_location_id": (lead.get("sub_location") or {}).get("id"),
                "placements": _placements(page),
                "transitions": [],
            },
            "state_changes": _state_changes(page, beat_id, len(panels)),
            "dialogue_present": bool(beat_dialogue),
            "dialogue_block": beat_dialogue,
            "events": events,
            # Page geometry is authored, so the numbering is known here rather
            # than measured afterwards.
            "layout": {
                "template": _clean(page.get("layout")).lower() or DEFAULT_TEMPLATE,
                "page": number,
                "side": page_side(number),
                "spread": spread or None,
                "spans": span,
                "panels": len(panels),
                "carries_turn": bool(page.get("carries_turn")),
                "turn_protected": bool(page.get("carries_turn")) and page_side(number) == "verso",
            },
        }
        atmosphere = page.get("atmosphere")
        if isinstance(atmosphere, dict) and atmosphere:
            beat["atmosphere"] = atmosphere
        by_scene.setdefault(sid, {"parent_scene_id": sid, "beats": []})["beats"].append(beat)
        number += span - 1

    # Every sequence the scene phase authored survives, in its order, whether or
    # not a page drew it. Emitting only the ones pages referenced would overwrite
    # the scene doc with a subset and quietly erase the record of what the issue
    # was supposed to cover — a sequence nobody drew is a gap to report, not a
    # sequence that never existed.
    ordering = list(existing) + [sid for sid in scene_order if sid not in existing]
    scenes: list[dict[str, Any]] = []
    for index, sid in enumerate(ordering, start=1):
        base = existing.get(sid) or {}
        beats = (by_scene.get(sid) or {}).get("beats") or []
        if not beats:
            remarks.append(
                {
                    "code": "sequence_undrawn",
                    "path": sid,
                    "message": (
                        f"sequence {base.get('title') or sid!r} has no pages — it is in the story "
                        "and not in the issue"
                    ),
                    "severity": "warning",
                }
            )
        scenes.append(
            {
                **base,
                "id": sid,
                "number": base.get("number") or index,
                "title": base.get("title") or f"sequence {index}",
                "summary": base.get("summary")
                or " ".join(e["description"] for b in beats for e in b["events"])[:1200],
            }
        )

    # An issue runs each sequence once, in order. Revisiting one means the issue
    # told its ending and then replayed its middle — which is how a page floor
    # gets padded rather than met. Live proof: pages 1-13 covered every sequence
    # and reached the ending, then pages 14-18 restarted at sequence 6.
    #
    # The replay is dropped rather than reported, for the same reason padding is
    # dropped from a cut: a page that repeats a sequence already told is not more
    # of the story, and keeping it would let the page band be satisfied by
    # repetition. The issue then runs short, which is visible as drift — an
    # honest number instead of a padded one.
    ordered = sorted(
        (b for v in by_scene.values() for b in v["beats"]),
        key=lambda x: x["layout"]["page"],
    )
    seen: list[str] = []
    dropped: list[dict[str, Any]] = []
    for beat in ordered:
        sid = beat["parent_scene_id"]
        if sid in seen and sid != seen[-1]:
            dropped.append(beat)
            continue
        if not seen or sid != seen[-1]:
            seen.append(sid)
    if dropped:
        replayed = sorted({b["parent_scene_id"] for b in dropped})
        pages_dropped = sorted(b["layout"]["page"] for b in dropped)
        remarks.append(
            {
                "code": "page_sequence_replayed",
                "path": ", ".join(replayed),
                "message": (
                    f"pages {pages_dropped} returned to sequence(s) already told and were dropped "
                    "— an issue runs each sequence once, so a repeat is padding rather than story"
                ),
                "severity": "warning",
            }
        )
        # By identity, not equality: two beats can be structurally equal — the
        # same panel count on the same sequence — and `b not in dropped` would
        # then discard the one that was kept.
        dropped_ids = {id(b) for b in dropped}
        keep = {id(b) for b in ordered if id(b) not in dropped_ids}
        for sid, v in list(by_scene.items()):
            v["beats"] = [b for b in v["beats"] if id(b) in keep]
            if not v["beats"]:
                by_scene.pop(sid)
        kept_events = {
            e["id"] for v in by_scene.values() for b in v["beats"] for e in b["events"]
        }
        frames[:] = [f for f in frames if f["event_id"] in kept_events]
        # Renumber, since dropping pages leaves gaps that would break the
        # recto/verso arithmetic every page-turn decision depends on.
        renumbered = 0
        for beat in sorted(
            (b for v in by_scene.values() for b in v["beats"]),
            key=lambda x: x["layout"]["page"],
        ):
            renumbered += 1
            span = beat["layout"].get("spans") or 1
            pair = (
                list(spread_of(renumbered) or ())
                if span == 1
                else [renumbered, renumbered + 1]
            )
            beat["layout"].update(
                {
                    "page": renumbered,
                    "side": page_side(renumbered),
                    "spread": pair or None,
                    "turn_protected": beat["layout"]["carries_turn"]
                    and page_side(renumbered) == "verso",
                }
            )
            # `geometry_flags` checked the fold against the page number the issue
            # was authored with. Dropping a page moves everything after it by one,
            # which is exactly the move that puts a spread on a recto — so the
            # spread is checked again against the number it actually prints on.
            if span > 1 and page_side(renumbered) == RECTO:
                remarks.append(
                    {
                        "code": "page_spread_off_fold",
                        "path": f"page_{renumbered:03d}",
                        "message": (
                            f"dropping a replayed page moved this spread onto page {renumbered}, "
                            "a recto — a spread must open on a verso to be seen as one image"
                        ),
                        "severity": "error",
                    }
                )
            renumbered += span - 1

    # Page rhythm is a property of consecutive pages, which is exactly what one
    # pass over the whole issue can see and a per-scene call could not. A run of
    # identical pages reads as a storyboard rather than a comic — the scope's own
    # pacing rule already says so, and live output produced eleven in a row.
    laid_out = sorted(
        (b for v in by_scene.values() for b in v["beats"]),
        key=lambda x: x["layout"]["page"],
    )
    counts = [b["layout"]["panels"] for b in laid_out]
    # `flat_runs` counts positions in that list, and a spread occupies two page
    # numbers from one position — so the run has to be read back through the
    # pages themselves or the remark names pages that carry other counts.
    numbers = [b["layout"]["page"] for b in laid_out]
    # Panel count is one axis of rhythm and who is in frame is the other. A page
    # can vary its tiling perfectly and still be the same two faces throughout,
    # which is the shape the cast roster invites if it is read as a checklist —
    # everybody listed, so everybody drawn, in every panel.
    framed: list[frozenset[str]] = []
    framed_at: list[int] = []
    for beat in laid_out:
        for event in beat["events"]:
            framed.append(
                frozenset(
                    str(r["cast_id"])
                    for r in ((event.get("entities") or {}).get("present") or {}).get(
                        "cast_age_state"
                    )
                    or []
                )
            )
            framed_at.append(beat["layout"]["page"])
    for run in framing_runs(framed):
        first, last = framed_at[run["from_panel"] - 1], framed_at[run["to_panel"] - 1]
        who = ", ".join(run["cast"])
        remarks.append(
            {
                "code": "panel_framing_flat",
                "path": f"pages {first}-{last}",
                "message": (
                    f"{run['to_panel'] - run['from_panel'] + 1} panels in a row frame exactly "
                    f"{who} - the tiling varies but the shot does not, and a page whose panels "
                    "all hold the same people is one setup drawn several times"
                ),
                "severity": "warning",
            }
        )

    # The camera, held to the same standard as the tiling and the framing. A view
    # is checked for being present and for being one of the six, never for
    # varying — so an issue can face one direction from first page to last and
    # pass cleanly. A live issue did: 72 panels, `north` on every one, while its
    # predecessor from the same source turned the camera five ways. Every view
    # resolved, so the geography looked complete and described one walkway.
    views = [
        normalize_facing_direction(_clean(panel.get("view")))
        for page in pages
        for panel in (page.get("panels") or [])
        if isinstance(panel, dict) and normalize_facing_direction(_clean(panel.get("view")))
    ]
    if len(views) >= VIEW_MONOTONY_FLOOR:
        direction, held = Counter(views).most_common(1)[0]
        share = held / len(views)
        if share > VIEW_DOMINANCE_MAX:
            remarks.append(
                {
                    "code": "issue_view_monotone",
                    "path": "issue",
                    "message": (
                        f"{held} of {len(views)} panels look {direction} ({share:.0%}) — the camera "
                        "barely turns, so the other directional views of every sub_location are "
                        "hardly drawn from and the geography is decorative rather than composed"
                    ),
                    "severity": "warning",
                }
            )

    for run in flat_runs(counts):
        first, last = numbers[run["from_page"] - 1], numbers[run["to_page"] - 1]
        remarks.append(
            {
                "code": "page_rhythm_flat",
                "path": f"pages {first}-{last}",
                "message": (
                    f"pages {first}-{last} all carry {run['panels']} panels - "
                    f"{FLAT_RUN}+ identical pages in a row read as a storyboard, not a comic"
                ),
                "severity": "warning",
            }
        )

    # The pictorial sweep runs in `phase_frames`, and a comic has no frames
    # phase — so appearance, props, atmosphere, wardrobe and speaker checks never
    # ran on an issue at all. The panels these pages synthesise are frames in
    # every respect the checks care about, so they are swept here instead. A live
    # issue drew one character in another's wardrobe state across three panels
    # and nothing in the run said so.
    from storyatom.graph.continuity import visual_continuity_flags

    beats_by_id = {
        str(b["id"]): b
        for v in by_scene.values()
        for b in v.get("beats") or []
        if isinstance(b, dict) and b.get("id")
    }
    flags_by_event = visual_continuity_flags(
        frames, beats_by_id=beats_by_id, enrichments=enrichments
    )
    for frame in frames:
        found = flags_by_event.get(str(frame.get("event_id")))
        if found:
            frame["continuity_flags"] = list(frame.get("continuity_flags") or []) + found
    for found in flags_by_event.values():
        remarks.extend(found)

    return (
        {"scenes": scenes, "assumptions": issue.get("assumptions") or []},
        {"by_scene": by_scene},
        {"frames": frames},
        remarks,
    )
