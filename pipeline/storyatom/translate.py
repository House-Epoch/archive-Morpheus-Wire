"""Pure translation from a story-atom sandbox into the strict graph-v5 model.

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
    CameraIntent,
    CastNode,
    DialogueLine,
    EntityState,
    EntityStateBinding,
    EventNode,
    FrameNode,
    LocationNode,
    LocationSpatialSpec,
    NarrativeGraphV5,
    NarrativeNode,
    ProjectNode,
    PropNode,
    SceneNode,
    SourceDocumentRef,
    SpatialConstructRef,
    SpatialWorldNode,
    StoryNode,
    TimelineSlot,
    WorldNode,
    WorldPrinciple,
    stamp_content_hash,
)
from pipeline.spatial.camera_ensemble import solve_six_camera_ensemble
from pipeline.spatial.location_views import build_descriptive_views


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
    return _load_json(sandbox_dir, "graph/world.json") or {}


def load_story(sandbox_dir: Path | str) -> dict[str, Any]:
    return _load_json(sandbox_dir, "graph/story.json") or {}


def load_entities(sandbox_dir: Path | str) -> dict[str, Any]:
    return _load_json(sandbox_dir, "graph/entities.json") or {}


def load_scenes(sandbox_dir: Path | str) -> list[dict[str, Any]]:
    payload = _load_json(sandbox_dir, "graph/scenes.json") or {}
    scenes = payload.get("scenes") if isinstance(payload, dict) else payload
    return [item for item in scenes or [] if isinstance(item, dict)]


def load_beats(sandbox_dir: Path | str) -> dict[str, Any]:
    payload = _load_json(sandbox_dir, "graph/beats.json") or {}
    by_scene = payload.get("by_scene") if isinstance(payload, dict) else {}
    return by_scene if isinstance(by_scene, dict) else {}


def load_frames(sandbox_dir: Path | str) -> list[dict[str, Any]]:
    payload = _load_json(sandbox_dir, "graph/frames.json") or {}
    frames = payload.get("frames") if isinstance(payload, dict) else payload
    return [item for item in frames or [] if isinstance(item, dict)]


def load_intake_manifest(sandbox_dir: Path | str) -> dict[str, Any]:
    return _load_json(sandbox_dir, "intake/manifest.json") or {}


def load_source_grid(sandbox_dir: Path | str) -> dict[int, str]:
    """Line number -> text map from the sandbox source grid."""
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
    return lines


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


def _join_traits(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{key}: {item}" for key, item in value.items() if item)
    return str(value or "")


def _str_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items() if item not in (None, "")}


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
    """Deterministic ``(dialogue_id, line span, raw entry)`` rows in story order."""
    rows: list[tuple[str, tuple[int, int] | None, dict[str, Any]]] = []
    for index, item in enumerate(story.get("dialogue") or []):
        if not isinstance(item, dict):
            continue
        rows.append((f"dlg_{index + 1:03d}", _line_range(item.get("excerpt")), item))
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
            description=": ".join(
                part for part in (str(item.get("title") or ""), str(item.get("synopsis") or "")) if part
            ),
        )
        for index, item in enumerate(story.get("narratives") or [])
        if isinstance(item, dict)
    ]
    return StoryNode(
        synopsis=str(story.get("logline") or ""),
        key_events=[item.event_id for item in events],
        narratives=narratives,
    )


def _cast_nodes(world: dict[str, Any], entities: dict[str, Any]) -> list[CastNode]:
    enrichment = entities.get("cast") or {}
    nodes: list[CastNode] = []
    for item in world.get("cast") or []:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "")
        cast_id = _safe_id(raw_id, "cast_")
        ages = [age for age in item.get("ages") or [] if isinstance(age, dict)]
        age_label = ""
        if ages:
            label = str(ages[0].get("label") or "")
            approx = str(ages[0].get("approx") or "")
            age_label = f"{label} ({approx})" if label and approx else label or approx
        states: list[EntityState] = []
        phenotype: dict[str, str] = {}
        for age_entry in (enrichment.get(raw_id) or {}).get("ages") or []:
            if not isinstance(age_entry, dict):
                continue
            age_id = str(age_entry.get("age_id") or "age")
            for state in age_entry.get("states") or []:
                if not isinstance(state, dict):
                    continue
                physiological = state.get("physiological") or {}
                description = "; ".join(
                    f"{key}: {_join_traits(value)}"
                    for key, value in physiological.items()
                    if _join_traits(value)
                )
                wardrobe = _str_map((state.get("wardrobe") or {}).get("custom"))
                states.append(
                    EntityState(
                        state_id=f"{age_id}_{state.get('id') or 'state'}",
                        label=str(state.get("label") or ""),
                        description=description,
                        wardrobe=wardrobe,
                    )
                )
                if not phenotype:
                    phenotype = {
                        str(key): _join_traits(value)
                        for key, value in physiological.items()
                        if _join_traits(value)
                    }
        nodes.append(
            CastNode(
                cast_id=cast_id,
                name=str(item.get("name") or ""),
                tier="key",
                age=age_label,
                genotype=_str_map(item.get("genotype")),
                phenotype=phenotype,
                states=states,
            )
        )
    return nodes


def _location_nodes(world: dict[str, Any], entities: dict[str, Any]) -> list[LocationNode]:
    enrichment = entities.get("locations") or {}
    nodes: list[LocationNode] = []
    for item in world.get("locations") or []:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "")
        detail = enrichment.get(raw_id) or {}
        parts = [str(item.get("description") or "")]
        exterior = str(detail.get("exterior") or "").strip()
        interior = str(detail.get("interior") or "").strip()
        notes = str(detail.get("notes") or "").strip()
        if exterior:
            parts.append(f"Exterior: {exterior}")
        if interior:
            parts.append(f"Interior: {interior}")
        if notes:
            parts.append(notes)
        nodes.append(
            LocationNode(
                location_id=_safe_id(raw_id, "loc_"),
                name=str(item.get("name") or ""),
                description="\n".join(part for part in parts if part),
                classification="named",
            )
        )
    return nodes


def _prop_nodes(world: dict[str, Any], entities: dict[str, Any]) -> list[PropNode]:
    enrichment = entities.get("props") or {}
    nodes: list[PropNode] = []
    for item in world.get("props") or []:
        if not isinstance(item, dict):
            continue
        raw_id = str(item.get("id") or "")
        detail = enrichment.get(raw_id) or {}
        raw_states = detail.get("states") or (item.get("appearance") or {}).get("states") or []
        states = [
            EntityState(
                state_id=str(state.get("id") or f"state_{index + 1}"),
                label=str(state.get("label") or ""),
                description=str(state.get("appearance") or ""),
                trigger=str(state.get("operation") or ""),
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
        speaker = _safe_id(item.get("cast_id"), "cast_") if item.get("cast_id") else ""
        lines.append(
            DialogueLine(
                dialogue_id=dialogue_id,
                speaker_id=speaker if speaker in cast_ids else "",
                text=_grid_text(grid, span),
                delivery=str(item.get("note") or ""),
            )
        )
    return lines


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
        entities = item.get("entities") or {}
        narratives = [
            _safe_id(value, "nar_") for value in item.get("narrative_edges") or []
        ]
        nodes.append(
            SceneNode(
                scene_id=scene_id,
                ordinal=position + 1,
                number=int(item.get("number") or (position + 1)),
                title=str(item.get("title") or ""),
                summary=str(item.get("summary") or ""),
                event_ids=[
                    event_id
                    for event_id, span in event_spans
                    if event_id in known_events and _overlaps(span, scene_span)
                ],
                cast_ids=[
                    value
                    for value in (_safe_id(raw, "cast_") for raw in entities.get("cast") or [])
                    if value in cast_ids
                ],
                location_ids=[
                    value
                    for value in (_safe_id(raw, "loc_") for raw in entities.get("locations") or [])
                    if value in location_ids
                ],
                prop_ids=[
                    value
                    for value in (_safe_id(raw, "prop_") for raw in entities.get("props") or [])
                    if value in prop_ids
                ],
                dialogue_ids=[
                    dialogue_id
                    for dialogue_id, span in dialogue_spans
                    if dialogue_id in dialogue_ids and _overlaps(span, scene_span)
                ],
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
    cast_nodes = _cast_nodes(world, entities)
    location_nodes = _location_nodes(world, entities)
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
        locations=location_nodes,
        props=prop_nodes,
        dialogue=dialogue,
        scenes=scene_nodes,
    )
    validated = NarrativeGraphV5.model_validate(graph.model_dump(mode="json"))
    return stamp_content_hash(validated)


# ---------------------------------------------------------------------------
# Stage 3: beats / frames (degraded spatial semantics)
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


def translate_stage3(sandbox_dir: Path | str, graph: NarrativeGraphV5) -> NarrativeGraphV5:
    """Add story-atom beats and mechanical six-camera frames to *graph*.

    Story-atom authors no SpatialLang acts, so every translated beat carries
    ``act.status='failed'`` (descriptive act), the spatial world is marked
    ``failed`` with descriptive location views, and frames are the wire's
    deterministic six-camera ensemble seeded with story-atom shot
    descriptions in beat-event order.
    """
    sandbox = Path(sandbox_dir)
    by_scene = load_beats(sandbox)
    raw_frames = load_frames(sandbox)
    story = load_story(sandbox)

    cast_ids = {item.cast_id for item in graph.cast}
    prop_ids = {item.prop_id for item in graph.props}
    location_ids = {item.location_id for item in graph.locations}
    dialogue_ids = {item.dialogue_id for item in graph.dialogue}
    dialogue_spans = [(dialogue_id, span) for dialogue_id, span, _ in _dialogue_ranges(story)]

    scene_order = {item.scene_id: item.ordinal for item in graph.scenes}
    beats: list[BeatNode] = []
    frames: list[FrameNode] = []

    for raw_scene_id in sorted(by_scene, key=lambda key: scene_order.get(_safe_id(key, "scene_"), 10**6)):
        scene_id = _safe_id(raw_scene_id, "scene_")
        if scene_id not in scene_order:
            continue
        scene = next(item for item in graph.scenes if item.scene_id == scene_id)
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
            for event in events:
                for present in (event.get("entities") or {}).get("present") or []:
                    if not isinstance(present, dict):
                        continue
                    raw_entity = str(present.get("cast_id") or "")
                    state_id = str(present.get("state_id") or "state")
                    as_cast = _safe_id(raw_entity, "cast_")
                    as_prop = _safe_id(raw_entity, "prop_")
                    if as_cast in cast_ids and as_cast not in cast_states:
                        age_id = str(present.get("age_id") or "age")
                        cast_states[as_cast] = EntityStateBinding(
                            entity_id=as_cast, state_id=f"{age_id}_{state_id}"
                        )
                    elif as_prop in prop_ids and as_prop not in prop_states:
                        prop_states[as_prop] = EntityStateBinding(
                            entity_id=as_prop, state_id=state_id
                        )
                for span in ((event.get("edges") or {}).get("dialogue") or []):
                    line_span = _line_range(span)
                    for dialogue_id, known_span in dialogue_spans:
                        if (
                            dialogue_id in dialogue_ids
                            and dialogue_id not in beat_dialogue
                            and _overlaps(line_span, known_span)
                        ):
                            beat_dialogue.append(dialogue_id)

            location_id = _safe_id(item.get("location_id"), "loc_")
            if location_id not in location_ids:
                location_id = scene.location_ids[0] if scene.location_ids else ""

            descriptions = [
                str(event.get("description") or "") for event in events
            ]
            entity_ids = [*cast_states, *prop_states]
            candidates = solve_six_camera_ensemble(beat_id, entity_ids=entity_ids)

            shot_frames = [
                frame
                for frame in raw_frames
                if str(frame.get("parent_scene_id") or "") == raw_scene_id
                and str(frame.get("parent_beat_id") or "") == raw_beat_id
            ]
            beat_frames: list[FrameNode] = []
            for candidate in candidates:
                shot = shot_frames[candidate.ordinal - 1] if candidate.ordinal <= len(shot_frames) else None
                framing_notes = (
                    f"storyatom event {shot.get('event_id')}"
                    if shot is not None
                    else "mechanical descriptive fallback"
                )
                beat_frames.append(
                    FrameNode(
                        frame_id=f"frame_{beat_id}_{candidate.ordinal:02d}",
                        beat_id=beat_id,
                        scene_id=scene_id,
                        camera_ordinal=candidate.ordinal,
                        camera=CameraIntent(
                            role=candidate.role,  # type: ignore[arg-type]
                            shot_scale=candidate.shot_scale,
                            elevation=candidate.elevation,
                            azimuth_degrees=candidate.azimuth_degrees,
                            target_entity_ids=list(candidate.target_entity_ids),
                            framing_notes=framing_notes,
                        ),
                        location_id=location_id,
                        visible_entity_ids=entity_ids,
                        bound_states=[*cast_states.values(), *prop_states.values()],
                        image_prompt=str(shot.get("shot_description") or "") if shot else "",
                    )
                )
            frames.extend(beat_frames)

            beats.append(
                BeatNode(
                    beat_id=beat_id,
                    scene_id=scene_id,
                    ordinal=ordinal,
                    location_id=location_id,
                    time_of_day=_time_of_day(item.get("time_of_day")),  # type: ignore[arg-type]
                    initial_action=descriptions[0] if descriptions else "",
                    resolving_action=descriptions[-1] if descriptions else "",
                    dialogue_ids=beat_dialogue,
                    cast_states=list(cast_states.values()),
                    prop_states=list(prop_states.values()),
                    act=ActRef(status="failed"),
                    timeline_slot=TimelineSlot(frame_ids=[beat_frames[0].frame_id]),
                )
            )

    locations, refs = _degraded_locations(graph)
    updated = graph.model_copy(
        update={
            "locations": locations,
            "spatial_world": SpatialWorldNode(construct_ref_map=refs, status="failed"),
            "beats": beats,
            "frames": frames,
            "video_clips": [],
            "pages": [],
            "dirty": [],
        }
    )
    validated = NarrativeGraphV5.model_validate(updated.model_dump(mode="json"))
    return stamp_content_hash(validated)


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
    "load_beats",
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
    "write_graph",
    "write_spatial_degraded_report",
]
