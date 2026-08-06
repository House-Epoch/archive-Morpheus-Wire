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

from storyatom.graph.naming import resolve_speaker

_WS = re.compile(r"\s+")

# A screenplay speaker tag at the head of a resolved line: `KIRYA:`, `ELDERLY
# DANCER:`, `LYRON THE ELDER:`. Anchored, all-caps-ish and colon-terminated, so
# ordinary prose cannot match it — a sentence with a lowercase letter in the
# first forty characters is not a tag.
_SPEAKER_TAG = re.compile(r"^[A-ZÀ-Þ][A-ZÀ-Þ0-9 .'\-]{0,38}:\s*")

# Curly and straight quotes, either side of a line.
_QUOTES = "“”‘’\"'"


def normalize_line_text(raw: str) -> str:
    """The spoken words, stripped of how the source happened to present them.

    Two phases can point at the same line and resolve different text, because
    they choose different spans over it. Measured on a live short film: the
    scene phase edges the whole source line and picks up the speaker tag —
    `KIRYA:  “I told you…”` — while the beat phase points at the speech alone,
    `I told you…`. Both are correct and both are the same line, but compared
    literally they are two, so 28% of a correctly-routed piece read as lost.

    Stripping the tag and the surrounding quotes makes the comparison about what
    was said rather than about where each phase drew its brackets. It is not a
    fuzzy match — nothing inside the speech is touched, so a reworded line is
    still a different line and still reported.
    """
    text = _SPEAKER_TAG.sub("", raw.strip())
    text = text.strip().strip(_QUOTES)
    return _WS.sub(" ", text).strip().strip(_QUOTES).strip().lower()


def _excerpt_coords(line: dict[str, Any]) -> str | None:
    """`in`/`out` coordinates as a key fragment, when the line points at source."""
    excerpt = line.get("excerpt") or line.get("source_excerpt")
    if not isinstance(excerpt, dict):
        return None
    start, end = excerpt.get("in"), excerpt.get("out")
    if isinstance(start, list) and isinstance(end, list):
        return f"@{start}:{end}"
    token = excerpt.get("token")
    return f"@{token}" if isinstance(token, str) and token.strip() else None


def line_key(line: Any) -> str | None:
    """A stable identity for one spoken line, or None if there is nothing said.

    Speaker is part of the key: the same words from two mouths are two lines,
    and an attribution that changes between phases is a fault worth surfacing
    rather than a match worth making.

    Text is the primary identity even though lines may be given as coordinates,
    because the resolver fills the text in before anything counts — so by this
    point a quoted line has both, and matching on text also catches a phase that
    dropped the coordinate. The coordinate is the fallback for the one case that
    leaves no text: a pointer that did not resolve. Keying on it there keeps a
    broken pointer *visible* as a line that never arrived, where returning None
    would delete it from both sides of the comparison and report full coverage
    over a line nobody will ever read.
    """
    if not isinstance(line, dict):
        return None
    # The id, when the line has one. It is the source's own identity for that
    # utterance, so it survives a reword, tells two identical lines from one
    # speaker apart, and lets a re-ask name what is missing instead of quoting
    # it back. Text remains the fallback for authored lines, which have no id.
    dlg_id = line.get("dlg_id") or line.get("dialogue_id")
    if isinstance(dlg_id, str) and dlg_id.strip():
        return dlg_id.strip().lower()
    # Two attribution shapes, both first-class. A panel or an event names the
    # speaker with `speaker_id`; the scene phase names them inside
    # `cast_age_state`, which is the pointer it edges every quoted line to.
    # Reading only the first collapsed every scene-supplied line onto an empty
    # speaker, so nothing a scene provided could match anything placed.
    cas = line.get("cast_age_state")
    from_pointer = cas.get("cast_id") if isinstance(cas, dict) else None
    speaker = str(
        line.get("speaker_id") or from_pointer or line.get("speaker_name") or ""
    ).strip().lower()
    text = line.get("line")
    if isinstance(text, str) and text.strip():
        spoken = normalize_line_text(text)
        if spoken:
            return f"{speaker}::{spoken}"
    coords = _excerpt_coords(line)
    return f"{speaker}::{coords}" if coords else None


def _declared_lines(scene: dict[str, Any]) -> set[int]:
    """Source line numbers this scene already points at."""
    seen: set[int] = set()
    for entry in (scene.get("dialogue") or []) + (scene.get("dialogue_block") or []):
        if not isinstance(entry, dict):
            continue
        excerpt = entry.get("excerpt") or entry.get("source_excerpt")
        if isinstance(excerpt, dict) and isinstance(excerpt.get("in"), list) and excerpt["in"]:
            try:
                seen.add(int(excerpt["in"][0]))
            except (TypeError, ValueError):
                continue
    return seen


