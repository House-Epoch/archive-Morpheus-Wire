"""Story Atom wave-9 ``video_prompt`` handoff for Morpheus Wire.

Parses the machine-readable container prompt written by SA
(``storyatom.package.video_prompt``) into per-frame timestamps with
**event** + **motion** (and optional movement phases) so MW can:

1. Prefer SA continuous groups when packing Grok ≤10s clips
2. Build granular as-sent timed prose (event + motion per window)
3. Stash the raw SA brief on ``VideoClipNode.source_sa_video_prompt``

All paths are **project-relative** (sandbox under the project dir). No
host-local absolute pathing — web / Railway workers resolve via
``sandbox_root(project_dir) / project_id``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

# Align with storyatom.package.video_prompt
SECONDS_PER_FRAME = 2.0
MAX_GROUP_SECONDS = 10.0

_T_LINE = re.compile(
    r"^\s*t=(?P<t0>[\d.]+)-(?P<t1>[\d.]+)s"
    r"(?:\s+clip_s=(?P<clip>[\d.]+))?"
    r"(?:\s+frame=(?P<frame>\S+))?"
    r"(?:\s+delivery=(?P<delivery>\S+))?"
    r"(?:\s+dlg=(?P<dlg>\S+))?",
)
_GROUP_LINE = re.compile(
    r"^group=(?P<gid>\d+)\s+continuous=(?P<cont>true|false)\s+"
    r"t=(?P<t0>[\d.]+)-(?P<t1>[\d.]+)s"
    r"(?:\s+duration_s=(?P<dur>[\d.]+))?"
    r"(?:\s+frames=(?P<n>\d+))?",
)
_KV = re.compile(r"^\s*(?P<key>[a-zA-Z_][\w]*)=(?P<val>.*)$")


@dataclass
class SaFrameBeat:
    """One SA picture's timed window inside a container video_prompt."""

    frame_id: str
    t0: float
    t1: float
    clip_s: float
    delivery: int | None = None
    dlg_ids: list[str] = field(default_factory=list)
    continuous_with_prev: bool = False
    camera_shot: str = ""
    transition: str = ""
    evt_id: str = ""
    event: str = ""
    motion: str = ""
    composition: str = ""
    focus: str = ""
    staging: str = ""
    place: str = ""
    location_to: str = ""
    # movement phases: anticipation / execution / aftermath (and free keys)
    phases: dict[str, str] = field(default_factory=dict)
    # free-form movement action lines
    movements: list[str] = field(default_factory=list)
    raw_block: str = ""

    @property
    def duration_seconds(self) -> float:
        if self.clip_s > 0:
            return self.clip_s
        return max(0.0, self.t1 - self.t0)


@dataclass
class SaContinuousGroup:
    group_id: int
    continuous: bool
    t0: float
    t1: float
    frame_ids: list[str] = field(default_factory=list)
    beats: list[SaFrameBeat] = field(default_factory=list)
    camera_shot: str = ""
    location: str = ""
    dlg_ids: list[str] = field(default_factory=list)

    @property
    def duration_seconds(self) -> float:
        return max(0.0, self.t1 - self.t0)


@dataclass
class SaVideoPromptDoc:
    """Parsed container-level wave-9 brief."""

    container_id: str
    title: str = ""
    frames: int = 0
    duration_s: float = 0.0
    clip_s: float = SECONDS_PER_FRAME
    max_group_s: float = MAX_GROUP_SECONDS
    groups: list[SaContinuousGroup] = field(default_factory=list)
    raw: str = ""

    def beat_by_frame(self) -> dict[str, SaFrameBeat]:
        out: dict[str, SaFrameBeat] = {}
        for group in self.groups:
            for beat in group.beats:
                if beat.frame_id:
                    out[beat.frame_id] = beat
        return out


def _one_line(text: str) -> str:
    return " ".join(str(text or "").split()).strip()


def _parse_dlg_token(token: str) -> list[str]:
    text = str(token or "").strip()
    if not text or text in {"—", "-", "none"}:
        return []
    out: list[str] = []
    for part in text.split(","):
        p = part.strip()
        if p and p not in out:
            out.append(p)
    return out


