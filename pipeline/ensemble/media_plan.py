"""Scope-aware Phase 5 plans with explicit spike/fallback behavior."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from pipeline.graph.v5.models import BeatNode, NarrativeGraphV5, PageNode
from pipeline.ensemble.prompt_stack import read_prompt_module
from pipeline.media_style import resolve_media_style_prefix
from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config


# Scopes whose deliverable requires rendering video clips. A comic's
# deliverable is the printed page, so comic never joins this set.
VIDEO_RENDER_SCOPES = frozenset({"film", "short_story", "music_video", "trailer"})

# Scopes that render individual frame images. A comic draws each page in one
# call from the page's authored panel prose (Story Atom's `pages` phase
# replaced beats and frames for that scope), so rendering the panels
# separately would pay for images nothing consumes — the page is the render
# unit, not a composite of them.
FRAME_RENDER_SCOPES = frozenset({"film", "short_story", "music_video", "trailer"})


def video_render_scope_active(
    graph: NarrativeGraphV5,
    project_dir: Path | str | None = None,
) -> bool:
    """Whether the active scope mix renders video clips (and so spends on them).

    The single shared definition of the comic-only check: scopes are derived
    exactly as the media runtime derives them — the graph's scalar primary
    scope plus the onboarding ``projectScopes`` list when ``project_dir`` is
    given. Callers must not infer comic-only from an empty clip selection; an
    active video scope with no curated timeline frames is a conflict, not a
    skip.
    """
    config = read_onboarding_config(Path(project_dir)) if project_dir is not None else {}
    scopes = active_project_scopes(config, graph.project.scope)
    return bool(VIDEO_RENDER_SCOPES & set(scopes))


def frame_render_scope_active(
    graph: NarrativeGraphV5,
    project_dir: Path | str | None = None,
) -> bool:
    """Whether the active scope mix renders individual frame images.

    False only for a comic-only mix, whose pages are drawn whole. A mix that
    also ships film or a trailer still renders frames for those lanes, and the
    comic pages simply gain the panel artwork as extra references.
    """
    config = read_onboarding_config(Path(project_dir)) if project_dir is not None else {}
    scopes = active_project_scopes(config, graph.project.scope)
    return bool(FRAME_RENDER_SCOPES & set(scopes))


def comic_render_scope_active(
    graph: NarrativeGraphV5,
    project_dir: Path | str | None = None,
) -> bool:
    """Whether the active scope mix ships the comic deliverable (pages zip + PDF).

    Mirrors :func:`video_render_scope_active`: scopes are the graph's scalar
    primary scope plus the onboarding ``projectScopes`` list when
    ``project_dir`` is given.
    """
    config = read_onboarding_config(Path(project_dir)) if project_dir is not None else {}
    scopes = active_project_scopes(config, graph.project.scope)
    return "comic" in scopes


def narrative_beat_order(graph: NarrativeGraphV5) -> list[BeatNode]:
    """Beats in story order: scenes by numeric ordinal, then beats by scene-local ordinal.

    Scene IDs are agent-authored strings with no ordering guarantee, so they must
    never be used as a sort key; unknown scene_ids sort last to stay fail-safe.
    """
    scene_ordinals = {scene.scene_id: scene.ordinal for scene in graph.scenes}
    unknown = len(scene_ordinals) + 1
    return sorted(
        graph.beats,
        key=lambda item: (scene_ordinals.get(item.scene_id, unknown), item.ordinal),
    )


@dataclass(frozen=True, slots=True)
class ClipRenderPlan:
    beat_id: str
    mode: Literal["multi_frame_cuts", "per_frame_fallback"]
    frame_ids: tuple[str, ...]
    reference_images: tuple[str, ...]
    prompt: str
    duration_seconds: float
    native_audio: bool = True
    # First-class VideoClipNode id when planned via pack_frames_into_clips.
    clip_id: str = ""
    # Dialogue lines already placed in timed windows (optional; empty → beat script).
    dialogue_text: str = ""


@dataclass(frozen=True, slots=True)
class Phase5Plan:
    scope: str
    clips: tuple[ClipRenderPlan, ...] = ()
    pages: tuple[PageNode, ...] = ()
    blockers: tuple[str, ...] = ()
    requires_cost_confirmation: bool = True
    # Active scope passes (primary first). Empty means legacy single-scope.
    scopes: tuple[str, ...] = ()
    # trailer_cut-selected subset of clips; populated when trailer is active.
    trailer_clips: tuple[ClipRenderPlan, ...] = ()


def timeline_selected_frame_ids(beat: BeatNode) -> tuple[str, ...]:
    """The frames a beat contributes to a deliverable.

    The two TimelineSlot fields are NOT interchangeable:

    * ``frames`` is the curated selection -- what the timeline actually uses.
    * ``frame_ids`` is the beat's authored candidate pool, which is normally
      larger (six camera roles per beat in the story-order fixture).

    So this falls back, it does not union: a curated selection always wins,
    and the pool is only consulted when nothing was curated. Same idiom as
    pipeline/testbed/evidence.py.

    The fallback exists because an uncurated beat is not the same as a beat
    with no frames. A live comic reached the timeline gate with all 60 beats
    holding a populated ``frame_ids`` and an empty ``frames``: every
    mechanical page came out with zero panels, comic_page_render_set filtered
    them all away, and the gate failed with "pages plan has no payable
    items" -- 64 frames rendered and stamped to the graph with no reachable
    deliverable.
    """
    curated = [item.frame_id for item in beat.timeline_slot.frames if item.frame_id]
    if curated:
        return tuple(dict.fromkeys(curated))
    return tuple(dict.fromkeys(value for value in beat.timeline_slot.frame_ids if value))


def _frame_ids(graph: NarrativeGraphV5, beat_id: str) -> list[str]:
    beat = next(item for item in graph.beats if item.beat_id == beat_id)
    return list(timeline_selected_frame_ids(beat))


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
    refs.extend(_beat_location_refs(graph, beat))
    return list(dict.fromkeys(refs))[:7]


def _beat_location_refs(graph: NarrativeGraphV5, beat: BeatNode) -> list[str]:
    """Location conditioning for a clip: the beat's SUBLOCATION TOUR GRID.

    Spec (clip_handler input images): "cast, sublocation grid, and props". This
    used to read graph.locations only -- never graph.sublocations -- and then
    extend with individual camera_view cell crops rather than the grid plate.
    Two problems: the grid is the coherent multi-angle reference R2V needs
    (single cells lose the spatial grounding), and since main locations stopped
    rendering a redundant grid of their own, roots carry no camera_views at all,
    so the clip lane was shipping NO location reference whatsoever.

    Falls back through the parent's base plate so a beat without a resolvable
    sublocation still conditions on its location.
    """
    sublocation_id = str(getattr(beat, "sublocation_id", "") or "").strip()
    location_id = str(getattr(beat, "location_id", "") or "").strip()
    sublocations = list(getattr(graph, "sublocations", None) or [])

    node = None
    if sublocation_id:
        node = next(
            (item for item in sublocations if item.location_id == sublocation_id), None
        )
    if node is None and location_id:
        # Beat pinned only to the main location: any of its sublocations still
        # describes the space better than the establishing plate.
        node = next(
            (
                item
                for item in sublocations
                if str(getattr(item, "parent_location_id", "") or "") == location_id
            ),
            None,
        )

    refs: list[str] = []
    if node is not None:
        spatial = getattr(node, "spatial", None)
        refs.extend(
            str(artifact)
            for artifact in (getattr(spatial, "grid_artifact_ids", None) or [])
            if str(artifact or "").strip()
        )
    if refs:
        return refs

    root = next(
        (item for item in graph.locations if item.location_id == location_id), None
    )
    if root is None:
        return refs
    spatial = getattr(root, "spatial", None)
    refs.extend(
        str(artifact)
        for artifact in (getattr(spatial, "grid_artifact_ids", None) or [])
        if str(artifact or "").strip()
    )
    identity = str(getattr(root, "uploaded_base_identity", "") or "").strip()
    if identity:
        refs.append(identity)
    return refs


def _clip_prompt(graph: NarrativeGraphV5, beat_id: str, frame_ids: list[str]) -> str:
    beat = next(item for item in graph.beats if item.beat_id == beat_id)
    frames = {frame.frame_id: frame for frame in graph.frames}
    cast_names = {item.cast_id: item.name or item.cast_id for item in graph.cast}
    dialogue = {item.dialogue_id: item for item in graph.dialogue}
    visible_cast = list(
        dict.fromkeys(
            entity_id
            for frame_id in frame_ids
            for entity_id in (frames.get(frame_id).visible_entity_ids if frames.get(frame_id) else [])
            if entity_id in cast_names
        )
    )
    if not visible_cast:
        visible_cast = list(
            dict.fromkeys(
                [item.cast_id for item in beat.performance]
                + [item.entity_id for item in beat.cast_states]
            )
        )
    # Everyone who speaks in this beat, in the order the frames show them. The
    # frames carry the line-to-shot binding a beat rollup cannot, so a two-hander
    # names the character who opens the exchange first; the rollup follows as the
    # mop-up for any line no frame claimed. The words themselves are NOT put in
    # this prompt — the handler prefixes `dialogue_text` ahead of the motion
    # prompt and slims a DIALOGUE section back out of it, so naming the lines
    # here would ship every one of them twice.
    speaker_ids = [
        dialogue_id
        for frame_id in frame_ids
        for dialogue_id in (frames[frame_id].dialogue_ids if frame_id in frames else [])
    ] + list(beat.dialogue_ids)
    speakers = list(
        dict.fromkeys(
            cast_names.get(dialogue[item_id].speaker_id, dialogue[item_id].speaker_id)
            for item_id in speaker_ids
            if item_id in dialogue and dialogue[item_id].speaker_id
        )
    )
    duration = max(1.0, min(10.0, beat.duration_target))
    prompt = read_prompt_module("shared/R_templates/video_beat.md").format(
        beat=beat,
        beat_id=beat.beat_id,
        cast_visible=", ".join(cast_names.get(item, item) for item in visible_cast) or "none",
        speaker=", ".join(speakers),
        style_token_qualities=resolve_media_style_prefix(
            graph.project.media_style_prefix, graph.project.media_style
        ),
        s=f"{duration:g}",
    )
    if not speakers:
        prompt = "\n".join(
            line for line in prompt.splitlines() if not line.startswith("[if dialogue]")
        )
    return prompt


def _active_scopes(graph: NarrativeGraphV5, scopes: Sequence[str] | None) -> tuple[str, ...]:
    ordered = [str(item or "").strip().lower() for item in (scopes or ()) if str(item or "").strip()]
    if not ordered:
        ordered = [graph.project.scope]
    return tuple(dict.fromkeys(ordered))


def _comic_pages(graph: NarrativeGraphV5) -> tuple[PageNode, ...]:
    pages: list[PageNode] = []
    for scene in sorted(graph.scenes, key=lambda item: item.ordinal):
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
                        frame_id
                        for item in bucket
                        for frame_id in timeline_selected_frame_ids(item)
                    ],
                )
            )
    return tuple(pages)


def page_panel_frame_ids(graph: NarrativeGraphV5, page: PageNode) -> tuple[str, ...]:
    """Frames composing a page's panels: authored frame_ids, else the page
    beats' timeline-curated selections."""
    if page.frame_ids:
        return tuple(dict.fromkeys(page.frame_ids))
    beats = {beat.beat_id: beat for beat in graph.beats}
    return tuple(
        dict.fromkeys(
            frame_id
            for beat_id in page.beat_ids
            if beat_id in beats
            for frame_id in timeline_selected_frame_ids(beats[beat_id])
        )
    )


