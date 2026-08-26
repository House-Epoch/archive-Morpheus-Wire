"""MIGRATION-ONLY: Story Atom sandbox → NarrativeGraphV5.

Live Story Atom production reads ``generation_packages*.json`` and canonical
registries. Do not import this module from package execution, spend, export,
or Studio primary reads.

Pure translation from a story-atom sandbox into the strict graph-v5 model.

Reads only sandbox JSON files (``graph/{world,story,entities,scenes,beats,
frames}.json``, ``source/source_grid.json``, ``intake/manifest.json``,
``status.json``) — no subprocess, no network — and produces a validated
:class:`~pipeline.graph.v5.models.NarrativeGraphV5`.

Contract notes (mirrors ``docs/REBUILD_PLAN.md`` decision 2):

* Missing optional sandbox files are tolerated exactly the way story-atom's
  own coalesce tolerates them (empty payloads).
* Story-atom beats carry **no SpatialLang acts**, so stage-3 translation takes
  the documented degraded path: every beat's ``act.status`` is ``failed`` and
  ``spatial_world.status`` is ``failed`` with descriptive location camera
  views, exactly like the ensemble runner's spatial degradation.  Callers
  persist ``reports/spatial_degraded.json`` via
  :func:`write_spatial_degraded_report` so the evidence checks recognise the
  degraded handoff.
* Story-atom beat/event ids are scene-scoped (the same ``beat_1``/``evt_1``
  ids repeat across scenes), so translated beat and frame ids embed the scene
  id for global uniqueness.  Story-authored key events keep their global
  ``evt_*`` ids.
* Source spans are omitted: story-atom excerpts are grid line ranges without
  normalized-document offsets, and fabricated offsets would be worse than
  absent provenance.  Sources come from the sandbox intake manifest (or are
  preserved from an existing graph).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import PIPELINE_ENGINE, PIPELINE_SPEC_VERSION
from pipeline.graph.v5.models import (
    ActRef,
    BeatNode,
    CameraPose,
    CastAgeNode,
    CastNode,
    DialogueLine,
    EntityState,
    EntityStateBinding,
    EventNode,
    FrameAuthoredCamera,
    FrameCastBlocking,
    FrameNode,
    FramePropBlocking,
    LocationCameraView,
    LocationNode,
    LocationSpatialSpec,
    NarrativeGraphV5,
    NarrativeNode,
    PageNode,
    ProjectNode,
    PropNode,
    SceneNode,
    SourceDocumentRef,
    SpatialConstructRef,
    SpatialWorldNode,
    StoryNode,
    SubLocationNode,
    TimelineSlot,
    WorldNode,
    WorldPrinciple,
    stamp_content_hash,
)
from pipeline.spatial.location_views import build_descriptive_views


LOGGER = logging.getLogger("pipeline.storyatom.translate")

_TIME_OF_DAY = {"dawn", "day", "dusk", "night"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Sandbox loading (tolerant, mirroring story-atom's coalesce)
# ---------------------------------------------------------------------------


def _load_json(sandbox_dir: Path | str, relative: str) -> Any:
    path = Path(sandbox_dir) / relative
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def load_status(sandbox_dir: Path | str) -> dict[str, Any]:
    return _load_json(sandbox_dir, "status.json") or {}


def load_world(sandbox_dir: Path | str) -> dict[str, Any]:
    from pipeline.storyatom.v15_graph import load_project_graph, project_world

    legacy = _load_json(sandbox_dir, "graph/world.json")
    if legacy:
        return legacy
    graph = load_project_graph(sandbox_dir)
    return project_world(graph) if graph else {}


def load_story(sandbox_dir: Path | str) -> dict[str, Any]:
    from pipeline.storyatom.v15_graph import load_project_graph, project_story

    legacy = _load_json(sandbox_dir, "graph/story.json")
    if legacy:
        return legacy
    graph = load_project_graph(sandbox_dir)
    return project_story(graph) if graph else {}


def load_entities(sandbox_dir: Path | str) -> dict[str, Any]:
    from pipeline.storyatom.v15_graph import load_project_graph, project_entities

    legacy = _load_json(sandbox_dir, "graph/entities.json")
    if legacy:
        return legacy
    graph = load_project_graph(sandbox_dir)
    return project_entities(graph) if graph else {}


def load_scenes(sandbox_dir: Path | str) -> list[dict[str, Any]]:
    from pipeline.storyatom.v15_graph import load_project_graph, project_scenes

    payload = _load_json(sandbox_dir, "graph/scenes.json") or {}
    if payload:
        scenes = payload.get("scenes") if isinstance(payload, dict) else payload
        rows = [item for item in scenes or [] if isinstance(item, dict)]
        if rows:
            return rows
    # Empty legacy ``{"scenes": []}`` must not mask a populated project_graph.
    graph = load_project_graph(sandbox_dir)
    return project_scenes(graph) if graph else []


def load_beats(sandbox_dir: Path | str) -> dict[str, Any]:
    from pipeline.storyatom.v15_graph import load_project_graph, project_beats

    payload = _load_json(sandbox_dir, "graph/beats.json") or {}
    by_scene = payload.get("by_scene") if isinstance(payload, dict) else {}
    if isinstance(by_scene, dict) and by_scene:
        # Normalize bare lists to document shape {beats: [...]}
        normalized: dict[str, Any] = {}
        for scene_id, doc in by_scene.items():
            if isinstance(doc, list):
                normalized[str(scene_id)] = {
                    "parent_scene_id": scene_id,
                    "beats": [b for b in doc if isinstance(b, dict)],
                }
            elif isinstance(doc, dict):
                normalized[str(scene_id)] = doc
        if any(
            (d.get("beats") if isinstance(d, dict) else d)
            for d in normalized.values()
        ):
            return normalized
    graph = load_project_graph(sandbox_dir)
    if graph:
        projected = project_beats(graph)
        return projected.get("by_scene") or {}
    return by_scene if isinstance(by_scene, dict) else {}


def load_frames(sandbox_dir: Path | str) -> list[dict[str, Any]]:
    from pipeline.storyatom.v15_graph import load_project_graph, project_frames

    payload = _load_json(sandbox_dir, "graph/frames.json") or {}
    if payload:
        frames = payload.get("frames") if isinstance(payload, dict) else payload
        rows = [item for item in frames or [] if isinstance(item, dict)]
        if rows:
            return rows
    # Empty legacy frames.json falls through to project_graph (incl. panel_).
    graph = load_project_graph(sandbox_dir)
    return project_frames(graph) if graph else []


def load_intake_manifest(sandbox_dir: Path | str) -> dict[str, Any]:
    return _load_json(sandbox_dir, "intake/manifest.json") or {}


# Story Atom's stage-3 phase outputs, newest authority first. A comic runs
# `pages`, a trailer `cut`, everything else `beats`; only one of these exists in
# any sandbox.
_STAGE3_PHASE_OUTPUTS = (
    ("pages", "agents/phase_05_pages/output.json"),
    ("beats", "agents/phase_05_beats/output.json"),
    ("cut", "agents/phase_04_cut/output.json"),
)


def load_dialogue_coverage(sandbox_dir: Path | str) -> dict[str, Any]:
    """Story Atom's hop-by-hop count of the spoken lines that survived.

    A dropped line is the one authoring fault that leaves no trace in the
    artifact: a silent panel and a panel that lost its balloon are the same
    picture, so nothing downstream notices and the piece simply reads quieter
    than it was written. Story Atom counts the lines mechanically at each hop —
    scene to panel, panel to frame — and writes the result beside the phase it
    checked. Reading it here is what turns that count into something the run can
    report; left on disk it says nothing to anyone.

    Empty when the sandbox predates the check or the phase wrote no coverage.
    """
    for phase, relative in _STAGE3_PHASE_OUTPUTS:
        payload = _load_json(sandbox_dir, relative)
        if not isinstance(payload, dict):
            continue
        coverage = payload.get("dialogue_coverage")
        if isinstance(coverage, dict) and coverage:
            return {"phase": phase, **coverage}
    return {}


def dialogue_coverage_losses(coverage: dict[str, Any]) -> list[str]:
    """One human sentence per hop that lost lines, worst hop first.

    Severity is story-atom's call, not the wire's: a comic re-voicing a supplied
    line at a permissive tier is a warning, the same drop at a tier that forbids
    authoring is a fault, and panel-to-frame is always an error because nothing
    in that hop has an author in it.
    """
    out: list[str] = []
    for hop in coverage.get("hops") or []:
        if not isinstance(hop, dict):
            continue
        name = hop.get("name") or "an unnamed hop"
        severity = hop.get("severity") or "error"
        # Counts, not set sizes: a line written twice and placed once is a drop
        # of one, and a line placed twice is as wrong as a line placed never.
        lost = sum(
            int(row.get("authored") or 0) - int(row.get("placed") or 0)
            for row in hop.get("dropped") or []
            if isinstance(row, dict)
        )
        repeated = sum(
            int(row.get("placed") or 0) - int(row.get("authored") or 0)
            for row in hop.get("duplicated") or []
            if isinstance(row, dict)
        )
        if lost > 0:
            out.append(
                f"{severity}: {lost} line(s) lost at {name} "
                f"({hop.get('placed')} placed of {hop.get('authored')})"
            )
        if repeated > 0:
            out.append(f"{severity}: {repeated} line(s) placed more than once at {name}")
    orphaned = int(coverage.get("orphaned_above_container") or 0)
    if orphaned:
        out.append(
            f"error: {orphaned} line(s) placed above a panel, where nothing letters them"
        )
    unresolved = int(coverage.get("unresolved_excerpts") or 0)
    if unresolved:
        out.append(
            f"error: {unresolved} excerpt(s) point at source that holds no speech"
        )
    multi_voice = int(coverage.get("multi_voice_excerpts") or 0)
    if multi_voice:
        out.append(
            f"warning: {multi_voice} excerpt(s) span more than one speaker; "
            "only the line each starts on survives"
        )
    return out


def load_source_grid(sandbox_dir: Path | str) -> dict[int, str]:
    """Line number -> text map from the sandbox source grid (v1 or v1.5)."""
    from pipeline.storyatom.v15_graph import project_source_grid

    payload = _load_json(sandbox_dir, "source/source_grid.json") or {}
    lines: dict[int, str] = {}
    for row in payload.get("lines") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("line"))
        except (TypeError, ValueError):
            continue
        lines[number] = str(row.get("text") or "")
    if lines:
        return lines
    return project_source_grid(sandbox_dir)


# ---------------------------------------------------------------------------
# Id and excerpt helpers
# ---------------------------------------------------------------------------


def _safe_id(value: Any, prefix: str) -> str:
    """Stable lowercase ``[a-z0-9_]`` id carrying the required wire prefix."""
    cleaned = re.sub(r"[^a-z0-9_]+", "_", str(value or "").strip().lower()).strip("_")
    if not cleaned:
        cleaned = "1"
    if not cleaned.startswith(prefix):
        cleaned = f"{prefix}{cleaned}"
    return cleaned


def _line_range(excerpt: Any) -> tuple[int, int] | None:
    """Story-atom ``{"in": [line, col], "out": [line, col]}`` -> line span."""
    if not isinstance(excerpt, dict):
        return None
    try:
        start = int((excerpt.get("in") or [])[0])
        end = int((excerpt.get("out") or [])[0])
    except (TypeError, ValueError, IndexError):
        return None
    if end < start:
        start, end = end, start
    return start, end


def _overlaps(left: tuple[int, int] | None, right: tuple[int, int] | None) -> bool:
    if left is None or right is None:
        return False
    return max(left[0], right[0]) <= min(left[1], right[1])


def _grid_text(grid: dict[int, str], span: tuple[int, int] | None) -> str:
    if span is None:
        return ""
    parts = [grid[line].strip() for line in range(span[0], span[1] + 1) if grid.get(line, "").strip()]
    return " ".join(parts)


# A screenplay speaker tag at the head of a resolved source line — ``KIRYA:``,
# ``ELDERLY DANCER:``. Mirrors story-atom's ``ingest.excerpts._SPEAKER_TAG``:
# anchored, upper-case and colon-terminated, so ordinary prose cannot match.
_SPEAKER_TAG = re.compile(r"^[A-ZÀ-Þ][A-ZÀ-Þ0-9 .'\-]{0,38}:\s*", re.MULTILINE)
_QUOTED_SPAN = re.compile(r"[“\"]([^“”\"]{1,600})[”\"]")
_QUOTE_CHARS = "“”‘’\"'"
_WHITESPACE = re.compile(r"\s+")


def _spoken_text(resolved: str) -> tuple[str, int]:
    """The words said inside a resolved grid range, and how many voices it holds.

    Excerpt coordinates are line-granular — the second element of ``[line,
    indent]`` is the indent, not a column — so a range always brings back whole
    source lines: the speaker tag, any narration between them, and every other
    voice the range swept up.  Writing that into a balloon letters a character
    name and somebody else's dialogue.

    Story Atom's ``ingest.excerpts.spoken_text`` extracts the speech before it
    fills a line in, so this is the same extraction on the wire's side of the
    boundary.  Without it the story-level ``graph.dialogue[].text`` carried raw
    source lines while the beat and panel lines carried clean speech, and the
    two shapes of the same line never compared equal.

    The voice count rides along because a range holding more than one speaker
    tag is too coarse to attribute — only the line it starts on survives.
    """
    if not resolved.strip():
        return "", 0
    voices = len(_SPEAKER_TAG.findall(resolved))
    quoted = _QUOTED_SPAN.findall(resolved)
    if quoted:
        # The range starts on the line that was pointed at, so the first span is
        # the one it meant; later spans belong to lines it swept up.
        return quoted[0].strip(), voices
    stripped = _SPEAKER_TAG.sub("", resolved).strip()
    return " ".join(stripped.split()), voices


def spoken_key(speaker_id: str, text: str) -> str:
    """One spoken line's identity, stable across the phase that wrote it.

    Two phases can point at the same line and resolve different text because
    they bracket it differently — the scene phase edges the whole source line
    and picks up ``KIRYA:  "I told you…"``, the page phase points at the speech
    alone.  Both are the same line.  Comparing them literally makes them two,
    which is how a correctly-routed piece read as having lost a quarter of its
    dialogue.

    Mirrors story-atom's ``graph.dialogue_coverage.line_key``: strip the tag and
    the surrounding quotes, fold case and whitespace, and nothing inside the
    speech is touched — so a *reworded* line is still a different line.
    """
    body = _SPEAKER_TAG.sub("", text.strip()).strip().strip(_QUOTE_CHARS)
    body = _WHITESPACE.sub(" ", body).strip().strip(_QUOTE_CHARS).strip().lower()
    return f"{speaker_id}|{body}"


def speaker_display_name(source: Any) -> str:
    """The name Story Atom gave a speaker, whichever key it used.

    Not every speaker is a cast node — a harbour guard, a radio, a voice from
    the crowd — and the vendor names all of them. Read as one function so the
    passes that materialize a line and the passes that place it agree on who
    said it even when the graph could not match them to a cast id.
    """
    if not isinstance(source, dict):
        return ""
    for key in ("speaker_name", "speaker", "name"):
        value = str(source.get(key) or "").strip()
        if value:
            return value
    return ""


def dialogue_line_key(speaker_id: str, speaker_name: str, text: str) -> str:
    """One spoken line's identity, including speakers the graph never resolved.

    ``spoken_key`` keys on the cast id, which mirrors story-atom's own
    ``line_key`` and is right for any speaker who is a cast node. A speaker the
    vendor named but the graph could not match leaves that id empty — so two
    different unmatched voices saying the same short line ("Get back!" from a
    guard and from a dockhand) keyed identically, and the second was discarded
    as a repeat of the first. A comic has no pass after the page, so that line
    was simply never spoken in the finished issue.

    Falling back to the name keeps them apart while leaving the resolved case
    byte-identical to ``spoken_key`` — the id still wins whenever there is one,
    so nothing that already compared equal stops doing so.
    """
    if speaker_id:
        return spoken_key(speaker_id, text)
    name = _WHITESPACE.sub(" ", str(speaker_name or "").strip()).strip().casefold()
    return spoken_key(f"name:{name}" if name else "", text)


def _join_traits(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{key}: {item}" for key, item in value.items() if item)
    return str(value or "")


def _str_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items() if item not in (None, "")}


# Story Atom widened `atmosphere` from a prose string to an object of named
# channels, resolved down the world -> scene -> beat -> frame cascade. The old
# free-prose string is now the `life` channel — who else is present, what they
# are doing, and what the place is doing on its own — so `life` leads here.
#
# Every channel is labelled, including `life`. Leading with it unlabelled read
# as one anonymous clause glued to the labelled ones, and `life` is the channel
# that decides whether a shot is populated or empty; the frame prompt has to
# say which part of the line that is.
#
# Order is fixed rather than dict order so the same atmosphere always renders
# the same string — the graph content hash is computed over this text.
#
# Beat overlays spell two channels differently (`light_state`, `mood_shift`)
# because a beat states a *change*; they fold onto the same labels as the
# resolved frame object rather than surfacing as separate clauses.
_ATMOSPHERE_CHANNELS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("life", ("life",)),
    ("mood", ("mood", "mood_shift")),
    ("light", ("light", "light_state")),
    ("weather", ("weather",)),
    ("sound", ("sound",)),
    ("palette", ("palette",)),
    ("tone", ("tone",)),
    ("register", ("register",)),
    ("genre", ("genre",)),
    ("season", ("season",)),
    ("sensory motifs", ("sensory_motifs",)),
    ("tension", ("tension",)),
)

# `time_of_day` is dropped because MW renders it in its own labeled slot
# directly above the atmosphere line (frame_prompt._frame_slice_body), and
# `inherited_from` is cascade bookkeeping — which layer supplied each channel —
# not anything a prompt should carry.
_ATMOSPHERE_SKIP: frozenset[str] = frozenset({"time_of_day", "inherited_from"})


def _atmosphere_clause(value: Any) -> str:
    """Flatten one atmosphere channel to prose, or "" when it says nothing."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        parts = [str(item).strip() for item in value if str(item or "").strip()]
        return ", ".join(parts)
    if isinstance(value, dict):
        # `tension` is {emotional, pace}; keep the sub-keys visible so "pace"
        # is not mistaken for the emotional reading.
        parts = [
            f"{key} {str(item).strip()}"
            for key, item in value.items()
            if str(item or "").strip()
        ]
        return ", ".join(parts)
    return str(value or "").strip()


