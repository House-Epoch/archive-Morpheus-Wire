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

from typing import Any

from storyatom.graph.atmosphere import resolve_frame_atmosphere
from storyatom.graph.layout import FLAT_RUN, RECTO, flat_runs, page_side, spread_of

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


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def template_span(page: dict[str, Any]) -> int:
    """How many pages of the issue this page consumes."""
    return TEMPLATE_SPAN.get(_clean(page.get("layout")).lower(), 1)


def template_slots(page: dict[str, Any]) -> tuple[str, ...] | None:
    """The panel sizes this page's template provides, or None if unrecognised."""
    return PAGE_TEMPLATES.get(_clean(page.get("layout")).lower())


def _dialogue(panel: dict[str, Any]) -> list[dict[str, Any]]:
    """Lettering on this panel, in reading order."""
    out: list[dict[str, Any]] = []
    for order, line in enumerate(panel.get("dialogue") or [], start=1):
        if not isinstance(line, dict) or not _clean(line.get("line")):
            continue
        style = _clean(line.get("style")).lower()
        out.append(
            {
                "order": order,
                "speaker_id": line.get("speaker_id"),
                "speaker_name": line.get("speaker_name"),
                "cast_age_state": {
                    "cast_id": line.get("speaker_id"),
                    "age_id": line.get("age_id"),
                    "state_id": line.get("state_id"),
                },
                "line": _clean(line.get("line")),
                "style": style if style in LETTERING_STYLES else "balloon",
            }
        )
    return out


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

    number = 0
    misnumbered = False
    for page in pages:
        number += 1
        remarks.extend(geometry_flags(page, number))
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
                    "main_location_id": _clean(page.get("main_location_id")) or None,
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
            "staging": {
                "sub_location_id": (lead.get("sub_location") or {}).get("id"),
                "placements": [],
                "transitions": [],
            },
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

    return (
        {"scenes": scenes, "assumptions": issue.get("assumptions") or []},
        {"by_scene": by_scene},
        {"frames": frames},
        remarks,
    )