def comic_page_render_set(
    graph: NarrativeGraphV5,
    *,
    scopes: Sequence[str] | None = None,
) -> tuple[PageNode, ...]:
    """The pages the comic deliverable renders and spend prices — one definition.

    Authored ``graph.pages`` (the phase-5 page_batch checkpoint) win over the
    mechanical scene buckets. Zero-panel pages are excluded here rather than at
    render time so the paid page count and the spend plan's expected items can
    never diverge. Empty when comic is not an active scope.
    """
    active = _active_scopes(graph, scopes)
    if "comic" not in active:
        return ()
    pages = tuple(graph.pages) or _comic_pages(graph)
    return tuple(page for page in pages if page_panel_frame_ids(graph, page))


def build_phase5_plan(
    graph: NarrativeGraphV5,
    *,
    multi_frame_r2v_verified: bool,
    scopes: Sequence[str] | None = None,
) -> Phase5Plan:
    """Additive per-scope Phase 5 plan.

    The film base pass (per-beat clip plans) always runs: comic pages cite
    beat frames and trailer_cut selects from the same beats, so every scope
    mix — and spend planning, which prices ``clips`` from this plan — sees the
    identical clip superset. The comic pass adds mechanical page buckets when
    active. ``scopes`` defaults to the graph's scalar primary scope; callers
    with a multi-scope onboarding_config pass the full active list.
    """
    active = _active_scopes(graph, scopes)
    clips: list[ClipRenderPlan] = []
    blockers: list[str] = []
    # The R2V spike only blocks scope mixes that render video; comic-only
    # projects ship pages, so the unverified-cuts caveat must not surface.
    if not multi_frame_r2v_verified and VIDEO_RENDER_SCOPES & set(active):
        blockers.append("multi-frame R2V cuts unverified; using per-frame subclip fallback")
    for beat in narrative_beat_order(graph):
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
                prompt=_clip_prompt(graph, beat.beat_id, selected),
                duration_seconds=max(1.0, min(10.0, beat.duration_target)),
            )
        )
    return Phase5Plan(
        scope=active[0],
        clips=tuple(clips),
        pages=_comic_pages(graph) if "comic" in active else (),
        blockers=tuple(blockers),
        scopes=active,
    )