def _scene_span(scene: dict[str, Any]) -> tuple[int, int] | None:
    exc = (scene.get("excerpts") or {}).get("scene") or {}
    start, end = exc.get("in"), exc.get("out")
    try:
        if isinstance(start, list) and isinstance(end, list) and start and end:
            return int(start[0]), int(end[0])
    except (TypeError, ValueError):
        return None
    return None


def route_unassigned_dialogue(
    scenes: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    cast_by_name: dict[str, str] | None = None,
    cast_nodes: list[dict[str, Any]] | None = None,
) -> tuple[int, list[dict[str, Any]]]:
    """Attach every located line to the scene whose source range holds it.

    Why this is not the agent's job
    -------------------------------
    Asking it to record the dialogue lost 92% of it. Handing it the located list
    and asking it to route made that worse, not better — 376 lines became 34,
    because "already located for you" reads as "already handled" and the sense of
    an obligation to emit them went with the burden of finding them.

    But the assignment was never a judgement call either. A scene declares the
    source range it covers, and a line at L13 belongs to whichever scene's range
    contains L13. That is arithmetic, and it is the third time in this pipeline
    that a model was being asked to re-derive something already determinate.

    So the agent keeps the part that needs reading — which character is speaking,
    in what state — and everything it did not attribute is routed here. Its own
    entries are never overwritten: a declared line has an attribution the index
    cannot supply, and an auto-routed one is marked so the difference stays
    visible.

    Lines falling in a gap between two ranges attach to the scene that was
    running, because a gap means the segmentation skipped source, not that the
    speech happened outside the story.
    """
    if not candidates or not scenes:
        return 0, []

    spans: list[tuple[int, int, dict[str, Any]]] = []
    for scene in scenes:
        span = _scene_span(scene)
        if span:
            spans.append((span[0], span[1], scene))
    if not spans:
        return 0, [
            {
                "code": "dialogue_unroutable_no_ranges",
                "path": "scenes",
                "message": (
                    "no scene declares the source range it covers, so located dialogue cannot be "
                    "routed to one. Every scene needs `excerpts.scene`"
                ),
                "severity": "error",
            }
        ]
    spans.sort()

    declared: set[int] = set()
    for scene in scenes:
        declared |= _declared_lines(scene)

    names = {k.strip().lower(): v for k, v in (cast_by_name or {}).items()}
    routed = 0
    unattributed = 0
    # A cue that resolved to nobody and a line that named nobody are different
    # faults with different fixes — an alias, versus a cast node that does not
    # exist. Kept apart so the remark can say which one happened.
    anonymous = 0
    unresolved_tokens: dict[str, int] = {}
    ambiguous: dict[str, list[str]] = {}

    for candidate in candidates:
        at = candidate["line"]
        if at in declared:
            continue
        target = None
        for start, end, scene in spans:
            if start <= at <= end:
                target = scene
                break
        if target is None:
            # In a gap, or past the last range: the scene that was running.
            preceding = [s for start, _e, s in spans if start <= at]
            target = preceding[-1] if preceding else spans[0][2]

        entry: dict[str, Any] = {
            "excerpt": dict(candidate["excerpt"]),
            "line": candidate["said"],
            "auto_routed": True,
        }
        token = (candidate.get("speaker") or "").strip()
        speaker = names.get(token.lower()) if token else None
        if not speaker and token:
            # The exact-name lookup above is the historical behaviour and is
            # kept as the first answer. Everything it misses goes through the
            # shared resolver, which knows that `cast_lyra` answers to `LYRA`
            # and that "Commander Lyron Alsire" is cued without its rank.
            found = resolve_speaker(token, cast_nodes or [])
            if found.ok:
                speaker = found.entity_id
            elif found.ambiguous:
                ambiguous.setdefault(token, sorted(found.candidates))
        if speaker:
            entry["cast_age_state"] = {"cast_id": speaker, "age_id": None, "state_id": None}
        else:
            # The source said who spoke. Dropping that on the way past made the
            # line unrecoverable by anything downstream — including a human
            # reading the graph — when the only thing actually missing was the
            # id. The name travels even when the id cannot.
            if token:
                entry["speaker_name"] = token
                unresolved_tokens.setdefault(token, 0)
                unresolved_tokens[token] += 1
                unattributed += 1
            else:
                # A line the locator found with no speaker cue at all — an
                # unattributed quote, a line of thought, a chorus. It is not the
                # same fault as a cue that named somebody and resolved to
                # nobody, and counting the two together made the remark say
                # every one of them "names a speaker", which is untrue of these
                # and sends a reader hunting for an alias that was never missing.
                anonymous += 1
        target.setdefault("dialogue", []).append(entry)
        routed += 1

    remarks: list[dict[str, Any]] = []
    if routed:
        remarks.append(
            {
                "code": "dialogue_auto_routed",
                "path": "scenes",
                "message": (
                    f"{routed} located line(s) the scene phase did not record were routed to the "
                    "scene whose source range holds them. They carry the words and the "
                    "coordinates; a downstream phase can place them"
                ),
                "severity": "info",
            }
        )
    if unattributed:
        # Naming the tokens is the difference between a number and a lead. The
        # old message reported a count, so a run that lost 130 of the
        # protagonist's lines read the same as one that lost a doorman's, and
        # the shape of the fault — one cast name, spelled two ways — was
        # invisible in the artifact.
        worst = sorted(unresolved_tokens.items(), key=lambda kv: -kv[1])[:6]
        detail = "; ".join(f"{tok!r} x{n}" for tok, n in worst)
        remarks.append(
            {
                "code": "dialogue_auto_routed_without_speaker",
                "path": "scenes",
                "message": (
                    f"{unattributed} auto-routed line(s) name a speaker no cast id could be "
                    "resolved for, so they carry words and `speaker_name` but no id. "
                    + (f"Unresolved: {detail}. " if detail else "")
                    + "Declare the spelling on the cast node's `aliases`, or name the cast so its "
                    "id handle matches the source cue"
                ),
                "severity": "warning",
                "unresolved": dict(sorted(unresolved_tokens.items(), key=lambda kv: -kv[1])),
            }
        )
    if anonymous:
        remarks.append(
            {
                "code": "dialogue_auto_routed_anonymous",
                "path": "scenes",
                "message": (
                    f"{anonymous} auto-routed line(s) carry no speaker cue at all — the source "
                    "quotes them without attributing them. No alias fixes this: either the world "
                    "phase never minted a cast node for whoever speaks, or the line is not speech"
                ),
                "severity": "info",
            }
        )
    if ambiguous:
        # Refused rather than guessed. Two cast answering to one token is a
        # world-graph problem, and picking one silently would be the only
        # outcome worse than leaving it unattributed.
        remarks.append(
            {
                "code": "dialogue_speaker_ambiguous",
                "path": "scenes",
                "message": (
                    f"{len(ambiguous)} speaker cue(s) matched more than one cast member and were "
                    "left unattributed rather than guessed: "
                    + "; ".join(f"{tok!r} -> {', '.join(ids)}" for tok, ids in sorted(ambiguous.items()))
                    + ". Give the cast distinct `aliases` so the cue resolves to one"
                ),
                "severity": "warning",
                "ambiguous": {k: list(v) for k, v in ambiguous.items()},
            }
        )
    return routed, remarks


