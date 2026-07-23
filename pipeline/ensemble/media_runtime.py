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
from pipeline.ensemble.spend import (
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
        plan = build_spend_plan(
            self._graph(),
            stage,
            multi_frame_r2v_verified=multi_frame_r2v_verified,
        )
        persist_spend_plan(self.project_dir, plan)
        if self.require_spend:
            require_spend_authorization(self.project_dir, plan)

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
        selected_beats = [
            str(slot.get("beat") or "").strip()
            for slot in (authoring.get("slots") or [])
            if isinstance(slot, dict) and str(slot.get("beat") or "").strip()
        ]

        if not selected_beats:
            return plan
        clips_by_beat = {item.beat_id: item for item in plan.clips}
        ordered: list[Any] = []
        seen: set[str] = set()
        for beat_id in selected_beats:
            if beat_id in clips_by_beat and beat_id not in seen:
                ordered.append(clips_by_beat[beat_id])
                seen.add(beat_id)
        return replace(plan, clips=tuple(ordered))

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.project_dir).as_posix()

    def _publish_graph_checkpoint(self) -> None:
        """Save graph-v5 and best-effort push it to Storage for live Studio UI.

        Frame stills are uploaded continuously; the graph stamps that tell the
        UI which stills exist used to flush only at job end, so the web pod
        showed blank timeline cards during long frame_generation runs.
        """
        self.pipeline._save_graph()
        try:
            from persistence import get_assets_persistence
        except Exception:
            return
        persistence = get_assets_persistence(None)
        if persistence is None:
            return

        async def _sync() -> None:
            for rel in ("graph/narrative_graph.v5.json", "graph/narrative_graph.json"):
                path = self.project_dir / rel
                if not path.is_file():
                    continue
                await persistence.ensure_asset_synced(
                    self.project_dir,
                    rel,
                    local_path=path,
                    metadata={"source": "ensemble_media_runtime", "status": "checkpoint"},
                )

        try:
            asyncio.run(_sync())
        except Exception:
            # Checkpoint publish must never fail the render itself.
            return

    @staticmethod
    def _relocate(source: Path, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != target.resolve():
            shutil.move(str(source), str(target))
        return target

    # ── references (R-REF-CAST / R-REF-PROP / R-REF-LOC) ────────────────

    def _location_render_targets(self) -> list[Any]:
        """Root locations and first-class sublocations both own camera views."""
        graph = self._graph()
        return [*list(graph.locations), *list(graph.sublocations)]

    def _existing_location_asset_paths(self, location_id: str) -> tuple[list[str], str]:
        """Discover already-rendered location cells / primary for graph stamping.

        The worker unlinks media after cloud sync, so existence is only useful
        while files are still local. Callers also pass freshly rendered paths.
        """
        primary_rel = f"locations/primary/{location_id}.png"
        primary = self.project_dir / primary_rel
        variants_dir = self.project_dir / "locations" / "variants"
        cells: list[str] = []
        if variants_dir.is_dir():
            prefix = f"{location_id}_"
            for path in sorted(variants_dir.glob(f"{location_id}_*.png")):
                if path.name.startswith(prefix) and path.is_file() and path.stat().st_size > 0:
                    cells.append(self._rel(path))
        if cells:
            return cells, primary_rel if primary.is_file() else cells[0]
        if primary.is_file() and primary.stat().st_size > 0:
            return [primary_rel], primary_rel
        return [], ""

    @staticmethod
    def _location_views_fully_stamped(location: Any) -> bool:
        views = list(getattr(location, "camera_views", None) or [])
        return bool(views) and all(str(getattr(view, "asset_path", "") or "").strip() for view in views)

    def _stamp_location_camera_views(
        self,
        location: Any,
        asset_paths: list[str],
        *,
        rough_rel: str = "",
        grid_artifact: str = "",
    ) -> bool:
        """Persist rendered cells onto every camera view (model_copy, not in-place).

        In-place mutation of nested pydantic view models has lost stamps on
        degraded spatial graphs in production; reassigning the list is durable.
        """
        paths = [str(path).strip().replace("\\", "/") for path in asset_paths if str(path).strip()]
        if not paths:
            return False
        views = list(getattr(location, "camera_views", None) or [])
        if not views:
            return False
        stamped = []
        for index, view in enumerate(views):
            asset = paths[index % len(paths)]
            stamped.append(
                view.model_copy(
                    update={
                        "asset_path": asset,
                        "untagged_asset_path": rough_rel or asset or str(
                            getattr(view, "untagged_asset_path", "") or ""
                        ),
                    }
                )
            )
        location.camera_views = stamped
        spatial = getattr(location, "spatial", None)
        if spatial is not None and grid_artifact:
            grid_ids = list(getattr(spatial, "grid_artifact_ids", None) or [])
            if grid_artifact not in grid_ids:
                grid_ids.append(grid_artifact)
                location.spatial = spatial.model_copy(update={"grid_artifact_ids": grid_ids})
        return True

    def _heal_location_reference_stamps(self) -> int:
        """Back-fill empty camera_view.asset_path from local rendered media."""
        healed = 0
        for location in self._location_render_targets():
            if self._location_views_fully_stamped(location):
                continue
            location_id = str(getattr(location, "location_id", "") or "")
            if not location_id:
                continue
            cells, grid_artifact = self._existing_location_asset_paths(location_id)
            if not cells:
                continue
            if self._stamp_location_camera_views(
                location,
                cells,
                rough_rel=grid_artifact,
                grid_artifact=grid_artifact,
            ):
                healed += 1
        return healed

    def _ensure_project_cover_after_references(self) -> None:
        """Generate the project poster once entity reference media exists.

        Stage-2 / reference_build is the first point with cast/location/prop
        images suitable for poster composition. Frame generation keeps a
        secondary ensure as a safety net for older projects.
        """
        try:
            from pipeline.project_cover import (
                build_project_cover_context,
                ensure_project_cover_art,
                generate_project_cover_art,
                project_cover_generation_status,
                project_cover_is_valid,
                run_project_cover_subprocess,
                PROJECT_COVER_REFRESHABLE_STATUSES,
            )
        except Exception:
            return

        skills_dir = Path(__file__).resolve().parents[1] / "agent" / "skills"
        config = getattr(self.pipeline, "config", None)
        run_id = config.get("runId") if isinstance(config, dict) else None
        pipeline_run_id = str(
            run_id
            or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID")
            or f"ensemble-cover-{self.project_dir.name}"
        )

        def stream_subprocess(*args: Any, **kwargs: Any):
            client = getattr(self.pipeline, "client", None)
            if client is not None:
                command = args[0] if args else kwargs.get("cmd", [])
                import subprocess

                return subprocess.CompletedProcess(command, 1, "", "injected client")
            return run_project_cover_subprocess(*args, **kwargs)

        context = build_project_cover_context(
            skills_dir=skills_dir,
            pipeline_run_id=pipeline_run_id,
            phase="phase_2_references",
            stream_subprocess=stream_subprocess,
            log=lambda message, *_args: None,
            log_ok=lambda message: None,
            log_warn=lambda message: None,
        )
        existing = project_cover_generation_status(self.project_dir)
        force_refresh = existing in PROJECT_COVER_REFRESHABLE_STATUSES
        if project_cover_is_valid(self.project_dir) and not force_refresh:
            ensure_project_cover_art(
                self.project_dir,
                dry_run=False,
                reason="reference_build_complete",
                context=context,
            )
            return
        try:
            generate_project_cover_art(
                self.project_dir,
                dry_run=False,
                context=context,
                force_reference_refresh=force_refresh,
                force_regenerate=force_refresh,
            )
        except Exception:
            ensure_project_cover_art(
                self.project_dir,
                dry_run=False,
                reason="reference_build_complete",
                context=context,
            )

    async def render_references(self) -> MediaRenderReport:
        self._check_spend("references")
        report = MediaRenderReport(operation="reference_build")
        graph = self._graph()
        total = sum(max(1, len(cast.states)) for cast in graph.cast)
        total += len(graph.props) + len(self._location_render_targets())
        progress = _RenderProgress(4, "references", "Rendering entity references", total)
        await self._render_cast_references(report, progress)
        await self._render_prop_references(report, progress)
        await self._render_location_references(report, progress)
        # Always heal stamps after the render loop so a successful media write
        # that failed to attach paths (or a prior partial job) still opens the
        # references gate.
        self._heal_location_reference_stamps()
        self.pipeline._save_graph()
        self._ensure_project_cover_after_references()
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
        for location in self._location_render_targets():
            location_id = str(location.location_id)
            if progress:
                progress.start(kind="location", item_id=location_id, action="reference")
            # Prefer graph stamps; if media is local but stamps were lost (the
            # live "stuck on casting" failure mode), heal before re-spending.
            if self._location_views_fully_stamped(location):
                report.skipped.append(f"location:{location_id}")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location_id,
                        status="succeeded",
                        path=f"locations/primary/{location_id}.png",
                    )
                continue
            existing_cells, existing_grid = self._existing_location_asset_paths(location_id)
            if existing_cells and self._stamp_location_camera_views(
                location,
                existing_cells,
                rough_rel=existing_grid,
                grid_artifact=existing_grid,
            ):
                report.skipped.append(f"location:{location_id}")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location_id,
                        status="succeeded",
                        path=existing_grid or existing_cells[0],
                    )
                continue
            env, construct_hash = self._construct_env(location)
            parent_location_id = str(getattr(location, "parent_location_id", "") or "")
            location_scenes = [
                scene
                for scene in graph.scenes
                if location_id in scene.location_ids
                or (parent_location_id and parent_location_id in scene.location_ids)
                or location_id in (getattr(scene, "sublocation_ids", None) or [])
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
            # Northstar location_reference_handler prompts (Morpheuswire.io.mmap):
            # coherent multi-view tour grid in media_style with cell angle mandates.
            is_interior = any(
                str(getattr(v, "view_class", "") or "") == "interior"
                for v in location.camera_views
            )
            space_label = "interior" if is_interior else "exterior"
            location_graph_slice = (
                f"{location.name or location_id} — {location.description} — "
                f"era {graph.world.era}, {graph.world.advancements}. "
                f"Story use: {scene_detail or 'approved location node only'}. "
                f"Required physical details: {prop_detail or 'none declared'}."
            )
            northstar_grid_prompt = (
                f"get a image grid showing a tour of the {space_label} of this location, "
                f"the image style is to be in {media_style or 'the approved project style'}. "
                "grid cells should be "
                "[top left image cell:get northwest angle wide shot]: "
                "[top middle cell: get northern angle wide shot]:"
                "[get north eastern angle wide shot] ::: "
                "[top right: get southwest angle wide shot], "
                "[bottom left cell: get southern angle wide shot], "
                "[bottom center cell: get south view: close angle], "
                "[bottom right: get southeast view, wide angle], "
                f"The location is {location_graph_slice} "
                "[Mandates: never label cells, never change grid guidelines or move them, "
                "only generate inside the grid cells, the environment must share lighting "
                "sources and shadows consistently through the environment, the purpose of "
                "this image is to craft a topology guide for all areas of this environment "
                "for study and reference. This is a single image in a single state of time "
                "at the same location.]"
            )
            if graph.spatial_world.status == "failed":
                northstar_grid_prompt += (
                    " Spatial3D unavailable: derive coherent views from approved location-node "
                    "details; preserve layout identity across the grid."
                )
            else:
                northstar_grid_prompt += (
                    " Preserve the supplied Spatial3D construct across all views."
                )
            handler = self._handler("location_grid")
            async with handler:
                output = await handler.generate(
                    LocationGridInput(
                        location_id=location_id,
                        prompt=northstar_grid_prompt,
                        template_type="interior" if is_interior else "exterior",
                        media_style=media_style,
                        output_dir=self.project_dir,
                        construct_env=env,
                        construct_hash=construct_hash,
                    )
                )
            if not output.image_path:
                report.failures.append(f"location:{location_id}")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location_id,
                        status="failed",
                        error_type="empty_output",
                    )
                continue
            report.rendered.append(self._rel(Path(output.image_path)))
            grid_artifact = self._rel(Path(output.image_path))
            # Deterministic cell -> camera-view attachment: sorted variant cells
            # cycle across the walkthrough views so every view carries a
            # rendered reference and the references gate can open.
            variants = [
                self._rel(Path(path)) for _, path in sorted((output.variant_paths or {}).items())
            ]
            rough_rel = (
                self._rel(Path(output.rough_grid_path)) if output.rough_grid_path else ""
            )
            stamped_paths = variants or [grid_artifact]
            if not self._stamp_location_camera_views(
                location,
                stamped_paths,
                rough_rel=rough_rel or grid_artifact,
                grid_artifact=grid_artifact,
            ):
                report.failures.append(f"location:{location_id}:stamp_failed")
                if progress:
                    progress.finish(
                        kind="location",
                        item_id=location_id,
                        status="failed",
                        error_type="stamp_failed",
                        path=grid_artifact,
                    )
                continue
            if progress:
                progress.finish(
                    kind="location",
                    item_id=location_id,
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
                # Persist stamps after every beat so Studio timeline/cast cards
                # can show composed stills while the job is still running.
                # Without this, assets land in Storage but image_artifact_id
                # stays empty until the whole job finishes → blank UI.
                self._publish_graph_checkpoint()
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

    # ── clips (Phase 5 plan execution) ──────────────────────────────────

    async def render_clips(self, *, multi_frame_r2v_verified: bool = False) -> MediaRenderReport:
        self._check_spend("clips", multi_frame_r2v_verified=multi_frame_r2v_verified)
        report = MediaRenderReport(operation="video_generation")
        graph = self._graph()
        plan = self._phase5_render_plan(
            multi_frame_r2v_verified=multi_frame_r2v_verified,
        )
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
        """Assemble the authoritative film/trailer MP4 in authored order."""
        from pipeline.ensemble.export_runtime import ExportRuntimeError, export_ordered_clips

        report = MediaRenderReport(operation="final_export")
        graph = self._graph()
        if graph.project.scope not in {"film", "trailer"}:
            report.fail("export:final", f"scope {graph.project.scope!r} is not available in the beta")
            return report
        plan = self._phase5_render_plan(
            multi_frame_r2v_verified=multi_frame_r2v_verified,
        )
        ordered_clip_ids = [f"clip_{item.beat_id}" for item in plan.clips]
        report.expected = ["export:final"]
        clips = {item.clip_id: item for item in graph.video_clips}
        missing = [
            clip_id
            for clip_id in ordered_clip_ids
            if clip_id not in clips
            or clips[clip_id].status != "complete"
            or not clips[clip_id].video_artifact_id
        ]
        if missing:
            report.fail("export:final", "missing complete clips: " + ", ".join(missing))
            return report
        paths = [self.project_dir / clips[clip_id].video_artifact_id for clip_id in ordered_clip_ids]
        export_id = f"export_{graph.project.scope}"
        try:
            result = export_ordered_clips(
                self.project_dir,
                project_id=graph.project.project_id,
                ordered_clip_paths=paths,
            )
        except ExportRuntimeError as exc:
            graph.exports = [item for item in graph.exports if item.export_id != export_id]
            graph.exports.append(
                ExportNode(
                    export_id=export_id,
                    scope=graph.project.scope,
                    ordered_clip_ids=ordered_clip_ids,
                    status="failed",
                    error=str(exc)[:1000],
                )
            )
            self.pipeline._save_graph()
            report.fail("export:final", str(exc))
            return report
        node = ExportNode(
            export_id=export_id,
            scope=graph.project.scope,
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
        graph.exports = [item for item in graph.exports if item.export_id != export_id]
        graph.exports.append(node)
        self.pipeline._save_graph()
        (report.skipped if result.reused else report.rendered).append(result.artifact_id)
        report.completed.append("export:final")
        return report


RENDER_OPERATIONS = ("references", "frames", "clips", "export")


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
