"""Every authored line has to reach a frame or a panel, and be counted saying so.

Goal
----
Make dialogue loss impossible to ship silently. A line that was written and then
did not land should be a reported number, not something noticed when someone
reads the finished issue and finds a conversation missing.

Why
---
A frame carrying no dialogue and a frame that *lost* its dialogue are the same
object. Nothing downstream can tell them apart, so a drop produces no error, no
warning and no visibly broken artifact — the run completes, the wiki renders,
and the piece is simply quieter than it was written to be.

Two live faults on this repo, in opposite directions, both invisible for that
reason:

  - a beat's rollup was stamped onto every silent frame in the beat, turning 3
    authored lines into 12 placements and 196 into 277
  - the guard that fixed it dropped a multi-event beat's rollup entirely when no
    event claimed it — 3 authored lines placed 0 times

One of those inflates and one deletes. Neither raised anything. The common
cause is that nobody was counting, so this module counts.

How a line is identified
------------------------
By speaker plus the text itself, whitespace-normalised. Not by id, because the
placement path does not carry one, and not fuzzily, because the prompts already
forbid paraphrase — a beat is told to emit "the full spoken text, never a
paraphrase". So a line that arrives reworded is a genuine finding rather than a
matching failure, and reporting it is correct.

Multiplicity is kept. A line spoken twice is ordinary writing, so the comparison
is between counts, never between sets; collapsing to a set would report every
deliberate repetition as a duplicate and every second utterance as a drop.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

_WS = re.compile(r"\s+")


def line_key(line: Any) -> str | None:
    """A stable identity for one spoken line, or None if there is nothing said.

    Speaker is part of the key: the same words from two mouths are two lines,
    and an attribution that changes between phases is a fault worth surfacing
    rather than a match worth making.
    """
    if not isinstance(line, dict):
        return None
    text = line.get("line")
    if not isinstance(text, str) or not text.strip():
        return None
    speaker = line.get("speaker_id") or line.get("speaker_name") or ""
    return f"{str(speaker).strip().lower()}::{_WS.sub(' ', text.strip()).lower()}"


def _count(lines: Any) -> Counter:
    counts: Counter = Counter()
    for line in lines or []:
        key = line_key(line)
        if key:
            counts[key] += 1
    return counts


def scene_lines(scenes: list[dict[str, Any]] | None) -> Counter:
    """What the scene phase edged, across both shapes it may use."""
    counts: Counter = Counter()
    for scene in scenes or []:
        if not isinstance(scene, dict):
            continue
        counts += _count(scene.get("dialogue_block"))
        if not scene.get("dialogue_block"):
            counts += _count(scene.get("dialogue"))
        for unit in scene.get("units") or []:
            if isinstance(unit, dict):
                counts += _count(unit.get("dialogue"))
    return counts


def beat_lines(by_scene: dict[str, Any] | None) -> Counter:
    """What the beat phase holds, counted where it will actually be read.

    An event's own block is what reaches a frame. The beat rollup is only
    counted for beats whose events carry nothing, because that is exactly the
    case where the rollup is the sole record of the line rather than a summary
    of records held below it. Counting both everywhere would double every line
    in the piece and report a 100% duplication rate on a correct run.
    """
    counts: Counter = Counter()
    for scene_beats in (by_scene or {}).values():
        if not isinstance(scene_beats, dict):
            continue
        for beat in scene_beats.get("beats") or []:
            if not isinstance(beat, dict):
                continue
            events = [e for e in (beat.get("events") or []) if isinstance(e, dict)]
            from_events: Counter = Counter()
            for event in events:
                from_events += _count(
                    event.get("dialogue_block") or (event.get("edges") or {}).get("dialogue")
                )
            if from_events:
                counts += from_events
            else:
                counts += _count(beat.get("dialogue_block"))
    return counts


def panel_lines(pages: list[dict[str, Any]] | None) -> tuple[Counter, Counter]:
    """`(on panels, above panels)` for a comic issue.

    The second half exists because a comic has no frame pass — the page phase is
    told it is "the only phase that places dialogue", so a line it writes onto a
    page rather than into a panel is read by nothing at all. That is a silent
    drop with a different cause from the beat one, and it needs its own count to
    be distinguishable from it.
    """
    on_panels: Counter = Counter()
    above_panels: Counter = Counter()
    for page in pages or []:
        if not isinstance(page, dict):
            continue
        above_panels += _count(page.get("dialogue") or page.get("dialogue_block"))
        for panel in page.get("panels") or []:
            if isinstance(panel, dict):
                on_panels += _count(panel.get("dialogue"))
    return on_panels, above_panels


def frame_lines(frames: list[dict[str, Any]] | None) -> Counter:
    """What actually reached a rendered unit — the only count that ships."""
    counts: Counter = Counter()
    for frame in frames or []:
        if isinstance(frame, dict):
            counts += _count(frame.get("dialogue_block"))
    return counts


def unplaced_from_scene(
    scene: dict[str, Any],
    containers: list[dict[str, Any]] | None,
    *,
    kind: str = "beat",
) -> list[str]:
    """Lines this scene supplied that no event or panel has taken, as raw text.

    The source grid supplies dialogue as `dg:` excerpts and the scene phase edges
    every one of them to a speaker. That is *provided* dialogue — it is not the
    structural phase's to decline. A line it never places is not trimmed, it is
    missing from the finished piece, and because a silent shot looks exactly like
    a shot that lost its line, nothing downstream can notice.

    Returned as text rather than as a report because the caller feeds this
    straight back to the agent that dropped them, and an agent can act on "you
    did not place these three lines" in a way it cannot act on a count.
    """
    provided = scene_lines([scene])
    if not provided:
        return []

    taken: Counter = Counter()
    for container in containers or []:
        if not isinstance(container, dict):
            continue
        if kind == "beat":
            for event in container.get("events") or []:
                if isinstance(event, dict):
                    taken += _count(
                        event.get("dialogue_block") or (event.get("edges") or {}).get("dialogue")
                    )
        else:
            for panel in container.get("panels") or []:
                if isinstance(panel, dict):
                    taken += _count(panel.get("dialogue"))

    # Keyed on speaker+text, so a line the agent reworded counts as unplaced —
    # which it is, since the prompts require the full spoken text verbatim.
    missing: list[str] = []
    for key, wanted in provided.items():
        for _ in range(max(0, wanted - taken.get(key, 0))):
            missing.append(key.split("::", 1)[-1])
    return missing


def compare(authored: Counter, placed: Counter) -> dict[str, Any]:
    """Line-by-line difference between two stages, both directions.

    Returns counts rather than sets so a line written twice and placed once is a
    drop of one, not a match.
    """
    dropped = [
        {"line": key, "authored": n, "placed": placed.get(key, 0)}
        for key, n in sorted(authored.items())
        if placed.get(key, 0) < n
    ]
    duplicated = [
        {"line": key, "authored": authored.get(key, 0), "placed": n}
        for key, n in sorted(placed.items())
        if n > authored.get(key, 0)
    ]
    return {
        "authored": sum(authored.values()),
        "placed": sum(placed.values()),
        "dropped": dropped,
        "duplicated": duplicated,
    }


def coverage_report(
    *,
    scenes: list[dict[str, Any]] | None = None,
    by_scene: dict[str, Any] | None = None,
    pages: list[dict[str, Any]] | None = None,
    frames: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Coverage hop by hop, so a loss says where it happened.

    A single authored-versus-placed number tells you a line vanished. It does
    not tell you whether the scene never reached the beat or the beat never
    reached the frame, and those are different bugs in different phases.
    """
    stages: list[dict[str, Any]] = []
    placed = frame_lines(frames)

    if pages is not None:
        on_panels, above_panels = panel_lines(pages)
        stages.append({"name": "panels", "lines": sum(on_panels.values())})
        stages.append({"name": "above_panels", "lines": sum(above_panels.values())})
        hops = [("panel_to_frame", on_panels, placed)]
        if scenes:
            hops.insert(0, ("scene_to_panel", scene_lines(scenes), on_panels))
        orphaned = above_panels
    else:
        beats = beat_lines(by_scene)
        stages.append({"name": "beats", "lines": sum(beats.values())})
        hops = [("beat_to_frame", beats, placed)]
        if scenes:
            hops.insert(0, ("scene_to_beat", scene_lines(scenes), beats))
        orphaned = Counter()

    stages.append({"name": "placed", "lines": sum(placed.values())})
    return {
        "stages": stages,
        "hops": [{"name": name, **compare(a, b)} for name, a, b in hops],
        "orphaned_above_container": sum(orphaned.values()),
    }