def multi_voice_excerpts(obj: Any) -> int:
    """Dialogue entries whose coordinate range swept up more than one speaker.

    Excerpt ranges are whole-line, so a range covering an exchange delivers both
    sides of it plus the narration between. `fill_dialogue_lines` keeps the first
    quoted span — the line the range starts on, which is the one the agent
    pointed at — and stamps the voice count so this can report the rest as lost
    rather than let them disappear into a truncation nobody sees.
    """
    found = 0
    if isinstance(obj, dict):
        if obj.get("excerpt_voices"):
            found += 1
        for value in obj.values():
            found += multi_voice_excerpts(value)
    elif isinstance(obj, list):
        for item in obj:
            found += multi_voice_excerpts(item)
    return found


def unresolved_excerpts(obj: Any) -> int:
    """Lines pointing at source that carry no text — pointers that did not land.

    Counted rather than repaired. A coordinate that resolves to nothing is
    either off the end of the grid or aimed at the wrong file, and both are
    faults in the pointer, not in the line.
    """
    found = 0
    if isinstance(obj, dict):
        if _excerpt_coords(obj) and any(
            key in obj for key in ("speaker_id", "speaker_name", "style", "order")
        ):
            text = obj.get("line")
            if not isinstance(text, str) or not text.strip():
                found += 1
        for value in obj.values():
            found += unresolved_excerpts(value)
    elif isinstance(obj, list):
        for item in obj:
            found += unresolved_excerpts(item)
    return found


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
    freedom: Any = None,
) -> dict[str, Any]:
    """Coverage hop by hop, so a loss says where it happened.

    A single authored-versus-placed number tells you a line vanished. It does
    not tell you whether the scene never reached the beat or the beat never
    reached the frame, and those are different bugs in different phases.
    """
    stages: list[dict[str, Any]] = []
    placed = frame_lines(frames)

    # Severity is per hop, because the hops do not mean the same thing.
    #
    # Inside the pipeline — panel to frame, beat to frame — a missing line is a
    # transport loss with no author in it: something was placed and did not
    # arrive. That is always an error.
    #
    # From the scene into a comic's panels it is a different claim. The page
    # phase is told dialogue is partly its own, and a comic re-voices: it
    # letters a supplied line in fewer words, splits one exchange across two
    # balloons, or drops a line the pictures already say. A live issue lettered
    # 28 lines against 46 supplied and authored 23 of its own, and none of that
    # is a fault — reporting it as 40 errors buried the one hop that mattered
    # and would have driven revision passes chasing nothing. It is a warning:
    # worth reading, never blocking.
    #
    # Out of a scene, the severity is the freedom tier's call, not the medium's.
    #
    # `dialogue_may_add` already states whether this run may put words in a
    # character's mouth that the source did not: false at strict and balanced,
    # true only at creative. That makes it the same question as "is supplied
    # dialogue binding", so it is read rather than a second knob invented beside
    # it that could disagree with the matrix printed in the agent's own prompt.
    #
    # This was previously a flat warning for a comic on the reasoning that a
    # comic re-voices. Measured, it does not: a live issue at balanced lettered
    # its supplied lines verbatim and left 18 of them out. Omission is the
    # failure, not paraphrase, and at a tier that forbids authoring it is a
    # fault rather than a note.
    supplied_is_binding = bool(freedom is not None and not getattr(freedom, "dialogue_may_add", True))
    from_scene = "error" if supplied_is_binding else "warning"

    if pages is not None:
        on_panels, above_panels = panel_lines(pages)
        stages.append({"name": "panels", "lines": sum(on_panels.values())})
        stages.append({"name": "above_panels", "lines": sum(above_panels.values())})
        hops = [("panel_to_frame", on_panels, placed, "error")]
        if scenes:
            hops.insert(0, ("scene_to_panel", scene_lines(scenes), on_panels, from_scene))
        orphaned = above_panels
    else:
        beats = beat_lines(by_scene)
        stages.append({"name": "beats", "lines": sum(beats.values())})
        hops = [("beat_to_frame", beats, placed, "error")]
        if scenes:
            # A film scope never had a licence to re-voice here, so this stays an
            # error even when the tier is silent about it.
            hops.insert(0, ("scene_to_beat", scene_lines(scenes), beats, "error"))
        orphaned = Counter()

    stages.append({"name": "placed", "lines": sum(placed.values())})
    return {
        "stages": stages,
        "hops": [
            {"name": name, "severity": severity, **compare(a, b)}
            for name, a, b, severity in hops
        ],
        "orphaned_above_container": sum(orphaned.values()),
        "unresolved_excerpts": unresolved_excerpts(pages if pages is not None else by_scene),
        "multi_voice_excerpts": multi_voice_excerpts(scenes)
        + multi_voice_excerpts(pages if pages is not None else by_scene),
        "supplied_is_binding": supplied_is_binding,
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
        severity = hop.get("severity") or "error"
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
                    "severity": severity,
                }
            )
        # A line placed that nothing upstream supplied is new dialogue, not a
        # duplicate. Whether that is the phase doing its job or exceeding its
        # licence is the freedom tier's call — `dialogue_may_add` is false at
        # strict and balanced, and a run at those tiers that invents speech has
        # departed from the source it was told to hold to.
        #
        # A warning rather than an error: an invented line is usable output, and
        # the bar for blocking a pass is output the projection could not use. The
        # loss of a supplied line clears that bar; an extra one does not.
        for entry in hop.get("duplicated") or []:
            if not entry["authored"]:
                if report.get("supplied_is_binding"):
                    flags.append(
                        {
                            "code": "dialogue_authored_beyond_freedom",
                            "path": hop["name"],
                            "message": (
                                "a line was placed that the source never supplied, at a freedom "
                                "tier where new dialogue is not permitted: "
                                f"{entry['line'].split('::', 1)[-1][:90]!r}"
                            ),
                            "severity": "warning",
                        }
                    )
                continue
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

    coarse = report.get("multi_voice_excerpts") or 0
    if coarse:
        flags.append(
            {
                "code": "dialogue_excerpt_covers_several_speakers",
                "path": "dialogue",
                "message": (
                    f"{coarse} dialogue excerpt(s) cover a range holding more than one speaker. "
                    "Ranges are whole-line, so an exchange comes back with its narration and both "
                    "voices in it; only the line the range starts on is kept and the rest are lost. "
                    "Point at one spoken line per excerpt"
                ),
                "severity": "error",
            }
        )

    unresolved = report.get("unresolved_excerpts") or 0
    if unresolved:
        flags.append(
            {
                "code": "dialogue_excerpt_unresolved",
                "path": "dialogue",
                "message": (
                    f"{unresolved} line(s) point at source coordinates that resolve to nothing, "
                    "so they carry no spoken text. Either the coordinates are off the grid or "
                    "they name the wrong lines; the speech is absent either way"
                ),
                "severity": "error",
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
