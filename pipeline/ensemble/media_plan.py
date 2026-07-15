"""Scope-aware Phase 5 plans with explicit spike/fallback behavior."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pipeline.graph.v5.models import NarrativeGraphV5, PageNode
from pipeline.ensemble.prompt_stack import read_prompt_module


@dataclass(frozen=True, slots=True)
class ClipRenderPlan:
    beat_id: str
    mode: Literal["multi_frame_cuts", "per_frame_fallback"]
    frame_ids: tuple[str, ...]
    reference_images: tuple[str, ...]
    prompt: str
    duration_seconds: float
    native_audio: bool = True


@dataclass(frozen=True, slots=True)
class Phase5Plan:
    scope: str
    clips: tuple[ClipRenderPlan, ...] = ()
    pages: tuple[PageNode, ...] = ()
    blockers: tuple[str, ...] = ()
    requires_cost_confirmation: bool = True


def _frame_ids(graph: NarrativeGraphV5, beat_id: str) -> list[str]:
    beat = next(item for item in graph.beats if item.beat_id == beat_id)
    selected = [item.frame_id for item in beat.timeline_slot.frames]
    return selected


def _refs(graph: NarrativeGraphV5, beat_id: str, frame_ids: list[str]) -> list[str]:
    frames = {frame.frame_id: frame for frame in graph.frames}
    beat = next(item for item in graph.beats if item.beat_id == beat_id)
    refs: list[str] = []
    for frame_id in frame_ids:
        frame = frames.get(frame_id)
        if frame and frame.image_artifact_id:
            refs.append(frame.image_artifact_id)
    cast = {item.cast_id: item for item in graph.cast}
    props = {item.prop_id: item for item in graph.props}
    for binding in [*beat.cast_states, *beat.prop_states]:
        entity = cast.get(binding.entity_id) or props.get(binding.entity_id)
        if not entity:
            continue
        state = next((item for item in entity.states if item.state_id == binding.state_id), None)
        if state:
            refs.extend(state.reference_artifact_ids)
    location = next((item for item in graph.locations if item.location_id == beat.location_id), None)
    if location:
        refs.extend(
            view.untagged_asset_path or view.asset_path
            for view in location.camera_views
            if view.untagged_asset_path or view.asset_path
        )
    return list(dict.fromkeys(refs))[:7]


def build_phase5_plan(
    graph: NarrativeGraphV5,
    *,
    multi_frame_r2v_verified: bool,
) -> Phase5Plan:
    if graph.project.scope == "comic":
        pages: list[PageNode] = []
        for scene in graph.scenes:
            beats = sorted(
                (item for item in graph.beats if item.scene_id == scene.scene_id),
                key=lambda item: item.ordinal,
            )
            if not beats:
                continue
            page_count = min(4, max(2, (len(beats) + 2) // 3))
            buckets = [[] for _ in range(page_count)]
            for index, beat in enumerate(beats):
                buckets[min(page_count - 1, index * page_count // len(beats))].append(beat)
            for number, bucket in enumerate(buckets, 1):
                pages.append(
                    PageNode(
                        page_id=f"page_{scene.scene_id}_{number:02d}",
                        scene_id=scene.scene_id,
                        number=number,
                        beat_ids=[item.beat_id for item in bucket],
                        frame_ids=[
                            selection.frame_id
                            for item in bucket
                            for selection in item.timeline_slot.frames
                        ],
                    )
                )
        return Phase5Plan(scope="comic", pages=tuple(pages))

    clips: list[ClipRenderPlan] = []
    blockers: list[str] = []
    if not multi_frame_r2v_verified:
        blockers.append("multi-frame R2V cuts unverified; using per-frame subclip fallback")
    for beat in sorted(graph.beats, key=lambda item: (item.scene_id, item.ordinal)):
        selected = _frame_ids(graph, beat.beat_id)
        if not selected:
            blockers.append(f"beat {beat.beat_id} has no curated timeline frames")
            continue
        clips.append(
            ClipRenderPlan(
                beat_id=beat.beat_id,
                mode="multi_frame_cuts" if multi_frame_r2v_verified else "per_frame_fallback",
                frame_ids=tuple(selected),
                reference_images=tuple(_refs(graph, beat.beat_id, selected)),
                prompt=read_prompt_module("shared/R_templates/clip.md").format(
                    resolving_action=beat.resolving_action,
                    performance_notes="; ".join(item.note for item in beat.performance) or "authored beat intent",
                    duration_target=max(1.0, min(10.0, beat.duration_target)),
                ),
                duration_seconds=max(1.0, min(10.0, beat.duration_target)),
            )
        )
    return Phase5Plan(
        scope=graph.project.scope,
        clips=tuple(clips),
        blockers=tuple(blockers),
    )


__all__ = ["ClipRenderPlan", "Phase5Plan", "build_phase5_plan"]
