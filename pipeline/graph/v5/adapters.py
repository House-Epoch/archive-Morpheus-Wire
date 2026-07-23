"""Deterministic compatibility graph to canonical v5 projection."""

from __future__ import annotations

from typing import Any, Mapping

from pipeline.graph.v5.models import (
    BeatNode,
    CameraIntent,
    CastNode,
    DialogueLine,
    EntityState,
    EventNode,
    FrameNode,
    LocationNode,
    LocationSpatialSpec,
    NarrativeGraphV5,
    ProjectNode,
    PropNode,
    SceneEvent,
    SceneNode,
    StoryNode,
    WorldNode,
    stamp_content_hash,
)
from pipeline.spatial.camera_ensemble import solve_six_camera_ensemble


def _get(value: Any, name: str, default: Any = "") -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _registry(graph: Any, name: str) -> dict[str, Any]:
    value = _get(graph, name, {}) or {}
    return dict(value) if isinstance(value, Mapping) else {}


def _state_records(records: Any, *, age_id: str = "") -> list[EntityState]:
    if not isinstance(records, Mapping):
        return []
    result: list[EntityState] = []
    for state_id, value in records.items():
        result.append(
            EntityState(
                state_id=str(state_id),
                age_id=str(_get(value, "age_id") or age_id or ""),
                label=str(_get(value, "name") or _get(value, "label") or state_id),
                description=str(
                    _get(value, "description")
                    or _get(value, "appearance")
                    or _get(value, "wardrobe_description")
                    or ""
                ),
            )
        )
    return result


