"""Director Boards: the storyboard, and the lead ingredient of every clip.

A Director Board is one 16:9 composite image that is a complete production spec
for one clip: six sequential shots with timestamps, camera, action, dialogue and
continuity tags; a top-down map with character (A1, A2...) and camera (C1...)
positions; character continuity sheets; the environment; props and their states;
lighting and mood; and global constraints.

The board's data is canonical and built here from the story first (moments,
cut, variants, dialogue), then rendered in one GPT Image 2.5 Sunburst request
carrying every reference the clip uses. Its six frames are cut out as the
storyboard cells, so each cell maps to the moment it shows. The video stage then
leads with the board and the same references.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from pipeline.directing.cut import select_events
from pipeline.directing.event_location import event_location_ids
from pipeline.directing.story_context import StoryContext
from pipeline.directing.story_nodes import applies, load_nodes, variants
from pipeline.directing.story_text import entity_names, humanize, project_look
from pipeline.media.reference_determinism import is_reference_satisfied
from pipeline.media.reference_plates import moodboard, plate, tour
from pipeline.media_style import resolve_media_style_prefix

CLIP_MAX_SECONDS = 30.0      # one board = one Seedance clip; a ceiling, never a target
SHOTS_PER_BOARD = 6
MAX_REFERENCES = 13          # Seedance takes 14 images; the board itself leads
FRAME_RATE = 24

# Coverage across a board's six shots: size, angle, camera movement.
COVERAGE = (
    ("wide establishing", "eye level", "slow push-in"),
    ("medium", "eye level", "tracking with the action"),
    ("close-up", "slightly low angle", "static"),
    ("over-the-shoulder", "eye level", "gentle pan"),
    ("medium-wide", "high angle", "crane down"),
    ("close-up", "eye level", "slow dolly out"),
)

# Layout the board is rendered in, so its six frames can be cut out exactly.
LAYOUT = (
    "STRICT LAYOUT: a header band across the top 8% of the image. Directly below it, the six storyboard frames in "
    "two rows of three, filling the full width and the band from 8% to 62% of the image height; each frame is a "
    "16:9 picture with its caption strip under it inside its own cell. The bottom 38% holds, left to right: the "
    "top-down scene map, the character continuity sheets, then a column with the environment perspective, prop "
    "inventory and lighting & mood swatches."
)
CELL_BAND = (0.08, 0.62)     # top and bottom of the frames band, as fractions of height
CELL_PICTURE = 0.78          # the picture's share of each cell's height; the caption is below

# The reusable generation template (Director Board spec, section 5).
TEMPLATE = (
    "Generate a comprehensive cinematic DIRECTOR BOARD as one unified high-resolution landscape image. Use the "
    "provided scene description and visual references to construct a complete, spatially coherent, temporally "
    "ordered video-production specification. Include six sequential cinematic storyboard frames with timestamps, "
    "shot identifiers, camera descriptions, character actions, expressions, and concise explanatory captions beneath "
    "each frame. Include a detailed top-down architectural scene map with a scale bar identifying all significant "
    "characters, furniture, props, entrances, and environmental features. Represent character movements with "
    "numbered positions and solid directional arrows. Represent camera positions, viewing directions and fields of "
    "view, and movement trajectories with distinct symbols and dashed arrows. Ensure every storyboard shot "
    "corresponds to identifiable character and camera positions on the map. Include character reference sheets "
    "showing front, three-quarter, side and rear views with key expressions, consistent clothing, facial features "
    "and proportions. Include one wide environmental perspective with scale markers demonstrating geometry, "
    "furniture placement, depth and relative scale. Include a visual prop inventory with each prop's state. Include "
    "a lighting and mood reference with palette swatches, key and fill direction and shadow softness. Include a "
    "small global constraints block. Maintain strict visual, spatial, temporal, character and prop continuity "
    "throughout: no character jumps, no prop or layout drift, every ID consistent across every panel. Use "
    "professional production-design typography, readable annotations, consistent identifiers and clearly separated "
    "visual sections. The result must stand alone as a visual specification of the intended video sequence."
)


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
    return max(2.0, agreed / count) if agreed and count else 5.0


def _turns(root: Path) -> set[str]:
    """Moments where an arc turns: a new beat starts there."""
    return {str(turn.get("chr_id")) for cid, node in load_nodes(root).items() if cid.startswith("arc_")
            for turn in node.get("turns") or [] if isinstance(turn, dict) and turn.get("chr_id")}


def _blocks(root: Path, context: StoryContext, events: list[dict[str, Any]], seconds: float) -> list[list[dict[str, Any]]]:
    """Consecutive moments contained in one clip.

    A clip holds together while the place, the story lane and the beat hold; it ends at
    the first natural seam (another place, another lane, an arc turn) or when one more
    moment would pass CLIP_MAX_SECONDS or six moments. Clips are never padded to the cap.
    """
    nodes, turns = load_nodes(root), _turns(root)

    def seam(event: dict[str, Any]) -> tuple[str, str]:
        places = event_location_ids(context, event)
        return (places[0] if places else "", str(nodes.get(str(event.get("cid")), {}).get("lane") or ""))

    blocks: list[list[dict[str, Any]]] = []
    for event in events:
        block = blocks[-1] if blocks else []
        fits = len(block) < SHOTS_PER_BOARD and (len(block) + 1) * seconds <= CLIP_MAX_SECONDS
        contained = block and seam(block[-1]) == seam(event) and str(event.get("cid")) not in turns
        if fits and contained:
            block.append(event)
        else:
            blocks.append([event])
    return blocks


def _dialogue(root: Path, event: dict[str, Any], names: dict[str, str]) -> list[dict[str, str]]:
    nodes = load_nodes(root)
    lines = []
    for item in event.get("dialogue") or []:
        if not isinstance(item, dict):
            continue
        node = nodes.get(str(item.get("cid") or item.get("dlg_id") or ""), {})
        speaker = str(item.get("speaker_name") or names.get(str(item.get("speaker") or node.get("speaker") or ""), "") or "Speaker")
        text = str(item.get("text") or item.get("line") or node.get("line") or "").strip()
        if text:
            voice = ", ".join(v for v in (str(node.get("delivery") or item.get("delivery") or ""), str(node.get("tone") or "")) if v)
            lines.append({"speaker": speaker, "line": text, "voice": voice,
                          "on_screen": "no" if str(node.get("mode") or "") in ("narration", "voiceover") else "yes"})
    return lines


def _state_plate(root: Path, cast_id: str, moment: str) -> tuple[str, Path]:
    """The wardrobe state this moment calls for, else the base plate."""
    for state_id, node in variants(root, "state_", cast_id):
        if moment in applies(node) and is_reference_satisfied(plate(root, "cast", state_id)):
            return str(node.get("name") or state_id), plate(root, "cast", state_id)
    return "base look", plate(root, "cast", cast_id)


def plan_boards(root: Path, context: StoryContext) -> list[Board]:
    root = Path(root).resolve()
    events = select_events(root, context.events)
    names = entity_names(context)
    seconds = moment_seconds(root, len(events))
    boards = []
    for index, block in enumerate(_blocks(root, context, events, seconds), 1):
        duration = round(seconds * len(block), 1)
        place_id = next((ids[0] for ids in (event_location_ids(context, e) for e in block) if ids), "")
        place = context.locations.get(place_id, {})
        cast_ids = list(dict.fromkeys(c for e in block for c in (e.get("cast_ids") or []) if c in context.cast))
        prop_ids = list(dict.fromkeys(p for e in block for p in (e.get("prop_ids") or []) if p in context.props))
        letters = {cid: chr(ord("A") + i) for i, cid in enumerate(cast_ids)}
        references: list[Path] = []

        cast = []
        for cid in cast_ids:
            state, ref = _state_plate(root, cid, str(block[0].get("cid")))
            cast.append({"letter": letters[cid], "id": cid, "name": names.get(cid, cid), "state": state,
                         "description": str(context.cast[cid].get("description") or "")})
            references.append(ref)
        props = []
        for pid in prop_ids:
            modes = [(m, n) for m, n in variants(root, "mode_", pid)
                     if any(m in map(str, e.get("participants") or []) for e in block)]
            mode_id, mode = modes[0] if modes else ("", {})
            props.append({"id": pid, "name": names.get(pid, pid), "state": str(mode.get("name") or "as introduced")})
            references.append(plate(root, "props", mode_id) if mode_id and is_reference_satisfied(plate(root, "props", mode_id))
                              else plate(root, "props", pid))
        if place_id:
            references += [plate(root, "locations", place_id), tour(root, place_id)]
            for sub_id, _ in variants(root, "subloc_", place_id):
                if any(sub_id in map(str, e.get("participants") or []) for e in block):
                    references.append(plate(root, "locations", sub_id))
        references.append(moodboard(root))
        references = [r for r in dict.fromkeys(references) if is_reference_satisfied(r)][:MAX_REFERENCES]

        # Six shots over the block's moments: every moment gets at least one, longer runs split.
        per_moment = [SHOTS_PER_BOARD // len(block) + (1 if i < SHOTS_PER_BOARD % len(block) else 0) for i in range(len(block))]
        shots: list[Shot] = []
        t = 0.0
        for m_index, (event, count) in enumerate(zip(block, per_moment)):
            dialogue = _dialogue(root, event, names)
            line = humanize(str(event.get("line") or ""), names)
            notes = humanize(str(event.get("movement_notes") or ""), names).strip().rstrip(".")
            beats = [line.rstrip("."), *([notes] if notes else []),
                     "Reaction and detail coverage of the same beat, the action carried on unbroken"]
            for part in range(count):
                n = len(shots)
                size, angle, movement = COVERAGE[n % len(COVERAGE)]
                length = seconds / count
                in_moment = [c for c in cast_ids if c in (event.get("cast_ids") or [])]
                shots.append(Shot(
                    id=f"S{n + 1:02d}", start=round(t, 2), end=round(t + length, 2), moment=str(event.get("cid")),
                    action=beats[min(part, len(beats) - 1)],
                    size=size, angle=angle, movement=movement, camera=f"C{n + 1}",
                    positions=[f"{letters[c]}{m_index + 1}" for c in in_moment],
                    dialogue=dialogue[part::count],
                    continuity="; ".join(f"{names.get(c, c)}: {_state_plate(root, c, str(event.get('cid')))[0]}" for c in in_moment)))
                t += length
        boards.append(Board(
            id=f"board_{index:02d}", index=index, moments=[str(e.get("cid")) for e in block], duration=duration,
            place=str(place.get("name") or "the setting"), place_description=str(place.get("description") or ""),
            lighting=str(place.get("lighting") or ""), cast=cast, props=props, shots=shots,
            references=[r.relative_to(root).as_posix() for r in references]))
    return boards


def board_prompt(root: Path, context: StoryContext, board: Board) -> str:
    style = resolve_media_style_prefix(None, context.media_style)
    look = project_look(root)
    lines = [
        f"{style} {TEMPLATE}", LAYOUT, "",
        f"HEADER: DIRECTOR BOARD {board.index:02d} — {context.name} | Scene: {board.place} | Duration {board.duration:.1f}s "
        f"| Cast: {', '.join(f'{c['letter']} = {c['name']}' for c in board.cast) or 'none'} | Style: {look or context.media_style}",
        "", "STORYBOARD (six frames, two rows of three):",
    ]
    for shot in board.shots:
        speech = " ".join(f"{d['speaker']}: \"{d['line']}\"" for d in shot.dialogue)
        lines.append(f"- {shot.id} [{_clock(shot.start)}–{_clock(shot.end)}] {shot.size}, {shot.angle}, camera {shot.camera} "
                     f"{shot.movement}. Action: {shot.action}."
                     + (f" Positions: {', '.join(shot.positions)}." if shot.positions else "")
                     + (f" Dialogue: {speech}." if speech else "")
                     + (f" Continuity: {shot.continuity}." if shot.continuity else ""))
    lines += [
        "", f"TOP-DOWN SCENE MAP of {board.place} with a scale bar: character positions "
        + ", ".join(f"{c['letter']}1–{c['letter']}{len(board.moments)} ({c['name']})" for c in board.cast)
        + f"; camera positions C1–C{len(board.shots)} with viewing cones and dashed trajectories; solid arrows for movement.",
        "CHARACTER SHEETS: " + ("; ".join(f"{c['letter']} {c['name']} — {c['state']}: {c['description'][:160]}" for c in board.cast)
                                or "no characters") + ". Match the attached name-tagged reference plates exactly.",
        f"ENVIRONMENT PERSPECTIVE: {board.place}. {board.place_description[:400]} Scale markers.",
        "PROPS: " + ("; ".join(f"{p['name']} ({p['state']})" for p in board.props) or "none") + ".",
        f"LIGHTING & MOOD: {board.lighting or 'motivated practical light'}. {look}",
        f"GLOBAL CONSTRAINTS: aspect 16:9, target duration {board.duration:.1f}s, {FRAME_RATE} fps, style: {style.strip()} "
        "Depth cues: foreground, midground, background layering.",
        "INVARIANTS: no character jumps between frames, no prop or layout drift, identical IDs in every panel.",
        "The reference images are the cast (name-tagged), the props, the place, its shot-spectrum tour and a STYLE "
        "REFERENCE grid (palette, light and texture only; never copy its content or its stamp).",
    ]
    return "\n".join(lines)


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


def render_boards(root: Path, context: StoryContext, adapter: Any, *, redo: Iterable[str] = (),
                  progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Render missing boards (or those asked again), cut their cells and save each board's spec."""
    root = Path(root).resolve()
    redo = set(redo)
    boards = plan_boards(root, context)
    made, kept, failed = [], [], []
    for index, board in enumerate(boards, 1):
        spec = board.image(root).with_suffix(".json")
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(json.dumps(asdict(board), indent=2, ensure_ascii=False), encoding="utf-8")
        again = "all" in redo or board.id in redo or any(m in redo for m in board.moments)
        if is_reference_satisfied(board.image(root)) and not again:
            kept.append(board.id)
            continue
        if progress:
            progress(f"Director board {index}/{len(boards)}", int(100 * index / max(1, len(boards))))
        try:
            adapter.render_image(
                model="gpt_image_2_5", prompt=board_prompt(root, context, board), destination=board.image(root),
                job_key=f"board:{board.id}", references=[root / r for r in board.references],
                extra_args=["--variant", "sunburst", "--quality", "high", "--resolution", "4k", "--aspect_ratio", "16:9"],
                fallback="nano_banana_2_1", fallback_args=["--resolution", "4k", "--aspect_ratio", "16:9"])
            cut_cells(root, board)
            made.append(board.id)
        except Exception as exc:  # noqa: BLE001 - the report names what failed
            failed.append({"board": board.id, "error": str(exc)[:300]})
    return {"made": made, "kept": kept, "failed": failed, "boards": [b.id for b in boards]}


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
    """Whole seconds for the provider: the board's contained duration, 4 s at the least."""
    import math

    return int(min(CLIP_MAX_SECONDS, max(4, math.ceil(board.duration - 1e-9))))


