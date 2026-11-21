from __future__ import annotations

from typing import Iterable

from pydantic import BaseModel

from graph.schema import NarrativeGraph, ProjectNode


class WindowBundle(BaseModel):
    primary_frame_ids: list[str]
    context_frame_ids: list[str]
    all_frame_ids: list[str]
    scene_ids: list[str]
    dialogue_ids: list[str]
    cast_ids: list[str]
    location_ids: list[str]
    prop_ids: list[str]
    graph: NarrativeGraph


def _ordered_unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def _frame_index(graph: NarrativeGraph, frame_id: str) -> int | None:
    try:
        return graph.frame_order.index(frame_id)
    except ValueError:
        return None


def _frames_in_span(graph: NarrativeGraph, start_frame: str, end_frame: str) -> list[str]:
    start = _frame_index(graph, start_frame)
    end = _frame_index(graph, end_frame)
    if start is None or end is None:
        return [fid for fid in [start_frame, end_frame] if fid in graph.frames]
    lo = min(start, end)
    hi = max(start, end)
    return graph.frame_order[lo : hi + 1]


def _clone_project(project: ProjectNode) -> ProjectNode:
    return ProjectNode.model_validate(project.model_dump(mode="json"))


def build_window_bundle(source_graph: NarrativeGraph, primary_frame_count: int) -> WindowBundle:
    unique_frame_order = _ordered_unique(source_graph.frame_order)
    primary_frame_ids = unique_frame_order[:primary_frame_count]
    if not primary_frame_ids:
        raise ValueError("Source graph has no frames to build a window from.")

    all_frame_ids = set(primary_frame_ids)

    first = source_graph.frames.get(primary_frame_ids[0])
    last = source_graph.frames.get(primary_frame_ids[-1])
    if first and first.previous_frame_id:
        all_frame_ids.add(first.previous_frame_id)
    if last and last.next_frame_id:
        all_frame_ids.add(last.next_frame_id)

    dialogue_ids: list[str] = []
    for dialogue_id in _ordered_unique(source_graph.dialogue_order):
        node = source_graph.dialogue[dialogue_id]
        span = _frames_in_span(source_graph, node.start_frame, node.end_frame)
        if any(fid in primary_frame_ids for fid in span):
            dialogue_ids.append(dialogue_id)
            all_frame_ids.update(span)
            all_frame_ids.add(node.primary_visual_frame)
            all_frame_ids.update(node.reaction_frame_ids)

    ordered_frames = [fid for fid in unique_frame_order if fid in all_frame_ids]
    context_frame_ids = [fid for fid in ordered_frames if fid not in primary_frame_ids]

    scene_ids = _ordered_unique(source_graph.frames[fid].scene_id for fid in ordered_frames)
    selected_scenes = [source_graph.scenes[sid] for sid in scene_ids if sid in source_graph.scenes]

    cast_ids = _ordered_unique(
        list(cid for scene in selected_scenes for cid in scene.cast_present)
        + [cs.cast_id for fid in ordered_frames for cs in source_graph.frames[fid].cast_states]
        + [source_graph.dialogue[did].cast_id for did in dialogue_ids]
    )
    prop_ids = _ordered_unique(
        list(pid for scene in selected_scenes for pid in scene.props_present)
        + [ps.prop_id for fid in ordered_frames for ps in source_graph.frames[fid].prop_states]
    )
    location_ids = _ordered_unique(
        [source_graph.frames[fid].location_id for fid in ordered_frames if source_graph.frames[fid].location_id]
        + [scene.location_id for scene in selected_scenes if scene.location_id]
    )

    graph = NarrativeGraph(project=_clone_project(source_graph.project))
    graph.cast = {
        cid: source_graph.cast[cid].model_copy(deep=True)
        for cid in cast_ids
        if cid in source_graph.cast
    }
    graph.locations = {
        lid: source_graph.locations[lid].model_copy(deep=True)
        for lid in location_ids
        if lid in source_graph.locations
    }
    graph.props = {
        pid: source_graph.props[pid].model_copy(deep=True)
        for pid in prop_ids
        if pid in source_graph.props
    }
    graph.scenes = {}
    for scene_id in scene_ids:
        if scene_id not in source_graph.scenes:
            continue
        scene = source_graph.scenes[scene_id].model_copy(deep=True)
        scene.frame_ids = [fid for fid in scene.frame_ids if fid in ordered_frames]
        scene.frame_count = len(scene.frame_ids)
        graph.scenes[scene_id] = scene
    graph.frames = {}
    for frame_id in ordered_frames:
        frame = source_graph.frames[frame_id].model_copy(deep=True)
        if frame.previous_frame_id not in ordered_frames:
            frame.previous_frame_id = None
        if frame.next_frame_id not in ordered_frames:
            frame.next_frame_id = None
        graph.frames[frame_id] = frame
    graph.dialogue = {
        did: source_graph.dialogue[did].model_copy(deep=True)
        for did in dialogue_ids
        if did in source_graph.dialogue
    }
    graph.cast_frame_states = {
        key: state.model_copy(deep=True)
        for key, state in source_graph.cast_frame_states.items()
        if state.frame_id in ordered_frames and state.cast_id in graph.cast
    }
    graph.prop_frame_states = {
        key: state.model_copy(deep=True)
        for key, state in source_graph.prop_frame_states.items()
        if state.frame_id in ordered_frames and state.prop_id in graph.props
    }
    graph.location_frame_states = {
        key: state.model_copy(deep=True)
        for key, state in source_graph.location_frame_states.items()
        if state.frame_id in ordered_frames and state.location_id in graph.locations
    }

    allowed_ids = set(cast_ids) | set(location_ids) | set(prop_ids) | set(scene_ids) | set(ordered_frames) | set(dialogue_ids)
    graph.edges = [
        edge.model_copy(deep=True)
        for edge in source_graph.edges
        if edge.source_id in allowed_ids and edge.target_id in allowed_ids
    ]
    graph.frame_order = ordered_frames
    graph.scene_order = scene_ids
    graph.dialogue_order = _ordered_unique(dialogue_ids)
    graph.seeded_domains = dict(source_graph.seeded_domains)
    graph.frame_completeness = {
        fid: source_graph.frame_completeness.get(fid, {})
        for fid in ordered_frames
        if fid in source_graph.frame_completeness
    }
    graph.total_tokens_used = source_graph.total_tokens_used
    graph.build_log = list(source_graph.build_log)

    return WindowBundle(
        primary_frame_ids=primary_frame_ids,
        context_frame_ids=context_frame_ids,
        all_frame_ids=ordered_frames,
        scene_ids=scene_ids,
        dialogue_ids=dialogue_ids,
        cast_ids=cast_ids,
        location_ids=location_ids,
        prop_ids=prop_ids,
        graph=graph,
    )
