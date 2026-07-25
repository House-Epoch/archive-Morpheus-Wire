"""Phase 3 graph build/resume orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core.morpheuswire_contracts import normalize_creative_freedom_tier
from pipeline.media_style import resolve_media_style_prefix


@dataclass(frozen=True)
class Phase3GraphBuildContext:
    graph_store_factory: Callable[[Path], Any]
    project_node_factory: Callable[..., Any]
    parse_cc_output: Callable[[Path, Any], Any]
    reference_collector_factory: Callable[[Any, Path], Any]
    dirty_pipeline_phases: Callable[[Path], Any]
    text_sources_newer_than_graph: Callable[[Path], tuple[bool, Path, float, float]]
    resumed_graph_missing_world_lock: Callable[[Path, Any], int]
    read_onboarding_config: Callable[[Path], dict[str, Any]]
    project_frame_budget: Callable[[Path], int | None]
    derive_output_size_from_frame_budget: Callable[[Any], Any]
    derive_output_size_label_from_frame_budget: Callable[[Any], Any]
    derive_frame_range_from_budget: Callable[[Any], Any]
    graph_media_snapshot: Callable[[Any], dict[str, Any]]
    apply_graph_media_snapshot: Callable[[Any, dict[str, Any]], int]
    write_parser_seed_sidecar: Callable[[Any, Any], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]


def phase_3a_build_or_resume_graph(
    project_dir: Path,
    *,
    rebuild_forced: bool,
    run_id: str,
    context: Phase3GraphBuildContext,
) -> tuple[Any, Any, str]:
    """Resume Phase 3 graph state from disk or rebuild it from creative text."""
    store = context.graph_store_factory(project_dir)
    existing_graph_path = store.graph_path
    had_existing = existing_graph_path.exists()
    try:
        if 3 in set(context.dirty_pipeline_phases(project_dir)):
            rebuild_forced = True
            context.log_warn(
                "phase_3a_rebuild_graph_forced: Phase 3 is dirty from creative text changes; "
                "rehydrating graph from creative_output files"
            )
    except Exception as exc:
        context.log_warn(f"phase_3a_dirty_check_failed: {type(exc).__name__}: {exc}")
    source_dirty, source_path, source_mtime, graph_mtime = context.text_sources_newer_than_graph(project_dir)
    if source_dirty:
        rebuild_forced = True
        source_time = datetime.fromtimestamp(source_mtime, timezone.utc).isoformat()
        graph_time = datetime.fromtimestamp(graph_mtime, timezone.utc).isoformat() if graph_mtime else "missing"
        context.log_warn(
            "phase_3a_rebuild_graph_forced: Phase 2 text is newer than narrative_graph.json; "
            f"rehydrating graph from text (source={source_path.relative_to(project_dir)}, "
            f"source_mtime={source_time}, graph_mtime={graph_time})"
        )

    if rebuild_forced and had_existing:
        context.log_warn(
            "phase_3a_rebuild_graph_forced: --rebuild-graph flag or dirty text requires rebuild; "
            "overwriting existing narrative_graph.json"
        )
    elif had_existing:
        try:
            graph = store.load()
        except Exception as exc:
            load_reason = f"{type(exc).__name__}: {exc}"
            context.log_warn(
                f"phase_3a_resume_load_failed: could not parse existing "
                f"narrative_graph.json - {load_reason}. Falling back to "
                "parser rebuild."
            )
        else:
            if (
                not graph.frames
                and not graph.cast
                and not graph.locations
                and not graph.props
                and not graph.edges
            ):
                context.log_warn(
                    "phase_3a_existing_graph_empty: narrative_graph.json exists "
                    "but contains no frames/cast/locations/props/edges - "
                    "rebuilding from parser instead of resuming."
                )
            else:
                resume_stale = context.resumed_graph_missing_world_lock(project_dir, graph)
                if resume_stale:
                    context.log_warn(
                        "phase_3a_resume_schema_stale: outline_skeleton.md "
                        f"declares era on {resume_stale} entit"
                        f"{'y' if resume_stale == 1 else 'ies'} that the "
                        "resumed graph has not lifted; rebuilding from parser"
                    )
                else:
                    context.log_ok(
                        "phase_3a_resumed_from_disk: reusing existing narrative_graph.json "
                        f"({len(graph.frames)} frames, {len(graph.cast)} cast, "
                        f"{len(graph.locations)} locations, {len(graph.props)} props, "
                        f"{len(graph.edges)} edges) - skipping parser"
                    )
                    return graph, store, "resumed_from_disk"

    config = context.read_onboarding_config(project_dir)
    frame_budget = context.project_frame_budget(project_dir)
    declared_frame_budget = config.get("frameBudget", config.get("frame_budget", "auto"))
    project_node = context.project_node_factory(
        project_id=config.get("projectId", ""),
        title=config.get("projectName", ""),
        pipeline=config.get("pipeline", "story_upload"),
        creative_freedom=normalize_creative_freedom_tier(config.get("creativeFreedom")),
        creative_freedom_permission=config.get("creativeFreedomPermission", ""),
        creative_freedom_failure_modes=config.get("creativeFreedomFailureModes", ""),
        dialogue_policy=config.get("dialoguePolicy", ""),
        frame_budget=frame_budget,
        output_size=context.derive_output_size_from_frame_budget(declared_frame_budget),
        output_size_label=context.derive_output_size_label_from_frame_budget(declared_frame_budget),
        frame_range=context.derive_frame_range_from_budget(declared_frame_budget),
        media_style=config.get("mediaStyle", "live_clear"),
        # Resolve onboarding prefix → table → live_clear at graph build so
        # every downstream image prompt lane sees a non-empty prefix.
        media_style_prefix=resolve_media_style_prefix(
            config.get("mediaStylePrefix", ""), config.get("mediaStyle", "live_clear")
        ),
        aspect_ratio=config.get("aspectRatio", "16:9"),
        style=config.get("style", []),
        genre=config.get("genre", []),
        mood=config.get("mood", []),
        extra_details=config.get("extraDetails", ""),
        source_files=config.get("sourceFiles", []),
    )

    media_snapshot: dict[str, Any] = {}
    if had_existing:
        try:
            media_snapshot = context.graph_media_snapshot(store.load())
        except Exception as exc:
            context.log_warn(f"phase_3a_media_snapshot_skipped: {type(exc).__name__}: {exc}")

    graph = context.parse_cc_output(project_dir, project_node)
    media_restored = context.apply_graph_media_snapshot(graph, media_snapshot)
    if media_restored:
        context.log_ok(
            "Preserved uploaded/generated entity media across manifest graph rebuild "
            f"({media_restored} field(s))"
        )
    try:
        from pipeline.graph.runtime_state import (
            propagate_cast_state_continuity,
            propagate_location_atmosphere_continuity,
            propagate_time_of_day_continuity,
            refresh_frame_cast_media_paths,
            refresh_frame_location_media_paths,
            refresh_frame_prop_media_paths,
        )

        propagate_cast_state_continuity(graph)
        propagate_time_of_day_continuity(graph)
        propagate_location_atmosphere_continuity(graph)
        media_path_refreshed = (
            refresh_frame_cast_media_paths(graph)
            + refresh_frame_prop_media_paths(graph)
            + refresh_frame_location_media_paths(graph)
        )
        if media_path_refreshed:
            context.log_ok(
                "Projected frame-owned reference media paths after graph rebuild "
                f"({media_path_refreshed} field(s))"
            )
    except Exception as exc:
        context.log_warn(f"phase_3a_frame_media_projection_skipped: {type(exc).__name__}: {exc}")
    store.save(graph)
    context.write_parser_seed_sidecar(store, graph)

    context.reference_collector_factory(graph, Path(project_dir)).sync_cast_bible(
        store=store,
        run_id=run_id,
        sequence_id=project_node.project_id,
    )

    if rebuild_forced and had_existing:
        origin = "parsed_rebuild"
    elif had_existing:
        origin = "parsed_fallback"
    else:
        origin = "parsed_fresh"
    return graph, store, origin