def clip_prompt(root: Path, context: StoryContext, board: Board) -> str:
    """Leads with the Director Board, names every reference by file, then the timed shots and the spoken lines."""
    style = resolve_media_style_prefix(None, context.media_style)
    refs = [f"Image 1 ({board.image(root).name}) is the DIRECTOR BOARD: follow its six frames in order, its map's "
            "character and camera positions and its continuity notes. Never show the board, its text or its labels."]
    for n, ref in enumerate(board.references, 2):
        name = Path(ref).name
        kind = ("STYLE REFERENCE: palette, light and texture only" if "style" in ref else
                "the shot-spectrum tour of the place" if name.endswith("_tour.png") else
                "a person, matched by the name tag (the tag never appears)" if "/cast/" in ref else
                "a prop" if "/props/" in ref else "the place")
        refs.append(f"Image {n} ({name}) is {kind}.")
    lines = [f"{style} One continuous {clip_seconds(board)}-second clip in {board.place}.", " ".join(refs), "",
             "TIMELINE:"]
    for shot in board.shots:
        lines.append(f"[{_clock(shot.start)}–{_clock(shot.end)}] {shot.id}: {shot.size}, {shot.angle}, {shot.movement}. {shot.action}.")
        for d in shot.dialogue:
            where = "on screen, lips synced" if d["on_screen"] == "yes" else "voiceover, off screen"
            lines.append(f"    {d['speaker']} ({where}{'; ' + d['voice'] if d['voice'] else ''}) says: \"{d['line']}\"")
    spoken = [d for shot in board.shots for d in shot.dialogue]
    if spoken:
        lines.append("Every quoted line is spoken in full, in this order, by the named speaker, in the voice described.")
    lines.append("Keep the world alive behind the action: background movement, weather and light, ambient sound. "
                 "No on-screen text, captions, subtitles or watermarks.")
    return "\n".join(lines)