def _atmosphere_text(value: Any) -> str:
    """Render Story Atom `atmosphere` as the prose slot MW's prompts expect.

    Accepts both shapes: the pre-`e6a6cb2` prose string is returned as-is, so a
    sandbox authored against the older pin still translates, and the current
    channel object renders as ``life: …; mood: …; light: …`` in a fixed order.
    Every channel is labelled, including ``life``.
    """
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, dict):
        return str(value or "").strip()

    clauses: list[str] = []
    for label, keys in _ATMOSPHERE_CHANNELS:
        for key in keys:
            if key in _ATMOSPHERE_SKIP:
                continue
            text = _atmosphere_clause(value.get(key))
            if text:
                clauses.append(f"{label}: {text}")
                break

    # A channel the vendor adds after this pin still reaches the prompt rather
    # than being silently dropped, labelled by its own key.
    known = {key for _, keys in _ATMOSPHERE_CHANNELS for key in keys}
    for key in sorted(value):
        if key in known or key in _ATMOSPHERE_SKIP:
            continue
        text = _atmosphere_clause(value.get(key))
        if text:
            clauses.append(f"{key.replace('_', ' ')}: {text}")
    return "; ".join(clauses)


def _time_of_day(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in _TIME_OF_DAY:
        return raw
    if "dawn" in raw or "morning" in raw:
        return "dawn"
    if "dusk" in raw or "evening" in raw or "sunset" in raw:
        return "dusk"
    if "night" in raw or "midnight" in raw:
        return "night"
    return "day"


def _dialogue_ranges(story: dict[str, Any]) -> list[tuple[str, tuple[int, int] | None, dict[str, Any]]]:
    """Deterministic ``(dialogue_id, line span, raw entry)`` rows in story order.

    Preserves both ``dlg_`` (extracted) and ``dlgx_`` (authored at wave 3.2)
    machine ids — ``_safe_id(..., "dlg_")`` keeps ``dlgx_*`` because they
    already start with the ``dlg_`` prefix characters.
    """
    rows: list[tuple[str, tuple[int, int] | None, dict[str, Any]]] = []
    for index, item in enumerate(story.get("dialogue") or []):
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or item.get("cid") or item.get("dialogue_id") or "").strip()
        if raw_id.startswith(("spk_", "dlgx_", "dlg_")):
            # Keep SA machine ids verbatim (only normalize charset).
            dialogue_id = re.sub(r"[^a-z0-9_]+", "_", raw_id.lower()).strip("_")
        elif raw_id:
            dialogue_id = _safe_id(raw_id, "dlg_")
        else:
            dialogue_id = f"dlg_{index + 1:03d}"
        rows.append((dialogue_id, _line_range(item.get("excerpt")), item))
    return rows


# ---------------------------------------------------------------------------
# Stage 1: world / story / entities / scenes
# ---------------------------------------------------------------------------


def _source_references(sandbox_dir: Path | str) -> list[SourceDocumentRef]:
    """Sources from the sandbox intake manifest.

    Story-atom records one SHA-256 per raw intake file and performs no wire
    normalization, so the normalized hash mirrors the original hash and the
    recorded path is the sandbox-relative intake copy.
    """
    references: list[SourceDocumentRef] = []
    for entry in load_intake_manifest(sandbox_dir).get("files") or []:
        if not isinstance(entry, dict):
            continue
        digest = str(entry.get("sha256") or "").lower()
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            continue
        sandbox_path = str(entry.get("sandbox_path") or entry.get("original_name") or "")
        references.append(
            SourceDocumentRef(
                document_id="source_"
                + hashlib.sha256(sandbox_path.encode("utf-8")).hexdigest()[:16],
                name=str(entry.get("original_name") or Path(sandbox_path).name),
                original_sha256=digest,
                normalized_sha256=digest,
                normalized_path=sandbox_path,
            )
        )
    return references


def _world_node(world: dict[str, Any]) -> WorldNode:
    body = world.get("world") or {}
    principles = [
        WorldPrinciple(
            principle_id=_safe_id(item.get("tag") or f"principle_{index + 1}", "principle_"),
            description=str(item.get("description") or ""),
        )
        for index, item in enumerate(body.get("principles") or [])
        if isinstance(item, dict)
    ]
    species = body.get("species") or {}
    species_records: list[dict[str, Any]] = [
        {"species_id": _safe_id(name, "species_"), "description": str(name)}
        for name in species.get("enum") or []
    ]
    species_records.extend(dict(item) for item in species.get("custom") or [] if isinstance(item, dict))
    return WorldNode(
        era=str(body.get("era") or ""),
        advancements=str(body.get("advancements") or ""),
        description=str(body.get("description") or body.get("visual_register") or ""),
        principles=principles,
        species_records=species_records,
    )


def _event_nodes(story: dict[str, Any]) -> list[EventNode]:
    events: list[EventNode] = []
    for index, item in enumerate(story.get("key_events") or []):
        if not isinstance(item, dict):
            continue
        events.append(
            EventNode(
                event_id=_safe_id(item.get("id") or f"evt_{index + 1}", "evt_"),
                ordinal=index + 1,
                summary=str(item.get("summary") or ""),
            )
        )
    return events


def _story_node(story: dict[str, Any], events: list[EventNode]) -> StoryNode:
    narratives = [
        NarrativeNode(
            narrative_id=_safe_id(item.get("id") or f"nar_{index + 1}", "nar_"),
            # Keep title and body separate so Outline cards can show name as
            # header and description as body (never the nar_* machine id).
            title=str(item.get("title") or item.get("name") or "").strip(),
            description=str(
                item.get("synopsis") or item.get("description") or ""
            ).strip(),
        )
        for index, item in enumerate(story.get("narratives") or [])
        if isinstance(item, dict)
    ]
    return StoryNode(
        synopsis=str(story.get("logline") or ""),
        key_events=[item.event_id for item in events],
        narratives=narratives,
    )


def _age_node_id(age: Any) -> str:
    """Resolve cast_age node id from world (``id``) or enrich (``age_id``) shapes."""
    if not isinstance(age, dict):
        return ""
    raw = age.get("id") if age.get("id") not in (None, "") else age.get("age_id")
    if raw in (None, ""):
        raw = age.get("age_id") or age.get("id")
    text = str(raw or "").strip()
    return text


def _state_display_name(state: Any) -> str:
    """Story Atom canonical state label is ``name``; ``label`` is a legacy alias."""
    if not isinstance(state, dict):
        return ""
    return str(state.get("name") or state.get("label") or "").strip()


def _state_machine_id(state: Any, *, index: int = 0) -> str:
    if not isinstance(state, dict):
        return f"state_{index + 1}"
    raw = state.get("id") or state.get("state_id")
    if raw not in (None, ""):
        return str(raw).strip()
    hint = _state_display_name(state) or f"state_{index + 1}"
    slug = re.sub(r"[^a-z0-9]+", "_", str(hint).lower()).strip("_") or f"state_{index + 1}"
    return slug if str(slug).startswith("state_") else f"state_{slug}"


def _world_age_display(ages: list[Any]) -> str:
    """Human age summary from world ages (label/name + years/approx)."""
    for age in ages:
        if not isinstance(age, dict):
            continue
        label = str(age.get("label") or age.get("name") or "").strip()
        years = age.get("years")
        approx = str(age.get("approx") or "").strip()
        years_text = ""
        if years not in (None, ""):
            years_text = str(years).strip()
        elif approx:
            years_text = approx
        if label and years_text:
            return f"{label} ({years_text})"
        if label:
            return label
        if years_text:
            return years_text
        aid = _age_node_id(age)
        if aid:
            return aid
    return ""


