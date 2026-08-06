"""Measure a finished graph against the run policy it was built under.

Scope used to be unmeasurable: the scope files quoted token budgets that nothing
counted, and a run reported `completed` whether it produced four scenes or four
hundred. This compares the real structural counts against the resolved policy
band and reports drift, so scope adherence is visible in `status.json` and
`REPORT.md` instead of being asserted in prose.
"""

from __future__ import annotations

from typing import Any

from storyatom.policy import RunPolicy


def _band_state(value: float, floor: float, ceiling: float) -> str:
    """Compare the real value, never a rounded one.

    Rounding first misreports the band edges: 3 events across 2 beats is 1.5,
    which `round()` turns into 2 and a floor of 2 then reads as in-band.

    `unbanded` is what a measure with no band reports. A comic has no page
    budget, so its page count answers to the source rather than to a number
    here — and passing a `(0, 0)` band through the comparison would call every
    issue ever drawn `over`, which is worse than saying nothing: it reports
    drift from a target that does not exist.
    """
    if not floor and not ceiling:
        return "unbanded"
    if value < floor:
        return "under"
    if value > ceiling:
        return "over"
    return "in_band"


def scope_adherence(
    graph: dict[str, Any],
    policy: RunPolicy,
    chronology: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Structural counts vs the policy band, plus a plain-language verdict."""
    stats = graph.get("stats") if isinstance(graph.get("stats"), dict) else {}
    scenes = int(stats.get("scenes") or 0)
    beats = int(stats.get("beats") or 0)
    events = int(stats.get("events") or 0)
    frames = int(stats.get("frames") or 0)

    scene_floor = policy.scene_target()
    scene_ceiling = policy.scene_ceiling()
    beat_floor = policy.beat_target()
    beat_ceiling = policy.beat_ceiling()
    event_floor, event_ceiling = policy.event_band()

    beats_per_scene = round(beats / scenes, 2) if scenes else 0.0
    events_per_beat = round(events / beats, 2) if beats else 0.0

    if policy.scope.container_mode == "cut":
        # In cut mode the containers are synthesised, so measuring them measures
        # the projection rather than the work: a movement became a scene because
        # the act shape has that many movements, and a beat holds five events
        # because a montage run grouped five shots. Both would read as drift
        # while describing a perfectly good cut. What the agent actually chose is
        # the movement sequence and the shots, so that is what is held to a band.
        movement_floor, movement_ceiling = policy.movement_band()
        shot_floor, shot_ceiling = policy.shot_band()
        measures = [
            {
                "measure": "movements",
                "value": scenes,
                "floor": movement_floor,
                "ceiling": movement_ceiling,
                "state": _band_state(scenes, movement_floor, movement_ceiling),
            },
            {
                "measure": "shots",
                "value": events,
                "floor": shot_floor,
                "ceiling": shot_ceiling,
                "state": _band_state(events, shot_floor, shot_ceiling),
            },
        ]
        # Reordering is the one property that separates a trailer from a
        # synopsis, and it is invisible to every count above. A cut whose shots
        # walk the story forward every time is drift even when it sits perfectly
        # inside both bands, so it is measured here rather than left to a reader.
        forward = (chronology or {}).get("forward_ratio")
        if forward is not None:
            measures.append(
                {
                    "measure": "forward_ratio",
                    "value": forward,
                    "floor": 0.0,
                    "ceiling": 0.9,
                    "state": _band_state(forward, 0.0, 0.9),
                    "note": "share of consecutive shots that move forward through the story",
                }
            )
    elif policy.scope.container_mode == "pages":
        # Comic containers are synthesised too: a beat is a page and an event is
        # a panel, so beats-per-scene measures how the issue was paginated rather
        # than anything an agent chose. Holding that to a beat band reported a
        # perfectly good issue as drift — two pages per sequence read as "under
        # 4-12 beats per scene". What the agent chose is pages and panels.
        panels_per_page = round(events / beats, 2) if beats else 0.0
        measures = [
            # Pages carry no band. There was one, built from a declared 22-page
            # count, and it failed both ways on live runs — a short pitch padded
            # itself up to the floor, a long script dropped 356 lines to stay
            # under the ceiling. The count is still reported, because how long
            # the issue ran is worth knowing; it is simply not drift.
            {
                "measure": "pages",
                "value": beats,
                "floor": 0,
                "ceiling": 0,
                "state": _band_state(beats, 0, 0),
                "note": (
                    "no page budget — an issue is as long as what it has to say, so the page "
                    "count answers to coverage and lettering fit rather than to a target"
                ),
            },
            {
                "measure": "panels_per_page",
                "value": panels_per_page,
                "floor": 1,
                "ceiling": 7,
                "state": _band_state(panels_per_page, 1, 7),
                "note": "seven is the ceiling; past that a page reads as a contact sheet",
            },
        ]
    else:
        measures = [
            {
                "measure": "scenes",
                "value": scenes,
                "floor": scene_floor,
                "ceiling": scene_ceiling,
                "state": _band_state(scenes, scene_floor, scene_ceiling),
            },
            {
                "measure": "beats_per_scene",
                "value": beats_per_scene,
                "floor": beat_floor,
                "ceiling": beat_ceiling,
                "state": _band_state(beats_per_scene, beat_floor, beat_ceiling),
            },
            {
                "measure": "events_per_beat",
                "value": events_per_beat,
                "floor": event_floor,
                "ceiling": event_ceiling,
                "state": _band_state(events_per_beat, event_floor, event_ceiling),
            },
        ]
    # Every event should become exactly one frame. Only measured once frames
    # exist — a run stopped before the frames phase is not drifting, it is
    # unfinished.
    if frames:
        frames_per_event = round(frames / events, 2) if events else 0.0
        measures.append(
            {
                "measure": "frames_per_event",
                "value": frames_per_event,
                "floor": 1,
                "ceiling": 1,
                "state": _band_state(frames_per_event, 1, 1),
            }
        )

    # An unbanded measure cannot drift: there is nothing to drift from. Counting
    # it as drift would report every comic issue ever drawn as out of scope on
    # the one axis its scope deliberately leaves to the source.
    drift = [m for m in measures if m["state"] not in ("in_band", "unbanded")]

    return {
        "scope": policy.scope.key,
        "creative_freedom": policy.freedom.key,
        "coverage_mode": policy.scope.coverage_mode,
        "act_shape": list(policy.scope.act_shape),
        "totals": {"scenes": scenes, "beats": beats, "events": events, "frames": frames},
        "measures": measures,
        "drift": [f"{m['measure']}={m['value']} ({m['state']} {m['floor']}–{m['ceiling']})" for m in drift],
        "in_scope": not drift,
    }


def continuity_summary(frames: list[dict[str, Any]]) -> dict[str, Any]:
    """Roll up every continuity flag stamped on frames, by code and severity."""
    by_code: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    total = 0
    flagged_frames = 0
    for frame in frames:
        flags = frame.get("continuity_flags")
        if not isinstance(flags, list) or not flags:
            continue
        flagged_frames += 1
        for flag in flags:
            if not isinstance(flag, dict):
                continue
            total += 1
            code = str(flag.get("code") or "unknown")
            severity = str(flag.get("severity") or "info")
            by_code[code] = by_code.get(code, 0) + 1
            by_severity[severity] = by_severity.get(severity, 0) + 1
    return {
        "total": total,
        "flagged_frames": flagged_frames,
        "by_code": by_code,
        "by_severity": by_severity,
    }


def format_adherence_lines(adherence: dict[str, Any], continuity: dict[str, Any]) -> list[str]:
    """Markdown block for REPORT.md."""
    totals = adherence.get("totals") or {}
    lines = [
        "## Scope adherence",
        "",
        f"- Scope: `{adherence.get('scope')}` · freedom: `{adherence.get('creative_freedom')}`",
        f"- Coverage mode: {adherence.get('coverage_mode')}",
        f"- Act shape: {' → '.join(adherence.get('act_shape') or [])}",
        "",
        "| Measure | Value | Band | State |",
        "|---------|-------|------|-------|",
    ]
    for measure in adherence.get("measures") or []:
        lines.append(
            f"| {measure['measure']} | {measure['value']} | "
            f"{measure['floor']}–{measure['ceiling']} | {measure['state']} |"
        )
    lines += [
        "",
        f"- Totals: {totals.get('scenes', 0)} scenes · {totals.get('beats', 0)} beats · "
        f"{totals.get('events', 0)} events · {totals.get('frames', 0)} frames",
        f"- In scope: **{'yes' if adherence.get('in_scope') else 'no'}**",
    ]
    if adherence.get("drift"):
        lines.append(f"- Drift: {', '.join(adherence['drift'])}")

    lines += [
        "",
        "## Visual continuity",
        "",
        f"- Flags: {continuity.get('total', 0)} across {continuity.get('flagged_frames', 0)} frames",
    ]
    by_code = continuity.get("by_code") or {}
    if by_code:
        for code, count in sorted(by_code.items(), key=lambda kv: -kv[1]):
            lines.append(f"  - `{code}` × {count}")
    else:
        lines.append("  - none")
    return lines