def coverage_flags(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Remarks for anything that did not survive a hop.

    A drop is an error rather than a warning. Every other fault in this pipeline
    leaves something visibly wrong in the artifact; this one leaves a piece that
    reads as complete and is quietly missing its words, which is the failure a
    reader is least able to catch and the author most needs told.
    """
    flags: list[dict[str, Any]] = []

    for hop in report.get("hops") or []:
        for entry in hop.get("dropped") or []:
            lost = entry["authored"] - entry["placed"]
            flags.append(
                {
                    "code": "dialogue_dropped",
                    "path": hop["name"],
                    "message": (
                        f"{lost} of {entry['authored']} placement(s) lost crossing "
                        f"{hop['name'].replace('_', ' ')}: {entry['line'].split('::', 1)[-1][:90]!r}"
                    ),
                    "severity": "error",
                }
            )
        for entry in hop.get("duplicated") or []:
            extra = entry["placed"] - entry["authored"]
            flags.append(
                {
                    "code": "dialogue_over_placed",
                    "path": hop["name"],
                    "message": (
                        f"a line authored {entry['authored']} time(s) was placed "
                        f"{entry['placed']} — {extra} extra: "
                        f"{entry['line'].split('::', 1)[-1][:90]!r}"
                    ),
                    "severity": "warning",
                }
            )

    orphaned = report.get("orphaned_above_container") or 0
    if orphaned:
        flags.append(
            {
                "code": "dialogue_above_any_panel",
                "path": "pages",
                "message": (
                    f"{orphaned} line(s) sit on a page rather than in one of its panels. The "
                    "page phase is the only phase that places dialogue in a comic, so nothing "
                    "downstream reads these and they are absent from the finished issue"
                ),
                "severity": "error",
            }
        )
    return flags