def parse_sa_video_prompt(text: str) -> SaVideoPromptDoc | None:
    """Parse one SA machine-grammar ``video_prompt`` string.

    Returns None when the text is empty or not a container video_prompt.
    """
    raw = str(text or "").strip()
    if not raw or not raw.lstrip().startswith("video_prompt"):
        return None

    lines = raw.splitlines()
    header = lines[0] if lines else ""
    container_id = ""
    title = ""
    frames_n = 0
    duration_s = 0.0
    clip_s = SECONDS_PER_FRAME
    max_group_s = MAX_GROUP_SECONDS

    # Header tokens: key=value
    for token in header.split():
        if "=" not in token:
            continue
        key, _, val = token.partition("=")
        if key == "container":
            container_id = val
        elif key == "title":
            title = val.replace("_", " ")
        elif key == "frames":
            try:
                frames_n = int(val)
            except ValueError:
                pass
        elif key == "duration_s":
            try:
                duration_s = float(val)
            except ValueError:
                pass
        elif key == "clip_s":
            try:
                clip_s = float(val)
            except ValueError:
                pass
        elif key == "max_group_s":
            try:
                max_group_s = float(val)
            except ValueError:
                pass
        elif key == "max_clip_s":
            try:
                max_group_s = float(val)
            except ValueError:
                pass
        elif key == "frame" and val:
            frames_n = max(frames_n, 1)

    if not container_id:
        # Fall back: first group frames= line may still be useful
        container_id = "container_unknown"

    groups: list[SaContinuousGroup] = []
    current: SaContinuousGroup | None = None
    if "format=storyatom.video_prompt.v2" in header:
        current = SaContinuousGroup(
            group_id=1,
            continuous=False,
            t0=0.0,
            t1=duration_s,
        )
    beat: SaFrameBeat | None = None
    beat_lines: list[str] = []
    in_phases = False
    composition_next = False
    staging_next = False

    def _flush_beat() -> None:
        nonlocal beat, beat_lines, in_phases, composition_next, staging_next
        if current is None or beat is None:
            beat = None
            beat_lines = []
            in_phases = False
            composition_next = False
            staging_next = False
            return
        beat.raw_block = "\n".join(beat_lines).strip()
        current.beats.append(beat)
        if beat.frame_id and beat.frame_id not in current.frame_ids:
            current.frame_ids.append(beat.frame_id)
        beat = None
        beat_lines = []
        in_phases = False
        composition_next = False
        staging_next = False

    def _flush_group() -> None:
        nonlocal current
        _flush_beat()
        if current is not None:
            groups.append(current)
        current = None

    for line in lines[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        g_match = _GROUP_LINE.match(stripped)
        if g_match:
            _flush_group()
            current = SaContinuousGroup(
                group_id=int(g_match.group("gid")),
                continuous=g_match.group("cont") == "true",
                t0=float(g_match.group("t0")),
                t1=float(g_match.group("t1")),
            )
            continue

        if current is None:
            continue

        # Group-level metadata (unindented key=value)
        if (
            not line.startswith(" ")
            and not line.startswith("\t")
            and not stripped.startswith("t=")
        ):
            if stripped.startswith("frames=") and "frame_" in stripped:
                ids = stripped.split("=", 1)[1].split()
                # frames=a,b,c delivery=…
                head = ids[0] if ids else ""
                for fid in head.split(","):
                    fid = fid.strip()
                    if fid and fid not in current.frame_ids:
                        current.frame_ids.append(fid)
                continue
            kv = _KV.match(stripped)
            if kv:
                key, val = kv.group("key"), kv.group("val").strip()
                group_field = True
                if key == "dlg":
                    current.dlg_ids = _parse_dlg_token(val)
                elif key == "location":
                    current.location = val
                elif key == "camera_shot":
                    current.camera_shot = val
                elif key == "continuous":
                    current.continuous = val == "true"
                else:
                    group_field = False
                if group_field:
                    continue

        t_match = _T_LINE.match(line)
        if t_match and t_match.group("frame"):
            _flush_beat()
            dlg = _parse_dlg_token(t_match.group("dlg") or "")
            delivery_raw = t_match.group("delivery")
            delivery: int | None
            try:
                delivery = int(delivery_raw) if delivery_raw else None
            except ValueError:
                delivery = None
            clip = t_match.group("clip")
            try:
                clip_f = float(clip) if clip else float(t_match.group("t1")) - float(
                    t_match.group("t0")
                )
            except (TypeError, ValueError):
                clip_f = clip_s
            beat = SaFrameBeat(
                frame_id=str(t_match.group("frame")),
                t0=float(t_match.group("t0")),
                t1=float(t_match.group("t1")),
                clip_s=clip_f,
                delivery=delivery,
                dlg_ids=dlg,
            )
            beat_lines = [line.rstrip()]
            continue

        if beat is None:
            continue

        beat_lines.append(line.rstrip())
        body = stripped

        if body in {"composition", "composition:"}:
            composition_next = True
            staging_next = False
            in_phases = False
            continue
        if body in {"position / staging", "staging", "staging:"}:
            staging_next = True
            composition_next = False
            in_phases = False
            continue
        if body == "phases" or body.startswith("phases "):
            in_phases = True
            composition_next = False
            staging_next = False
            continue
        if body in {"movements", "sound", "dialogue", "edges", "atmosphere"}:
            in_phases = False
            composition_next = False
            staging_next = False
            if body == "movements":
                continue
            continue

        if composition_next and not body.startswith(
            ("motion=", "event=", "evt_id=", "focus=", "camera", "place=", "cast=")
        ):
            # free prose line after "composition"
            if not beat.composition:
                beat.composition = _one_line(body)
            else:
                beat.composition = _one_line(f"{beat.composition} {body}")
            composition_next = False
            continue

        if staging_next and not body.startswith(
            ("motion=", "event=", "evt_id=", "focus=", "camera", "place=")
        ):
            if body.startswith("staging="):
                beat.staging = _one_line(body[len("staging=") :])
            elif not beat.staging:
                beat.staging = _one_line(body)
            else:
                beat.staging = _one_line(f"{beat.staging} {body}")
            staging_next = False
            continue

        if in_phases:
            # phase=value under movements
            if "=" in body:
                pk, _, pv = body.partition("=")
                pk = pk.strip()
                if pk in {
                    "anticipation",
                    "execution",
                    "aftermath",
                    "hold",
                    "release",
                } or pk.isidentifier():
                    beat.phases[pk] = _one_line(pv)
            continue

        if body.startswith("continuous_with_prev="):
            beat.continuous_with_prev = body.split("=", 1)[1].strip() == "true"
        elif body.startswith("camera_shot="):
            beat.camera_shot = body.split("=", 1)[1].strip()
        elif body.startswith("transition="):
            beat.transition = body.split("=", 1)[1].strip()
        elif body.startswith("evt_id="):
            beat.evt_id = body.split("=", 1)[1].strip()
        elif body.startswith("event="):
            beat.event = _one_line(body[len("event=") :])
        elif body.startswith("motion="):
            beat.motion = _one_line(body[len("motion=") :])
        elif body.startswith("focus="):
            beat.focus = _one_line(body[len("focus=") :])
        elif body.startswith("place="):
            beat.place = _one_line(body[len("place=") :])
        elif body.startswith("location_to="):
            # may include location_from=… location_to=… on one line
            if "location_to=" in body:
                beat.location_to = _one_line(body.split("location_to=", 1)[1])
        elif body.startswith("dlg_ids="):
            beat.dlg_ids = _parse_dlg_token(body.split("=", 1)[1])
        elif body.startswith("description=") or body.startswith("action=") or body.startswith(
            "performance="
        ):
            beat.movements.append(_one_line(body.split("=", 1)[1]))
        elif body.startswith("camera "):
            # camera shot=… angle=… view=…
            if not beat.camera_shot:
                beat.camera_shot = _one_line(body[len("camera ") :])

    _flush_group()

    return SaVideoPromptDoc(
        container_id=container_id,
        title=title,
        frames=frames_n,
        duration_s=duration_s,
        clip_s=clip_s,
        max_group_s=max_group_s,
        groups=groups,
        raw=raw,
    )


def load_sa_video_prompt_export(
    sandbox_dir: Path | str,
    *,
    scope: str | None = None,
) -> dict[str, Any] | None:
    """Load ``graph/video_prompts.json`` from a Story Atom sandbox (project-relative).

    Prefers scoped ``video_prompts.{scope}.json`` when present, else the default
    export. Returns None when the package has not written wave-9 output yet.
    """
    root = Path(sandbox_dir)
    graph_dir = root / "graph"
    candidates: list[Path] = []
    if scope:
        candidates.append(graph_dir / f"video_prompts.{scope}.json")
    candidates.append(graph_dir / "video_prompts.json")
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("format", "").startswith(
            "storyatom.video_prompt"
        ):
            return data
        if isinstance(data, dict) and "by_container" in data:
            return data
    return None


def docs_from_export(export: dict[str, Any] | None) -> list[SaVideoPromptDoc]:
    """Parse every container prompt from a package ``video_prompts`` export."""
    if not isinstance(export, dict):
        return []
    by_container = export.get("by_container") or {}
    if not isinstance(by_container, dict):
        return []
    docs: list[SaVideoPromptDoc] = []
    for cid, meta in by_container.items():
        if not isinstance(meta, dict):
            continue
        by_frame = meta.get("by_frame") or {}
        if isinstance(by_frame, dict) and by_frame:
            for frame_meta in by_frame.values():
                if not isinstance(frame_meta, dict):
                    continue
                prompt = str(frame_meta.get("primary_prompt") or "").strip()
                doc = parse_sa_video_prompt(prompt) if prompt else None
                if doc is not None:
                    if not doc.container_id or doc.container_id == "container_unknown":
                        doc.container_id = str(cid)
                    docs.append(doc)
            continue
        prompt = str(meta.get("prompt") or "").strip()
        if not prompt:
            continue
        doc = parse_sa_video_prompt(prompt)
        if doc is None:
            continue
        if not doc.container_id or doc.container_id == "container_unknown":
            doc.container_id = str(cid)
        docs.append(doc)
    return docs


def index_beats_by_frame(docs: Sequence[SaVideoPromptDoc]) -> dict[str, SaFrameBeat]:
    """Union of frame_id → beat across containers (later docs win on collision)."""
    out: dict[str, SaFrameBeat] = {}
    for doc in docs:
        out.update(doc.beat_by_frame())
    return out


def index_groups_by_frame(
    docs: Sequence[SaVideoPromptDoc],
) -> dict[str, SaContinuousGroup]:
    """Map each frame_id to its continuous group (for pack alignment)."""
    out: dict[str, SaContinuousGroup] = {}
    for doc in docs:
        for group in doc.groups:
            for fid in group.frame_ids or [b.frame_id for b in group.beats]:
                if fid:
                    out[fid] = group
    return out


def sa_raw_for_frames(
    docs: Sequence[SaVideoPromptDoc],
    frame_ids: Iterable[str],
) -> str:
    """Join raw SA container prompts that cover any of the given frame ids."""
    wanted = {str(f) for f in frame_ids if f}
    if not wanted:
        return ""
    parts: list[str] = []
    seen: set[str] = set()
    for doc in docs:
        covered = set(doc.beat_by_frame()) & wanted
        if not covered:
            continue
        key = doc.container_id or id(doc)
        if key in seen:
            continue
        seen.add(str(key))
        if doc.raw:
            parts.append(doc.raw.strip())
    return "\n\n".join(parts).strip()


def granular_motion_windows(
    beat: SaFrameBeat,
    *,
    clip_t0: float = 0.0,
) -> list[tuple[float, float, str]]:
    """Build granular timed prose windows for one SA frame beat.

    When movement **phases** exist, subdivide the frame window evenly across
    anticipation / execution / aftermath (and any extra named phases).
    Otherwise emit a single window with Event + Motion + staging.

    Times are relative to the **clip** start (``clip_t0`` is the frame's start
    offset inside the ship clip, not the container).
    """
    span = beat.duration_seconds or SECONDS_PER_FRAME
    if span <= 0:
        span = SECONDS_PER_FRAME

    phase_order = ["anticipation", "execution", "aftermath"]
    named = [p for p in phase_order if beat.phases.get(p)]
    # Include any extra phase keys in stable order
    for key in beat.phases:
        if key not in named and beat.phases.get(key):
            named.append(key)

    def _base_bits() -> list[str]:
        bits: list[str] = []
        if beat.event:
            bits.append(f"Event: {beat.event.rstrip('.')}")
        if beat.motion:
            bits.append(f"Motion: {beat.motion.rstrip('.')}")
        for mov in beat.movements:
            if mov and mov not in bits:
                bits.append(mov.rstrip("."))
        if beat.staging:
            bits.append(f"Staging: {beat.staging.rstrip('.')}")
        elif beat.composition:
            bits.append(beat.composition.rstrip("."))
        if beat.focus:
            bits.append(f"Focus: {beat.focus.rstrip('.')}")
        if beat.camera_shot and beat.camera_shot not in {"—", "-"}:
            bits.append(f"Camera: {beat.camera_shot}")
        return bits

    if len(named) >= 2:
        step = span / len(named)
        windows: list[tuple[float, float, str]] = []
        for i, phase in enumerate(named):
            t0 = clip_t0 + i * step
            t1 = clip_t0 + span if i == len(named) - 1 else clip_t0 + (i + 1) * step
            bits = _base_bits()
            # Lead with the phase action for this sub-window
            phase_text = beat.phases.get(phase) or ""
            head = f"{phase.capitalize()}: {phase_text.rstrip('.')}" if phase_text else phase.capitalize()
            body_bits = [head] + [b for b in bits if not b.startswith("Motion:")]
            # Keep event on the first sub-window only to avoid repetition
            if i > 0:
                body_bits = [b for b in body_bits if not b.startswith("Event:")]
            windows.append((round(t0, 2), round(t1, 2), ". ".join(body_bits).strip()))
        return windows

    bits = _base_bits()
    if not bits:
        bits = [f"Continue action for frame {beat.frame_id}"]
    # Single phase still surfaces as Motion if only phases present
    if named and beat.phases.get(named[0]):
        bits.insert(0, f"{named[0].capitalize()}: {beat.phases[named[0]].rstrip('.')}")
    return [(round(clip_t0, 2), round(clip_t0 + span, 2), ". ".join(bits).strip())]


def resolve_sa_frame_id(
    *,
    mw_frame_id: str,
    source_frame_id: str = "",
    source_event_id: str = "",
    sa_index: dict[str, SaFrameBeat],
) -> SaFrameBeat | None:
    """Map a MW FrameNode to its SA wave-9 beat when present."""
    for candidate in (
        source_frame_id,
        mw_frame_id,
        # strip common MW global prefixes if any
        source_frame_id.split("/")[-1] if source_frame_id else "",
        mw_frame_id.split("/")[-1] if mw_frame_id else "",
    ):
        key = str(candidate or "").strip()
        if key and key in sa_index:
            return sa_index[key]
    # Soft match: suffix of sa ids
    if source_frame_id:
        for key, beat in sa_index.items():
            if key.endswith(source_frame_id) or source_frame_id.endswith(key):
                return beat
    if source_event_id:
        for beat in sa_index.values():
            if beat.evt_id == source_event_id:
                return beat
    return None


def load_docs_for_project(
    project_dir: Path | str,
    *,
    project_id: str,
    scope: str | None = None,
) -> list[SaVideoPromptDoc]:
    """Load + parse wave-9 export under ``project_dir/story_atom/<project_id>/``.

    Web-safe: only paths relative to the given project directory.
    """
    from pipeline.storyatom.adapter import sandbox_root

    root = Path(project_dir)
    sandbox = sandbox_root(root) / str(project_id)
    export = load_sa_video_prompt_export(sandbox, scope=scope)
    return docs_from_export(export)


__all__ = [
    "MAX_GROUP_SECONDS",
    "SECONDS_PER_FRAME",
    "SaContinuousGroup",
    "SaFrameBeat",
    "SaVideoPromptDoc",
    "docs_from_export",
    "granular_motion_windows",
    "index_beats_by_frame",
    "index_groups_by_frame",
    "load_docs_for_project",
    "load_sa_video_prompt_export",
    "parse_sa_video_prompt",
    "resolve_sa_frame_id",
    "sa_raw_for_frames",
]
