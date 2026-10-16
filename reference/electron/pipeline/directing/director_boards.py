"""Director Boards: the storyboard, and the lead ingredient of every clip.

A Director Board is one 16:9 composite image that is a complete production spec
for one clip: six sequential shots with timestamps, camera, action, dialogue and
continuity tags; a top-down map with character (A1, A2...) and camera (C1...)
positions; character continuity sheets; the environment; props and their states;
lighting and mood; and global constraints.

The board's data is canonical and built here from the story first (moments,
cut, variants, dialogue), then rendered in one GPT Image 2.5 Flare request at 4K (Nano Banana 2.1 if it fails)
carrying every reference the clip uses. Its six frames are cut out as the
storyboard cells, so each cell maps to the moment it shows. The video stage then
leads with the board and the same references.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from pipeline.directing.cut import select_events
from pipeline.directing.event_location import event_location_ids
from pipeline.directing.ingredient_sheets import KINDS, build_sheet
from pipeline.directing.story_context import StoryContext
from pipeline.directing.story_nodes import applies, load_nodes, variants
from pipeline.directing.story_text import entity_names, humanize, project_look
from pipeline.media.reference_determinism import is_reference_satisfied
from pipeline.media.reference_plates import moodboard, plate, tour
from pipeline.media_style import resolve_media_style_prefix
from pipeline.directing import media_revision as revisions

CLIP_MAX_SECONDS = 30.0      # one board = one Seedance clip; a ceiling, never a target
CLIP_MIN_SECONDS = 4.0       # Seedance renders whole seconds from 4 up
SHOTS_PER_BOARD = 6
CELL_DIRECTION_CHARS = 1400   # per directed cell in the board prompt; GPT Image takes about 32,000 characters
BOARD_PROMPT_CHARS = 31000    # the whole board request; GPT Image 2.5 refuses a prompt past about 32,000
MAX_REFERENCES = 13          # Seedance takes 14 images; the board itself leads
FRAME_RATE = 24

# Coverage across a board's six anchoring moments: size, angle, camera movement.
COVERAGE = (
    ("wide establishing", "eye level", "slow push-in"),
    ("medium", "eye level", "tracking with the action"),
    ("close-up", "slightly low angle", "static"),
    ("over-the-shoulder", "eye level", "gentle pan"),
    ("medium-wide", "high angle", "crane down"),
    ("close-up", "eye level", "slow dolly out"),
)

# Each of the 6 frames in a Director Board represents an anchoring moment / cut across the clip's span (ideally 30s).
ANCHOR_LABELS = (
    "1. ESTABLISHING SHOT (Cam A)",
    "2. APPROACH / MOVEMENT (Cam B)",
    "3. DIALOGUE / ACTION - PART 1 (Cam C)",
    "4. ESCALATION / SHIFT (Cam D)",
    "5. CLIMAX / DIALOGUE - PART 2 (Cam E)",
    "6. REACTION / LANDING (Cam F)",
)

# Layout the board is rendered in, so its six frames can be cut out exactly.
LAYOUT = (
    "STRICT LAYOUT: a header band across the top 8% of the image. Directly below it, the six storyboard frames in "
    "two rows of three, filling the full width and the band from 8% to 62% of the image height; each frame is a "
    "16:9 picture with its numbered anchoring-moment banner at the top of the cell and its Camera + Action/Dialogue "
    "caption strip under it inside its own cell. The bottom 38% holds, left to right: the top-down scene map "
    "(floor plan with Cam A–Cam F viewing cones and character paths), the character continuity sheets (front/side/back "
    "turnarounds + labeled facial expressions), then a column with the environment perspective, prop breakdown and "
    "lighting & mood swatches."
)
CELL_BAND = (0.08, 0.62)     # top and bottom of the frames band, as fractions of height
CELL_PICTURE = 0.78          # the picture's share of each cell's height; the caption is below

# The Director Board preset: the full specification, verbatim, from the frame_director skill. It leads
# every board prompt; the board's own prompt and its story moments follow it.
PRESET_PATH = Path(__file__).resolve().parents[2] / "skills" / "frame_director" / "director_board_preset.md"


def board_preset() -> str:
    return PRESET_PATH.read_text(encoding="utf-8").strip()


@dataclass
class Shot:
    id: str
    start: float
    end: float
    moment: str
    action: str
    size: str
    angle: str
    movement: str
    camera: str
    positions: list[str] = field(default_factory=list)
    dialogue: list[dict[str, str]] = field(default_factory=list)
    continuity: str = ""
    direction: dict[str, Any] = field(default_factory=dict)


@dataclass
class Board:
    id: str
    index: int
    moments: list[str]
    duration: float
    place: str
    place_description: str
    lighting: str
    cast: list[dict[str, str]]
    props: list[dict[str, str]]
    shots: list[Shot]
    references: list[str]
    plan_revision: str = ""
    sheets: list[dict[str, Any]] = field(default_factory=list)

    def image(self, root: Path) -> Path:
        return root / "frames" / "director_boards" / f"{self.id}.png"

    def cells(self, root: Path) -> list[Path]:
        return [root / "frames" / "director_boards" / "cells" / f"{self.id}_{shot.id}.png" for shot in self.shots]


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60):02d}:{seconds % 60:04.1f}"


def moment_seconds(root: Path, count: int) -> float:
    """Each cut moment's share of the agreed running time; 5 s when none is agreed."""
    try:
        manifest = json.loads((root / "project.json").read_text(encoding="utf-8"))
        agreed = float(((manifest.get("meta") or {}).get("conversation_context") or {}).get("agreed_duration_seconds") or 0)
    except (OSError, ValueError, TypeError):
        agreed = 0.0
    seconds = agreed / count if agreed and count else 5.0
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("The agreed running time must be a positive finite duration.")
    if seconds > CLIP_MAX_SECONDS:
        raise ValueError("A story moment exceeds the 30-second clip ceiling. Split its action into additional "
                         "authored moments before rendering; the engine will not truncate the story.")
    return seconds


def _turns(root: Path) -> set[str]:
    """Moments where an arc turns: a new beat starts there."""
    return {str(turn.get("chr_id")) for cid, node in load_nodes(root).items() if cid.startswith("arc_")
            for turn in node.get("turns") or [] if isinstance(turn, dict) and turn.get("chr_id")}


def _select_anchor_indices(count: int, target: int = SHOTS_PER_BOARD) -> list[int]:
    """Pick the ``target`` most sensitive anchoring moment indices across ``count`` story moments.

    Always anchors the opening (0) and closing (count - 1) moments, distributing intermediate
    cuts evenly across the span so the 6 board cells represent the key visual turning points.
    """
    if count <= 0:
        return []
    if count <= target:
        return list(range(count))
    return [round(i * (count - 1) / (target - 1)) for i in range(target)]