def _merge_cast_age_states(
    world_cast: dict[str, Any],
    enrichment: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Merge Phase 3 enrich states onto world ages (id ↔ age_id).

    Mirrors Story Atom ``apply_cast_enrichment``:
    - Match enrich ages to world-declared ages by id.
    - Drop unmatched enrich ages when world ages exist (typos stay non-canonical).
    - Allow a single enrich-only default age when world ages are empty.
    - Also accept states already nested on world ages (post-coalesce dumps).
    """
    enr = enrichment if isinstance(enrichment, dict) else {}
    enr_by_age: dict[str, dict[str, Any]] = {}
    for age in enr.get("ages") or []:
        if not isinstance(age, dict):
            continue
        aid = _age_node_id(age)
        if aid:
            enr_by_age[aid] = age

    ages_out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for age in world_cast.get("ages") or []:
        if not isinstance(age, dict):
            continue
        aid = _age_node_id(age)
        if not aid:
            continue
        seen.add(aid)
        node = dict(age)
        node["id"] = aid
        match = enr_by_age.get(aid)
        if match is not None:
            node["states"] = list(match.get("states") or node.get("states") or [])
            if match.get("years") is not None and node.get("years") is None:
                node["years"] = match.get("years")
            if (match.get("name") or match.get("label")) and not (
                node.get("label") or node.get("name")
            ):
                node["label"] = match.get("name") or match.get("label")
        else:
            node["states"] = list(node.get("states") or [])
        ages_out.append(node)

    if not seen and enr_by_age:
        # World declared no ages — keep a single enrich default.
        aid, match = next(iter(enr_by_age.items()))
        ages_out.append(
            {
                "id": aid,
                "label": match.get("name") or match.get("label") or aid,
                "years": match.get("years"),
                "states": list(match.get("states") or []),
            }
        )
    return ages_out


def _graph_age_id(cast_id: str, source_age_id: str) -> str:
    """Globally unique age node id (SA age ids repeat across cast)."""
    raw = str(source_age_id or "").strip()
    if not raw:
        raw = "1"
    # Prefer age_<cast>_<source> without double-prefix noise.
    cast_tail = cast_id[5:] if cast_id.startswith("cast_") else cast_id
    age_tail = raw[4:] if raw.startswith("age_") else raw
    return _safe_id(f"age_{cast_tail}_{age_tail}", "age_")


def _cast_and_age_nodes(
    world: dict[str, Any], entities: dict[str, Any]
) -> tuple[list[CastNode], list[CastAgeNode]]:
    """Build cast identity nodes + first-class age nodes (states hang on ages)."""
    enrichment = entities.get("cast") or {}
    cast_nodes: list[CastNode] = []
    age_nodes: list[CastAgeNode] = []
    for item in world.get("cast") or []:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "").strip()
        # Keep SA machine ids for cast_ / crd_ / xtr_ — do not rewrite crd_→cast_crd_.
        if raw_id.startswith(("cast_", "crd_", "xtr_")):
            cast_id = re.sub(r"[^a-z0-9_]+", "_", raw_id.lower()).strip("_")
        else:
            cast_id = _safe_id(raw_id, "cast_")
        enr = enrichment.get(raw_id) if isinstance(enrichment, dict) else None
        if not isinstance(enr, dict) and isinstance(enrichment, dict):
            enr = enrichment.get(cast_id)
        merged_ages = _merge_cast_age_states(item, enr if isinstance(enr, dict) else None)
        age_label = _world_age_display(merged_ages or list(item.get("ages") or []))
        flat_states: list[EntityState] = []
        age_ids: list[str] = []
        phenotype: dict[str, str] = {}
        genotype_raw = item.get("genotype")
        if isinstance(genotype_raw, str) and genotype_raw.strip():
            genotype_map = {"species": genotype_raw.strip()}
        else:
            genotype_map = _str_map(genotype_raw)
        species = str(
            item.get("species")
            or item.get("species_id")
            or genotype_map.get("species")
            or genotype_map.get("species_id")
            or ""
        ).strip()
        # Authored color / phenotype bag from SA — copy only; do not invent.
        if isinstance(item.get("phenotype"), dict) and item.get("phenotype"):
            phenotype = _str_map(item.get("phenotype"))
        seen_keys: set[tuple[str, str]] = set()
        for age_entry in merged_ages:
            source_age_id = _age_node_id(age_entry)
            if not source_age_id:
                continue
            graph_age_id = _graph_age_id(cast_id, source_age_id)
            age_states: list[EntityState] = []
            # Age-level physiology (v1.5 age nodes carry build/face/hair directly).
            age_level_phys = age_entry.get("physiological")
            if not isinstance(age_level_phys, dict):
                age_level_phys = {}
            for pkey in (
                "band",
                "build",
                "height",
                "face",
                "hair",
                "marks",
                "eyes",
                "skin",
                "body",
                "voice",
            ):
                if age_entry.get(pkey) not in (None, "") and pkey not in age_level_phys:
                    age_level_phys[pkey] = age_entry.get(pkey)
            age_phys: dict[str, str] = {
                str(pkey): _join_traits(value)
                for pkey, value in age_level_phys.items()
                if _join_traits(value)
            }
            for index, state in enumerate(age_entry.get("states") or []):
                if not isinstance(state, dict):
                    continue
                state_id = _state_machine_id(state, index=index)
                key = (source_age_id, state_id)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                physiological = state.get("physiological") or {}
                description = "; ".join(
                    f"{pkey}: {_join_traits(value)}"
                    for pkey, value in physiological.items()
                    if _join_traits(value)
                )
                # Wardrobe is a flat channel bag on v1.5 state nodes
                # (headware/top/bottoms/footware/register); the legacy shape
                # nested the same channels under "custom".
                wardrobe_raw = state.get("wardrobe")
                wardrobe_raw = wardrobe_raw if isinstance(wardrobe_raw, dict) else {}
                nested = wardrobe_raw.get("custom")
                wardrobe = _str_map(nested if isinstance(nested, dict) else wardrobe_raw)
                phys_map = {
                    str(pkey): _join_traits(value)
                    for pkey, value in physiological.items()
                    if _join_traits(value)
                }
                if phys_map:
                    age_phys = {**phys_map, **age_phys} if age_phys else phys_map
                if phys_map and not phenotype:
                    phenotype = dict(phys_map)
                # v1.5 carries the wearer's physical condition as prose on the
                # state ("slippers damp through with sweat"), with `cause` for
                # what put them in it. Without this a v1.5 state translated to a
                # label and nothing else.
                if not description:
                    description = str(state.get("condition") or "").strip()
                entity_state = EntityState(
                    state_id=state_id,
                    age_id=source_age_id,
                    label=_state_display_name(state) or state_id,
                    description=description,
                    trigger=str(state.get("cause") or "").strip(),
                    wardrobe=wardrobe,
                )
                age_states.append(entity_state)
                flat_states.append(entity_state)
            if age_phys and not phenotype:
                # Surface age body traits on cast phenotype when no state bag exists.
                phenotype = dict(age_phys)
            years_raw = age_entry.get("years")
            years_text = (
                str(years_raw).strip()
                if years_raw not in (None, "")
                else str(age_entry.get("approx") or "").strip()
            )
            label = str(
                age_entry.get("label")
                or age_entry.get("name")
                or age_entry.get("band")
                or years_text
                or source_age_id
            ).strip()
            age_nodes.append(
                CastAgeNode(
                    age_id=graph_age_id,
                    cast_id=cast_id,
                    source_age_id=source_age_id,
                    label=label,
                    years=years_text,
                    physiological=age_phys,
                    states=age_states,
                )
            )
            age_ids.append(graph_age_id)
        role = str(item.get("role") or genotype_map.get("role") or "").strip()
        # Shell summary: Story Atom station only (who they are in the story).
        station = str(
            item.get("station") or genotype_map.get("station") or item.get("description") or ""
        ).strip()
        description = station
        tier = _cast_tier(
            role=role,
            branch=str(item.get("branch") or genotype_map.get("branch") or ""),
            name=str(item.get("name") or ""),
            explicit=str(item.get("tier") or ""),
        )
        # SA crowd/extra prefixes are authoritative when present.
        if cast_id.startswith("crd_"):
            tier = "crowd"
            if not role:
                role = "crowd"
        elif cast_id.startswith("xtr_"):
            tier = "extra"
            if not role:
                role = "extra"
        # Crowds are group plates — do not invent per-age state trees.
        if tier == "crowd":
            age_nodes = [a for a in age_nodes if a.cast_id != cast_id]
            age_ids = []
            flat_states = []
        cast_nodes.append(
            CastNode(
                cast_id=cast_id,
                name=str(item.get("name") or ""),
                role=role,
                description=description,
                tier=tier,
                species=species,
                age=age_label if tier != "crowd" else "",
                genotype=genotype_map,
                phenotype=phenotype,
                # Compatibility mirror for render/UI that still walk cast.states.
                states=flat_states,
                age_ids=age_ids,
            )
        )
    return cast_nodes, age_nodes


def _cast_tier(*, role: str, branch: str, name: str, explicit: str = "") -> str:
    """Map SA cues onto key | extra | crowd without inventing story meaning."""
    explicit_norm = explicit.strip().lower()
    if explicit_norm in {"key", "extra", "crowd"}:
        return explicit_norm
    blob = " ".join(
        part.strip().lower() for part in (role, branch, name) if part and str(part).strip()
    )
    if any(
        token in blob
        for token in (
            "crowd",
            "group",
            "mob",
            "throng",
            "onlookers",
            "bystanders",
            "ensemble plate",
        )
    ):
        return "crowd"
    if any(
        token in blob
        for token in (
            "extra",
            "walk-on",
            "walk on",
            "background",
            "bit part",
            "day player",
        )
    ):
        return "extra"
    if branch.strip().lower() in {"group", "crowd", "mass"}:
        return "crowd"
    return "key"


def _format_zone_blob(zone: Any, *, label: str) -> str:
    """Serialize SA hierarchical interior/exterior for LocationNode.description."""
    if zone is None:
        return ""
    if isinstance(zone, str):
        return f"{label}: {zone.strip()}" if zone.strip() else ""
    if not isinstance(zone, dict):
        return ""
    lines: list[str] = [f"{label}:"]
    raw_subs = zone.get("sub_locations")
    if raw_subs is None:
        raw_subs = zone.get("sub_location")
    if isinstance(raw_subs, dict):
        raw_subs = [raw_subs]
    for sub in raw_subs or []:
        if not isinstance(sub, dict):
            continue
        name = str(sub.get("name") or sub.get("id") or "sub").strip()
        lines.append(f"  - {name}")
        for view_key in (
            "northwest_view",
            "north_view",
            "northeast_view",
            "southeast_view",
            "south_view",
            "southwest_view",
            # Legacy cardinals (normalized upstream into six-dir when present).
            "west_view",
            "east_view",
        ):
            text = str(sub.get(view_key) or "").strip()
            if text:
                lines.append(f"    {view_key}: {text}")
    # Allow plain description string under zone.
    if str(zone.get("description") or "").strip():
        lines.append(str(zone.get("description")).strip())
    return "\n".join(lines) if len(lines) > 1 else ""


def _scale_to_spatial(detail: dict[str, Any], item: dict[str, Any]) -> LocationSpatialSpec:
    """Map SA scale enum/custom onto graph-v5 LocationSpatialSpec.size."""
    scale = detail.get("scale") if isinstance(detail.get("scale"), dict) else item.get("scale")
    size = ""
    if isinstance(scale, dict):
        enum_val = str(scale.get("enum") or "").strip()
        custom = scale.get("custom") if isinstance(scale.get("custom"), dict) else {}
        if enum_val:
            size = enum_val
        elif custom:
            size = str(custom.get("name") or custom.get("description") or "").strip()
    elif isinstance(scale, str):
        size = scale.strip()
    return LocationSpatialSpec(size=size) if size else LocationSpatialSpec()


def _sa_direction_view_id(kind: str, key: Any) -> str:
    """SA frame tokens are ``rad_240`` / ``orb_000`` — keep that id shape."""
    prefix = "rad_" if kind == "radial" else "orb_" if kind == "orbital" else f"{kind}_"
    token = str(key).strip()
    if token.isdigit():
        return f"{prefix}{int(token):03d}"
    if token.startswith(("rad_", "orb_")):
        return token
    return f"{prefix}{token}"


def _camera_views_from_sa_direction_bags(
    *,
    location_id: str,
    item: dict[str, Any],
    view_class: str = "environment",
) -> list[LocationCameraView]:
    """Map SA radial/orbital prose bags → LocationCameraView rows (direct).

    No SpatialLang rebuild — view_id is the SA token frames already cite.
    """
    views: list[LocationCameraView] = []
    seen: set[str] = set()
    for kind in ("radial", "orbital"):
        bag = item.get(kind)
        if not isinstance(bag, dict):
            continue
        for key, prose in bag.items():
            label = str(prose or "").strip()
            if not label:
                continue
            view_id = _sa_direction_view_id(kind, key)
            if view_id in seen:
                continue
            seen.add(view_id)
            views.append(
                LocationCameraView(
                    view_id=view_id,
                    location_id=location_id,
                    view_class=(
                        view_class
                        if view_class in {"interior", "exterior", "environment"}
                        else "environment"
                    ),
                    role=kind,
                    # Pose is unknown until spatial solve; keep a neutral stub so
                    # the SA label/token can still address the view.
                    camera=CameraPose(eye=(0.0, 1.6, 0.0), target=(0.0, 1.6, -1.0)),
                    label=label,
                )
            )
    return views


def _zone_sub_rows(zone: Any) -> list[dict[str, Any]]:
    """Every sub-location row in an SA interior/exterior zone, whatever its shape.

    Story Atom writes this zone in more than one shape and the reader only
    accepted one of them — a dict wrapping ``sub_locations``. A zone that
    arrived as a bare list of subs, or as a single sub, or as prose returned
    nothing and the whole interior (or exterior) of that location vanished with
    no warning: no sublocation nodes, no grids, no tour.

    Accepted, in order: {"sub_locations": [...]} / {"sub_location": {...}} /
    a bare list of subs / a single sub dict / a string, which becomes one
    unnamed zone row so the zone at least exists.
    """
    if zone in (None, "", {}, []):
        return []
    if isinstance(zone, str):
        text = zone.strip()
        return [{"name": text, "description": text}] if text else []
    if isinstance(zone, list):
        rows = zone
    elif isinstance(zone, dict):
        raw_subs = zone.get("sub_locations")
        if raw_subs is None:
            raw_subs = zone.get("sub_location")
        if raw_subs is None:
            # A dict that IS the sub, rather than a wrapper around subs.
            rows = [zone] if (zone.get("id") or zone.get("name")) else []
        elif isinstance(raw_subs, dict):
            rows = [raw_subs]
        elif isinstance(raw_subs, list):
            rows = raw_subs
        else:
            rows = []
    else:
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if isinstance(row, dict):
            out.append(row)
        elif isinstance(row, str) and row.strip():
            out.append({"name": row.strip()})
    return out


def _sublocations_from_zone(
    *,
    parent_id: str,
    zone: Any,
    zone_kind: str,
    seen: set[str],
) -> list[SubLocationNode]:
    rows = _zone_sub_rows(zone)
    if zone not in (None, "", {}, []) and not rows:
        LOGGER.warning(
            "storyatom_translate_zone_dropped parent=%s kind=%s shape=%s",
            parent_id,
            zone_kind,
            type(zone).__name__,
        )
    out: list[SubLocationNode] = []
    for index, sub in enumerate(rows, start=1):
        raw_sub = str(sub.get("id") or sub.get("name") or "").strip()
        if not raw_sub:
            # An unnamed sub is still a real space the location has. Naming it
            # by position keeps it (and its camera views) instead of dropping
            # the room because the vendor left the label blank.
            raw_sub = f"{zone_kind or 'zone'}_{index}"
            LOGGER.warning(
                "storyatom_translate_unnamed_sublocation parent=%s kind=%s index=%d",
                parent_id,
                zone_kind,
                index,
            )
        # Prefer SA id; fall back to stable slug under parent.
        sub_id = _safe_id(raw_sub if raw_sub.startswith("subloc") else f"subloc_{raw_sub}", "subloc_")
        serial = 2
        base = sub_id
        while sub_id in seen:
            sub_id = f"{base}_{serial}"
            serial += 1
        seen.add(sub_id)
        base_desc = str(sub.get("description") or "").strip()
        # Keep description clean; direction prose lives on camera_views.
        if zone_kind and base_desc:
            desc = f"[{zone_kind}] {base_desc}".strip()
        elif zone_kind:
            desc = f"[{zone_kind}]"
        else:
            desc = base_desc
        space = zone_kind if zone_kind in {"interior", "exterior"} else ""
        camera_views = _camera_views_from_sa_direction_bags(
            location_id=sub_id,
            item=sub,
            view_class=space or "environment",
        )
        out.append(
            SubLocationNode(
                location_id=sub_id,
                parent_location_id=parent_id,
                name=str(sub.get("name") or raw_sub),
                description=desc,
                space_kind=space,
                camera_views=camera_views,
            )
        )
    return out


def _location_nodes(
    world: dict[str, Any], entities: dict[str, Any]
) -> tuple[list[LocationNode], list[SubLocationNode]]:
    """Build graph locations + hierarchical SA sublocations (interior/exterior)."""
    enrichment = entities.get("locations") or {}
    nodes: list[LocationNode] = []
    sublocations: list[SubLocationNode] = []
    seen_sub: set[str] = set()
    for item in world.get("locations") or []:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "")
        detail = enrichment.get(raw_id) or {}
        if not isinstance(detail, dict):
            detail = {}
        parent_id = _safe_id(raw_id, "loc_")
        # Main location description only. Interior/exterior sublocation tour
        # text lives on SubLocationNode rows (and grids), never folded into
        # the location card description pane.
        main_description = str(
            detail.get("description") or item.get("description") or ""
        ).strip()
        notes = str(detail.get("notes") or "").strip()
        if notes and notes not in main_description:
            main_description = "\n".join(
                part for part in (main_description, notes) if part
            ).strip()
        exterior = detail.get("exterior")
        if exterior is None:
            exterior = item.get("exterior")
        interior = detail.get("interior")
        if interior is None:
            interior = item.get("interior")
        loc_camera_views = _camera_views_from_sa_direction_bags(
            location_id=parent_id,
            item=item if isinstance(item, dict) else {},
            view_class="environment",
        )
        # Also pull radial/orbital from enrichment detail when present.
        if isinstance(detail, dict):
            for kind in ("radial", "orbital"):
                if kind not in item and detail.get(kind) not in (None, "", {}):
                    bag = {kind: detail.get(kind)}
                    loc_camera_views.extend(
                        _camera_views_from_sa_direction_bags(
                            location_id=parent_id,
                            item=bag,
                            view_class="environment",
                        )
                    )
        nodes.append(
            LocationNode(
                location_id=parent_id,
                name=str(item.get("name") or ""),
                description=main_description,
                classification="named",
                spatial=_scale_to_spatial(detail, item),
                camera_views=loc_camera_views,
            )
        )
        sublocations.extend(
            _sublocations_from_zone(
                parent_id=parent_id, zone=exterior, zone_kind="exterior", seen=seen_sub
            )
        )
        sublocations.extend(
            _sublocations_from_zone(
                parent_id=parent_id, zone=interior, zone_kind="interior", seen=seen_sub
            )
        )
    return nodes, sublocations


def _assign_frames_to_beats(
    *,
    by_scene: dict[str, Any],
    scene_order: dict[str, int],
    raw_frames: list[dict[str, Any]],
) -> dict[tuple[str, int], list[dict[str, Any]]]:
    """Place EVERY authored frame on a beat, keyed ``(raw_scene_id, position)``.

    Story Atom frames name their parents in several ways and the translator
    matched on four of them: scene+beat, scene-only, beat-only, and page. A
    frame that matched none was dropped on the floor — no node, no card in the
    Frames tab, no error. A sandbox whose frames name a parent this list does
    not recognise (or name none at all) translated to a graph with zero frames
    while the outline underneath it was complete.

    Matching is unchanged and still preferred; what changes is the tail. Every
    unmatched frame is now placed:

    1. on the beat its ``parent_beat_id`` names, in whichever scene holds it;
    2. else on the first beat of the scene its ``parent_scene_id`` names;
    3. else on the first beat of the piece.

    A frame placed by (2) or (3) is in the wrong beat until the vendor names
    its parent properly — and it is IN the project, renderable and visible,
    which is the whole point. Each fallback is logged with the frame id.

    ``position`` is the beat's index inside its scene's ordered beat list, so
    the key survives Story Atom reusing ``beat_1`` across scenes.
    """
    ordered_beats: list[tuple[str, int, dict[str, Any]]] = []
    for raw_scene_id in sorted(
        by_scene, key=lambda key: scene_order.get(_safe_id(key, "scene_"), 10**6)
    ):
        if _safe_id(raw_scene_id, "scene_") not in scene_order:
            continue
        doc = by_scene.get(raw_scene_id) or {}
        raw_beats = [item for item in doc.get("beats") or [] if isinstance(item, dict)]
        ordered = sorted(
            enumerate(raw_beats),
            key=lambda pair: (int(pair[1].get("order") or (pair[0] + 1)), pair[0]),
        )
        for position, (_, item) in enumerate(ordered):
            ordered_beats.append((raw_scene_id, position, item))

    assigned: dict[tuple[str, int], list[dict[str, Any]]] = {}
    if not ordered_beats:
        if raw_frames:
            LOGGER.warning(
                "storyatom_translate_frames_unplaceable count=%d reason=no_beats",
                len(raw_frames),
            )
        return assigned

    claimed: set[int] = set()
    for raw_scene_id, position, item in ordered_beats:
        # Mirror the main loop's default id exactly, so a frame naming the
        # synthesized "beat_<order>" still matches the beat it means.
        raw_beat_id = str(item.get("id") or f"beat_{int(item.get('order') or (position + 1))}")
        beat_layout = item.get("layout") if isinstance(item.get("layout"), dict) else {}
        beat_page_num = beat_layout.get("page")
        bucket = assigned.setdefault((raw_scene_id, position), [])
        for index, frame in enumerate(raw_frames):
            if index in claimed:
                continue
            f_scene = str(frame.get("parent_scene_id") or "")
            f_beat = str(frame.get("parent_beat_id") or "")
            f_page = str(frame.get("parent_page_id") or "")
            f_layout = frame.get("layout") if isinstance(frame.get("layout"), dict) else {}
            f_page_num = f_layout.get("page")
            # Prefer scene+beat. Beat-only match is only safe when the frame
            # has no scene (SA beat ids are often reused per scene, e.g.
            # beat_1 on scene_1 and scene_2). Page matches are comic-only.
            matched = False
            if f_scene and f_scene == raw_scene_id and f_beat == raw_beat_id:
                matched = True
            elif f_scene and f_scene == raw_scene_id and not f_beat:
                matched = True
            elif f_beat and f_beat == raw_beat_id and not f_scene:
                matched = True
            elif (
                beat_page_num is not None
                and f_page_num is not None
                and int(beat_page_num) == int(f_page_num)
            ):
                matched = True
            elif f_page and beat_page_num is not None:
                # panel_page_0003_* vs layout.page=3
                try:
                    matched = (
                        f_page.endswith(f"_{int(beat_page_num):04d}")
                        or f_page.endswith(f"_{int(beat_page_num):03d}")
                        or f_page == f"page_{int(beat_page_num):03d}"
                        or f_page == f"page_{int(beat_page_num):04d}"
                    )
                except (TypeError, ValueError):
                    matched = False
            if matched:
                bucket.append(frame)
                claimed.add(index)

    # The tail: everything the rules above did not claim.
    beat_key_by_raw_beat: dict[str, tuple[str, int]] = {}
    first_key_by_scene: dict[str, tuple[str, int]] = {}
    for raw_scene_id, position, item in ordered_beats:
        # Mirror the main loop's default id exactly, so a frame naming the
        # synthesized "beat_<order>" still matches the beat it means.
        raw_beat_id = str(item.get("id") or f"beat_{int(item.get('order') or (position + 1))}")
        beat_key_by_raw_beat.setdefault(raw_beat_id, (raw_scene_id, position))
        first_key_by_scene.setdefault(raw_scene_id, (raw_scene_id, position))
    fallback_key = (ordered_beats[0][0], ordered_beats[0][1])

    adopted = 0
    for index, frame in enumerate(raw_frames):
        if index in claimed:
            continue
        frame_id = str(frame.get("id") or f"frame_{index + 1}")
        f_beat = str(frame.get("parent_beat_id") or "")
        f_scene = str(frame.get("parent_scene_id") or "")
        key = (
            beat_key_by_raw_beat.get(f_beat)
            or first_key_by_scene.get(f_scene)
            or fallback_key
        )
        how = (
            "parent_beat"
            if f_beat in beat_key_by_raw_beat
            else "scene_first_beat"
            if f_scene in first_key_by_scene
            else "first_beat"
        )
        assigned.setdefault(key, []).append(frame)
        claimed.add(index)
        adopted += 1
        LOGGER.warning(
            "storyatom_translate_frame_adopted frame=%s parent_scene=%s parent_beat=%s "
            "placed_on=%s via=%s",
            frame_id,
            f_scene or "-",
            f_beat or "-",
            f"{key[0]}#{key[1]}",
            how,
        )
    if adopted:
        LOGGER.warning(
            "storyatom_translate_frames_adopted count=%d of=%d",
            adopted,
            len(raw_frames),
        )
    return assigned


def _event_space_sublocation(event: dict[str, Any]) -> str:
    """Prefer exterior or interior sub_location id on a beat event (SA tip)."""
    for key in ("exterior", "interior"):
        zone = event.get(key)
        if not isinstance(zone, dict):
            continue
        sub = zone.get("sub_location") or zone.get("sub_locations")
        if isinstance(sub, dict):
            raw = str(sub.get("id") or sub.get("name") or "").strip()
            if raw:
                return _safe_id(raw if raw.startswith("subloc") else f"subloc_{raw}", "subloc_")
        if isinstance(sub, list) and sub and isinstance(sub[0], dict):
            raw = str(sub[0].get("id") or sub[0].get("name") or "").strip()
            if raw:
                return _safe_id(raw if raw.startswith("subloc") else f"subloc_{raw}", "subloc_")
    return ""


def _entity_cast_ids(entities: dict[str, Any], cast_ids: set[str]) -> list[str]:
    """Accept cast list, cast_age_state list, or nested present bags."""
    out: list[str] = []
    raw_list: list[Any] = []
    if isinstance(entities.get("cast_age_state"), list):
        raw_list = list(entities.get("cast_age_state") or [])
    elif isinstance(entities.get("cast"), list):
        raw_list = list(entities.get("cast") or [])
    elif isinstance(entities.get("present"), dict):
        raw_list = list((entities.get("present") or {}).get("cast_age_state") or [])
    for raw in raw_list:
        if isinstance(raw, dict):
            cid = _safe_id(raw.get("cast_id") or raw.get("id"), "cast_")
        else:
            cid = _safe_id(raw, "cast_")
        if cid in cast_ids and cid not in out:
            out.append(cid)
    return out


def _entity_prop_ids(entities: dict[str, Any], prop_ids: set[str]) -> list[str]:
    out: list[str] = []
    raw_list: list[Any] = []
    if isinstance(entities.get("prop_state"), list):
        raw_list = list(entities.get("prop_state") or [])
    elif isinstance(entities.get("props"), list):
        raw_list = list(entities.get("props") or [])
    elif isinstance(entities.get("present"), dict):
        raw_list = list((entities.get("present") or {}).get("prop_state") or [])
    for raw in raw_list:
        if isinstance(raw, dict):
            pid = _safe_id(raw.get("prop_id") or raw.get("id"), "prop_")
        else:
            pid = _safe_id(raw, "prop_")
        if pid in prop_ids and pid not in out:
            out.append(pid)
    return out


def _entity_main_location_ids(entities: dict[str, Any], location_ids: set[str]) -> list[str]:
    """Prefer SA ``main_locations``; fall back to ``locations``."""
    out: list[str] = []
    raw_list: list[Any] = []
    if isinstance(entities.get("main_locations"), list):
        raw_list = list(entities.get("main_locations") or [])
    elif isinstance(entities.get("locations"), list):
        raw_list = list(entities.get("locations") or [])
    elif entities.get("location"):
        raw_list = [entities.get("location")]
    for raw in raw_list:
        if isinstance(raw, dict):
            lid = _safe_id(raw.get("location_id") or raw.get("id") or raw.get("main_location_id"), "loc_")
        else:
            lid = _safe_id(raw, "loc_")
        if lid in location_ids and lid not in out:
            out.append(lid)
    return out


def _prop_nodes(world: dict[str, Any], entities: dict[str, Any]) -> list[PropNode]:
    enrichment = entities.get("props") or {}
    nodes: list[PropNode] = []
    for item in world.get("props") or []:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "")
        detail = enrichment.get(raw_id) or {}
        appearance_bag = item.get("appearance")
        raw_states = (
            detail.get("states")
            # v1.5 projects the prop's modes onto the prop itself.
            or item.get("states")
            or (appearance_bag if isinstance(appearance_bag, dict) else {}).get("states")
            or []
        )
        states = [
            EntityState(
                state_id=_state_machine_id(state, index=index),
                label=_state_display_name(state) or _state_machine_id(state, index=index),
                description=str(state.get("appearance") or ""),
                trigger=str(state.get("operation") or state.get("cause") or ""),
            )
            for index, state in enumerate(raw_states)
            if isinstance(state, dict)
        ]
        nodes.append(
            PropNode(
                prop_id=_safe_id(raw_id, "prop_"),
                name=str(item.get("name") or ""),
                appearance=states[0].description if states else "",
                function=str(detail.get("notes") or item.get("function") or ""),
                states=states,
            )
        )
    return nodes


def _dialogue_lines(
    story: dict[str, Any],
    grid: dict[int, str],
    cast_ids: set[str],
) -> list[DialogueLine]:
    lines: list[DialogueLine] = []
    for dialogue_id, span, item in _dialogue_ranges(story):
        raw_speaker = str(
            item.get("cast_id") or item.get("speaker_id") or item.get("speaker") or ""
        ).strip()
        speaker = ""
        if raw_speaker.startswith("cast_"):
            speaker = _safe_id(raw_speaker, "cast_")
        elif raw_speaker:
            # Display name only — leave speaker_id empty, keep speaker_name.
            speaker = ""
        # The line the agent authored wins over the range it points at: story-atom
        # resolves an excerpt-only entry before it writes the doc, and a line
        # written out in full under creative freedom has no range to resolve.
        text = str(item.get("line") or item.get("text") or "").strip()
        if not text:
            # Whole grid lines come back with the speaker tag and whatever else
            # the range swept up — extract the speech rather than lettering that.
            text, _ = _spoken_text(_grid_text(grid, span))
        lines.append(
            DialogueLine(
                dialogue_id=dialogue_id,
                speaker_id=speaker if speaker in cast_ids else "",
                # Kept even when the id resolved: a story-level line whose
                # cast_id later stops matching still knows who said it.
                speaker_name=speaker_display_name(item)
                or (raw_speaker if not raw_speaker.startswith("cast_") else ""),
                text=text,
                delivery=str(item.get("note") or item.get("delivery") or ""),
            )
        )
    return lines


def _speaker_blocked_lines(
    blocks: Any,
    *,
    beat_id: str,
    cast_ids: set[str],
    existing_ids: set[str],
    cast_by_name: dict[str, str] | None = None,
    seen_bodies: set[str] | None = None,
    grid: dict[int, str] | None = None,
    index: dict[str, str] | None = None,
) -> list[DialogueLine]:
    """Materialize Story Atom speaker-blocked ``dialogue_block`` rows.

    Northstar Stage 3 / SA tip require full spoken lines per speaker on beats
    (not only story-level excerpt dialogue). Accepts list of dicts or legacy
    ``"NAME: line"`` strings.

    ``cast_by_name`` resolves a speaker the vendor identified by name rather
    than id. Story Atom always writes ``speaker_name`` and only sometimes
    writes a ``speaker_id`` that matches a cast node, so without the name pass
    those lines reached the UI with a blank speaker and rendered as "**:**
    line" in the script.

    ``seen_bodies`` is shared across one beat's event-level and beat-level
    blocks: Story Atom rolls the same spoken line up to the beat when its
    events already carry it, and materializing both produced two records with
    different ids for one line. That duplication is why the display layers
    deduped by speaker+text — which in turn silently dropped a line a
    character legitimately says twice. Collapsing here lets those layers key
    on the id alone.

    ``grid`` resolves a line given as coordinates alone. Under story-atom's
    dialogue contract a supplied line is *pointed at* rather than retyped —
    ``{"speaker_id": …, "excerpt": {"in": [12, 0], "out": [12, 48]}}`` with no
    ``line`` at all — because coordinates cannot drift the way a retyped clause
    can. Story Atom fills the text in before it writes the doc, so this is the
    fallback for the case where that resolution did not happen: a sandbox
    written before the contract, or a pointer resolved against a grid the phase
    did not have. Without it those entries fail the ``if not text: continue``
    below and the line is dropped silently, which is exactly the loss the
    contract exists to prevent.

    ``index`` collects ``spoken key -> dialogue_id`` for everything this call
    materializes, so the panel that speaks a line can point at the same record
    the beat carries instead of minting a second one for the same words.
    """
    if not isinstance(blocks, list):
        return []
    cast_by_name = cast_by_name or {}
    out: list[DialogueLine] = []
    for position, raw in enumerate(blocks):
        speaker = ""
        # The vendor's display name, kept whether or not it resolves to a cast
        # node. It is the only attribution an unmatched speaker has, and every
        # surface downstream — page prompt, script tab — had nothing but a
        # blank id to work from without it.
        speaker_name = ""
        text = ""
        delivery = ""
        if isinstance(raw, str):
            text = raw.strip()
            if ":" in text:
                head, tail = text.split(":", 1)
                name = head.strip()
                speaker_guess = _safe_id(name, "cast_")
                if speaker_guess in cast_ids:
                    speaker = speaker_guess
                    text = tail.strip()
                elif name.casefold() in cast_by_name:
                    speaker = cast_by_name[name.casefold()]
                    text = tail.strip()
                # A legacy "NAME: line" string names its speaker in the head
                # even when the cast has no such member; keep that name and
                # the speech apart either way.
                if _SPEAKER_TAG.match(f"{name}:") or speaker:
                    speaker_name = name
                    text = tail.strip()
        elif isinstance(raw, dict):
            speaker_name = speaker_display_name(raw)
            text = str(raw.get("line") or raw.get("text") or "").strip()
            if not text and grid:
                # Coordinates without text: resolve the words rather than lose
                # the line. See the ``grid`` note in the docstring.
                text, _ = _spoken_text(
                    _grid_text(
                        grid,
                        _line_range(raw.get("excerpt") or raw.get("source_excerpt")),
                    )
                )
            delivery = str(raw.get("direction") or raw.get("note") or "").strip()
            for key in ("speaker_id", "cast_id", "speaker"):
                if raw.get(key):
                    candidate = _safe_id(raw.get(key), "cast_")
                    if candidate in cast_ids:
                        speaker = candidate
                        break
            cas = raw.get("cast_age_state")
            if not speaker and isinstance(cas, dict) and cas.get("cast_id"):
                candidate = _safe_id(cas.get("cast_id"), "cast_")
                if candidate in cast_ids:
                    speaker = candidate
            if not speaker:
                # Name-only speaker: match the vendor's display name against
                # the cast rather than dropping the attribution.
                for key in ("speaker_name", "speaker", "name"):
                    name = str(raw.get(key) or "").strip().casefold()
                    if name and name in cast_by_name:
                        speaker = cast_by_name[name]
                        break
        else:
            continue
        if not text:
            continue
        # Normalized rather than a plain casefold: the same line reaches this
        # function bracketed two ways (the scene phase keeps the speaker tag and
        # the quotes, the panel points at the speech alone), and comparing those
        # literally makes one line into two.
        #
        # Keyed on the name when there is no cast id, or the collapse below
        # cannot tell one unmatched voice from another and eats the second of
        # two characters who say the same short line.
        body_key = dialogue_line_key(speaker, speaker_name, text)
        if seen_bodies is not None:
            if body_key in seen_bodies:
                continue
            seen_bodies.add(body_key)
        dialogue_id = f"dlg_{beat_id}_{position + 1:03d}"
        serial = 2
        while dialogue_id in existing_ids:
            dialogue_id = f"dlg_{beat_id}_{position + 1:03d}_{serial}"
            serial += 1
        existing_ids.add(dialogue_id)
        if index is not None:
            index.setdefault(body_key, dialogue_id)
        out.append(
            DialogueLine(
                dialogue_id=dialogue_id,
                speaker_id=speaker,
                speaker_name=speaker_name,
                text=text,
                delivery=delivery,
            )
        )
    return out


def _panel_dialogue(
    container: Any,
    *,
    cast_ids: set[str],
    cast_by_name: dict[str, str],
    grid: dict[int, str] | None,
    index: dict[str, str],
    dialogue_by_id: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """One panel's or shot's lettering, resolved onto the beat's dialogue ids.

    Story Atom's page projection writes the same ``dialogue_block`` rows onto
    the event, onto the frame, and rolled up onto the beat, so the words are
    already materialized by the time this runs — what is missing downstream is
    *which panel says them*. That binding is the whole point of the phase: a
    line placed on the container above its moment is not slightly wrong, it is
    unplaceable, and the renderer has to guess which panel speaks it.

    Comic **panels** (wave 5) author speech as structured id refs::

        "dialogue": [{"id": "dlg_0042", "lettering": "balloon"}]

    Those must resolve the same way film frames' ``dialogue_block`` rows do —
    panel placement + lettering style on the page map — with text filled from
    the graph dialogue table (or grid) rather than re-minted.

    So this resolves rather than materializes. Rows are matched into ``index``
    by the same normalized key the beat pass wrote, and a row that matches
    nothing is reported by returning no ``dialogue_id`` for it — that is a line
    the panel holds and the beat does not, which is a story-atom-side loss the
    wire should surface rather than paper over with a second record.
    """
    if not isinstance(container, dict):
        return []
    rows: list[dict[str, Any]] = []
    dialogue_by_id = dialogue_by_id or {}

    def _append_row(
        *,
        dialogue_id: str,
        speaker: str,
        speaker_name: str,
        text: str,
        style: str,
    ) -> None:
        if not text and not dialogue_id:
            return
        # Prefer content-key match into the beat index when text is known.
        resolved_id = dialogue_id
        if text:
            keyed = index.get(dialogue_line_key(speaker, speaker_name, text), "")
            if keyed:
                resolved_id = keyed
        rows.append(
            {
                "dialogue_id": resolved_id,
                "speaker": speaker,
                "speaker_name": speaker_name,
                "line": text,
                # The lettering decision, not a stylistic note: `caption`,
                # `off-panel` and `thought` say the speaker is not talking in
                # this panel, and a page drawn without them puts a tail on a
                # mouth that is not there.
                "style": style.strip().lower() or "balloon",
            }
        )

    # --- Film / event shape: dialogue_block with line text -------------------
    for raw in container.get("dialogue_block") or []:
        if not isinstance(raw, dict):
            continue
        text = str(raw.get("line") or raw.get("text") or "").strip()
        if not text and grid:
            text, _ = _spoken_text(
                _grid_text(
                    grid, _line_range(raw.get("excerpt") or raw.get("source_excerpt"))
                )
            )
        if not text:
            continue
        speaker = ""
        for key in ("speaker_id", "cast_id", "speaker"):
            if raw.get(key):
                candidate = _safe_id(raw.get(key), "cast_")
                if candidate in cast_ids:
                    speaker = candidate
                    break
        cas = raw.get("cast_age_state")
        if not speaker and isinstance(cas, dict) and cas.get("cast_id"):
            candidate = _safe_id(cas.get("cast_id"), "cast_")
            if candidate in cast_ids:
                speaker = candidate
        if not speaker:
            for key in ("speaker_name", "speaker", "name"):
                name = str(raw.get(key) or "").strip().casefold()
                if name and name in cast_by_name:
                    speaker = cast_by_name[name]
                    break
        # Same key the beat pass wrote, name fallback included — a panel row
        # whose speaker never resolved must still find the record the beat
        # minted for it, or the page loses the binding that lets the renderer
        # letter it in the right balloon.
        speaker_name = speaker_display_name(raw)
        style = str(
            raw.get("style") or raw.get("lettering") or ""
        ).strip().lower() or "balloon"
        _append_row(
            dialogue_id=str(raw.get("dialogue_id") or raw.get("id") or "").strip(),
            speaker=speaker,
            speaker_name=speaker_name,
            text=text,
            style=style,
        )

    # --- Comic panel shape: dialogue: [{id, lettering}] ----------------------
    for raw in container.get("dialogue") or []:
        dialogue_id = ""
        lettering = "balloon"
        if isinstance(raw, str) and raw.strip().startswith(("spk_", "dlgx_", "dlg_")):
            dialogue_id = raw.strip()
        elif isinstance(raw, dict):
            dialogue_id = str(raw.get("id") or raw.get("dialogue_id") or "").strip()
            lettering = str(
                raw.get("lettering") or raw.get("style") or "balloon"
            ).strip() or "balloon"
        else:
            continue
        if not dialogue_id.startswith(("spk_", "dlgx_", "dlg_")):
            continue
        # Skip if dialogue_block already claimed this id (avoid double balloons).
        if any(r.get("dialogue_id") == dialogue_id for r in rows):
            continue
        record = dialogue_by_id.get(dialogue_id)
        text = ""
        speaker = ""
        speaker_name = ""
        if record is not None:
            text = str(getattr(record, "text", None) or "").strip()
            if not text and isinstance(record, dict):
                text = str(record.get("text") or record.get("line") or "").strip()
            speaker = str(
                getattr(record, "speaker_id", None)
                or (record.get("speaker_id") if isinstance(record, dict) else "")
                or ""
            ).strip()
            speaker_name = str(
                getattr(record, "speaker_name", None)
                or (record.get("speaker_name") if isinstance(record, dict) else "")
                or ""
            ).strip()
        # Only place a panel balloon when we can resolve the spoken line (or the
        # id already exists on the graph). Unresolved dlgx_ ids must not land on
        # FrameNode.dialogue_ids — graph validation refuses unknown dialogue refs.
        if not text and dialogue_id not in dialogue_by_id:
            continue
        _append_row(
            dialogue_id=dialogue_id,
            speaker=speaker,
            speaker_name=speaker_name,
            text=text,
            style=lettering,
        )

    return rows


def _scene_nodes(
    scenes: list[dict[str, Any]],
    story: dict[str, Any],
    events: list[EventNode],
    *,
    cast_ids: set[str],
    location_ids: set[str],
    prop_ids: set[str],
    dialogue_ids: set[str],
    narrative_ids: set[str],
    sublocation_ids: set[str] | None = None,
) -> list[SceneNode]:
    event_spans = [
        (
            _safe_id(item.get("id") or f"evt_{index + 1}", "evt_"),
            _line_range(item.get("source_excerpt")),
        )
        for index, item in enumerate(story.get("key_events") or [])
        if isinstance(item, dict)
    ]
    dialogue_spans = [(dialogue_id, span) for dialogue_id, span, _ in _dialogue_ranges(story)]
    known_events = {item.event_id for item in events}

    nodes: list[SceneNode] = []
    ordered = sorted(
        enumerate(scenes),
        key=lambda pair: (int(pair[1].get("number") or (pair[0] + 1)), pair[0]),
    )
    for position, (_, item) in enumerate(ordered):
        scene_id = _safe_id(item.get("id") or f"scene_{position + 1}", "scene_")
        excerpts = item.get("excerpts") or {}
        scene_span = _line_range(excerpts.get("scene"))
        entities = item.get("entities") if isinstance(item.get("entities"), dict) else {}
        # Explicit cast/location lists from v1.5 projection (no span needed).
        if item.get("cast_present") and not entities.get("cast"):
            entities = {**entities, "cast": list(item.get("cast_present") or [])}
        if item.get("location") and not (
            entities.get("locations") or entities.get("main_locations") or entities.get("location")
        ):
            entities = {**entities, "location": item.get("location")}
        narratives = [
            _safe_id(value, "nar_")
            for value in (
                item.get("narrative_edges")
                or item.get("narratives")
                or []
            )
        ]
        # Prefer SA-authored event id lists; fall back to excerpt span overlap.
        explicit_events: list[str] = []
        for raw in item.get("events") or []:
            eid = _safe_id(raw, "evt_")
            if eid in known_events and eid not in explicit_events:
                explicit_events.append(eid)
        span_events = [
            event_id
            for event_id, span in event_spans
            if event_id in known_events and _overlaps(span, scene_span)
        ]
        scene_event_ids = explicit_events or span_events
        nodes.append(
            SceneNode(
                scene_id=scene_id,
                ordinal=position + 1,
                number=int(item.get("number") or (position + 1)),
                title=str(item.get("title") or ""),
                summary=str(item.get("summary") or ""),
                event_ids=scene_event_ids,
                cast_ids=_entity_cast_ids(entities, cast_ids),
                location_ids=_entity_main_location_ids(entities, location_ids),
                prop_ids=_entity_prop_ids(entities, prop_ids),
                # A v1.5 scene cites chronicle rows; its sub-spaces and spoken
                # lines are stated there rather than on the scene, and the span
                # overlap below finds nothing when the scene carries no excerpt.
                sublocation_ids=[
                    sid
                    for sid in (
                        _safe_id(value, "subloc_")
                        for value in (item.get("sublocations") or [])
                    )
                    if sid in (sublocation_ids or set())
                ],
                dialogue_ids=list(
                    dict.fromkeys(
                        [
                            dialogue_id
                            for dialogue_id, span in dialogue_spans
                            if dialogue_id in dialogue_ids
                            and _overlaps(span, scene_span)
                        ]
                        + [
                            str(value)
                            for value in (item.get("dialogue") or [])
                            if str(value) in dialogue_ids
                        ]
                    )
                ),
                narrative_id=next((value for value in narratives if value in narrative_ids), ""),
            )
        )
    return nodes


def translate_stage1(
    sandbox_dir: Path | str,
    *,
    project_name: str,
    project_id: str,
    scope: str = "film",
    creative_freedom: str = "balanced",
    media_style: str = "",
    media_style_prefix: str = "",
    existing_graph: NarrativeGraphV5 | None = None,
) -> NarrativeGraphV5:
    """Translate stage-1 sandbox output into a validated graph-v5 checkpoint.

    When ``existing_graph`` is provided the project node (gates, approvals,
    hashes, config) and non-empty source set are preserved and only the
    authored stage-1 nodes are replaced; downstream beats/frames/clips/pages
    are reset because re-authored scenes invalidate them.
    """
    sandbox = Path(sandbox_dir)
    world = load_world(sandbox)
    story = load_story(sandbox)
    entities = load_entities(sandbox)
    scenes = load_scenes(sandbox)
    grid = load_source_grid(sandbox)

    events = _event_nodes(story)
    world_node = _world_node(world)
    story_node = _story_node(story, events)
    cast_nodes, age_nodes = _cast_and_age_nodes(world, entities)
    location_nodes, sublocation_nodes = _location_nodes(world, entities)
    prop_nodes = _prop_nodes(world, entities)
    cast_ids = {item.cast_id for item in cast_nodes}
    dialogue = _dialogue_lines(story, grid, cast_ids)
    scene_nodes = _scene_nodes(
        scenes,
        story,
        events,
        cast_ids=cast_ids,
        location_ids={item.location_id for item in location_nodes},
        prop_ids={item.prop_id for item in prop_nodes},
        dialogue_ids={item.dialogue_id for item in dialogue},
        narrative_ids={item.narrative_id for item in story_node.narratives},
        sublocation_ids={item.location_id for item in sublocation_nodes},
    )

    if existing_graph is not None:
        project = existing_graph.project
        revision = existing_graph.revision
        sources = list(existing_graph.sources) or _source_references(sandbox)
    else:
        project = ProjectNode(
            project_id=project_id,
            title=project_name,
            pipeline_engine=PIPELINE_ENGINE,
            pipeline_spec_version=PIPELINE_SPEC_VERSION,
            scope=scope,  # type: ignore[arg-type]
            creativity=creative_freedom,  # type: ignore[arg-type]
            media_style=media_style,
            media_style_prefix=media_style_prefix,
        )
        revision = 1
        sources = _source_references(sandbox)

    graph = NarrativeGraphV5(
        revision=revision,
        project=project,
        sources=sources,
        story=story_node,
        events=events,
        world=world_node,
        cast=cast_nodes,
        ages=age_nodes,
        locations=location_nodes,
        sublocations=sublocation_nodes,
        props=prop_nodes,
        dialogue=dialogue,
        scenes=scene_nodes,
    )
    validated = NarrativeGraphV5.model_validate(graph.model_dump(mode="json"))
    return stamp_content_hash(validated)


# ---------------------------------------------------------------------------
# Stage 3: beats plus deterministic review frame slots (degraded spatial semantics)
# ---------------------------------------------------------------------------


def _degraded_locations(
    graph: NarrativeGraphV5,
) -> tuple[list[LocationNode], dict[str, SpatialConstructRef]]:
    """Mirror the runner's description-fallback location shape."""
    refs: dict[str, SpatialConstructRef] = {}
    locations: list[LocationNode] = []
    for location in graph.locations:
        failed_ref = location.spatial_construct.model_copy(
            update={
                "construct_id": f"degraded:{location.location_id}",
                "construct_hash": "",
                "canonical_path": "",
                "status": "failed",
            }
        )
        refs[location.location_id] = failed_ref
        locations.append(
            location.model_copy(
                update={
                    "spatial": LocationSpatialSpec(
                        navigable_areas=["description_backed_unsolved"],
                        build_source="",
                    ),
                    "spatial_construct": failed_ref,
                    "camera_views": build_descriptive_views(
                        location.location_id,
                        label=location.name or location.location_id,
                        description=location.description,
                    ),
                }
            )
        )
    return locations, refs


def _frame_visibility(
    shot: dict[str, Any],
    *,
    cast_ids: set[str],
    prop_ids: set[str],
) -> tuple[list[FrameCastBlocking], list[FramePropBlocking], list[EntityStateBinding]]:
    """Parse Story Atom visible / entities_visible / props_visible into graph fields."""
    cast_blocking: list[FrameCastBlocking] = []
    prop_blocking: list[FramePropBlocking] = []
    bindings: list[EntityStateBinding] = []
    seen_cast: set[str] = set()
    seen_prop: set[str] = set()

    def _add_cast(entry: dict[str, Any]) -> None:
        raw_id = str(entry.get("cast_id") or entry.get("prop_id") or "").strip()
        as_cast = _safe_id(raw_id, "cast_") if raw_id else ""
        as_prop = _safe_id(raw_id, "prop_") if raw_id else ""
        # Mis-tagged props sometimes appear under entities_visible with cast_id=prop_*.
        if as_prop in prop_ids and as_cast not in cast_ids:
            _add_prop(
                {
                    "prop_id": as_prop,
                    "state_id": entry.get("state_id") or "",
                    "note": entry.get("appearance_note") or entry.get("action") or "",
                }
            )
            return
        if as_cast not in cast_ids or as_cast in seen_cast:
            return
        seen_cast.add(as_cast)
        position = entry.get("position") if isinstance(entry.get("position"), dict) else {}
        interaction = (
            entry.get("interaction_with")
            if isinstance(entry.get("interaction_with"), dict)
            else {}
        )
        age_id = str(entry.get("age_id") or "").strip()
        state_id = str(entry.get("state_id") or "state").strip() or "state"
        cast_blocking.append(
            FrameCastBlocking(
                cast_id=as_cast,
                age_id=age_id,
                state_id=state_id,
                action=str(entry.get("action") or "").strip(),
                ground_depth=str(position.get("ground_depth") or "").strip(),
                facing=str(position.get("facing") or "").strip(),
                pose=str(position.get("pose") or "").strip(),
                appearance_note=str(entry.get("appearance_note") or "").strip(),
                interaction_with={
                    str(key): value for key, value in interaction.items() if value not in (None, "")
                },
            )
        )
        bindings.append(
            EntityStateBinding(entity_id=as_cast, state_id=state_id, age_id=age_id)
        )

    def _add_prop(entry: dict[str, Any]) -> None:
        raw_id = str(entry.get("prop_id") or entry.get("id") or "").strip()
        as_prop = _safe_id(raw_id, "prop_") if raw_id else ""
        if as_prop not in prop_ids or as_prop in seen_prop:
            return
        seen_prop.add(as_prop)
        state_id = str(entry.get("state_id") or "state").strip() or "state"
        prop_blocking.append(
            FramePropBlocking(
                prop_id=as_prop,
                state_id=state_id,
                note=str(entry.get("note") or "").strip(),
            )
        )
        bindings.append(EntityStateBinding(entity_id=as_prop, state_id=state_id))

    raw_visible = shot.get("visible") if isinstance(shot.get("visible"), dict) else {}
    for entry in raw_visible.get("cast_age_state") or []:
        if isinstance(entry, dict):
            _add_cast(entry)
    for entry in raw_visible.get("prop_state") or []:
        if isinstance(entry, dict):
            _add_prop(entry)
    for entry in shot.get("entities_visible") or []:
        if isinstance(entry, dict):
            _add_cast(entry)
        elif isinstance(entry, str) and entry.strip():
            _add_cast({"cast_id": entry})
    for entry in shot.get("props_visible") or []:
        if isinstance(entry, dict):
            _add_prop(entry)
        elif isinstance(entry, str) and entry.strip():
            _add_prop({"prop_id": entry})

    return cast_blocking, prop_blocking, bindings


def translate_stage3(
    sandbox_dir: Path | str,
    graph: NarrativeGraphV5,
    *,
    include_frame_descriptions: bool = False,
) -> NarrativeGraphV5:
    """Add Story Atom beats and, for the Stage 4 call, authored frame records.

    Story-atom authors no SpatialLang acts, so every translated beat carries
    ``act.status='failed'`` (descriptive act), and the spatial world is marked
    ``failed`` with descriptive location views. Stage 3 produces beats and
    dialogue only. When ``include_frame_descriptions`` is true (stage 4), one
    graph frame is created for every Story Atom ``graph/frames.json`` record.
    No camera slots, fallbacks, alternates, or frame-count normalization are
    introduced.
    """
    sandbox = Path(sandbox_dir)
    by_scene = load_beats(sandbox)
    # Film stage 4 and comic panels both project into load_frames(). Comic
    # stage 3 already authors panels (wave 5) — treat them as frames so
    # dialogue blocking lands on panels before stage 4 package.
    if include_frame_descriptions:
        raw_frames = load_frames(sandbox)
    else:
        all_pictures = load_frames(sandbox)
        raw_frames = [
            row
            for row in all_pictures
            if str(row.get("id") or "").startswith("panel_")
        ]
    story = load_story(sandbox)
    # Needed here, not only at stage 1: under story-atom's dialogue contract a
    # supplied line is pointed at by coordinates instead of retyped, so a beat
    # or panel row can arrive with an ``excerpt`` and no ``line``.
    grid = load_source_grid(sandbox)

    cast_ids = {item.cast_id for item in graph.cast}
    # Display name -> cast id, for the speaker Story Atom names but does not
    # always give a matching id. First writer wins so a duplicated name cannot
    # silently re-point earlier lines at a later character.
    cast_by_name: dict[str, str] = {}
    for member in graph.cast:
        key = str(member.name or "").strip().casefold()
        if key:
            cast_by_name.setdefault(key, member.cast_id)
    prop_ids = {item.prop_id for item in graph.props}
    location_ids = {item.location_id for item in graph.locations}
    dialogue_ids = {item.dialogue_id for item in graph.dialogue}
    # BeatNode.sublocation_id is validated against the graph's sublocations, so
    # an id read off an event must be checked before it is bound.
    known_sublocation_ids = {item.location_id for item in graph.sublocations}
    dialogue_spans = [(dialogue_id, span) for dialogue_id, span, _ in _dialogue_ranges(story)]
    extra_dialogue: list[DialogueLine] = []

    # A trailer's containers are authored HERE, not at stage 1. Its `cut` phase
    # selects across the finished world rather than segmenting a story in
    # sequence, so it writes graph/scenes.json beside beats.json and stage 1
    # stops after `enrich` with no scenes at all.
    #
    # Stage 3 has always assumed the scenes already existed on the graph. The
    # scene_order guard below therefore dropped every beat the cut had just
    # authored, the graph never gained the cut's scenes either, and the trailer
    # arrived at its script gate with zero beats: "beats_compiled is still false
    # after script_generation -- no beat carries a compiled act", live
    # 2026-08-04. Adopt the sandbox's scenes when the graph carries none.
    scenes: list[SceneNode] = list(graph.scenes)
    if not scenes:
        scenes = _scene_nodes(
            load_scenes(sandbox),
            story,
            list(graph.events),
            cast_ids=cast_ids,
            location_ids=location_ids,
            prop_ids=prop_ids,
            dialogue_ids=dialogue_ids,
            narrative_ids={item.narrative_id for item in graph.story.narratives},
            sublocation_ids=known_sublocation_ids,
        )
    scene_order = {item.scene_id: item.ordinal for item in scenes}
    # Every authored frame gets a beat before the loop starts, so the loop can
    # never leave one behind.
    frames_by_beat_key = _assign_frames_to_beats(
        by_scene=by_scene, scene_order=scene_order, raw_frames=raw_frames
    )
    beats: list[BeatNode] = []
    frames: list[FrameNode] = []
    # Keyed by authored page number, because a page is what several beats share
    # — see the accumulation below for what appending per beat cost.
    pages_by_number: dict[int, dict[str, Any]] = {}

    for raw_scene_id in sorted(by_scene, key=lambda key: scene_order.get(_safe_id(key, "scene_"), 10**6)):
        scene_id = _safe_id(raw_scene_id, "scene_")
        if scene_id not in scene_order:
            continue
        scene = next(item for item in scenes if item.scene_id == scene_id)
        doc = by_scene.get(raw_scene_id) or {}
        raw_beats = [item for item in doc.get("beats") or [] if isinstance(item, dict)]
        ordered = sorted(
            enumerate(raw_beats),
            key=lambda pair: (int(pair[1].get("order") or (pair[0] + 1)), pair[0]),
        )
        seen_beat_ids = {item.beat_id for item in beats}
        for position, (_, item) in enumerate(ordered):
            ordinal = int(item.get("order") or (position + 1))
            raw_beat_id = str(item.get("id") or f"beat_{ordinal}")
            beat_id = f"beat_{scene_id}_{ordinal:02d}"
            serial = 2
            while beat_id in seen_beat_ids:
                beat_id = f"beat_{scene_id}_{ordinal:02d}_{serial}"
                serial += 1
            seen_beat_ids.add(beat_id)
            events = [entry for entry in item.get("events") or [] if isinstance(entry, dict)]

            cast_states: dict[str, EntityStateBinding] = {}
            prop_states: dict[str, EntityStateBinding] = {}
            beat_dialogue: list[str] = []
            # v1.5 rolls a beat's spoken lines up onto the beat itself as dlg_
            # ids; the events carry the prose but not the ids, so reading only
            # the events left every beat with no dialogue_ids at all.
            for raw_did in item.get("dialogue") or []:
                did = str(raw_did or "").strip()
                if did in dialogue_ids and did not in beat_dialogue:
                    beat_dialogue.append(did)

            def _ingest_present(present: Any) -> None:
                if not isinstance(present, dict):
                    return
                raw_entity = str(
                    present.get("cast_id")
                    or (present.get("cast_age_state") or {}).get("cast_id")
                    or present.get("prop_id")
                    or (present.get("prop_state") or {}).get("prop_id")
                    or ""
                )
                cas = present.get("cast_age_state") if isinstance(present.get("cast_age_state"), dict) else {}
                prop_state = present.get("prop_state") if isinstance(present.get("prop_state"), dict) else {}
                state_id = str(
                    present.get("state_id")
                    or cas.get("state_id")
                    or prop_state.get("state_id")
                    or "state"
                ).strip() or "state"
                as_cast = _safe_id(raw_entity, "cast_")
                as_prop = _safe_id(raw_entity, "prop_")
                if as_cast in cast_ids and as_cast not in cast_states:
                    age_id = str(
                        present.get("age_id")
                        or cas.get("age_id")
                        or ""
                    ).strip()
                    cast_states[as_cast] = EntityStateBinding(
                        entity_id=as_cast,
                        state_id=state_id,
                        age_id=age_id,
                    )
                elif as_prop in prop_ids and as_prop not in prop_states:
                    prop_states[as_prop] = EntityStateBinding(
                        entity_id=as_prop, state_id=state_id
                    )

            def _ingest_entity_bag(bag: Any) -> None:
                if isinstance(bag, list):
                    for present in bag:
                        _ingest_present(present)
                    return
                if not isinstance(bag, dict):
                    return
                # Nested SA form: entities.present.{cast_age_state,prop_state}
                present = bag.get("present") if "present" in bag else bag
                if isinstance(present, list):
                    for entry in present:
                        _ingest_present(entry)
                    return
                if not isinstance(present, dict):
                    return
                for key in ("cast_age_state", "prop_state", "cast", "props"):
                    for entry in present.get(key) or []:
                        if isinstance(entry, dict):
                            if key == "cast_age_state" and "cast_id" not in entry:
                                continue
                            if key == "prop_state" and "prop_id" not in entry and "cast_id" not in entry:
                                entry = {**entry, "prop_id": entry.get("id")}
                            _ingest_present(entry)
                        elif isinstance(entry, str):
                            _ingest_present({"cast_id": entry} if key in {"cast", "cast_age_state"} else {"prop_id": entry})

            # One beat's spoken lines, whether the vendor put them on the
            # events or rolled them up to the beat. Shared so the same line
            # arriving both ways is materialized once, with one id.
            beat_line_bodies: set[str] = set()
            # ``spoken key -> dialogue_id`` for this beat, so the panel that
            # speaks a line can point at the record the beat already holds.
            beat_line_index: dict[str, str] = {}

            for event in events:
                _ingest_entity_bag(event.get("entities") or {})
                for span in ((event.get("edges") or {}).get("dialogue") or []):
                    line_span = _line_range(span)
                    for dialogue_id, known_span in dialogue_spans:
                        if (
                            dialogue_id in dialogue_ids
                            and dialogue_id not in beat_dialogue
                            and _overlaps(line_span, known_span)
                        ):
                            beat_dialogue.append(dialogue_id)
                # Prefer event-level speaker-blocked blocks when present.
                for line in _speaker_blocked_lines(
                    event.get("dialogue_block"),
                    beat_id=beat_id,
                    cast_ids=cast_ids,
                    existing_ids=dialogue_ids,
                    cast_by_name=cast_by_name,
                    seen_bodies=beat_line_bodies,
                    grid=grid,
                    index=beat_line_index,
                ):
                    extra_dialogue.append(line)
                    beat_dialogue.append(line.dialogue_id)
            # Beat-level blocks (SA may roll up empty event blocks here).
            for line in _speaker_blocked_lines(
                item.get("dialogue_block"),
                beat_id=beat_id,
                cast_ids=cast_ids,
                existing_ids=dialogue_ids,
                cast_by_name=cast_by_name,
                seen_bodies=beat_line_bodies,
                grid=grid,
                index=beat_line_index,
            ):
                if line.dialogue_id not in beat_dialogue:
                    extra_dialogue.append(line)
                    beat_dialogue.append(line.dialogue_id)

            # SA tip: main_location_id is preferred; location_id is legacy alias.
            location_id = _safe_id(
                item.get("main_location_id") or item.get("location_id"), "loc_"
            )
            if location_id not in location_ids:
                location_id = scene.location_ids[0] if scene.location_ids else ""
            # Event space pointer: first event with exterior/interior sub_location.
            sublocation_id = ""
            for event in events:
                sublocation_id = _event_space_sublocation(event)
                if sublocation_id:
                    break
            if not sublocation_id:
                # v1.5 events name the space directly rather than nesting it
                # under exterior/interior.sub_location, so the legacy probe
                # above found nothing on any beat.
                for event in events:
                    space = str(event.get("location") or "").strip()
                    if space in known_sublocation_ids:
                        sublocation_id = space
                        break

            # Blank event descriptions must not win the slot: initial_action
            # takes descriptions[0] and resolving_action descriptions[-1], so an
            # untitled first or last event handed the beat an empty action while
            # its siblings carried the prose.
            descriptions = [
                text
                for event in events
                for text in [str(event.get("description") or "").strip()]
                if text
            ]
            if not descriptions:
                # A beat with no event prose still states its own intent; the
                # script reads the beat description rather than nothing.
                beat_prose = str(
                    item.get("description") or item.get("intent") or ""
                ).strip()
                if beat_prose:
                    descriptions = [beat_prose]
            entity_ids = [*cast_states, *prop_states]
            # Match film frames by scene+beat. Comic panels may only carry a
            # page id — also accept parent_beat_id alone, or page-number layout
            # shared with this beat's layout.page.
            beat_layout = (
                item.get("layout") if isinstance(item.get("layout"), dict) else {}
            )
            # Which authored pictures this beat draws. Assigned once, up front,
            # for EVERY frame in the sandbox (see _assign_frames_to_beats), so
            # a frame whose parent ids match no beat is placed rather than
            # silently discarded.
            shot_frames = frames_by_beat_key.get((raw_scene_id, position), [])
            beat_frames: list[FrameNode] = []
            # Panel/shot -> the lines it speaks, in reading order. Filled from
            # the frames when there are frames, and from the events otherwise —
            # a comic's pages are translated at stage 3, before frames are read,
            # and its page still has to know which panel says what.
            panel_lettering: list[tuple[str, list[dict[str, Any]]]] = []
            # Graph dialogue table for resolving panel {id, lettering} refs.
            dialogue_by_id: dict[str, Any] = {
                item.dialogue_id: item for item in graph.dialogue
            }
            for item_dlg in extra_dialogue:
                dialogue_by_id[item_dlg.dialogue_id] = item_dlg
            used_frame_ids: set[str] = {frame.frame_id for frame in frames}
            if shot_frames:
                shot_sfx_cues: list[str] = []
                for frame_index, shot in enumerate(shot_frames, start=1):
                    # Stable unique id: prefer explicit id/frame_id. Never use
                    # event_id alone — multiple shots share one event id.
                    raw_frame_id = str(
                        shot.get("id") or shot.get("frame_id") or ""
                    ).strip()
                    if not raw_frame_id:
                        evt = str(shot.get("event_id") or "").strip()
                        raw_frame_id = (
                            f"{evt}_{frame_index:03d}" if evt else f"{frame_index:03d}"
                        )
                    raw_event_id = str(shot.get("event_id") or "")
                    # Keep comic panel ids stable (panel_page_…) for page maps.
                    if raw_frame_id.startswith("panel_"):
                        frame_id = _safe_id(raw_frame_id, "panel_")
                    else:
                        frame_id = _safe_id(
                            f"frame_{beat_id}_{raw_frame_id}", "frame_"
                        )
                    if frame_id in used_frame_ids:
                        frame_id = _safe_id(
                            f"{frame_id}_{frame_index:03d}", "frame_"
                        )
                    used_frame_ids.add(frame_id)

                    cast_blocking, prop_blocking, bound_from_shot = _frame_visibility(
                        shot, cast_ids=cast_ids, prop_ids=prop_ids
                    )
                    visible_ids = [item.cast_id for item in cast_blocking] + [
                        item.prop_id for item in prop_blocking
                    ]
                    if not visible_ids:
                        visible_ids = list(entity_ids)
                    bound_by_entity = {
                        binding.entity_id: binding
                        for binding in [*cast_states.values(), *prop_states.values()]
                    }
                    for binding in bound_from_shot:
                        bound_by_entity[binding.entity_id] = binding
                    bound_states = [
                        bound_by_entity[entity_id]
                        for entity_id in visible_ids
                        if entity_id in bound_by_entity
                    ]
                    assigned = shot.get("assigned_by_beat")
                    shot_location = (
                        str(assigned.get("main_location_id") or "")
                        if isinstance(assigned, dict)
                        else ""
                    )
                    frame_location_id = (
                        shot_location if shot_location in location_ids else location_id
                    )
                    frame_sublocation_id = sublocation_id
                    # v1.5 frames name the space they play in directly, and it
                    # is usually a sublocation (75 of 92 on the orchid-florist
                    # sandbox). That id is not in location_ids, so it fell
                    # through to the beat's root location and the frame carried
                    # no sublocation at all -- which is what kept the
                    # sublocation's authored degree views out of the prompt.
                    shot_space = str(shot.get("location") or "").strip()
                    if shot_space.startswith("subloc_"):
                        frame_sublocation_id = shot_space
                    elif shot_space in location_ids:
                        frame_location_id = shot_space
                    if isinstance(assigned, dict):
                        for zone in ("interior", "exterior"):
                            zone_payload = assigned.get(zone)
                            if not isinstance(zone_payload, dict):
                                continue
                            sub = zone_payload.get("sub_location") or zone_payload.get(
                                "sub_locations"
                            )
                            if isinstance(sub, list) and sub:
                                sub = sub[0]
                            if isinstance(sub, dict) and sub.get("id"):
                                frame_sublocation_id = _safe_id(sub.get("id"), "subloc_")
                                break
                            if isinstance(sub, str) and sub.strip():
                                frame_sublocation_id = _safe_id(sub, "subloc_")
                                break
                    cam_raw = shot.get("camera") if isinstance(shot.get("camera"), dict) else {}
                    # Story Atom first-class edge: camera_facing_direction selects
                    # one of six sublocation directional view PNGs for the frame.
                    cfd = (
                        shot.get("camera_facing_direction")
                        if isinstance(shot.get("camera_facing_direction"), dict)
                        else {}
                    )
                    if not cfd and isinstance(shot.get("edges"), dict):
                        maybe = shot["edges"].get("camera_facing_direction")
                        if isinstance(maybe, dict):
                            cfd = maybe
                    if not cfd and isinstance(cam_raw.get("sublocation_view"), dict):
                        sub_view = cam_raw["sublocation_view"]
                        cfd = {
                            "direction": cam_raw.get("facing_direction")
                            or str(sub_view.get("field") or "")
                            .removesuffix("_view")
                            .replace("_", ""),
                            "view": sub_view.get("field") or "",
                            "description": sub_view.get("description") or "",
                        }
                    # SA frame view tokens (rad_240 / orb_000) — use as-is.
                    sa_view = str(
                        shot.get("view")
                        or cam_raw.get("view")
                        or cam_raw.get("facing_direction")
                        or cfd.get("view")
                        or cfd.get("direction")
                        or ""
                    ).strip()
                    facing_direction = str(
                        cfd.get("direction") or cam_raw.get("facing_direction") or ""
                    ).strip().lower()
                    facing_view = str(cfd.get("view") or "").strip().lower()
                    if sa_view.startswith(("rad_", "orb_")):
                        # Direct map: do not rewrite to compass names or *_view.
                        facing_direction = sa_view
                        facing_view = sa_view
                    else:
                        if not facing_view and facing_direction:
                            facing_view = f"{facing_direction}_view"
                        if facing_view.endswith("_view") and not facing_direction:
                            facing_direction = facing_view[: -len("_view")]
                        # Only alias short compass tokens — never rad_/orb_.
                        _facing_aliases = {
                            "nw": "northwest",
                            "n": "north",
                            "ne": "northeast",
                            "se": "southeast",
                            "s": "south",
                            "sw": "southwest",
                            "w": "northwest",
                            "west": "northwest",
                            "e": "northeast",
                            "east": "northeast",
                        }
                        if facing_direction in _facing_aliases:
                            facing_direction = _facing_aliases[facing_direction]
                        if facing_view in {"west_view", "east_view"}:
                            facing_direction = (
                                "northwest"
                                if facing_view == "west_view"
                                else "northeast"
                            )
                            facing_view = f"{facing_direction}_view"
                    authored_camera = FrameAuthoredCamera(
                        angle=str(
                            cam_raw.get("angle") or shot.get("angle") or ""
                        ).strip(),
                        focus=str(
                            cam_raw.get("focus") or shot.get("focus") or ""
                        ).strip(),
                        focal_length=str(cam_raw.get("focal_length") or "").strip(),
                        facing_direction=facing_direction,
                        facing_view=facing_view,
                        facing_description=str(cfd.get("description") or "").strip(),
                    )
                    # Prefer SA edge sub_location id when present on the facing edge.
                    cfd_sub = cfd.get("sub_location") if isinstance(cfd.get("sub_location"), dict) else {}
                    if cfd_sub.get("id"):
                        frame_sublocation_id = _safe_id(cfd_sub.get("id"), "subloc_")
                    # Story Atom resolves the world -> scene -> beat cascade
                    # onto the frame, so a shot's own atmosphere is already the
                    # full register; the beat overlay is the fallback for a
                    # sandbox authored before frames carried one.
                    frame_atmosphere = _atmosphere_text(
                        shot.get("atmosphere") or item.get("atmosphere") or ""
                    )
                    # The lines this shot speaks. Story Atom places every line on
                    # the moment that speaks it — a comic panel, a cut's shot —
                    # and the beat rollup is built from those, not the other way
                    # round. Reading only the rollup left the wire knowing what a
                    # beat said and not which picture said it, so the renderer
                    # picked the first panel and the rest of the page drew mute.
                    frame_lettering = _panel_dialogue(
                        shot,
                        cast_ids=cast_ids,
                        cast_by_name=cast_by_name,
                        grid=grid,
                        index=beat_line_index,
                        dialogue_by_id=dialogue_by_id,
                    )
                    panel_lettering.append((frame_id, frame_lettering))
                    for cue in shot.get("sfx_lettering") or []:
                        text = str(cue or "").strip()
                        if text and text not in shot_sfx_cues:
                            shot_sfx_cues.append(text)
                    # Panel size/shape are part of comic blocking prose.
                    panel_size = str(shot.get("size") or "").strip()
                    panel_shape = str(shot.get("shape") or "").strip()
                    # Story Atom's package_agent assembles the prompt it intends
                    # this picture to be drawn from -- composition, focus,
                    # staging, the aesthetic register and its restraint clauses
                    # -- on the wave-8 image_ leaf. Prefer it over re-composing
                    # shot/angle/view + composition here, which dropped the
                    # register and the restraint entirely.
                    image_prompt = str(shot.get("packaged_prompt") or "").strip()
                    if not image_prompt:
                        image_prompt = str(
                            shot.get("shot_description")
                            or shot.get("description")
                            or shot.get("composition")
                            or ""
                        ).strip()
                    if panel_size or panel_shape:
                        geom = ", ".join(bit for bit in (panel_size, panel_shape) if bit)
                        if image_prompt and geom:
                            image_prompt = f"{image_prompt} [{geom}]"
                        elif geom:
                            image_prompt = geom
                    from pipeline.storyatom.reuse import parse_reuse

                    reuse_of, reuse_same, reuse_difference = parse_reuse(
                        shot.get("position")
                    )
                    beat_frames.append(
                        FrameNode(
                            frame_id=frame_id,
                            dialogue_ids=[
                                row["dialogue_id"]
                                for row in frame_lettering
                                if row["dialogue_id"]
                            ],
                            beat_id=beat_id,
                            scene_id=scene_id,
                            camera_ordinal=None,
                            camera=None,
                            source_frame_id=raw_frame_id,
                            source_event_id=raw_event_id,
                            source_ordinal=frame_index,
                            location_id=frame_location_id,
                            sublocation_id=frame_sublocation_id,
                            visible_entity_ids=list(dict.fromkeys(visible_ids)),
                            bound_states=bound_states,
                            authored_camera=authored_camera,
                            cast_blocking=cast_blocking,
                            prop_blocking=prop_blocking,
                            time_of_day_note=str(
                                shot.get("time_of_day") or item.get("time_of_day") or ""
                            ).strip(),
                            atmosphere=frame_atmosphere,
                            # The degree the shot faces IS the environment
                            # reference: media_runtime resolves this to that
                            # single camera view's asset and hands the model
                            # the one correct cell instead of the contact-sheet
                            # grid plate (six viewpoints, separator bands and
                            # baked corner labels). SA states the token on
                            # every frame and it was going nowhere.
                            selected_location_view_ids=(
                                [sa_view] if sa_view.startswith(("rad_", "orb_")) else []
                            ),
                            image_prompt=image_prompt,
                            reuse_of_frame_id=reuse_of,
                            reuse_same=reuse_same,
                            reuse_difference=reuse_difference,
                            # The other two wave-8 leaves for this picture. No
                            # handler spends them yet -- MW has no sound lane,
                            # and the clip path assembles timed prose from the
                            # wave-9 brief rather than sending SA's machine
                            # grammar -- but the package now reaches the graph
                            # instead of being dropped at translate.
                            sound_prompt=str(shot.get("packaged_sound_prompt") or "").strip(),
                            sound_ambience=str(
                                shot.get("packaged_sound_ambience") or ""
                            ).strip(),
                            motion_prompt=str(shot.get("packaged_motion_prompt") or "").strip(),
                        )
                    )
            frames.extend(beat_frames)

            if not panel_lettering:
                # No frames read yet — a comic's pages are translated at stage
                # 3, and story-atom's page projection writes the same rows onto
                # the event as onto the frame, so the events carry the panel
                # split just as well. Ordinal panel numbers stand in for frame
                # ids until stage 4 fills them.
                panel_lettering = [
                    (
                        "",
                        _panel_dialogue(
                            event,
                            cast_ids=cast_ids,
                            cast_by_name=cast_by_name,
                            grid=grid,
                            index=beat_line_index,
                            dialogue_by_id=dialogue_by_id,
                        ),
                    )
                    for event in events
                ]

            # A comic's `pages` phase authors the whole issue at once and
            # projects each page onto one beat, carrying the page geometry in
            # `layout`. Panel count, panel size and the page turn are one
            # decision made with every page in view, which is exactly what the
            # mechanical scene-bucket fallback in media_plan._comic_pages
            # cannot reproduce — so keep the authored numbering when it is
            # there. Scopes that never run `pages` carry no `layout` and leave
            # graph.pages empty, as before.
            layout = item.get("layout") if isinstance(item.get("layout"), dict) else {}
            page_number = layout.get("page")
            if isinstance(page_number, int) and page_number >= 1:
                # Accumulate onto the page, do NOT append a record per beat.
                # A comic page is exactly the thing several beats share — that
                # is what the layout's page number says — and one record each
                # produced several `page_003`s, every one of them holding only
                # its own beat's panels. The render loop writes them all to
                # comic/pages/page_003.png, so the first wrote the file and the
                # rest were skipped as already-present: the page shipped with
                # one beat's panels drawn and the others simply missing, which
                # reads as a page set in the wrong place. Both the paid page
                # count and the export index counted every duplicate, so the
                # issue also came out longer than it was authored, with one
                # rendered image repeated under two page entries.
                page = pages_by_number.setdefault(
                    page_number,
                    {
                        "scene_id": scene_id,
                        "beat_ids": [],
                        "frame_ids": [],
                        # The page's lettering, panel by panel, in reading
                        # order. A page has no lettering of its own — every
                        # line belongs to one panel — so this is a map, not a
                        # list: what the renderer draws in each balloon and
                        # where. Left empty, `_page_dialogue_lines` fell back
                        # to the beat rollup, which knows the words and not the
                        # panel, and the page was drawn with its dialogue
                        # guessed onto the first frame.
                        "dialogue_map": [],
                        # Panel sfx lettering is the page's onomatopoeia: SA
                        # authors it per panel and it reached the panel row and
                        # stopped there, so no THUD or crash was ever lettered.
                        "onomatopoeia": [],
                        "panels": 0,
                    },
                )
                # Panel numbers run across the whole page, not per beat. They
                # are read as "which picture on this page", so restarting at 1
                # for the page's second beat pointed its balloons back at the
                # first beat's panels.
                for position, (frame_id, rows) in enumerate(panel_lettering, start=1):
                    panel = page["panels"] + position
                    page["dialogue_map"].extend(
                        {"panel": panel, "frame_id": frame_id, **row} for row in rows
                    )
                page["panels"] += len(panel_lettering)
                for cue in shot_sfx_cues:
                    if cue not in page["onomatopoeia"]:
                        page["onomatopoeia"].append(cue)
                page["beat_ids"].append(beat_id)
                page["frame_ids"].extend(frame.frame_id for frame in beat_frames)

            beats.append(
                BeatNode(
                    beat_id=beat_id,
                    scene_id=scene_id,
                    ordinal=ordinal,
                    location_id=location_id,
                    sublocation_id=sublocation_id,
                    time_of_day=_time_of_day(item.get("time_of_day")),  # type: ignore[arg-type]
                    atmosphere=_atmosphere_text(item.get("atmosphere") or ""),
                    initial_action=descriptions[0] if descriptions else "",
                    resolving_action=descriptions[-1] if descriptions else "",
                    dialogue_ids=beat_dialogue,
                    cast_states=list(cast_states.values()),
                    prop_states=list(prop_states.values()),
                    act=ActRef(status="failed"),
                    timeline_slot=TimelineSlot(
                        frame_ids=[beat_frames[0].frame_id] if beat_frames else []
                    ),
                )
            )

    # Frame continuity follows authored Story Atom order. This is a reference
    # relationship only; it does not create or select a camera plan.
    if frames:
        frames = [
            frame.model_copy(
                update={
                    "previous_frame_id": frames[index - 1].frame_id
                    if index > 0
                    else ""
                }
            )
            for index, frame in enumerate(frames)
        ]

    # Preserve a Phase-2 native Spatial BUILD when the wire already solved it.
    # Story Atom authors no acts, so beat.act stays failed until a later Act
    # repair pass, but location constructs and camera-view slots must survive.
    if graph.spatial_world.status == "built" and graph.spatial_world.construct_ref_map:
        locations = list(graph.locations)
        spatial_world = graph.spatial_world
    else:
        locations, refs = _degraded_locations(graph)
        spatial_world = SpatialWorldNode(construct_ref_map=refs, status="failed")
    # Ensure beat sublocation_ids resolve (SA event space pointers).
    known_sub = {item.location_id for item in graph.sublocations}
    extra_subs: list[SubLocationNode] = []
    for beat in beats:
        sid = str(beat.sublocation_id or "").strip()
        if sid and sid not in known_sub and beat.location_id:
            extra_subs.append(
                SubLocationNode(
                    location_id=sid,
                    parent_location_id=beat.location_id,
                    name=sid,
                    description="storyatom event space pointer",
                )
            )
            known_sub.add(sid)
    dialogue = list(graph.dialogue) + extra_dialogue
    updated = graph.model_copy(
        update={
            "locations": locations,
            "sublocations": list(graph.sublocations) + extra_subs,
            "spatial_world": spatial_world,
            # Identical to graph.scenes for every scope that segments at stage 1;
            # for a trailer this is where the cut's containers land.
            "scenes": scenes,
            "beats": beats,
            "frames": frames,
            "dialogue": dialogue,
            "video_clips": [],
            "pages": [
                PageNode(
                    page_id=f"page_{number:03d}",
                    scene_id=str(page["scene_id"]),
                    number=number,
                    beat_ids=list(page["beat_ids"]),
                    frame_ids=list(dict.fromkeys(page["frame_ids"])),
                    dialogue_map=list(page["dialogue_map"]),
                    onomatopoeia_cues=list(page["onomatopoeia"]),
                )
                for number, page in sorted(pages_by_number.items())
            ],
            "dirty": [],
        }
    )
    validated = NarrativeGraphV5.model_validate(updated.model_dump(mode="json"))
    return stamp_content_hash(validated)


def translate_stage4(sandbox_dir: Path | str, graph: NarrativeGraphV5) -> NarrativeGraphV5:
    """Apply Story Atom phase-6 frame descriptions to the approved beat graph.

    Stage 4 uses the same graph translation shape as stage 3, but is called
    only after the script/beat approval gate. The sandbox already contains
    the phase-5 beat checkpoint, while ``graph/frames.json`` is the new
    phase-6 output being harvested here.
    """
    return translate_stage3(sandbox_dir, graph, include_frame_descriptions=True)


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def write_graph(project_dir: Path | str, graph: NarrativeGraphV5) -> Path:
    """Atomically write ``graph/narrative_graph.v5.json`` (tmp + replace)."""
    graph_path = Path(project_dir) / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(graph_path.parent), suffix=".tmp", prefix="graph_v5_"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(graph.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_path, graph_path)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise
    return graph_path


def write_spatial_degraded_report(
    project_dir: Path | str,
    graph: NarrativeGraphV5,
    *,
    failed_at: str = "storyatom_stage3",
) -> Path:
    """Record the documented degraded-spatial handoff for evidence checks."""
    diagnostic = (
        "story-atom beats carry no SpatialLang acts; "
        "descriptive fallback until the wire act compiler runs"
    )
    report = {
        "schemaVersion": 1,
        "mode": "description_fallback",
        "errorType": "StoryAtomDescriptiveActs",
        "diagnosticSha256": hashlib.sha256(diagnostic.encode("utf-8")).hexdigest(),
        "locationIds": [item.location_id for item in graph.locations],
        "continued": True,
        "failedAt": failed_at,
        "generatedAt": _utc_now(),
    }
    report_path = Path(project_dir) / "reports" / "spatial_degraded.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report_path


__all__ = [
    "dialogue_coverage_losses",
    "load_beats",
    "load_dialogue_coverage",
    "load_entities",
    "load_frames",
    "load_intake_manifest",
    "load_scenes",
    "load_source_grid",
    "load_status",
    "load_story",
    "load_world",
    "translate_stage1",
    "translate_stage3",
    "translate_stage4",
    "write_graph",
    "write_spatial_degraded_report",
]
