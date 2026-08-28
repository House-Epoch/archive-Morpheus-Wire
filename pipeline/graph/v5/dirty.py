"""Unified graph/spatial invalidation planner for schema v5."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from pipeline.graph.v5.models import DirtyRecord, NarrativeGraphV5


KIND_ORDER = {name: index for index, name in enumerate(
    ("world", "story", "entity", "scene", "beat", "act", "frame", "clip", "page")
)}


@dataclass(frozen=True, slots=True)
class DirtyTarget:
    kind: str
    target_id: str


def _graph_edges(graph: NarrativeGraphV5) -> dict[DirtyTarget, set[DirtyTarget]]:
    edges: dict[DirtyTarget, set[DirtyTarget]] = {}

    def connect(source: DirtyTarget, target: DirtyTarget) -> None:
        edges.setdefault(source, set()).add(target)

    world = DirtyTarget("world", graph.world.world_id)
    story = DirtyTarget("story", graph.story.story_id)
    for entity in [*graph.cast, *graph.props, *graph.locations, *graph.sublocations]:
        entity_id = getattr(entity, "cast_id", None) or getattr(entity, "prop_id", None) or entity.location_id
        connect(world, DirtyTarget("entity", str(entity_id)))
    for event in graph.events:
        connect(story, DirtyTarget("entity", event.event_id))
    for scene in graph.scenes:
        scene_target = DirtyTarget("scene", scene.scene_id)
        connect(story, scene_target)
        connect(world, scene_target)
        for entity_id in [*scene.cast_ids, *scene.prop_ids, *scene.location_ids, *scene.sublocation_ids]:
            connect(DirtyTarget("entity", entity_id), scene_target)
    for beat in graph.beats:
        beat_target = DirtyTarget("beat", beat.beat_id)
        act_target = DirtyTarget("act", beat.beat_id)
        connect(DirtyTarget("scene", beat.scene_id), beat_target)
        connect(beat_target, act_target)
        if beat.location_id:
            connect(DirtyTarget("entity", beat.location_id), act_target)
        if beat.sublocation_id:
            connect(DirtyTarget("entity", beat.sublocation_id), act_target)
    for frame in graph.frames:
        frame_target = DirtyTarget("frame", frame.frame_id)
        connect(DirtyTarget("act", frame.beat_id), frame_target)
        for entity_id in frame.visible_entity_ids:
            connect(DirtyTarget("entity", entity_id), frame_target)
    for clip in graph.video_clips:
        clip_target = DirtyTarget("clip", clip.clip_id)
        connect(DirtyTarget("beat", clip.beat_id), clip_target)
        for frame_id in dict.fromkeys([*clip.frame_ids, clip.hero_frame_id]):
            if frame_id:
                connect(DirtyTarget("frame", frame_id), clip_target)
    for page in graph.pages:
        page_target = DirtyTarget("page", page.page_id)
        for beat_id in page.beat_ids:
            connect(DirtyTarget("beat", beat_id), page_target)
        page_frame_ids = list(page.frame_ids)
        if not page_frame_ids and page.beat_ids:
            page_beats = set(page.beat_ids)
            page_frame_ids = [
                frame.frame_id for frame in graph.frames if frame.beat_id in page_beats
            ]
        for frame_id in page_frame_ids:
            connect(DirtyTarget("frame", frame_id), page_target)
    return edges


def plan_dirty(
    graph: NarrativeGraphV5,
    *,
    kind: str,
    target_id: str,
    reason: str,
) -> list[DirtyRecord]:
    """Return the minimal downstream set in stable topological order."""
    start = DirtyTarget(kind, target_id)
    edges = _graph_edges(graph)
    queue: deque[DirtyTarget] = deque([start])
    seen: set[DirtyTarget] = set()
    while queue:
        current = queue.popleft()
        if current in seen:
            continue
        seen.add(current)
        queue.extend(sorted(edges.get(current, ()), key=lambda item: (KIND_ORDER[item.kind], item.target_id)))
    ordered = sorted(seen, key=lambda item: (KIND_ORDER.get(item.kind, 99), item.target_id))
    return [
        DirtyRecord(
            kind=item.kind,  # type: ignore[arg-type]
            target_id=item.target_id,
            reason=reason,
            source_id=target_id if item != start else "",
        )
        for item in ordered
    ]


__all__ = ["DirtyTarget", "plan_dirty"]
