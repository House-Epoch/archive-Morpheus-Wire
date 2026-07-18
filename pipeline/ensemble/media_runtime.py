"""Native v0.2.1 media executor — renders Studio media directly from graph-v5.

Replaces the retired legacy-orchestrator "compatibility" pass: references,
frames, and clips are produced by driving the pipeline handlers in-process
against the direct graph, then writing artifact paths back onto the v5 nodes
the Studio surfaces read (``CastNode.states[].reference_artifact_ids``,
``LocationCameraView.asset_path``, ``FrameNode.image_artifact_id``,
``VideoClipNode.video_artifact_id``).
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from pipeline.ensemble.media_plan import Phase5Plan, build_phase5_plan, narrative_beat_order
from pipeline.ensemble.prompt_stack import read_prompt_module
from pipeline.graph.v5.models import NarrativeGraphV5, VideoClipNode
from pipeline.graph.progress_markers import (
    emit_activity,
    emit_checkpoint,
    emit_substage,
)
from pipeline.handlers import get_handler
from pipeline.handlers.models import (
    CastImageInput,
    FrameInput,
    LocationGridInput,
    VideoClipInput,
)


class MediaRuntimeError(RuntimeError):
    """A media render failed in a way the operation cannot recover from."""


@dataclass
class MediaRenderReport:
    operation: str
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "renderedCount": len(self.rendered),
            "rendered": self.rendered,
            "skipped": self.skipped,
            "failures": self.failures,
        }


def _fields_line(values: dict[str, str]) -> str:
    return ", ".join(f"{key} {value}" for key, value in values.items() if value)


@dataclass
class _RenderProgress:
    """Emit durable item-level progress for the worker bridge."""

    phase: int
    stage: str
    label: str
    total: int
    done: int = 0

    def __post_init__(self) -> None:
        emit_substage(phase=self.phase, stage=self.stage, label=self.label, total=self.total)

    def start(self, *, kind: str, item_id: str, action: str) -> None:
        emit_activity(
            kind=kind,
            id=item_id,
            action=action,
            done=self.done,
            total=self.total,
        )

    def finish(
        self,
        *,
        kind: str,
        item_id: str,
        status: str,
        path: str = "",
        error_type: str = "",
    ) -> None:
        self.done += 1
        emit_checkpoint(
            kind=kind,
            id=item_id,
            status=status,
            path=path,
            error_type=error_type,
            done=self.done,
            total=self.total,
        )


class EnsembleMediaRuntime:
    """Drive the render handlers against a loaded :class:`EnsemblePipeline`."""

    def __init__(
        self,
        pipeline: Any,
        *,
        replicate_token: str | None = None,
        xai_key: str | None = None,
        handler_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.pipeline = pipeline
        self.project_dir = Path(pipeline.project_dir)
        self.replicate_token = (
            replicate_token
            if replicate_token is not None
            else str(os.getenv("REPLICATE_API_TOKEN") or "")
        )
        self.xai_key = xai_key if xai_key is not None else str(os.getenv("XAI_API_KEY") or "")
        # Resolved at call time so tests can monkeypatch the module factory.
        self.handler_factory = handler_factory or get_handler

    # ── shared helpers ──────────────────────────────────────────────────

    def _graph(self) -> NarrativeGraphV5:
        return self.pipeline._graph()

    def _handler(self, name: str) -> Any:
        return self.handler_factory(
            name,
            replicate_token=self.replicate_token,
            xai_key=self.xai_key,
        )

    def _style(self) -> tuple[str, str]:
        project = self._graph().project
        return project.media_style or "live_clear", (
            project.media_style_prefix or project.media_style or "the approved project style token"
        )

    def _phase5_render_plan(self, *, multi_frame_r2v_verified: bool = False) -> Phase5Plan:
        """Load the scope-authoring selection before spending on media."""
        graph = self._graph()
        plan = build_phase5_plan(
            graph,
            multi_frame_r2v_verified=multi_frame_r2v_verified,
        )
        if graph.project.scope != "trailer":
            return plan

        selection_path = self.project_dir / "reports" / "scope_authoring.json"
        if not selection_path.is_file():
            return plan
        try:
            authoring = json.loads(selection_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return plan
        selected_beats = {
            str(slot.get("beat") or "").strip()
            for slot in (authoring.get("slots") or [])
            if isinstance(slot, dict) and str(slot.get("beat") or "").strip()
        }

        if not selected_beats:
            return plan
        return replace(
            plan,
            clips=tuple(item for item in plan.clips if item.beat_id in selected_beats),
        )

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.project_dir).as_posix()

    @staticmethod
    def _relocate(source: Path, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != target.resolve():
            shutil.move(str(source), str(target))
        return target

    # ── references (R-REF-CAST / R-REF-PROP / R-REF-LOC) ────────────────

    async def render_references(self) -> MediaRenderReport:
        report = MediaRenderReport(operation="reference_build")
        graph = self._graph()
        total = sum(max(1, len(cast.states)) for cast in graph.cast)
        total += len(graph.props) + len(graph.locations)
        progress = _RenderProgress(4, "references", "Rendering entity references", total)
        await self._render_cast_references(report, progress)
        await self._render_prop_references(report, progress)
        await self._render_location_references(report, progress)
        self.pipeline._save_graph()
        return report

    def _cast_prompt(self, cast: Any, state: Any) -> str:
        template = read_prompt_module("shared/R_templates/ref_cast.md")
        _, style = self._style()
        identity = _fields_line(dict(cast.genotype))
        phenotype = _fields_line(dict(cast.phenotype))
        wardrobe = _fields_line(dict(state.wardrobe)) if state is not None else ""
        lines = [
            template.splitlines()[0].replace("{style_token_qualities}", style),
            f"Subject: {cast.name or cast.cast_id} — {identity}; {cast.age}; {phenotype}.",
        ]
        if state is not None and wardrobe:
            lines.append(f'Wardrobe state "{state.state_id}": {wardrobe}.')
        lines.append(
            "Neutral pose, full body, front three-quarter view, flat even lighting, "
            "plain neutral background. Must read clearly at small sizes."
        )
        return "\n".join(lines)

    async def _render_cast_references(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None = None,
    ) -> None:
        graph = self._graph()
        media_style, _ = self._style()
        for cast in graph.cast:
            base_state = cast.states[0] if cast.states else None
            if progress:
                progress.start(kind="cast", item_id=cast.cast_id, action="reference")
            composite_rel = f"cast/composites/{cast.cast_id}_ref.png"
            composite = self.project_dir / composite_rel
            # The graph record is the idempotency authority: the worker's
            # unlink-after-sync removes local media once published, so a
            # missing file with a recorded artifact id means "done".
            already_recorded = bool(
                base_state is not None
                and composite_rel in base_state.reference_artifact_ids
            )
            if not composite.exists() and not already_recorded:
                handler = self._handler("cast_image")
                async with handler:
                    output = await handler.generate(
                        CastImageInput(
                            cast_id=cast.cast_id,
                            prompt=self._cast_prompt(cast, base_state),
                            media_style=media_style,
                            output_dir=self.project_dir,
                        )
                    )
                if not output.image_path:
                    report.failures.append(f"cast:{cast.cast_id}")
                    if progress:
                        progress.finish(kind="cast", item_id=cast.cast_id, status="failed", error_type="empty_output")
                    continue
                report.rendered.append(composite_rel)
            else:
                report.skipped.append(composite_rel)
            if base_state is not None and composite_rel not in base_state.reference_artifact_ids:
                base_state.reference_artifact_ids.append(composite_rel)
            if progress:
                progress.finish(
                    kind="cast",
                    item_id=cast.cast_id,
                    status="succeeded",
                    path=composite_rel,
                )
            # Per-state wardrobe variants beyond the base state.
            for state in cast.states[1:]:
                variant_rel = f"cast/variants/{cast.cast_id}_{state.state_id}.png"
                variant = self.project_dir / variant_rel
                if progress:
                    progress.start(kind="cast_state", item_id=f"{cast.cast_id}:{state.state_id}", action="reference")
                if not variant.exists() and variant_rel not in state.reference_artifact_ids:
                    handler = self._handler("cast_image")
                    async with handler:
                        output = await handler.generate(
                            CastImageInput(
                                cast_id=cast.cast_id,
                                prompt=self._cast_prompt(cast, state),
                                media_style=media_style,
                                output_dir=self.project_dir,
                            )
                        )
                    if not output.image_path:
                        report.failures.append(f"cast:{cast.cast_id}:{state.state_id}")
                        if progress:
                            progress.finish(
                                kind="cast_state",
                                item_id=f"{cast.cast_id}:{state.state_id}",
                                status="failed",
                                error_type="empty_output",
                            )
                        continue
                    self._relocate(Path(output.image_path), variant)
                    report.rendered.append(variant_rel)
                else:
                    report.skipped.append(variant_rel)
                if variant_rel not in state.reference_artifact_ids:
                    state.reference_artifact_ids.append(variant_rel)
                if progress:
                    progress.finish(
                        kind="cast_state",
                        item_id=f"{cast.cast_id}:{state.state_id}",
                        status="succeeded",
                        path=variant_rel,
                    )

    async def _render_prop_references(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None = None,
    ) -> None:
        graph = self._graph()
        media_style, style = self._style()
        template = read_prompt_module("shared/R_templates/ref_prop.md")
        for prop in graph.props:
            target_rel = f"props/generated/{prop.prop_id}.png"
            target = self.project_dir / target_rel
            if progress:
                progress.start(kind="prop", item_id=prop.prop_id, action="reference")
            already_recorded = bool(
                prop.states and target_rel in prop.states[0].reference_artifact_ids
            )
            if target.exists() or already_recorded:
                report.skipped.append(target_rel)
            else:
                prompt = (
                    template.splitlines()[0].replace("{style_token_qualities}", style)
                    + f"\nSubject: {prop.name or prop.prop_id} — {prop.appearance}. "
                    + f"Function: {prop.function}."
                    + "\nIsolated on plain neutral background, three-quarter view, even lighting."
                )
                handler = self._handler("cast_image")
                async with handler:
                    output = await handler.generate(
                        CastImageInput(
                            cast_id=prop.prop_id,
                            prompt=prompt,
                            media_style=media_style,
                            output_dir=self.project_dir,
                        )
                    )
                if not output.image_path:
                    report.failures.append(f"prop:{prop.prop_id}")
                    if progress:
                        progress.finish(kind="prop", item_id=prop.prop_id, status="failed", error_type="empty_output")
                    continue
                self._relocate(Path(output.image_path), target)
                report.rendered.append(target_rel)
            if prop.states and target_rel not in prop.states[0].reference_artifact_ids:
                prop.states[0].reference_artifact_ids.append(target_rel)
            if progress:
                progress.finish(kind="prop", item_id=prop.prop_id, status="succeeded", path=target_rel)

    def _construct_env(self, location: Any) -> tuple[dict[str, Any] | None, str]:
        ref = location.spatial_construct
        construct_path = self.project_dir / (ref.canonical_path or "")
        if not ref.canonical_path or not construct_path.is_file():
            return None, ref.construct_hash
        try:
            payload = json.loads(construct_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None, ref.construct_hash
        env = payload.get("engine_env")
        return (env if isinstance(env, dict) else None), ref.construct_hash

    async def _render_location_references(
        self,
        report: MediaRenderReport,
        progress: _RenderProgress | None = None,
    ) -> None:
        graph = self._graph()
        media_style, _ = self._style()
        for location in graph.locations:
            if progress:
                progress.start(kind="location", item_id=location.location_id, action="reference")
            if location.camera_views and all(
                view.asset_path for view in location.camera_views
            ):
                report.skipped.append(f"location:{location.location_id}")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location.location_id,
                        status="succeeded",
                        path=f"locations/primary/{location.location_id}.png",
                    )
                continue
            env, construct_hash = self._construct_env(location)
            handler = self._handler("location_grid")
            async with handler:
                output = await handler.generate(
                    LocationGridInput(
                        location_id=location.location_id,
                        prompt=(
                            f"{location.name or location.location_id} — {location.description} — "
                            f"era {graph.world.era}, {graph.world.advancements}"
                        ),
                        template_type=(
                            "interior"
                            if any(v.view_class == "interior" for v in location.camera_views)
                            else "exterior"
                        ),
                        media_style=media_style,
                        output_dir=self.project_dir,
                        construct_env=env,
                        construct_hash=construct_hash,
                    )
                )
            if not output.image_path:
                report.failures.append(f"location:{location.location_id}")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location.location_id,
                        status="failed",
                        error_type="empty_output",
                    )
                continue
            report.rendered.append(self._rel(Path(output.image_path)))
            grid_artifact = self._rel(Path(output.image_path))
            if grid_artifact not in location.spatial.grid_artifact_ids:
                location.spatial.grid_artifact_ids.append(grid_artifact)
            # Deterministic cell -> camera-view attachment: sorted variant cells
            # cycle across the nine walkthrough views so every view carries a
            # rendered reference and media_plan._refs stops seeing blanks.
            variants = [
                self._rel(Path(path)) for _, path in sorted(output.variant_paths.items())
            ]
            rough_rel = (
                self._rel(Path(output.rough_grid_path)) if output.rough_grid_path else ""
            )
            for index, view in enumerate(location.camera_views):
                if variants:
                    view.asset_path = variants[index % len(variants)]
                else:
                    view.asset_path = grid_artifact
                view.untagged_asset_path = rough_rel or view.asset_path
            if progress:
                progress.finish(
                    kind="location",
                    item_id=location.location_id,
                    status="succeeded",
                    path=grid_artifact,
                )

    # ── frames (mechanical 2x4 solve -> timeline-selected renders) ──────

    def _frame_reference_images(self, graph: NarrativeGraphV5, frame: Any) -> list[Path]:
        refs: list[Path] = []
        if frame.previs_artifact_id:
            previs = self.project_dir / frame.previs_artifact_id
            if previs.exists():
                refs.append(previs)
        views = {
            view.view_id: view
            for location in [*graph.locations, *graph.sublocations]
            for view in location.camera_views
        }
        for view_id in frame.selected_location_view_ids:
            view = views.get(view_id)
            if view and view.asset_path:
                refs.append(self.project_dir / view.asset_path)
                break
        cast_ids = {item.cast_id for item in graph.cast}
        prop_ids = {item.prop_id for item in graph.props}
        state_by_entity: dict[str, str] = {
            binding.entity_id: binding.state_id for binding in frame.bound_states
        }
        for entity_id in frame.visible_entity_ids:
            if entity_id in cast_ids:
                state_id = state_by_entity.get(entity_id, "")
                cast = next(item for item in graph.cast if item.cast_id == entity_id)
                base = cast.states[0].state_id if cast.states else ""
                rel = (
                    f"cast/composites/{entity_id}_ref.png"
                    if not state_id or state_id == base
                    else f"cast/variants/{entity_id}_{state_id}.png"
                )
                refs.append(self.project_dir / rel)
            elif entity_id in prop_ids:
                refs.append(self.project_dir / f"props/generated/{entity_id}.png")
        return [item for item in dict.fromkeys(refs) if item.exists()]

    async def _render_beat_grid(
        self,
        graph: NarrativeGraphV5,
        beat: Any,
        frames: list[Any],
    ) -> dict[str, str] | None:
        """Generate and slice one 2x4 contact sheet for a six-frame beat.

        The individual-frame path remains a compatibility fallback for older
        projects without a native previs image or for a handler returning an
        invalid grid. A valid direct run therefore makes one image request per
        beat and persists the six authored cells plus two alternates.
        """
        if len(frames) != 6:
            return None
        from pipeline.frame_grid import FrameGridError, build_beat_grid_packet, slice_beat_grid

        packets = [
            (
                frame.frame_id,
                {
                    "prompt": frame.image_prompt,
                    "reference_images": [str(path) for path in self._frame_reference_images(graph, frame)],
                },
            )
            for frame in frames
        ]
        try:
            grid_packet = build_beat_grid_packet(beat.beat_id, packets)
        except FrameGridError:
            return None
        grid_path = self.project_dir / f"frames/grids/{beat.beat_id}_4k_grid.png"
        if not grid_path.exists():
            handler = self._handler("frame")
            async with handler:
                output = await handler.generate(
                    FrameInput(
                        frame_id=f"{beat.beat_id}_grid",
                        prompt=grid_packet["prompt"],
                        prompt_sheet_nodes_text=grid_packet["prompt_sheet_nodes_text"],
                        reference_images=[Path(path) for path in grid_packet["reference_images"]],
                        output_dir=self.project_dir,
                    )
                )
            if not output.image_path:
                return None
            try:
                self._relocate(Path(output.image_path), grid_path)
            except OSError:
                return None
        try:
            return slice_beat_grid(
                grid_path,
                beat_id=beat.beat_id,
                frame_ids=[frame.frame_id for frame in frames],
                project_dir=self.project_dir,
            )
        except (FrameGridError, OSError):
            return None

    async def render_frames(self) -> MediaRenderReport:
        report = MediaRenderReport(operation="frame_generation")
        graph = self._graph()
        # Render every deterministic camera candidate in beat order. The
        # timeline selection is a playback/hero decision and may contain only
        # two curated frames; it must not reduce the six-frame contact sheet
        # generated for each beat.
        frames_by_beat = {
            beat.beat_id: [frame for frame in graph.frames if frame.beat_id == beat.beat_id]
            for beat in narrative_beat_order(graph)
        }
        frames = [frame for beat in narrative_beat_order(graph) for frame in frames_by_beat[beat.beat_id]]
        progress = _RenderProgress(5, "frames", "Rendering composed frames", len(frames))
        for beat in narrative_beat_order(graph):
            beat_frames = frames_by_beat[beat.beat_id]
            grid_output = await self._render_beat_grid(graph, beat, beat_frames)
            if grid_output is not None:
                for frame in beat_frames:
                    progress.start(kind="frame", item_id=frame.frame_id, action="generate")
                    frame.image_artifact_id = grid_output[frame.frame_id]
                    report.rendered.append(frame.image_artifact_id)
                    progress.finish(
                        kind="frame",
                        item_id=frame.frame_id,
                        status="succeeded",
                        path=frame.image_artifact_id,
                    )
                continue
            for frame in beat_frames:
                if progress:
                    progress.start(kind="frame", item_id=frame.frame_id, action="generate")
                target_rel = f"frames/composed/{frame.frame_id}_gen.png"
                if frame.image_artifact_id or (self.project_dir / target_rel).exists():
                    frame.image_artifact_id = frame.image_artifact_id or target_rel
                    report.skipped.append(target_rel)
                    progress.finish(
                        kind="frame",
                        item_id=frame.frame_id,
                        status="succeeded",
                        path=target_rel,
                    )
                    continue
                references = self._frame_reference_images(graph, frame)
                handler = self._handler("frame")
                async with handler:
                    output = await handler.generate(
                        FrameInput(
                            frame_id=frame.frame_id,
                            prompt=frame.image_prompt,
                            reference_images=references,
                            output_dir=self.project_dir,
                        )
                    )
                if not output.image_path:
                    report.failures.append(f"frame:{frame.frame_id}")
                    progress.finish(
                        kind="frame",
                        item_id=frame.frame_id,
                        status="failed",
                        error_type="empty_output",
                    )
                    continue
                frame.image_artifact_id = self._rel(Path(output.image_path))
                report.rendered.append(frame.image_artifact_id)
                progress.finish(
                    kind="frame",
                    item_id=frame.frame_id,
                    status="succeeded",
                    path=frame.image_artifact_id,
                )
        self.pipeline._save_graph()
        return report

    # ── clips (Phase 5 plan execution) ──────────────────────────────────

    async def render_clips(self, *, multi_frame_r2v_verified: bool = False) -> MediaRenderReport:
        report = MediaRenderReport(operation="video_generation")
        graph = self._graph()
        plan = self._phase5_render_plan(
            multi_frame_r2v_verified=multi_frame_r2v_verified,
        )
        dialogue = {item.dialogue_id: item for item in graph.dialogue}
        beats = {beat.beat_id: beat for beat in graph.beats}
        existing_clips = {clip.clip_id: clip for clip in graph.video_clips}
        progress = _RenderProgress(6, "clips", "Rendering video clips", len(plan.clips))
        for clip_plan in plan.clips:
            progress.start(kind="clip", item_id=clip_plan.beat_id, action="generate")
            beat = beats.get(clip_plan.beat_id)
            if beat is None or not clip_plan.frame_ids:
                report.failures.append(f"clip:{clip_plan.beat_id}:no-frames")
                progress.finish(
                    kind="clip",
                    item_id=clip_plan.beat_id,
                    status="failed",
                    error_type="no_frames",
                )
                continue
            hero_frame_id = clip_plan.frame_ids[0]
            frame_image = self.project_dir / f"frames/composed/{hero_frame_id}_gen.png"
            if not frame_image.exists():
                report.failures.append(f"clip:{clip_plan.beat_id}:hero-frame-missing")
                progress.finish(
                    kind="clip",
                    item_id=clip_plan.beat_id,
                    status="failed",
                    error_type="hero_frame_missing",
                )
                continue
            clip_id = f"clip_{clip_plan.beat_id}"
            target_rel = f"video/clips/{hero_frame_id}.mp4"
            if beat.clip.status == "complete" or (self.project_dir / target_rel).exists():
                report.skipped.append(target_rel)
            else:
                dialogue_text = " ".join(
                    dialogue[item].text
                    for item in beat.dialogue_ids
                    if item in dialogue and dialogue[item].text
                )
                references = [
                    self.project_dir / item
                    for item in clip_plan.reference_images
                    if (self.project_dir / item).exists()
                ]
                handler = self._handler("video_clip")
                async with handler:
                    output = await handler.generate(
                        VideoClipInput(
                            frame_id=hero_frame_id,
                            dialogue_text=dialogue_text,
                            motion_prompt=clip_plan.prompt,
                            frame_image_path=frame_image,
                            reference_images=references,
                            suggested_duration=max(1, int(clip_plan.duration_seconds)),
                            output_dir=self.project_dir,
                        )
                    )
                if not output.video_path:
                    report.failures.append(f"clip:{clip_plan.beat_id}")
                    progress.finish(
                        kind="clip",
                        item_id=clip_plan.beat_id,
                        status="failed",
                        error_type="empty_output",
                    )
                    continue
                report.rendered.append(self._rel(Path(output.video_path)))
            beat.timeline_slot.clip_id = clip_id
            beat.clip.asset_ref = target_rel
            beat.clip.status = "complete"
            if clip_id not in existing_clips:
                graph.video_clips.append(
                    VideoClipNode(
                        clip_id=clip_id,
                        beat_id=clip_plan.beat_id,
                        hero_frame_id=hero_frame_id,
                        video_artifact_id=target_rel,
                    )
                )
            else:
                existing_clips[clip_id].video_artifact_id = target_rel
            progress.finish(
                kind="clip",
                item_id=clip_plan.beat_id,
                status="succeeded",
                path=target_rel,
            )
        self.pipeline._save_graph()
        return report


RENDER_OPERATIONS = ("references", "frames", "clips")


def run_render_operation(pipeline: Any, operation: str, **kwargs: Any) -> MediaRenderReport:
    """Synchronous entry point used by the ensemble CLI/worker bridge."""
    runtime = EnsembleMediaRuntime(pipeline)
    if operation == "references":
        return asyncio.run(runtime.render_references())
    if operation == "frames":
        return asyncio.run(runtime.render_frames())
    if operation == "clips":
        return asyncio.run(
            runtime.render_clips(
                multi_frame_r2v_verified=bool(kwargs.get("multi_frame_r2v_verified", False))
            )
        )
    raise MediaRuntimeError(f"unknown render operation: {operation}")


__all__ = [
    "EnsembleMediaRuntime",
    "MediaRenderReport",
    "MediaRuntimeError",
    "RENDER_OPERATIONS",
    "run_render_operation",
]