def render_clips(root: Path, context: StoryContext, adapter: Any, *, redo: Iterable[str] = (),
                 progress: Callable[[str, int], None] | None = None) -> dict[str, Any]:
    """Render each board's clip once (or again when asked); boards must be rendered first."""
    root = Path(root).resolve()
    redo = set(redo)
    boards = plan_boards(root, context)
    made, kept, failed = [], [], []
    for index, board in enumerate(boards, 1):
        target = clip_path(root, board)
        again = "all" in redo or board.id in redo or target.stem in redo or any(m in redo for m in board.moments)
        if target.is_file() and target.stat().st_size > 10_000 and not again:
            kept.append(board.id)
            continue
        if not is_reference_satisfied(board.image(root)):
            failed.append({"board": board.id, "error": "its Director Board is not rendered yet"})
            continue
        if progress:
            progress(f"Clip {index}/{len(boards)} ({clip_seconds(board)}s)", int(100 * index / max(1, len(boards))))
        prompt = clip_prompt(root, context, board)
        board.image(root).with_name(f"{board.id}.video_prompt.txt").write_text(prompt, encoding="utf-8")
        try:
            adapter.render_video(prompt=prompt, destination=target, job_key=f"video:{board.id}",
                                 references=[board.image(root), *(root / r for r in board.references)],
                                 duration=clip_seconds(board))
            made.append(board.id)
        except Exception as exc:  # noqa: BLE001 - the report names what failed
            failed.append({"board": board.id, "error": str(exc)[:300]})
    return {"made": made, "kept": kept, "failed": failed, "clips": [clip_path(root, b).name for b in boards]}