def v3_to_v5(graph: Any) -> NarrativeGraphV5:
    """Project the live compatibility graph into direct typed v5 nodes.

    Each old authored frame is treated as one story beat. The v5 Frame Agent
    surface is then seeded with exactly six deterministic camera intents.
    """
    project = _get(graph, "project", {})
    world = _get(graph, "world", {})
    cast_registry = _registry(graph, "cast")
    location_registry = _registry(graph, "locations")
    prop_registry = _registry(graph, "props")
    scene_registry = _registry(graph, "beats") or _registry(graph, "scenes")
    frame_registry = _registry(graph, "frames")
    frame_order = [str(item) for item in (_get(graph, "frame_order", []) or [])]
    ordered_frame_ids = [item for item in frame_order if item in frame_registry]
    ordered_frame_ids.extend(item for item in frame_registry if item not in ordered_frame_ids)

    cast = []
    for cast_id, node in cast_registry.items():
        identity = _get(node, "identity", {})
        cast.append(
            CastNode(
                cast_id=str(cast_id),
                name=str(_get(node, "display_name") or _get(node, "name") or cast_id),
                genotype={
                    key: str(value)
                    for key, value in {
                        "species": _get(node, "species") or _get(identity, "species"),
                        "gender": _get(identity, "gender"),
                        "hair_color": _get(identity, "hair_color"),
                        "eyes": _get(identity, "eyes"),
                    }.items()
                    if value
                },
                phenotype={
                    key: str(value)
                    for key, value in {
                        "age": _get(node, "age") or _get(identity, "age_descriptor"),
                        "stature": _get(identity, "stature") or _get(identity, "build"),
                        "hair_style": _get(identity, "hair_style"),
                    }.items()
                    if value
                },
                states=(
                    _state_records(_get(node, "state_variants", {}))
                    + [
                        state
                        for age_tag, age_raw in (
                            (_get(node, "age_variants", {}) or {}).items()
                            if isinstance(_get(node, "age_variants", {}), Mapping)
                            else []
                        )
                        for state in _state_records(
                            _get(age_raw, "states", {}) if isinstance(age_raw, Mapping) else {},
                            age_id=str(_get(age_raw, "tag") or age_tag or ""),
                        )
                    ]
                ),
            )
        )

    locations = [
        LocationNode(
            location_id=str(location_id),
            name=str(_get(node, "name") or location_id),
            description=str(_get(node, "description") or _get(node, "summary") or ""),
            spatial=LocationSpatialSpec(
                size=str(_get(node, "size") or ""),
                structures=[{"description": str(_get(node, "structures"))}]
                if str(_get(node, "structures") or "").strip()
                else [],
                navigable_areas=[
                    str(item)
                    for item in (_get(_get(node, "floorplan", {}), "zones", []) or [])
                    if isinstance(item, str)
                ],
            ),
        )
        for location_id, node in location_registry.items()
    ]
    props = [
        PropNode(
            prop_id=str(prop_id),
            name=str(_get(node, "name") or prop_id),
            appearance=str(_get(node, "appearance") or _get(node, "description") or ""),
            function=str(_get(node, "use") or ""),
            states=_state_records(_get(node, "state_variants", {})),
        )
        for prop_id, node in prop_registry.items()
    ]

    scene_ids: list[str] = []
    frames_for_scene: dict[str, list[Any]] = {}
    for frame_id in ordered_frame_ids:
        frame = frame_registry[frame_id]
        scene_id = str(_get(frame, "parent_beat_id") or _get(frame, "scene_id") or "scene_1")
        if scene_id not in scene_ids:
            scene_ids.append(scene_id)
        frames_for_scene.setdefault(scene_id, []).append(frame)
    for scene_id in scene_registry:
        if str(scene_id) not in scene_ids:
            scene_ids.append(str(scene_id))

    dialogue: list[DialogueLine] = []
    beats: list[BeatNode] = []
    frames: list[FrameNode] = []
    scenes: list[SceneNode] = []
    story_events: list[EventNode] = []
    dialogue_ids_by_scene: dict[str, list[str]] = {}

    for scene_ordinal, scene_id in enumerate(scene_ids, start=1):
        old_scene = scene_registry.get(scene_id, {})
        old_frames = frames_for_scene.get(scene_id, [])
        cast_ids: list[str] = []
        location_ids: list[str] = []
        prop_ids: list[str] = []
        events: list[SceneEvent] = []
        for local_ordinal, old_frame in enumerate(old_frames, start=1):
            old_frame_id = str(_get(old_frame, "frame_id") or f"{scene_id}_{local_ordinal}")
            beat_id = f"beat__{old_frame_id}"
            visible_cast = [
                str(_get(item, "cast_id") or item)
                for item in (_get(old_frame, "cast_visible", []) or [])
                if str(_get(item, "cast_id") or item) in cast_registry
            ]
            visible_props = [
                str(_get(item, "prop_id") or item)
                for item in (_get(old_frame, "prop_visible", []) or [])
                if str(_get(item, "prop_id") or item) in prop_registry
            ]
            location_id = str(_get(old_frame, "location_id") or _get(old_scene, "primary_location") or "")
            if location_id not in location_registry:
                location_id = ""
            cast_ids.extend(visible_cast)
            prop_ids.extend(visible_props)
            if location_id:
                location_ids.append(location_id)

            beat_dialogue_ids: list[str] = []
            for dialogue_ordinal, line in enumerate(_get(old_frame, "dialogue", []) or [], start=1):
                text = str(_get(line, "text") or _get(line, "raw_line") or "").strip()
                if not text:
                    continue
                dialogue_id = f"dlg__{old_frame_id}__{dialogue_ordinal:02d}"
                speaker_id = str(_get(line, "cast_id") or _get(line, "speaker_tag") or "")
                dialogue.append(
                    DialogueLine(
                        dialogue_id=dialogue_id,
                        speaker_id=speaker_id if speaker_id in cast_registry else "",
                        text=text,
                        delivery=str(_get(line, "tone_delivery") or ""),
                    )
                )
                beat_dialogue_ids.append(dialogue_id)
                dialogue_ids_by_scene.setdefault(scene_id, []).append(dialogue_id)

            initial = str(
                _get(old_frame, "initial_action")
                or _get(old_frame, "narrative_beat")
                or _get(old_frame, "shot_description")
                or ""
            )
            resolving = str(
                _get(old_frame, "resolving_action")
                or _get(old_frame, "transition_action")
                or _get(old_frame, "action_summary")
                or ""
            )
            beats.append(
                BeatNode(
                    beat_id=beat_id,
                    scene_id=scene_id,
                    ordinal=local_ordinal,
                    initial_action=initial,
                    resolving_action=resolving,
                    dialogue_ids=beat_dialogue_ids,
                )
            )
            event_id = "evt_legacy_" + "".join(
                char if char.isalnum() else "_" for char in old_frame_id.lower()
            ).strip("_")
            events.append(SceneEvent(event_id=event_id, summary=initial or resolving))
            story_events.append(
                EventNode(
                    event_id=event_id,
                    ordinal=len(story_events) + 1,
                    summary=initial or resolving,
                )
            )
            ensemble = solve_six_camera_ensemble(
                beat_id, entity_ids=[*visible_cast, *visible_props]
            )
            for camera in ensemble:
                frames.append(
                    FrameNode(
                        frame_id=f"{old_frame_id}__cam_{camera.ordinal:02d}",
                        beat_id=beat_id,
                        scene_id=scene_id,
                        camera_ordinal=camera.ordinal,
                        camera=CameraIntent(
                            role=camera.role,
                            shot_scale=camera.shot_scale,
                            elevation=camera.elevation,
                            azimuth_degrees=camera.azimuth_degrees,
                            target_entity_ids=list(camera.target_entity_ids),
                        ),
                        visible_entity_ids=[*visible_cast, *visible_props],
                        image_prompt=str(_get(old_frame, "image_prompt") or ""),
                    )
                )
        unique_cast = list(dict.fromkeys(cast_ids))
        unique_props = list(dict.fromkeys(prop_ids))
        unique_locations = list(dict.fromkeys(location_ids))
        scenes.append(
            SceneNode(
                scene_id=scene_id,
                ordinal=scene_ordinal,
                title=str(_get(old_scene, "title") or ""),
                summary=str(_get(old_scene, "summary") or _get(old_scene, "synopsis") or ""),
                start=events[0].summary if events else "",
                event_ids=[event.event_id for event in events],
                events=events,
                end=events[-1].summary if events else "",
                cast_ids=unique_cast,
                location_ids=unique_locations,
                prop_ids=unique_props,
                dialogue_ids=dialogue_ids_by_scene.get(scene_id, []),
            )
        )

    creativity = str(_get(project, "creative_freedom") or "balanced").strip().lower()
    if creativity == "unbounded":
        creativity = "creative"
    if creativity not in {"strict", "balanced", "creative"}:
        creativity = "balanced"
    graph_v5 = NarrativeGraphV5(
        project=ProjectNode(
            project_id=str(_get(project, "project_id") or "project"),
            title=str(_get(project, "title") or ""),
            scope="film",
            creativity=creativity,
        ),
        story=StoryNode(
            synopsis=str(_get(project, "extra_details") or ""),
            key_events=[event.event_id for event in story_events],
        ),
        events=story_events,
        world=WorldNode(
            era=str(_get(world, "era") or ""),
            advancements=str(_get(world, "technology_level") or ""),
            description=str(_get(world, "world_description") or ""),
        ),
        cast=cast,
        locations=locations,
        props=props,
        dialogue=dialogue,
        scenes=scenes,
        beats=beats,
        frames=frames,
    )
    return stamp_content_hash(graph_v5)


__all__ = ["v3_to_v5"]