def _blocks(root: Path, context: StoryContext, events: list[dict[str, Any]], seconds: float) -> list[list[dict[str, Any]]]:
    """Consecutive moments contained in one clip (up to a 30-second span).

    A clip holds together while the place and the story lane hold; another place or another
    lane always starts a new clip. Moments in one place and lane that fit inside
    CLIP_MAX_SECONDS (30s) are one clip: an arc turn inside them is a beat the board shows,
    not a cut. A run longer than the ceiling is cut, at the latest arc turn that leaves both
    sides whole clips of at least CLIP_MIN_SECONDS, else at the ceiling. A board is NOT
    artificially capped at 6 chr_ moments: any number of chr_ moments that fit inside the
    30-second window can be grouped into one board, and the 6 board frames (S01–S06) will be
    chosen as the key visual anchoring points across that duration. Clips are never padded.
    """
    nodes, turns = load_nodes(root), _turns(root)

    def seam(event: dict[str, Any]) -> tuple[str, str]:
        places = event_location_ids(context, event)
        return (places[0] if places else "", str(nodes.get(str(event.get("cid")), {}).get("lane") or ""))

    def stands_alone(count: int) -> bool:
        span = count * seconds
        return span >= CLIP_MIN_SECONDS - 1e-6 and math.isclose(span, round(span), abs_tol=1e-6)

    runs: list[list[dict[str, Any]]] = []
    for event in events:
        if runs and seam(runs[-1][-1]) == seam(event):
            runs[-1].append(event)
        else:
            runs.append([event])
    per_clip = max(1, int((CLIP_MAX_SECONDS + 1e-6) // seconds))
    blocks: list[list[dict[str, Any]]] = []
    for run in runs:
        while len(run) > per_clip:
            cut = next((i for i in range(per_clip, 0, -1) if str(run[i].get("cid")) in turns
                        and stands_alone(i) and stands_alone(len(run) - i)), per_clip)
            blocks.append(run[:cut])
            run = run[cut:]
        blocks.append(run)
    return blocks


def _dialogue(root: Path, event: dict[str, Any], names: dict[str, str]) -> list[dict[str, str]]:
    nodes = load_nodes(root)
    lines = []
    for index, item in enumerate(event.get("dialogue") or [], 1):
        if not isinstance(item, dict):
            continue
        dialogue_id = str(item.get("cid") or item.get("dlg_id") or item.get("id") or "")
        node = nodes.get(dialogue_id, {})
        speaker = str(item.get("speaker_name") or names.get(str(item.get("speaker") or node.get("speaker") or ""), "") or "Speaker")
        text = str(item.get("text") or item.get("line") or node.get("line") or "").strip()
        if not text:
            raise ValueError(f"Spoken line {index} in {event.get('cid')} has no authoritative text.")
        if text:
            voice = ", ".join(v for v in (str(node.get("delivery") or item.get("delivery") or ""), str(node.get("tone") or "")) if v)
            off_screen = (item.get("on_screen") is False or node.get("on_screen") is False
                          or node.get("narration") is True or str(node.get("mode") or "") in ("narration", "voiceover"))
            lines.append({"cid": dialogue_id or f"speech_{event.get('cid')}_{index}",
                          "speaker": speaker, "line": text, "voice": voice,
                          "on_screen": "no" if off_screen else "yes"})
    return lines


def _event_cast(event: dict[str, Any]) -> list[str]:
    return list(dict.fromkeys([*(event.get("cast_ids") or []),
                               *(str(p) for p in event.get("participants") or [] if str(p).startswith("cast_"))]))


def touched(root: Path, context: StoryContext, block: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Every person and prop the board's moments touch: named in the moment, taking part in it, shown in one
    of its modes, or carried in the state a person is in at that moment."""
    cast_ids: list[str] = []
    prop_ids: list[str] = []
    for event in block:
        moment = str(event.get("cid"))
        people = [c for c in _event_cast(event) if c in context.cast]
        cast_ids += people
        prop_ids += [*(event.get("prop_ids") or []),
                     *(str(p) for p in event.get("participants") or [] if str(p).startswith("prop_"))]
        prop_ids += [str((context.variants.get(str(m)) or {}).get("owner") or "")
                     for m in event.get("participants") or [] if str(m).startswith("mode_")]
        for person in people:
            for _, node in variants(root, "state_", person):
                if moment in applies(node):
                    carried = node.get("carried") or []
                    prop_ids += [str(c.get("cid") or c.get("id")) if isinstance(c, dict) else str(c)
                                 for c in ([carried] if isinstance(carried, str) else carried)]
    return (list(dict.fromkeys(cast_ids)),
            list(dict.fromkeys(p for p in prop_ids if p in context.props)))


def _state_plate(root: Path, cast_id: str, moment: str) -> tuple[str, Path]:
    """The state this moment calls for, else the base plate. A condition (wet, muddy) is drawn over its
    outfit, so when both apply the condition's plate is the one that shows the moment."""
    current = [(state_id, node) for state_id, node in variants(root, "state_", cast_id) if moment in applies(node)]
    current.sort(key=lambda item: str(item[1].get("kind") or "") != "condition")
    for state_id, node in current:
        return str(node.get("name") or state_id), plate(root, "cast", state_id)
    return "base look", plate(root, "cast", cast_id)


def _progressive_action_beats(line: str, notes: str, count: int) -> list[str]:
    """Derive ``count`` distinct, progressive visual anchoring beats from a moment's authored action
    and movement notes without falling back to repetitive filler boilerplate."""
    base = line.rstrip(".").strip()
    move = notes.rstrip(".").strip()
    if count <= 1:
        return [f"{base}. {move}".strip(". ") if move and move.lower() not in base.lower() else base]
    # Split compound sentences or clauses when the author wrote multiple phases inside one chr_ moment.
    clauses = [c.strip().rstrip(".") for c in re.split(r"(?<=[.;])\s+|\s+then\s+|\s+as\s+|\s+while\s+",
                                                       f"{base}. {move}" if move else base) if c.strip()]
    if len(clauses) >= count:
        # Group clauses across the requested count so every part advances the action.
        out = []
        for idx in range(count):
            start_i = idx * len(clauses) // count
            end_i = (idx + 1) * len(clauses) // count
            out.append(". ".join(clauses[start_i:max(start_i + 1, end_i)]))
        return out
    phases = [
        base,
        f"{move} ({base})" if move else f"Initiating movement and spatial progression: {base}",
        f"Mid-beat shift in posture, gaze, and physical momentum as {base[0].lower() + base[1:] if len(base) > 1 else base}",
        f"Close physical detail and tactile contact during the ongoing action: {base}",
        f"Peak inflection and weight transfer across the space: {move or base}",
        f"Settling into the exit posture and directional alignment after {base[0].lower() + base[1:] if len(base) > 1 else base}",
    ]
    return phases[:count]


def plan_boards(root: Path, context: StoryContext) -> list[Board]:
    root = Path(root).resolve()
    events = select_events(root, context.events)
    names = entity_names(context)
    seconds = moment_seconds(root, len(events))
    event_indices = {str(event.get("cid") or ""): i for i, event in enumerate(events)}
    scheduled_voiceover = _scheduled_voiceover(root)
    boards = []
    for index, block in enumerate(_blocks(root, context, events, seconds), 1):
        duration = seconds * len(block)
        if duration < 4 or not math.isclose(duration, round(duration), abs_tol=1e-6):
            raise ValueError("Each contained clip needs an agreed whole-second duration from 4 to 30 seconds. "
                             "Adjust the cut or its duration before rendering; clips are never padded.")
        duration = float(round(duration))
        place_id = next((ids[0] for ids in (event_location_ids(context, e) for e in block) if ids), "")
        place = context.locations.get(place_id, {})
        cast_ids, prop_ids = touched(root, context, block)
        letters = {cid: chr(ord("A") + i) for i, cid in enumerate(cast_ids)}
        rel = lambda path: path.relative_to(root).as_posix()  # noqa: E731
        rows: dict[str, list[dict[str, Any]]] = {kind: [] for kind in KINDS}

        cast = []
        for cid in cast_ids:
            states = [_state_plate(root, cid, str(event.get("cid"))) for event in block
                      if cid in _event_cast(event)]
            state = "; ".join(dict.fromkeys(s for s, _ in states))
            cast.append({"letter": letters[cid], "id": cid, "name": names.get(cid, cid), "state": state,
                         "description": str(context.cast[cid].get("description") or "")})
            rows["cast"].append({"id": cid, "label": f"{letters[cid]} {names.get(cid, cid)}: {state}",
                                 "plates": list(dict.fromkeys(rel(ref) for _, ref in states))})
        props = []
        for pid in prop_ids:
            modes = [(m, n) for m, n in variants(root, "mode_", pid)
                     if any(m in map(str, e.get("participants") or []) for e in block)]
            props.append({"id": pid, "name": names.get(pid, pid),
                          "state": "; ".join(str(n.get("name") or m) for m, n in modes) or "as introduced"})
            # The prop itself, then each mode the moments show it in.
            plates = [plate(root, "props", pid)] if is_reference_satisfied(plate(root, "props", pid)) or not modes else []
            plates += [plate(root, "props", m) for m, _ in modes]
            rows["props"].append({"id": pid, "label": names.get(pid, pid), "plates": [rel(x) for x in plates]})
        # The board's place first, then every other place its moments reach (a run from the market into the alley).
        places = list(dict.fromkeys([*([place_id] if place_id else []),
                                     *(i for e in block for i in event_location_ids(context, e))]))
        for loc in places:
            if loc != place_id and not is_reference_satisfied(plate(root, "locations", loc)):
                continue
            plates = [plate(root, "locations", loc)]
            plates += [plate(root, "locations", sub_id) for sub_id, _ in variants(root, "subloc_", loc)
                       if any(sub_id in map(str, e.get("participants") or []) for e in block)]
            if is_reference_satisfied(tour(root, loc)):
                plates.append(tour(root, loc))
            rows["locations"].append({"id": loc, "label": names.get(loc, loc), "plates": [rel(x) for x in plates]})

        # One stitched sheet per type; until every plate on a sheet exists, its plates go as they are,
        # so a missing plate still stops the board before anything is spent.
        sheets: list[dict[str, Any]] = []
        references: list[Path] = []
        for kind in KINDS:
            if not rows[kind]:
                continue
            built = build_sheet(root, kind, rows[kind])
            if built is None:
                references += [root / x for row in rows[kind] for x in row["plates"]]
                continue
            sheets.append({"kind": kind, "path": rel(built), "rows": rows[kind]})
            references.append(built)
        if is_reference_satisfied(moodboard(root)):
            references.append(moodboard(root))
        references = list(dict.fromkeys(references))
        if len(references) > MAX_REFERENCES:
            raise ValueError("This board exceeds the reference budget. Split the cut before rendering; "
                             "required identities and states will not be silently dropped.")

        shots: list[Shot] = []
        t = 0.0
        block_start = event_indices[str(block[0].get("cid") or "")] * seconds

        def _prepare_event_dialogue(event: dict[str, Any]) -> list[dict[str, Any]]:
            dialogue = _dialogue(root, event, names)
            moment_start = event_indices[str(event.get("cid") or "")] * seconds - block_start
            for line_index, item in enumerate(dialogue):
                cue = scheduled_voiceover.get(item["cid"])
                if item["on_screen"] == "no" and cue is not None:
                    cue_start = float(cue["start_sec"])
                    cue_moment = str(cue["moment_id"])
                    expected_start = event_indices.get(cue_moment)
                    if cue_moment != str(event.get("cid")) or expected_start is None:
                        raise ValueError(f"Voiceover cue {item['cid']} is assigned to a different or missing story moment.")
                    if not moment_start - 0.05 <= cue_start - block_start < moment_start + seconds:
                        raise ValueError(f"Voiceover cue {item['cid']} does not fall within its story moment.")
                    dialogue[line_index] = {**item, "timing_start_sec": cue_start - block_start,
                                            "moment_end_sec": moment_start + seconds}
            return dialogue

        if len(block) <= SHOTS_PER_BOARD:
            # Six anchoring shots distributed across the block's moments: every moment gets at least one,
            # and multi-shot moments get progressive action phases rather than repetitive filler.
            per_moment = [SHOTS_PER_BOARD // len(block) + (1 if i < SHOTS_PER_BOARD % len(block) else 0)
                          for i in range(len(block))]
            for m_index, (event, count) in enumerate(zip(block, per_moment)):
                shot_dialogue = _prepare_event_dialogue(event)
                dialogue_offset = 0
                line = humanize(str(event.get("line") or ""), names)
                notes = humanize(str(event.get("movement_notes") or ""), names)
                beats = _progressive_action_beats(line, notes, count)
                for part in range(count):
                    n = len(shots)
                    size, angle, movement = COVERAGE[n % len(COVERAGE)]
                    length = seconds / count
                    line_count = len(shot_dialogue) // count + int(part < len(shot_dialogue) % count)
                    speech = shot_dialogue[dialogue_offset:dialogue_offset + line_count]
                    dialogue_offset += line_count
                    in_moment = [c for c in cast_ids if c in _event_cast(event)]
                    shots.append(Shot(
                        id=f"S{n + 1:02d}", start=round(t, 2), end=round(t + length, 2), moment=str(event.get("cid")),
                        action=beats[min(part, len(beats) - 1)],
                        size=size, angle=angle, movement=movement, camera=f"C{n + 1}",
                        positions=[f"{letters[c]}{m_index + 1}" for c in in_moment],
                        dialogue=speech,
                        continuity="; ".join(f"{names.get(c, c)}: {_state_plate(root, c, str(event.get('cid')))[0]}" for c in in_moment)))
                    t += length
        else:
            # More than 6 chr_ moments fit inside this board's 30-second window!
            # Partition the block into 6 contiguous groups around the 6 most sensitive visual anchoring points
            # so S01–S06 anchor the 6 key cuts while every chr_ moment and dialogue line is preserved in order.
            anchors = _select_anchor_indices(len(block), SHOTS_PER_BOARD)
            for n in range(SHOTS_PER_BOARD):
                start_idx = anchors[n] if n == 0 else (anchors[n - 1] + anchors[n]) // 2 + 1
                end_idx = len(block) if n == SHOTS_PER_BOARD - 1 else (anchors[n] + anchors[n + 1]) // 2 + 1
                group = block[start_idx:end_idx] or [block[anchors[n]]]
                anchor_event = block[anchors[n]]
                size, angle, movement = COVERAGE[n % len(COVERAGE)]
                length = seconds * len(group)
                speech = [d for ev in group for d in _prepare_event_dialogue(ev)]
                in_moment = list(dict.fromkeys(c for ev in group for c in cast_ids if c in _event_cast(ev)))
                group_actions = []
                for ev in group:
                    ev_line = humanize(str(ev.get("line") or ""), names).rstrip(".")
                    ev_notes = humanize(str(ev.get("movement_notes") or ""), names).strip().rstrip(".")
                    group_actions.append(f"{ev_line} ({ev_notes})" if ev_notes and ev_notes.lower() not in ev_line.lower() else ev_line)
                shots.append(Shot(
                    id=f"S{n + 1:02d}", start=round(t, 2), end=round(t + length, 2), moment=str(anchor_event.get("cid")),
                    action="; then ".join(a for a in group_actions if a),
                    size=size, angle=angle, movement=movement, camera=f"C{n + 1}",
                    positions=[f"{letters[c]}{anchors[n] + 1}" for c in in_moment],
                    dialogue=speech,
                    continuity="; ".join(f"{names.get(c, c)}: {_state_plate(root, c, str(anchor_event.get('cid')))[0]}" for c in in_moment)))
                t += length
        boards.append(Board(
            id=f"board_{index:02d}", index=index, moments=[str(e.get("cid")) for e in block], duration=duration,
            place=str(place.get("name") or "the setting"), place_description=str(place.get("description") or ""),
            lighting=str(place.get("lighting") or ""), cast=cast, props=props, shots=shots,
            references=[r.relative_to(root).as_posix() for r in references], sheets=sheets))
    validate_coverage(root, context, boards)
    return boards


def _scheduled_voiceover(root: Path) -> dict[str, dict[str, Any]]:
    """Read explicit narrator cue starts from the pending creator-review script."""
    path = root / "media" / "audio" / "voiceover_script.json"
    try:
        lines = json.loads(path.read_text(encoding="utf-8-sig")).get("lines") or []
    except (OSError, ValueError, TypeError):
        return {}
    out = {}
    for item in lines:
        if not isinstance(item, dict) or not item.get("dialogue_id") or not item.get("moment_id"):
            continue
        try:
            start = float(item["start_sec"])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(start) and start >= 0:
            out[str(item["dialogue_id"])] = {"start_sec": start, "moment_id": str(item["moment_id"])}
    return out


def validate_coverage(root: Path, context: StoryContext, boards: list[Board]) -> dict[str, Any]:
    """Every agreed cut moment and utterance, exactly once and in order."""
    events = select_events(root, context.events)
    expected = [str(e.get("cid") or "") for e in events]
    if not expected or any(not cid for cid in expected) or len(set(expected)) != len(expected):
        raise ValueError("The cut must contain unique, identified story moments.")
    if [cid for board in boards for cid in board.moments] != expected:
        raise ValueError("Director Boards do not cover every agreed cut moment in order.")
    names = entity_names(context)
    for board in boards:
        board_events = [e for e in events if str(e.get("cid")) in board.moments]
        expected_board_dlg = [d for e in board_events for d in _dialogue(root, e, names)]
        actual_board_dlg = [{key: d.get(key, "") for key in ("cid", "speaker", "line", "voice", "on_screen")}
                            for s in board.shots for d in s.dialogue]
        if actual_board_dlg != expected_board_dlg:
            raise ValueError(f"Dialogue coverage differs from the source for {board.id}.")
    for board in boards:
        clip_seconds(board)
        shot_moments = {s.moment for s in board.shots}
        valid_moments = (shot_moments == set(board.moments)
                         if len(board.moments) <= SHOTS_PER_BOARD
                         else shot_moments.issubset(set(board.moments)) and len(shot_moments) == SHOTS_PER_BOARD)
        if ([s.id for s in board.shots] != [f"S{n:02d}" for n in range(1, SHOTS_PER_BOARD + 1)]
                or abs(board.shots[0].start) > 0.01
                or abs(board.shots[-1].end - board.duration) > 0.01
                or any(abs(a.end - b.start) > 0.01 for a, b in zip(board.shots, board.shots[1:]))
                or not valid_moments):
            raise ValueError(f"Board {board.id} has missing, overlapping or unassigned coverage.")
    return {"format": "morpheus.coverage/1", "cut_moments": expected,
            "duration_seconds": sum(b.duration for b in boards),
            "boards": [{"id": b.id, "moments": b.moments, "duration_seconds": b.duration,
                        "references": b.references, "shots": [asdict(s) for s in b.shots]} for b in boards]}


def board_prompt(root: Path, context: StoryContext, board: Board) -> str:
    """The board request, whole. When six directed cells push it past what GPT Image takes, each cell's
    direction is cut back, whole sentences at a time, until the board fits; nothing else is dropped."""
    for cell_chars in (CELL_DIRECTION_CHARS, 1000, 700, 450, 250):
        prompt = _board_prompt(root, context, board, cell_chars)
        if len(prompt) <= BOARD_PROMPT_CHARS:
            break
    return prompt


def _board_prompt(root: Path, context: StoryContext, board: Board, cell_chars: int) -> str:
    style = resolve_media_style_prefix(context.media_style_prefix, context.media_style)
    look = project_look(root)
    lines = [
        style.strip(), "", "DIRECTOR BOARD PRESET:", board_preset(), "",
        "THIS BOARD:", LAYOUT, "",
        f"HEADER: DIRECTOR BOARD {board.index:02d} — {context.name} | Scene: \"{board.place}\" | Duration {board.duration:.1f}s "
        f"| Cast: {', '.join(f'{c['letter']} = {c['name']}' for c in board.cast) or 'none'} | Style: {look or context.media_style} "
        "| Goal: Visual reference for video generation | \"Same Scene. Multiple Perspectives. Full Context.\"",
        "", "STORYBOARD (six sequential anchoring-moment frames, two rows of three):",
    ]
    for idx, shot in enumerate(board.shots):
        anchor_label = ANCHOR_LABELS[idx % len(ANCHOR_LABELS)]
        speech = " ".join(f"{d['speaker']}: \"{d['line']}\"" for d in shot.dialogue
                           if "timing_start_sec" not in d)
        design = (shot.direction or {}).get("shot") or {}
        comp_detail = "; ".join(
            f"{label}: {design[key]}"
            for label, key in (("Lens", "lens_intent"), ("Height", "camera_height"), ("Axis", "camera_axis"),
                               ("Composition", "composition"), ("Focus", "focus"), ("Performance", "performance"),
                               ("Phase", "motion_phase"))
            if design.get(key)
        )
        lines.append(f"- {shot.id} ({anchor_label}) [{_clock(shot.start)}–{_clock(shot.end)}] {shot.size}, {shot.angle}, camera {shot.camera} "
                     f"{shot.movement}. Action: {shot.action}."
                     + (f" Staging & Camera: {comp_detail}." if comp_detail else "")
                     + (f" Positions: {', '.join(shot.positions)}." if shot.positions else "")
                     + (f" Dialogue: {speech}." if speech else "")
                     + (f" Continuity: {shot.continuity}." if shot.continuity else ""))
        if shot.direction:
            # A cell's direction, cut to whole sentences, keeps six cells and the preset under the renderer's limit.
            lines.append(_sentences(shot.direction["renderer_prompt"], cell_chars))
    timed_voiceover = [d for shot in board.shots for d in shot.dialogue if "timing_start_sec" in d]
    if timed_voiceover:
        lines += ["", "OFF-SCREEN NARRATION CUES (cue each line at its story moment; audio is mixed separately):"]
        lines.extend(f"- {_clock(d['timing_start_sec'])} to {_clock(d['moment_end_sec'])}: "
                     f"{d['speaker']}: \"{d['line']}\"" for d in timed_voiceover)
    lines += [
        "", "ATTACHED INGREDIENTS, IN PROVIDER INPUT ORDER:",
        *attached_lines(board),
        "", f"TOP-DOWN SCENE MAP (FLOOR PLAN) of {board.place} with a scale bar: character positions "
        + ", ".join(f"{c['letter']}1–{c['letter']}{len(board.moments)} ({c['name']})" for c in board.cast)
        + f"; camera positions C1 (Cam A Start)–C{len(board.shots)} (Cam F End) with viewing cones and dashed trajectories; solid arrows for character movement paths.",
        "CHARACTER SHEETS (TURNAROUNDS & FACIAL EXPRESSIONS): "
        + ("; ".join(f"{c['letter']} {c['name']} (Front / Side / Back + key facial expressions) — {c['state']}: {_sentences(c['description'], 360).rstrip('.')}"
                     for c in board.cast)
           or "no characters") + ". Match the attached name-tagged reference plates exactly.",
        f"ENVIRONMENT PERSPECTIVE: {board.place}. {board.place_description[:400]} Scale markers.",
        "PROPS (PROP BREAKDOWN): " + ("; ".join(f"{p['name']} ({p['state']})" for p in board.props) or "none") + ".",
        f"LIGHTING & MOOD: {board.lighting or 'motivated practical light'}. {look}",
        f"GLOBAL CONSTRAINTS: aspect 16:9, target duration {board.duration:.1f}s, {FRAME_RATE} fps, style: {style.strip()} "
        "Depth cues: foreground, midground, background layering.",
        "INVARIANTS: no character jumps between frames, no prop or layout drift, identical IDs in every panel.",
        "The reference images are stitched sheets, one per type: the cast (one row per person, in the state each "
        "moment calls for), the props (one row per prop: the prop, then its modes) and the places (one row per "
        "place: the place, its sublocations, then its six-view tour); every panel carries its name stamp. The last "
        "is a STYLE REFERENCE grid (palette, light and texture only; never copy its content or its stamp).",
        "", *story_moments(root, context, board),
    ]
    return "\n".join(lines)


def _sentences(text: str, limit: int) -> str:
    """Whole sentences up to ``limit`` characters, without Story Atom's notes about its sources."""
    from pipeline.media.reference_prompts import unsourced

    out = ""
    for sentence in re.split(r"(?<=[.!?])\s+", unsourced(text)):
        if out and len(out) + len(sentence) + 1 > limit:
            break
        out = f"{out} {sentence}".strip()
    return out


def ingredient_plates(board: Board) -> list[str]:
    """Every source plate the board carries, on a sheet or on its own, in input order."""
    on_sheet = {sheet["path"]: sheet for sheet in board.sheets}
    return [x for ref in board.references
            for x in ([p for row in on_sheet[ref]["rows"] for p in row["plates"]] if ref in on_sheet else [ref])]


def panels(board: Board) -> dict[str, str]:
    """Where each plate sits among the attached images: ``Image 1, row 2, panel 1``, or ``Image 4``."""
    out: dict[str, str] = {}
    on_sheet = {sheet["path"]: sheet for sheet in board.sheets}
    for index, ref in enumerate(board.references, 1):
        sheet = on_sheet.get(ref)
        if not sheet:
            out.setdefault(Path(ref).stem, f"Image {index}")
            continue
        for number, row in enumerate(sheet["rows"], 1):
            for panel, plate_rel in enumerate(row["plates"], 1):
                out.setdefault(Path(plate_rel).stem, f"Image {index}, row {number}, panel {panel}")
    return out


def attached_lines(board: Board) -> list[str]:
    on_sheet = {sheet["path"]: sheet for sheet in board.sheets}
    lines = []
    for index, ref in enumerate(board.references, 1):
        sheet = on_sheet.get(ref)
        if not sheet:
            lines.append(f"Image {index}: {Path(ref).name} ({ref})")
            continue
        lines.append(f"Image {index}: {sheet['kind'].upper()} SHEET ({ref})")
        for number, row in enumerate(sheet["rows"], 1):
            lines.append(f"   row {number}: {row['label']} - panels: "
                         + ", ".join(f"{panel} {Path(x).stem}" for panel, x in enumerate(row["plates"], 1)))
    return lines


def story_moments(root: Path, context: StoryContext, board: Board) -> list[str]:
    """The board's chr_ moments as the graph wrote them, each with its timecode window, cast, location and props
    tagged to the attached image that shows them."""
    attached = panels(board)
    tag = lambda cid: f" ({attached[cid]})" if cid in attached else ""  # noqa: E731
    name = lambda pool, cid: str((pool.get(cid) or {}).get("name") or cid)  # noqa: E731
    events = {str(e.get("cid")): e for e in context.events}
    names = entity_names(context)
    moment_len = board.duration / max(1, len(board.moments))
    lines = [f"STORY MOMENTS FROM THE GRAPH ({len(board.moments)}, in order; each line timestamped across the {board.duration:.1f}s board):"]
    for number, cid in enumerate(board.moments, 1):
        event = events.get(cid) or {}
        m_start = (number - 1) * moment_len
        m_end = number * moment_len
        shots = ", ".join(s.id for s in board.shots if s.moment == cid or (s.start < m_end - 0.01 and s.end > m_start + 0.01))
        ev_line = humanize(str(event.get("line") or ""), names)
        ev_notes = humanize(str(event.get("movement_notes") or ""), names).strip()
        lines.append(f"{number}. [{_clock(m_start)}–{_clock(m_end)}] {cid}" + (f" [anchored by {shots}]" if shots else "")
                     + f": {ev_line}" + (f" | Movement: {ev_notes}" if ev_notes else ""))
        cast = []
        moment_cast, moment_props = touched(root, context, [event])
        for cast_id in moment_cast:
            state, path = _state_plate(root, cast_id, cid)
            cast.append(f"{cast_id} = {name(context.cast, cast_id)}, {state}{tag(path.stem)}")
        places = event_location_ids(context, event) or ([str(event["location_id"])] if event.get("location_id") else [])
        where = " -> ".join(f"{place} = {name(context.locations, place)}{tag(place)}"
                            + (f", tour{tag(place + '_tour')}" if place + "_tour" in attached else "")
                            for place in places) or "none"
        props = []
        for prop in moment_props:
            # A prop shown in one of its modes is tagged to that mode's plate.
            modes = [m for m in attached if m.startswith("mode_")
                     and str((context.variants.get(m) or {}).get("owner") or "") == prop]
            shown = next((m for m in modes if m in map(str, event.get("participants") or [])), None) or (
                None if prop in attached else next(iter(modes), None))
            props.append(f"{prop} = {name(context.props, prop)}{tag(prop)}"
                         + (f", {name(context.variants, shown)}{tag(shown)}" if shown else ""))
        lines.append(f"   Ingredients - cast: {'; '.join(cast) or 'none'} | location: {where} | props: {'; '.join(props) or 'none'}")
    return lines


def cut_cells(root: Path, board: Board) -> list[Path]:
    """Cut the six storyboard frames out of the rendered board."""
    from PIL import Image

    image = Image.open(board.image(root))
    width, height = image.size
    top, bottom = (int(height * f) for f in CELL_BAND)
    row_height = (bottom - top) // 2
    out = []
    for index, target in enumerate(board.cells(root)):
        row, col = divmod(index, 3)
        x0, y0 = col * width // 3, top + row * row_height
        box = (x0, y0, (col + 1) * width // 3, y0 + int(row_height * CELL_PICTURE))
        target.parent.mkdir(parents=True, exist_ok=True)
        image.crop(box).save(target)
        out.append(target)
    return out


def production_note(root: Path, stage: str, board_id: str) -> str:
    notes = revisions.read_json(root / "story" / "director_notes.json") or {}
    return str((notes.get(stage) or {}).get(board_id) or "")


def board_revision(root: Path, context: StoryContext, board: Board) -> str:
    from pipeline.directing.director_runtime import doctrine_revision
    plan = asdict(board)
    plan["plan_revision"] = ""
    for shot in plan["shots"]:
        shot["direction"] = {}
    return revisions.input_revision(root, plan=plan, prompt=board_prompt(root, context, board),
                                    references=board.references,
                                    route={"model": "gpt_image_2_5", "variant": "flare",
                                           "doctrine": doctrine_revision("image_director"),
                                           "note": production_note(root, "frames", board.id)})


def _revision_stamp(revision: str) -> dict[str, str]:
    return {key: revision for key in ("story_revision", "coverage_revision", "look_revision", "catalog_revision",
                                     "board_revision", "capability_revision", "budget_revision", "branch_id")}


def frame_task(root: Path, context: StoryContext, board: Board, shot: Shot, revision: str,
               previous: dict[str, Any] | None = None) -> dict[str, Any]:
    from pipeline.directing.director_runtime import reference_library
    frame_id = f"{board.id}_{shot.id}"
    context_id = f"context_{frame_id}_{revision[:16]}"
    library = reference_library(root, board.references)
    event = next(e for e in context.events if e.get("cid") == shot.moment)
    board_events = [e for e in context.events if str(e.get("cid")) in board.moments]
    active = {_state_plate(root, c, shot.moment)[1].stem for c in event.get("cast_ids") or []}
    active.update(event.get("participants") or [])
    for bev in board_events:
        if any(str(bev.get("cid")) == shot.moment or (shot.action and str(bev.get("line") or "")[:24] in shot.action) for _ in (1,)):
            active.update(_state_plate(root, c, str(bev.get("cid")))[1].stem for c in bev.get("cast_ids") or [])
            active.update(bev.get("participants") or [])
    prior_cells = [
        {"id": s.id, "time": [s.start, s.end], "moment": s.moment, "action": s.action,
         "camera": s.camera, "positions": s.positions,
         "directed_shot": (s.direction or {}).get("shot")}
        for s in board.shots if s.id < shot.id and s.direction
    ]
    locked = {"schema_version": "1.0.0", "decision_id": "direction_" + frame_id, "frame_id": frame_id,
              "revision": _revision_stamp(revision), "intent_sha256": revisions.digest(asdict(shot)),
              "context_manifest_id": context_id, "look_snapshot_id": "look_" + revision,
              "operation": "generate", "base_artifact_id": None, "observed_artifact_ids": []}
    return {"context_id": context_id, "locked": locked, "reference_library": library,
            "reference_selection": "locked",
            "allowed_variant_ids": sorted(active), "TARGET_SLICE": event,
            "BOARD_TIMELINE_CONTEXT": {
                "board_id": board.id,
                "duration_sec": board.duration,
                "place": board.place,
                "lighting": board.lighting,
                "board_moments": board_events,
                "all_six_anchor_slots": [
                    {"id": s.id, "anchor_role": ANCHOR_LABELS[idx % len(ANCHOR_LABELS)],
                     "start_sec": s.start, "end_sec": s.end, "moment": s.moment,
                     "camera": s.camera, "positions": s.positions, "action": s.action}
                    for idx, s in enumerate(board.shots)
                ],
                "directed_preceding_cells": prior_cells,
            },
            "TARGET_FRAME": {**asdict(shot), "pinned_references": pinned_references(library)},
            "base_shot": {"action": shot.action},
            "allowed_changes": ["shot_size", "angle", "lens_intent", "camera_height", "camera_axis",
                                "composition", "focus", "performance", "motion_phase"],
            "look": resolve_media_style_prefix(context.media_style_prefix, context.media_style) + " " + project_look(root),
            "director_note": production_note(root, "frames", board.id),
            **({"PREVIOUS_OBSERVATION": previous} if previous else {})}


def pinned_references(library: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every attached image, as the bindings the director must return unchanged: the program, not the
    director, chooses a board's ingredients."""
    return [{k: ref[k] for k in ("binding_id", "artifact_id", "variant_id", "role")} for ref in library]


def inspection_path(root: Path, board: Board, kind: str = "board") -> Path:
    if kind == "board":
        return board.image(root).with_name(f"{board.id}.inspection.json")
    return clip_path(root, board).with_name(f"{clip_path(root, board).stem}.inspection.json")


def board_intent(board: Board) -> dict[str, Any]:
    return {"board": board.id, "place": board.place, "duration_sec": board.duration,
            "cast": [{"id": c["letter"], "name": c["name"], "state": c["state"]} for c in board.cast],
            "props": board.props, "shots": [{"id": s.id, "time": [s.start, s.end], "action": s.action,
                                             "positions": s.positions, "dialogue": s.dialogue} for s in board.shots]}


def inspect_board(root: Path, director: Any, board: Board, image: Path | None = None) -> dict[str, Any]:
    """The frame director looks at its board: what is there, how it ends, and whether it needs a fix."""
    image = image or board.image(root)
    result = director.inspect("board", board.id, [image.relative_to(root).as_posix()], board_intent(board))
    revisions.write_json(inspection_path(root, board), result)
    return result


def tune_board(root: Path, adapter: Any, board: Board, candidate: Path, instruction: str) -> Path:
    """One image edit while it is cheaper than a new board: keep everything, fix what failed."""
    tuned = candidate.with_name(candidate.stem + ".tuned.png")
    adapter.render_image(
        model="gpt_image_2_5", destination=tuned, job_key=f"board_tune:{board.id}",
        prompt=("Keep the layout, every panel, the six frames, the map, the sheets, the labels and the style of "
                f"image 1 exactly. Change only this: {instruction}"),
        references=[candidate, *(root / r for r in board.references)],
        extra_args=["--variant", "flare", "--quality", "high", "--resolution", "4k", "--aspect_ratio", "16:9"],
        fallback="nano_banana_2_1", fallback_args=["--resolution", "4k", "--aspect_ratio", "16:9"])
    if not is_reference_satisfied(tuned):
        raise ValueError("The tuning edit returned a missing or corrupt board.")
    tuned.replace(candidate)
    return candidate


def accepted_board(root: Path, context: StoryContext, planned: Board) -> Board | None:
    """Resolve the exact accepted spec paired with its image, never a newly inferred spec."""
    revision = board_revision(root, context, planned)
    image = planned.image(root)
    spec = image.with_suffix(".json")
    receipt = revisions.read_json(revisions.receipt_path(image)) or {}
    if (not is_reference_satisfied(image) or not revisions.is_current(image, revision)
            or receipt.get("spec_sha256") != revisions.file_digest(spec)):
        return None
    data = revisions.read_json(spec)
    if not data or data.get("plan_revision") != revision:
        return None
    return Board(**{**data, "shots": [Shot(**s) for s in data["shots"]]})


def _assert_current_plan(root: Path, context: StoryContext, board_id: str, revision: str) -> None:
    saved = revisions.read_json(root / "story_context.json")
    current_context = StoryContext.from_dict(saved) if saved is not None else context
    current = next((b for b in plan_boards(root, current_context) if b.id == board_id), None)
    if not current or board_revision(root, current_context, current) != revision:
        raise ValueError("The board's inputs changed during direction or rendering. Review the new plan first.")


def _promote_board(root: Path, context: StoryContext, board: Board, candidate: Path) -> None:
    _assert_current_plan(root, context, board.id, board.plan_revision)
    revisions.promote(candidate, board.image(root))
    cut_cells(root, board)
    spec = board.image(root).with_suffix(".json")
    revisions.write_json(spec, asdict(board))
    revisions.checkpoint(board.image(root), board.plan_revision, spec_sha256=revisions.file_digest(spec))


def _recover_board(root: Path, context: StoryContext, planned: Board) -> bool:
    revision = board_revision(root, context, planned)
    for candidate in revisions.attempts(planned.image(root)):
        spec = candidate.with_suffix(".json")
        receipt = revisions.read_json(revisions.receipt_path(candidate)) or {}
        if (not revisions.is_current(candidate, revision)
                or receipt.get("spec_sha256") != revisions.file_digest(spec)):
            continue
        data = revisions.read_json(spec)
        if data and data.get("plan_revision") == revision:
            board = Board(**{**data, "shots": [Shot(**s) for s in data["shots"]]})
            _promote_board(root, context, board, candidate)
            return True
    return False


def render_boards(root: Path, context: StoryContext, adapter: Any, *, redo: Iterable[str] = (),
                  director: Any = None,
                  progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Render missing boards (or those asked again), cut their cells and save each board's spec."""
    root = Path(root).resolve()
    redo = set(redo)
    boards = plan_boards(root, context)
    revisions.write_json(root / "story" / "coverage.json", validate_coverage(root, context, boards))
    made, kept, failed, tuned = [], [], [], []
    # The frame director's memory: what the previous board was seen to end on.
    previous: dict[str, Any] | None = None
    for index, board in enumerate(boards, 1):
        if previous is None and index > 1:
            earlier = revisions.read_json(inspection_path(root, boards[index - 2]))
            previous = {"board": boards[index - 2].id, **earlier} if earlier else None
        again = "all" in redo or board.id in redo or any(m in redo for m in board.moments)
        if not again and not accepted_board(root, context, board):
            try:
                if _recover_board(root, context, board):
                    kept.append(board.id)
                    continue
            except Exception as exc:
                failed.append({"board": board.id, "error": str(exc)[:300]})
                continue
        if is_reference_satisfied(board.image(root)) and not again:
            if accepted_board(root, context, board):
                kept.append(board.id)
            else:
                failed.append({"board": board.id, "error": "Its inputs changed or its render has no revision receipt. "
                               "Review the new plan and explicitly redo this board; existing media was preserved."})
            continue
        if progress:
            progress(f"Director board {index}/{len(boards)}", int(100 * index / max(1, len(boards))))
        try:
            missing = [r for r in board.references if not is_reference_satisfied(revisions.project_path(root, r))]
            if missing:
                raise ValueError("Required reference images are missing: " + ", ".join(missing))
            from pipeline.directing.director_runtime import LocalDirector
            director = director or LocalDirector(root)
            revision = board_revision(root, context, board)
            capability = adapter.model_capabilities("gpt_image_2_5")
            for shot in board.shots:
                task = frame_task(root, context, board, shot, revision,
                                  {k: previous[k] for k in ("board", "observation", "end_state") if k in previous}
                                  if previous else None)
                task["model_capability"] = capability
                shot.direction = director.decide("image_director", task)
                design = shot.direction["shot"]
                shot.size, shot.angle = design["shot_size"], design["angle"]
                # A still's motion_phase is an instant, not invented camera travel.
                shot.movement = "camera movement authored by the clip director"
            board.plan_revision = revision
            _assert_current_plan(root, context, board.id, revision)
            candidate = revisions.candidate_path(board.image(root))
            adapter.render_image(
                model="gpt_image_2_5", prompt=board_prompt(root, context, board), destination=candidate,
                job_key=f"board:{board.id}", references=[root / r for r in board.references],
                extra_args=["--variant", "flare", "--quality", "high", "--resolution", "4k", "--aspect_ratio", "16:9"],
                fallback="nano_banana_2_1", fallback_args=["--resolution", "4k", "--aspect_ratio", "16:9"])
            if not is_reference_satisfied(candidate):
                raise ValueError("The provider returned a missing or corrupt Director Board.")
            # Inspect, and tune once while an edit is cheaper than a new board.
            seen = director.inspect("board", board.id, [candidate.relative_to(root).as_posix()], board_intent(board))
            if seen["needs_tuning"] and seen["tuning_instruction"]:
                if progress:
                    progress(f"Tuning board {index}: {seen['tuning_instruction'][:60]}", int(100 * index / max(1, len(boards))))
                tune_board(root, adapter, board, candidate, seen["tuning_instruction"])
                seen = director.inspect("board", board.id, [candidate.relative_to(root).as_posix()], board_intent(board))
                tuned.append(board.id)
            revisions.write_json(candidate.with_suffix(".json"), asdict(board))
            revisions.checkpoint(candidate, revision, spec_sha256=revisions.file_digest(candidate.with_suffix(".json")))
            _promote_board(root, context, board, candidate)
            revisions.write_json(inspection_path(root, board), seen)
            previous = {"board": board.id, **seen}
            made.append(board.id)
            # The living storyboard grows board by board.
            from pipeline.context_primer import ensure_storyboard_pdf
            ensure_storyboard_pdf(root)
        except Exception as exc:  # noqa: BLE001 - the report names what failed
            failed.append({"board": board.id, "error": str(exc)[:300]})
            previous = None
    return {"made": made, "kept": kept, "failed": failed, "tuned": tuned, "boards": [b.id for b in boards]}


def load_board(root: Path, board_id: str) -> dict[str, Any] | None:
    spec = Path(root) / "frames" / "director_boards" / f"{board_id}.json"
    try:
        return json.loads(spec.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --- Video: one Seedance clip per board ------------------------------------------------

def clip_path(root: Path, board: Board) -> Path:
    return Path(root) / "video" / "clips" / f"clip_{board.index:02d}.mp4"


def clip_seconds(board: Board) -> int:
    """Validate the authored duration rather than silently truncating or padding it."""
    if (not math.isfinite(board.duration) or not 4 <= board.duration <= CLIP_MAX_SECONDS
            or not math.isclose(board.duration, round(board.duration), abs_tol=1e-6)):
        raise ValueError("The board duration must be an agreed whole number of seconds from 4 to 30.")
    return int(round(board.duration))


def clip_prompt(root: Path, context: StoryContext, board: Board) -> str:
    """Leads with the Director Board, names every reference by file, then the timed shots and the spoken lines."""
    style = resolve_media_style_prefix(context.media_style_prefix, context.media_style)
    refs = [f"Image 1 ({board.image(root).name}) is the DIRECTOR BOARD (primary visual specification): follow its six "
            "anchoring-moment frames S01–S06 in chronological order, its top-down floor plan's character paths and "
            "camera positions (Cam A–Cam F / C1–C6), and its continuity notes. Never show the board grid, its text "
            "or its labels on screen."]
    on_sheet = {sheet["path"]: sheet for sheet in board.sheets}
    what = {"cast": "the people, one row each in the state the clip calls for, matched by their name tags (a tag never "
                    "appears)", "props": "the props, one row each: the prop, then its modes",
            "locations": "the places, one row each: the place, its sublocations, then its six-view tour"}
    for n, ref in enumerate(board.references, 2):
        name = Path(ref).name
        sheet = on_sheet.get(ref)
        if sheet:
            rows = "; ".join(f"row {i}: {row['label']}" for i, row in enumerate(sheet["rows"], 1))
            refs.append(f"Image {n} ({name}) is the {sheet['kind'].upper()} SHEET, {what[sheet['kind']]} ({rows}).")
            continue
        kind = ("STYLE REFERENCE: palette, light and texture only" if "style" in ref else
                "the place's six-view tour" if name.endswith("_tour.png") else
                "a person, matched by the name tag (the tag never appears)" if "/cast/" in ref else
                "a prop" if "/props/" in ref else "the place")
        refs.append(f"Image {n} ({name}) is {kind}.")
    lines = [f"{style} One continuous {clip_seconds(board)}-second clip in {board.place}.", " ".join(refs), "",
             "TIMELINE (six anchoring moments across the clip):"]
    for idx, shot in enumerate(board.shots):
        anchor_label = ANCHOR_LABELS[idx % len(ANCHOR_LABELS)]
        design = (shot.direction or {}).get("shot") or {}
        directed_detail = "; ".join(
            f"{label}: {design[key]}"
            for label, key in (("composition", "composition"), ("focus", "focus"),
                               ("performance", "performance"), ("motion phase", "motion_phase"))
            if design.get(key)
        )
        lines.append(f"[{_clock(shot.start)}–{_clock(shot.end)}] {shot.id} ({anchor_label}): {shot.size}, {shot.angle}, {shot.movement}. {shot.action}."
                     + (f" ({directed_detail}.)" if directed_detail else ""))
        for d in shot.dialogue:
            if "timing_start_sec" in d:
                continue
            where = "on screen, lips synced" if d["on_screen"] == "yes" else "voiceover, off screen"
            lines.append(f"    {d['speaker']} ({where}{'; ' + d['voice'] if d['voice'] else ''}) says: \"{d['line']}\"")
    if len(board.moments) > SHOTS_PER_BOARD:
        events_by_cid = {str(e.get("cid")): e for e in context.events}
        names = entity_names(context)
        moment_len = board.duration / len(board.moments)
        lines.append("CHRONOLOGICAL STORY BEATS ACROSS THE CLIP:")
        for m_idx, cid in enumerate(board.moments):
            ev = events_by_cid.get(cid) or {}
            m_start, m_end = m_idx * moment_len, (m_idx + 1) * moment_len
            ev_line = humanize(str(ev.get("line") or ""), names).rstrip(".")
            ev_notes = humanize(str(ev.get("movement_notes") or ""), names).strip().rstrip(".")
            lines.append(f"[{_clock(m_start)}–{_clock(m_end)}] {cid}: {ev_line}"
                         + (f" — {ev_notes}." if ev_notes else "."))
    timed_voiceover = [d for shot in board.shots for d in shot.dialogue if "timing_start_sec" in d]
    if timed_voiceover:
        lines.append("OFF-SCREEN VOICEOVER CUES (a separate timed track laid over the clip; do not voice these lines):")
        lines.extend(f"[{_clock(d['timing_start_sec'])}–{_clock(d['moment_end_sec'])}] "
                     f"{d['speaker']}: \"{d['line']}\"" for d in timed_voiceover)
    spoken = [d for shot in board.shots for d in shot.dialogue if "timing_start_sec" not in d]
    if spoken:
        lines.append("Every quoted line is spoken in full, in this order, by the named speaker, in the voice described.")
    # Clips are rendered with their own native sound; muting a clip is an edit-time choice when audio is layered.
    lines.append("Keep the world alive behind the action: background movement, weather and light. "
                 "NATIVE SOUND: generate the sound of what is on screen, in sync with it: the place's ambience and "
                 "weather, footsteps, breathing and the objects the characters handle"
                 + (", and every quoted line spoken, lip-synced to its speaker" if spoken else "")
                 + ". No music, narration or sound the picture does not motivate. "
                 "No on-screen text, captions, subtitles or watermarks.")
    return "\n".join(lines)


def clip_task(root: Path, board: Board, revision: str, previous: dict[str, Any] | None = None) -> dict[str, Any]:
    from pipeline.directing.director_runtime import reference_library
    context_id = f"context_clip_{board.id}_{revision[:16]}"
    library = reference_library(root, [board.image(root).relative_to(root).as_posix(), *board.references])
    timing = [{"utterance_id": f"utterance_{board.id}_{d['cid']}",
               "start_ms": round(float(d.get("timing_start_sec", s.start)) * 1000),
               "end_ms": round(float(d.get("moment_end_sec", s.end)) * 1000),
               "delivery": d["voice"] or "natural delivery"}
              for s in board.shots for d in s.dialogue]
    board_inspection = revisions.read_json(inspection_path(root, board, "board"))
    locked = {"schema_version": "1.0.0", "decision_id": "direction_clip_" + board.id,
              "clip_id": "clip_" + board.id, "revision": _revision_stamp(revision),
              "context_manifest_id": context_id, "look_snapshot_id": "look_" + board.plan_revision,
              "chr_ids": board.moments, "selected_frame_ids": [f"{board.id}_{s.id}" for s in board.shots],
              "previous_clip_artifact_id": (previous or {}).get("clip"),
              "previous_observation_id": (f"observation_{previous['clip']}" if previous else None),
              "operation": "storyboard_interpretation", "target_duration_ms": clip_seconds(board) * 1000,
              "dialogue_timing": timing, "transition": "cut"}
    return {"context_id": context_id, "locked": locked, "reference_library": library,
            "reference_selection": "locked",
            "TARGET_CLIP": {**asdict(board), "pinned_references": pinned_references(library)}, "base_design": locked,
            "BOARD_INSPECTION": board_inspection,
            "allowed_changes": ["start_condition", "end_condition", "camera_motion", "performance"],
            "director_note": production_note(root, "video", board.id),
            **({"PREVIOUS_OBSERVATION": previous, "JOIN_RULE": JOIN_RULE} if previous else {})}


# Clips join on a cut. The previous clip's ending is evidence for continuity, not a gate: where it does not reach
# this board's opening, the cut covers the gap and the clip still opens on its own board.
JOIN_RULE = ("The transition into this clip is a cut. Carry from PREVIOUS_OBSERVATION only what persists across a cut: "
             "wardrobe and its condition, props and their state, light, weather and screen direction. If its end_state "
             "does not reach this board's first frame (a different position or place), the cut covers that gap: open on "
             "this board's first frame as drawn. That is not missing context; do not return needs_context for it.")


def render_clips(root: Path, context: StoryContext, adapter: Any, *, redo: Iterable[str] = (),
                 director: Any = None,
                 progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Render each board's clip once (or again when asked); boards must be rendered first."""
    root = Path(root).resolve()
    redo = set(redo)
    boards = plan_boards(root, context)
    made, kept, failed, retaken = [], [], [], []
    # The video director's memory: how the previous clip was seen to end.
    previous: dict[str, Any] | None = None
    for index, board in enumerate(boards, 1):
        if previous is None and index > 1:
            earlier = revisions.read_json(inspection_path(root, boards[index - 2], "clip"))
            previous = ({"clip": clip_path(root, boards[index - 2]).stem,
                         **{k: earlier[k] for k in ("observation", "end_state") if k in earlier}} if earlier else None)
        target = clip_path(root, board)
        again = "all" in redo or board.id in redo or target.stem in redo or any(m in redo for m in board.moments)
        if not is_reference_satisfied(board.image(root)):
            failed.append({"board": board.id, "error": "its Director Board is not rendered yet"})
            continue
        accepted = accepted_board(root, context, board)
        if not accepted:
            failed.append({"board": board.id, "error": "Its Director Board is stale or has no revision receipt. "
                           "Review and redo the board before video."})
            continue
        board = accepted
        from pipeline.directing.director_runtime import LocalDirector
        revision = clip_revision(root, context, board)
        if not again and not revisions.is_current(target, revision):
            recovered = next((p for p in revisions.attempts(target)
                              if revisions.is_current(p, revision)), None)
            if recovered:
                revisions.promote(recovered, target)
                revisions.checkpoint(target, revision)
                kept.append(board.id)
                continue
        if target.is_file() and target.stat().st_size > 10_000 and not again:
            if revisions.is_current(target, revision):
                kept.append(board.id)
            else:
                failed.append({"board": board.id, "error": "This clip no longer matches its board or references. "
                               "Review and explicitly redo it; existing media was preserved."})
            continue
        if progress:
            progress(f"Clip {index}/{len(boards)} ({clip_seconds(board)}s)", int(100 * index / max(1, len(boards))))
        try:
            director = director or LocalDirector(root)
            task = clip_task(root, board, revision, previous)
            task["model_capability"] = adapter.model_capabilities("seedance_2_5")
            direction = director.decide("video_director", task)
            prompt = clip_prompt(root, context, board) + "\n" + "\n".join(
                f"{label}: {direction[key]}" for label, key in
                (("START", "start_condition"), ("END", "end_condition"),
                 ("CAMERA", "camera_motion"), ("PERFORMANCE", "performance")))
            board.image(root).with_name(f"{board.id}.video_prompt.txt").write_text(prompt, encoding="utf-8")
            _assert_current_plan(root, context, board.id, board.plan_revision)
            if not accepted_board(root, context, next(b for b in plan_boards(root, context) if b.id == board.id)):
                raise ValueError("The board changed during clip direction; review it before video.")
            candidate = revisions.candidate_path(target)
            adapter.render_video(prompt=prompt, destination=candidate, job_key=f"video:{board.id}",
                                 references=[board.image(root), *(root / r for r in board.references)],
                                 duration=clip_seconds(board))
            revisions.checkpoint(candidate, revision)
            _assert_current_plan(root, context, board.id, board.plan_revision)
            current = accepted_board(root, context, next(b for b in plan_boards(root, context) if b.id == board.id))
            if current is None or clip_revision(root, context, current) != revision:
                raise ValueError("Clip inputs changed during rendering; the candidate was preserved for review.")
            revisions.promote(candidate, target)
            revisions.checkpoint(target, revision)
            # Inspect the clip's opening, middle and last frame; its ending opens the next clip.
            intent = {"board": board.id, "intent": board_intent(board), "direction": {k: direction[k] for k in
                      ("start_condition", "end_condition", "camera_motion", "performance")}}
            seen = director.inspect("clip", target.stem, clip_frames(root, target), intent)
            if (seen.get("checks") or {}).get("follows_board") is False:
                # One retake while the board is unfollowed: a clip that skips its beats breaks every join after it.
                if progress:
                    progress(f"Retaking clip {index}: it did not follow its board", int(100 * index / max(1, len(boards))))
                retake = candidate.with_name(f"retake_{candidate.name}")
                adapter.render_video(prompt=retake_prompt(prompt, board, seen), destination=retake,
                                     job_key=f"video_retake:{board.id}",
                                     references=[board.image(root), *(root / r for r in board.references)],
                                     duration=clip_seconds(board))
                revisions.checkpoint(retake, revision)
                revisions.promote(retake, target)
                revisions.checkpoint(target, revision)
                seen = director.inspect("clip", target.stem, clip_frames(root, target), {**intent, "take": 2})
                retaken.append(board.id)
            revisions.write_json(inspection_path(root, board, "clip"), seen)
            previous = {"clip": target.stem, "observation": seen["observation"], "end_state": seen["end_state"]}
            made.append(board.id)
        except Exception as exc:  # noqa: BLE001 - the report names what failed
            failed.append({"board": board.id, "error": str(exc)[:300]})
            previous = None
    return {"made": made, "kept": kept, "failed": failed, "retaken": retaken,
            "clips": [clip_path(root, b).name for b in boards]}


def retake_prompt(prompt: str, board: Board, seen: dict[str, Any]) -> str:
    """The clip prompt again, told what the first take showed and that every beat must play."""
    beats = "; ".join(f"{s.id} [{_clock(s.start)}-{_clock(s.end)}] {s.action}" for s in board.shots)
    note = str(seen.get("tuning_instruction") or "").strip()
    return (f"{prompt}\nRETAKE: the previous take did not follow the board. It showed: {seen.get('observation', '')} "
            f"This take must play every beat of the board, in order and in its time: {beats}."
            + (f" {note}" if note else ""))


def clip_frames(root: Path, clip: Path) -> list[str]:
    """Stills from a clip's start, middle and end, for the video director to look at."""
    import subprocess

    out_dir = root / "work" / "director_calls" / "clip_frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip)],
                           capture_output=True, text=True, timeout=30)
    try:
        length = float(probe.stdout.strip())
    except ValueError:
        length = 0.0
    frames = []
    for label, at in (("start", 0.1), ("middle", length / 2), ("end", max(0.0, length - 0.1))):
        target = out_dir / f"{clip.stem}_{label}.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(clip), "-frames:v", "1",
                        str(target)], capture_output=True, timeout=60)
        if target.is_file():
            frames.append(target.relative_to(root).as_posix())
    return frames


def clip_revision(root: Path, context: StoryContext, board: Board) -> str:
    from pipeline.directing.director_runtime import doctrine_revision
    return revisions.input_revision(root, plan=asdict(board), prompt=clip_prompt(root, context, board),
                                    references=[board.image(root).relative_to(root).as_posix(), *board.references],
                                    route={"model": "seedance_2_5", "doctrine": doctrine_revision("video_director"),
                                           "note": production_note(root, "video", board.id)})


def current_clips(root: Path, context: StoryContext) -> list[Path]:
    """The only valid assembly order; missing and obsolete clips stop export."""
    boards = plan_boards(root, context)
    result = []
    for planned in boards:
        board = accepted_board(root, context, planned)
        if not board:
            raise ValueError(f"Director Board {planned.id} is missing or stale; the full cut cannot be assembled.")
        path = clip_path(root, board)
        if not revisions.is_current(path, clip_revision(root, context, board)):
            raise ValueError(f"Clip for {board.id} is missing or stale; the full cut cannot be assembled.")
        result.append(path)
    return result