def scoped_render_plan(
    graph: NarrativeGraphV5,
    *,
    multi_frame_r2v_verified: bool,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
) -> Phase5Plan:
    """Scope-filtered Phase 5 selection: exactly what render and spend touch.

    Comic-only mixes keep the film base clip superset plan-only (pages are the
    deliverable), so ``clips`` empties. When trailer is active, the authored
    trailer_cut selection (``reports/scope_authoring.json``) populates
    ``trailer_clips`` and replaces ``clips`` for film-less mixes; without a
    ``project_dir`` — or before phase 5 wrote the selection — the film
    superset stands in.
    """
    plan = build_phase5_plan(
        graph, multi_frame_r2v_verified=multi_frame_r2v_verified, scopes=scopes
    )
    active = set(plan.scopes)
    if "trailer" not in active:
        if not active & VIDEO_RENDER_SCOPES:
            return replace(plan, clips=())
        return plan

    if project_dir is None:
        return plan
    selection_path = Path(project_dir) / "reports" / "scope_authoring.json"
    if not selection_path.is_file():
        return plan
    try:
        authoring = json.loads(selection_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return plan
    if not isinstance(authoring, dict):
        # Valid JSON that is not an object (a bare list, say) used to reach
        # .get() and raise AttributeError here, failing the render outright.
        # The documented contract for an unusable selection is "fall back to the
        # film superset", which is also what workspace_progress_v5's gate does,
        # so a malformed file must degrade rather than crash phase 5.
        return plan
    # Multi-scope runs nest the trailer output; single-scope legacy files
    # keep the trailer_cut output (and its "slots") at the top level.
    trailer_authoring = (
        authoring.get("trailer") if isinstance(authoring.get("trailer"), dict) else authoring
    )
    selected_beats = [
        str(slot.get("beat") or "").strip()
        for slot in (trailer_authoring.get("slots") or [])
        if isinstance(slot, dict) and str(slot.get("beat") or "").strip()
    ]

    if not selected_beats:
        return plan
    clips_by_beat = {item.beat_id: item for item in plan.clips}
    ordered: list[ClipRenderPlan] = []
    seen: set[str] = set()
    for beat_id in selected_beats:
        if beat_id in clips_by_beat and beat_id not in seen:
            ordered.append(clips_by_beat[beat_id])
            seen.add(beat_id)
    plan = replace(plan, trailer_clips=tuple(ordered))
    if "film" not in active:
        plan = replace(plan, clips=tuple(ordered))
    return plan


__all__ = [
    "ClipRenderPlan",
    "FRAME_RENDER_SCOPES",
    "Phase5Plan",
    "VIDEO_RENDER_SCOPES",
    "build_phase5_plan",
    "comic_page_render_set",
    "comic_render_scope_active",
    "frame_render_scope_active",
    "narrative_beat_order",
    "page_panel_frame_ids",
    "scoped_render_plan",
    "video_render_scope_active",
]
