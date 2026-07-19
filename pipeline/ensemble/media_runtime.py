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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pipeline.ensemble.media_plan import (
    Phase5Plan,
    comic_page_render_set,
    narrative_beat_order,
    page_panel_frame_ids,
    scoped_render_plan,
)
from pipeline.ensemble.prompt_stack import read_prompt_module
from pipeline.project_runtime_config import active_project_scopes
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    build_spend_plan,
    persist_spend_plan,
    require_spend_authorization,
    spend_authorization_required,
)
from pipeline.frame_grid import FrameGridError, build_beat_grid_packet, slice_beat_grid
from pipeline.graph.v5.models import (
    ExportNode,
    FrameGridArtifact,
    GridTileArtifact,
    NarrativeGraphV5,
    VideoClipNode,
)
from pipeline.spatial.constructs import file_hash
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
from pipeline.handlers.video_clip import video_prompt_sheet_overflow


class MediaRuntimeError(RuntimeError):
    """A media render failed in a way the operation cannot recover from."""


@dataclass
class MediaRenderReport:
    operation: str
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    expected: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    item_errors: dict[str, str] = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return not self.failures and set(self.expected).issubset(self.completed)

    def fail(self, item_id: str, error: str) -> None:
        self.failures.append(item_id)
        self.item_errors[item_id] = error

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "expectedCount": len(self.expected),
            "renderedCount": len(self.rendered),
            "rendered": self.rendered,
            "skipped": self.skipped,
            "failures": self.failures,
            "itemErrors": self.item_errors,
            "complete": self.complete,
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
        require_spend: bool | None = None,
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
        self.require_spend = (
            bool(require_spend)
            if require_spend is not None
            else handler_factory is None and spend_authorization_required()
        )

    # ── shared helpers ──────────────────────────────────────────────────

    def _graph(self) -> NarrativeGraphV5:
        return self.pipeline._graph()

    def _handler(self, name: str) -> Any:
        return self.handler_factory(
            name,
            replicate_token=self.replicate_token,
            xai_key=self.xai_key,
        )

    def _check_spend(
        self,
        stage: str,
        *,
        multi_frame_r2v_verified: bool = False,
    ) -> None:
        graph = self._graph()
        scoped: dict[str, Any] = (
            {"scopes": self._active_scopes(), "project_dir": self.project_dir}
            if stage in {"clips", "pages"}
            else {}
        )
        plan = build_spend_plan(
            graph,
            stage,
            multi_frame_r2v_verified=multi_frame_r2v_verified,
            **scoped,
        )
        persist_spend_plan(self.project_dir, plan)
        if not self.require_spend:
            return
        try:
            require_spend_authorization(self.project_dir, plan)
        except SpendAuthorizationError as exc:
            if stage != "clips":
                raise
            # The timeline gate authorizes clips before phase 5 authors the
            # trailer_cut selection, so its plan can price the film clip
            # superset. That superset strictly contains this render set, so
            # accept it — then restore the actual (smaller) plan as the
            # persisted spend record.
            fallback = build_spend_plan(
                graph,
                stage,
                multi_frame_r2v_verified=multi_frame_r2v_verified,
                scopes=self._active_scopes(),
            )
            if fallback.plan_hash == plan.plan_hash or not (
                set(plan.expected_items) <= set(fallback.expected_items)
            ):
                raise
            try:
                require_spend_authorization(self.project_dir, fallback)
            except SpendAuthorizationError:
                persist_spend_plan(self.project_dir, plan)
                raise exc from None
            persist_spend_plan(self.project_dir, plan)

    def _style(self) -> tuple[str, str]:
        project = self._graph().project
        return project.media_style or "live_clear", (
            project.media_style_prefix or project.media_style or "the approved project style token"
        )

    def _active_scopes(self) -> tuple[str, ...]:
        """Active scope passes: the graph's primary scope plus config extras."""
        return active_project_scopes(self.pipeline.config, self._graph().project.scope)

    def _phase5_render_plan(self, *, multi_frame_r2v_verified: bool = False) -> Phase5Plan:
        """Load the scope-authoring selection before spending on media."""
        return scoped_render_plan(
            self._graph(),
            multi_frame_r2v_verified=multi_frame_r2v_verified,
            scopes=self._active_scopes(),
            project_dir=self.project_dir,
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
        self._check_spend("references")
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
                                # Northstar Stage 2: states render img2img from
                                # the approved base composite. A published/
                                # unlinked base falls back to text-to-image
                                # inside the handler. output_path keeps the
                                # variant from clobbering the base it is
                                # conditioned on.
                                base_image=composite if composite.exists() else None,
                                output_path=variant,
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
                            # Render straight to the prop path instead of
                            # bouncing through cast/composites/.
                            output_path=target,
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
            location_scenes = [
                scene for scene in graph.scenes if location.location_id in scene.location_ids
            ]
            scene_detail = " ".join(
                f"Scene {scene.ordinal} {scene.title}: {scene.summary or scene.start} "
                f"Resolve: {scene.end_fulfillment or scene.end}."
                for scene in location_scenes
            )
            prop_ids = {value for scene in location_scenes for value in scene.prop_ids}
            prop_detail = "; ".join(
                f"{item.name or item.prop_id}: {item.appearance}"
                for item in graph.props
                if item.prop_id in prop_ids
            )
            handler = self._handler("location_grid")
            async with handler:
                output = await handler.generate(
                    LocationGridInput(
                        location_id=location.location_id,
                        prompt=(
                            f"{location.name or location.location_id} — {location.description} — "
                            f"era {graph.world.era}, {graph.world.advancements}. "
                            f"Story use: {scene_detail or 'approved location node only'} "
                            f"Required physical details: {prop_detail or 'none declared'}. "
                            + (
                                "Spatial3D unavailable: derive all nine coherent views from these approved "
                                "location-node details; preserve layout identity across the grid."
                                if graph.spatial_world.status == "failed"
                                else "Preserve the supplied Spatial3D construct across all nine views."
                            )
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
    ) -> dict[str, str]:
        """Generate and slice the one required 2x4 contact sheet for a beat."""
        if len(frames) != 6:
            raise MediaRuntimeError(
                f"beat {beat.beat_id} requires exactly six native frames; received {len(frames)}"
            )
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
        grid_packet = build_beat_grid_packet(
            beat.beat_id,
            packets,
            allow_description_fallback=graph.spatial_world.status == "failed",
        )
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
                raise MediaRuntimeError(f"beat {beat.beat_id} image provider returned no grid")
            self._relocate(Path(output.image_path), grid_path)
        try:
            sliced = slice_beat_grid(
                grid_path,
                beat_id=beat.beat_id,
                frame_ids=[frame.frame_id for frame in frames],
                project_dir=self.project_dir,
            )
        except (FrameGridError, OSError) as exc:
            raise MediaRuntimeError(f"beat {beat.beat_id} grid validation failed: {exc}") from exc

        index_path = self.project_dir / "frames" / "grids" / f"{beat.beat_id}.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        alternates = [str(item) for item in index.get("alternatePaths") or []]
        tiles = [
            GridTileArtifact(
                index=index,
                role="authored",
                frame_id=frame.frame_id,
                artifact_id=sliced[frame.frame_id],
                content_hash=file_hash(self.project_dir / sliced[frame.frame_id]),
            )
            for index, frame in enumerate(frames)
        ]
        tiles.extend(
            GridTileArtifact(
                index=index,
                role="alternate",
                artifact_id=artifact_id,
                content_hash=file_hash(self.project_dir / artifact_id),
            )
            for index, artifact_id in enumerate(alternates, start=6)
        )
        artifact = FrameGridArtifact(
            beat_id=beat.beat_id,
            grid_artifact_id=self._rel(grid_path),
            grid_content_hash=file_hash(grid_path),
            index_artifact_id=self._rel(index_path),
            tiles=tiles,
        )
        existing = {item.beat_id: item for item in graph.frame_grids}
        existing[beat.beat_id] = artifact
        graph.frame_grids = [
            existing[item.beat_id]
            for item in narrative_beat_order(graph)
            if item.beat_id in existing
        ]
        return sliced

    async def render_frames(self) -> MediaRenderReport:
        self._check_spend("frames")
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
        report.expected = [f"frame:{frame.frame_id}" for frame in frames]
        progress = _RenderProgress(5, "frames", "Rendering composed frames", len(frames))
        for beat in narrative_beat_order(graph):
            beat_frames = frames_by_beat[beat.beat_id]
            try:
                grid_output = await self._render_beat_grid(graph, beat, beat_frames)
                for frame in beat_frames:
                    progress.start(kind="frame", item_id=frame.frame_id, action="generate")
                    frame.image_artifact_id = grid_output[frame.frame_id]
                    report.rendered.append(frame.image_artifact_id)
                    report.completed.append(f"frame:{frame.frame_id}")
                    progress.finish(
                        kind="frame",
                        item_id=frame.frame_id,
                        status="succeeded",
                        path=frame.image_artifact_id,
                    )
            except (MediaRuntimeError, FrameGridError, OSError, ValueError) as exc:
                for frame in beat_frames:
                    item_id = f"frame:{frame.frame_id}"
                    report.fail(item_id, str(exc))
                    progress.finish(
                        kind="frame",
                        item_id=frame.frame_id,
                        status="failed",
                        error_type="grid_contract",
                    )
        self.pipeline._save_graph()
        return report

    # ── comic pages (Stage 6 comic scope: composed page renders) ────────

    def _page_prompt(self, graph: NarrativeGraphV5, page: Any, panel_count: int) -> str:
        # comic_page.md placeholders are prose tokens ("{speaker -> line}") that
        # str.format cannot parse, so substitution is explicit replace calls.
        template = read_prompt_module("shared/R_templates/comic_page.md")
        _, style = self._style()
        cast_names = {item.cast_id: item.name or item.cast_id for item in graph.cast}
        lines: list[str] = []
        for entry in page.dialogue_map:
            if not isinstance(entry, dict):
                continue
            speaker = str(entry.get("speaker") or entry.get("speaker_id") or "").strip()
            text = str(entry.get("line") or entry.get("text") or "").strip()
            if text:
                lines.append(f"{cast_names.get(speaker, speaker) or 'voice'}: {text}")
        if not lines:
            dialogue = {item.dialogue_id: item for item in graph.dialogue}
            beats = {item.beat_id: item for item in graph.beats}
            for beat_id in page.beat_ids:
                beat = beats.get(beat_id)
                for dialogue_id in beat.dialogue_ids if beat else []:
                    line = dialogue.get(dialogue_id)
                    if line and line.text:
                        speaker = cast_names.get(line.speaker_id, line.speaker_id) or "voice"
                        lines.append(f"{speaker}: {line.text}")
        prompt = (
            template.replace("{n}", str(panel_count))
            .replace("{beat_ids}", ", ".join(page.beat_ids) or "the approved page beats")
            .replace("{style_token_qualities}", style)
            .replace(
                "{compositor_layout}",
                f"{panel_count} panels in a balanced left-to-right grid",
            )
            .replace("{speaker -> line}", "; ".join(lines) or "none")
        )
        if page.onomatopoeia_cues:
            prompt += (
                "\nOnomatopoeia cues: "
                + ", ".join(str(cue) for cue in page.onomatopoeia_cues)
                + "."
            )
        return prompt

    def _page_cast_references(self, graph: NarrativeGraphV5, frame_ids: tuple[str, ...]) -> list[Path]:
        """Cast identity refs for a page: the state image each panel bound.

        Mirrors the frame-render resolution (:meth:`_frame_reference_images`):
        non-base bound states resolve to their ``cast/variants/`` state image;
        the base state only exists as the identity composite, which page-mode
        packs accept (the panels themselves carry state continuity).
        """
        frames = {frame.frame_id: frame for frame in graph.frames}
        cast_by_id = {item.cast_id: item for item in graph.cast}
        refs: list[Path] = []
        for frame_id in frame_ids:
            frame = frames.get(frame_id)
            if frame is None:
                continue
            state_by_entity = {
                binding.entity_id: binding.state_id for binding in frame.bound_states
            }
            for entity_id in frame.visible_entity_ids:
                cast = cast_by_id.get(entity_id)
                if cast is None:
                    continue
                state_id = state_by_entity.get(entity_id, "")
                base = cast.states[0].state_id if cast.states else ""
                rel = (
                    f"cast/composites/{entity_id}_ref.png"
                    if not state_id or state_id == base
                    else f"cast/variants/{entity_id}_{state_id}.png"
                )
                path = self.project_dir / rel
                if path.exists():
                    refs.append(path)
        return list(dict.fromkeys(refs))

    async def render_pages(self) -> MediaRenderReport:
        """Compose approved beat frames into rendered comic pages (northstar Stage 6)."""
        report = MediaRenderReport(operation="page_generation")
        graph = self._graph()
        scopes = self._active_scopes()
        pages = comic_page_render_set(graph, scopes=scopes)
        if not pages:
            report.fail(
                "pages:plan",
                f"scopes {list(scopes)!r} plan no comic pages; comic scope inactive or unpaged",
            )
            return report
        self._check_spend("pages")
        # Zero-panel pages are excluded from the paid render set but never
        # silently: they surface in the report and the export index.
        rendered_ids = {page.page_id for page in pages}
        report.skipped.extend(
            f"page:{page.page_id} (no panels)"
            for page in graph.pages
            if page.page_id not in rendered_ids
        )
        report.expected = [f"page:{page.page_id}" for page in pages]
        frames = {frame.frame_id: frame for frame in graph.frames}
        graph_pages = {page.page_id: page for page in graph.pages}
        progress = _RenderProgress(6, "pages", "Rendering comic pages", len(pages))
        for page in pages:
            progress.start(kind="page", item_id=page.page_id, action="generate")
            target_rel = f"comic/pages/{page.page_id}.png"
            target = self.project_dir / target_rel
            node = graph_pages.get(page.page_id)
            already_recorded = bool(
                node is not None
                and node.media_artifact_id == target_rel
                and node.render_status == "complete"
            )
            if target.exists() or already_recorded:
                report.skipped.append(target_rel)
            else:
                panel_frame_ids = page_panel_frame_ids(graph, page)
                frame_refs = [
                    self.project_dir / frames[frame_id].image_artifact_id
                    for frame_id in panel_frame_ids
                    if frame_id in frames and frames[frame_id].image_artifact_id
                ]
                frame_refs = [item for item in frame_refs if item.exists()]
                if not frame_refs:
                    report.fail(f"page:{page.page_id}", "no rendered beat frames available")
                    progress.finish(
                        kind="page",
                        item_id=page.page_id,
                        status="failed",
                        error_type="missing_frames",
                    )
                    continue
                references = [
                    *frame_refs,
                    *self._page_cast_references(graph, panel_frame_ids),
                ]
                handler = self._handler("frame")
                try:
                    async with handler:
                        output = await handler.generate(
                            FrameInput(
                                frame_id=f"{page.page_id}_page",
                                # Panel count tracks the refs that actually
                                # ship: page_panels packs every panel frame
                                # uncapped, so prompt and pack stay in sync.
                                prompt=self._page_prompt(graph, page, len(frame_refs)),
                                reference_images=list(dict.fromkeys(references)),
                                output_dir=self.project_dir,
                                reference_mode="page_panels",
                            )
                        )
                except Exception as exc:  # noqa: BLE001 - isolate one page's failure from the batch
                    report.fail(f"page:{page.page_id}", str(exc))
                    progress.finish(
                        kind="page",
                        item_id=page.page_id,
                        status="failed",
                        error_type="handler_error",
                    )
                    continue
                if not output.image_path:
                    report.fail(f"page:{page.page_id}", "provider returned no page image")
                    progress.finish(
                        kind="page",
                        item_id=page.page_id,
                        status="failed",
                        error_type="empty_output",
                    )
                    continue
                self._relocate(Path(output.image_path), target)
                report.rendered.append(target_rel)
            if node is None:
                node = page.model_copy(deep=True)
                graph.pages.append(node)
                graph_pages[page.page_id] = node
            node.media_artifact_id = target_rel
            node.render_status = "complete"
            report.completed.append(f"page:{page.page_id}")
            progress.finish(
                kind="page",
                item_id=page.page_id,
                status="succeeded",
                path=target_rel,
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
        # Scope mixes with no video deliverable (comic-only) render no clips,
        # so they must not demand — or persist — a clip spend plan.
        if plan.clips:
            self._check_spend("clips", multi_frame_r2v_verified=multi_frame_r2v_verified)
        report.expected = [f"clip:{item.beat_id}" for item in plan.clips]
        dialogue = {item.dialogue_id: item for item in graph.dialogue}
        beats = {beat.beat_id: beat for beat in graph.beats}
        existing_clips = {clip.clip_id: clip for clip in graph.video_clips}
        progress = _RenderProgress(6, "clips", "Rendering video clips", len(plan.clips))
        for clip_plan in plan.clips:
            progress.start(kind="clip", item_id=clip_plan.beat_id, action="generate")
            beat = beats.get(clip_plan.beat_id)
            if beat is None or not clip_plan.frame_ids:
                report.fail(f"clip:{clip_plan.beat_id}", "no curated frames")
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
                report.fail(f"clip:{clip_plan.beat_id}", "hero frame is missing")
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
                            # Parity with the legacy phase6 CLI
                            # (--prompt-sheet-video-text): the handler slims
                            # these sections out of the text prompt assuming
                            # they ship in the reserved final r2v slot, so
                            # they must ride the sheet or they are lost.
                            prompt_sheet_video_text=video_prompt_sheet_overflow(
                                clip_plan.prompt
                            ),
                            suggested_duration=max(1, int(clip_plan.duration_seconds)),
                            output_dir=self.project_dir,
                        )
                    )
                if not output.video_path:
                    report.fail(f"clip:{clip_plan.beat_id}", "provider returned no video")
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
                        content_hash=(
                            file_hash(self.project_dir / target_rel)
                            if (self.project_dir / target_rel).is_file()
                            else ""
                        ),
                        status="complete",
                    )
                )
            else:
                existing_clips[clip_id].video_artifact_id = target_rel
                existing_clips[clip_id].content_hash = (
                    file_hash(self.project_dir / target_rel)
                    if (self.project_dir / target_rel).is_file()
                    else existing_clips[clip_id].content_hash
                )
                existing_clips[clip_id].status = "complete"
            progress.finish(
                kind="clip",
                item_id=clip_plan.beat_id,
                status="succeeded",
                path=target_rel,
            )
            report.completed.append(f"clip:{clip_plan.beat_id}")
        self.pipeline._save_graph()
        return report

    async def render_export(self, *, multi_frame_r2v_verified: bool = False) -> MediaRenderReport:
        """Assemble the authoritative Stage 6 deliverables per active scope:
        film/trailer MP4s in authored order plus the comic pages zip + PDF."""
        from pipeline.ensemble.export_runtime import ExportRuntimeError, export_ordered_clips

        report = MediaRenderReport(operation="final_export")
        graph = self._graph()
        scopes = self._active_scopes()
        # The exportable deliverables come from the active scope list, not the
        # scalar primary: a comic-primary project with film or trailer active
        # still ships that video deliverable alongside the comic outputs.
        export_scope = next((item for item in ("film", "trailer") if item in scopes), None)
        comic_pass = "comic" in scopes
        if export_scope is None and not comic_pass:
            report.fail(
                "export:final",
                f"scopes {list(scopes)!r} have no exportable deliverable available in the beta",
            )
            return report
        plan = self._phase5_render_plan(
            multi_frame_r2v_verified=multi_frame_r2v_verified,
        )
        # A film-led export additionally assembles the authored trailer
        # selection when trailer is active; a trailer-led export already
        # renders the cut as plan.clips.
        trailer_pass = export_scope is not None and export_scope != "trailer" and "trailer" in scopes
        report.expected = (
            (["export:final"] if export_scope is not None else [])
            + (["export:trailer"] if trailer_pass else [])
            + (["export:comic"] if comic_pass else [])
        )
        clips = {item.clip_id: item for item in graph.video_clips}
        graph_dirty = False

        def export_pass(scope: str, clip_plans: tuple[Any, ...], item_key: str, variant: str) -> bool:
            nonlocal graph_dirty
            export_id = f"export_{scope}"
            ordered_clip_ids = [f"clip_{item.beat_id}" for item in clip_plans]
            missing = [
                clip_id
                for clip_id in ordered_clip_ids
                if clip_id not in clips
                or clips[clip_id].status != "complete"
                or not clips[clip_id].video_artifact_id
            ]
            if missing:
                report.fail(item_key, "missing complete clips: " + ", ".join(missing))
                return False
            paths = [self.project_dir / clips[clip_id].video_artifact_id for clip_id in ordered_clip_ids]
            try:
                result = export_ordered_clips(
                    self.project_dir,
                    project_id=graph.project.project_id,
                    ordered_clip_paths=paths,
                    variant=variant,
                )
            except ExportRuntimeError as exc:
                graph.exports = [item for item in graph.exports if item.export_id != export_id]
                graph.exports.append(
                    ExportNode(
                        export_id=export_id,
                        scope=scope,
                        ordered_clip_ids=ordered_clip_ids,
                        status="failed",
                        error=str(exc)[:1000],
                    )
                )
                graph_dirty = True
                report.fail(item_key, str(exc))
                return False
            graph.exports = [item for item in graph.exports if item.export_id != export_id]
            graph.exports.append(
                ExportNode(
                    export_id=export_id,
                    scope=scope,
                    ordered_clip_ids=ordered_clip_ids,
                    artifact_id=result.artifact_id,
                    content_hash=result.content_hash,
                    size_bytes=result.size_bytes,
                    duration_seconds=result.duration_seconds,
                    video_codec=result.video_codec,
                    audio_codec=result.audio_codec,
                    resolution=result.resolution,
                    status="complete",
                )
            )
            graph_dirty = True
            (report.skipped if result.reused else report.rendered).append(result.artifact_id)
            report.completed.append(item_key)
            return True

        if export_scope is not None:
            primary_ok = export_pass(export_scope, plan.clips, "export:final", "final")
            if trailer_pass and primary_ok:
                if not plan.trailer_clips:
                    report.fail(
                        "export:trailer",
                        "trailer scope is active but the trailer_cut selected no clips",
                    )
                else:
                    # The trailer reuses clips the film pass already rendered — a
                    # second assembly, never additional provider spend.
                    export_pass("trailer", plan.trailer_clips, "export:trailer", "trailer")
        if comic_pass:
            # Independent deliverable: a failed video pass must not hide the
            # comic outputs and vice versa.
            graph_dirty = await self._export_comic(graph, report, scopes) or graph_dirty
        if graph_dirty:
            self.pipeline._save_graph()
        return report

    async def _export_comic(
        self,
        graph: NarrativeGraphV5,
        report: MediaRenderReport,
        scopes: tuple[str, ...],
    ) -> bool:
        """Assemble the comic deliverables (pages zip + PDF) from rendered pages.

        Local assembly only — no provider spend. Returns whether the graph's
        export nodes changed. Fails loudly on any unrendered content page.
        """
        from pipeline.export_archives import (
            ExportArchiveError,
            assemble_comic_pages_zip,
            write_comic_pdf,
            zip_safe_name,
        )

        item_key = "export:comic"
        export_id = "export_comic"
        pages = comic_page_render_set(graph, scopes=scopes)
        if not pages:
            report.fail(
                item_key,
                "comic scope is active but no pages with panels are authored; run the pages render first",
            )
            return False
        missing = [
            page.page_id
            for page in pages
            if page.render_status != "complete"
            or not page.media_artifact_id
            or not (self.project_dir / page.media_artifact_id).is_file()
        ]
        if missing:
            report.fail(item_key, "missing rendered pages: " + ", ".join(missing))
            return False
        rendered_ids = {page.page_id for page in pages}
        empty_page_ids = [
            page.page_id for page in graph.pages if page.page_id not in rendered_ids
        ]
        safe = zip_safe_name(graph.project.project_id, "project")
        export_dir = self.project_dir / "comic" / "export"
        zip_path = export_dir / f"project_{safe}_comic_pages.zip"
        pdf_path = export_dir / f"project_{safe}_comic.pdf"
        graph.exports = [item for item in graph.exports if item.export_id != export_id]
        try:
            await assemble_comic_pages_zip(
                self.project_dir,
                pages,
                zip_path,
                project_id=graph.project.project_id,
                project_name=graph.project.title,
                empty_page_ids=empty_page_ids,
            )
            write_comic_pdf(self.project_dir, pages, pdf_path)
        except ExportArchiveError as exc:
            graph.exports.append(
                ExportNode(
                    export_id=export_id,
                    scope="comic",
                    status="failed",
                    error=str(exc)[:1000],
                )
            )
            report.fail(item_key, str(exc))
            return True
        graph.exports.append(
            ExportNode(
                export_id=export_id,
                scope="comic",
                artifact_id=self._rel(pdf_path),
                content_hash=file_hash(pdf_path),
                size_bytes=pdf_path.stat().st_size,
                status="complete",
            )
        )
        report.rendered.extend([self._rel(zip_path), self._rel(pdf_path)])
        report.completed.append(item_key)
        return True


RENDER_OPERATIONS = ("references", "frames", "clips", "pages", "export")


def run_render_operation(pipeline: Any, operation: str, **kwargs: Any) -> MediaRenderReport:
    """Synchronous entry point used by the ensemble CLI/worker bridge."""
    runtime = EnsembleMediaRuntime(pipeline)
    if operation == "references":
        return asyncio.run(runtime.render_references())
    if operation == "frames":
        return asyncio.run(runtime.render_frames())
    if operation == "pages":
        return asyncio.run(runtime.render_pages())
    if operation == "clips":
        return asyncio.run(
            runtime.render_clips(
                multi_frame_r2v_verified=bool(kwargs.get("multi_frame_r2v_verified", False))
            )
        )
    if operation == "export":
        return asyncio.run(
            runtime.render_export(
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
