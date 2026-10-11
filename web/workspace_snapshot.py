"""Workspace snapshot assembly and cache helpers."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from pipeline.directing.cut import read_cut
from web.workspace_assets import project_file_url as _project_file_url
from web.workspace_chat import _build_chat_history
from web.workspace_concept import _build_creative_concept
from web.workspace_cover import (
    _PROJECT_COVER_META_REL,
    _PROJECT_COVER_SUMMARY_REL,
    _manifest_project_cover,
    _project_cover_known,
    _project_cover_rel,
)
from web.workspace_dialogue import _build_dialogue_blocks
from web.workspace_entities import _build_entities
from web.workspace_graph_data import load_workspace_graph_data as _graph_data
from web.workspace_media import _resolve_existing_rel_path
from web.workspace_outline import _build_skeleton_plan
from web.workspace_sockets import script_markdown_from_surface, surfaces_for_project
from web.workspace_output import comic_export_rels
from web.workspace_phase_status import (
    _manifest_export_path,
    derive_pipeline_blocked,
    phase_completion_state,
    pipeline_artifact_progress,
)
from web.workspace_project_summary import _build_project_summary
from web.workspace_schema import detect_schema_staleness
from web.workspace_state import (
    _WORKSPACE_SNAPSHOT_CACHE,
    _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE,
    _WORKSPACE_SNAPSHOT_TTL_SECONDS,
    _workspace_snapshot_cache_key,
    _workspace_snapshot_signature,
    load_json,
    load_workspace_state,
    read_text,
    ui_phase_report_path,
)
from web.workspace_timeline import (
    _build_beat_frame_sets,
    _build_comic_pages,
    _build_storyboard_frames,
    _build_timeline_frames,
)

logger = logging.getLogger(__name__)


_DIALOGUE_COVERAGE_REL = "reports/storyatom_dialogue_coverage.json"

_STATUS_RECOVERY_LANE = {
    "generating_references": "references",
    "generating_script": "script",
    "generating_frames": "frames",
    "generating_video": "clips",
    "generating_export": "exports",
}

_STATUS_GATE = {
    "skeleton_review": "outline",
    "entity_review": "entity",
    "reference_review": "references",
    "script_review": "script",
    "timeline_review": "timeline",
    "video_review": "video",
}


def derive_workspace_execution_state(
    project: dict[str, Any] | None,
    recovery: dict[str, Any] | None,
    pipeline_blocked: dict[str, Any] | None,
    workers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Choose one safe execution summary while retaining orthogonal lanes."""
    status = str((project or {}).get("status") or "").strip().lower()
    gate = _STATUS_GATE.get(status)
    if gate:
        return {
            "state": "awaiting_user_gate",
            "readiness": "awaiting_user_gate",
            "reasonCode": "gate_authorization_required",
            "displayMessage": "Review and approve this step to continue.",
            "action": "review_gate",
            "retryable": False,
            "gate": gate,
            "source": "creative_checkpoint",
        }

    candidates = [
        worker.get("execution")
        for worker in workers or []
        if (
            isinstance(worker, dict)
            and isinstance(worker.get("execution"), dict)
            and str(worker["execution"].get("state") or "")
            not in {"idle", "complete"}
            and worker["execution"].get("statusClass") != "failed_nonblocking"
            and worker["execution"].get("blocking") is not False
        )
    ]
    priority = {
        "replanning": 90,
        "failed": 80,
        "generating": 70,
        "queued": 60,
        "blocked": 50,
        "paused": 45,
        "awaiting_user_gate": 40,
        "complete": 20,
        "idle": 10,
    }
    if candidates:
        selected = max(
            candidates,
            key=lambda item: priority.get(str(item.get("state") or ""), 0),
        )
        return {**selected, "source": "pipeline_job"}

    if isinstance(pipeline_blocked, dict):
        execution = pipeline_blocked.get("execution")
        if isinstance(execution, dict):
            return {**execution, "source": "pipeline_blocked"}

    lane = _STATUS_RECOVERY_LANE.get(status)
    lane_state = (recovery or {}).get(lane) if lane else None
    if isinstance(lane_state, dict):
        return {
            key: value
            for key, value in {**lane_state, "lane": lane, "source": "storyatom_recovery"}.items()
            if key
            in {
                "state",
                "readiness",
                "reasonCode",
                "displayMessage",
                "action",
                "retryable",
                "lane",
                "retryTargets",
                "source",
            }
        }

    if status == "complete":
        return {
            "state": "complete",
            "readiness": "complete",
            "reasonCode": "complete",
            "displayMessage": "All deliverables are current.",
            "action": "none",
            "retryable": False,
            "source": "creative_checkpoint",
        }
    return {
        "state": "idle",
        "readiness": None,
        "reasonCode": None,
        "displayMessage": "Waiting for the next pipeline step.",
        "action": "none",
        "retryable": False,
        "source": "workspace",
    }


def _workspace_progression(
    project_dir: Path,
    approvals: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Shared progression projection. Failures stay on the snapshot."""
    try:
        from pipeline.storyatom.progression import evaluate_progression

        return evaluate_progression(project_dir, approvals=approvals).as_dict()
    except Exception:
        logger.warning("workspace_progression_failed dir=%s", project_dir, exc_info=True)
        return {
            "readable": True,
            "workspaceStatus": None,
            "diagnostic": {
                "operation": "evaluate_progression",
                "failureClass": "workspace_progression_failed",
                "failureDetail": "Progression could not be fully evaluated.",
                "blocking": False,
                "retryable": True,
            },
        }


def _compact_storyatom_recovery(
    project_dir: Path,
    approvals: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Exact missing media and already-fulfilled gates for recovery."""
    try:
        from pipeline.storyatom.recovery import compact_recovery, reconcile_storyatom_production

        recovery = reconcile_storyatom_production(project_dir, approvals=approvals)
    except Exception:
        logger.warning("workspace_recovery_reconcile_failed dir=%s", project_dir, exc_info=True)
        return None
    if not recovery:
        return None
    return compact_recovery(recovery)


def _outline_lanes(project_dir: Path) -> list[dict[str, str]]:
    """The authored ``lane_`` nodes: id, name and relation, in id order."""
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
    except Exception:  # noqa: BLE001 - lanes are decoration on the outline
        return []
    lanes: list[dict[str, str]] = []
    for node in sa.nodes("lane_"):
        if not isinstance(node, dict):
            continue
        cid = str(node.get("cid") or node.get("id") or "").strip()
        if not cid:
            continue
        lanes.append(
            {
                "cid": cid,
                "name": str(node.get("name") or "").strip(),
                "relation": str(node.get("relation") or "").strip(),
            }
        )
    lanes.sort(key=lambda row: row["cid"])
    return lanes


def _build_dialogue_coverage(project_dir: Path) -> dict[str, Any] | None:
    """Story Atom's hop-by-hop line count, as something the studio can show.

    A dropped line is the one authoring fault that leaves no trace in the
    artifact — a silent panel and a panel that lost its balloon are the same
    picture — so Story Atom counts the lines mechanically at each hop and the
    runner writes the result here. Nothing read it back: the file sat in
    `reports/` and the count was only ever a log line on a worker nobody was
    tailing. Live on 2026-08-05 a comic shipped having lost both of its
    authored lines to the project brief, green the whole way.

    Returns None when the file is absent (a project that predates the check, or
    one whose phase wrote no coverage) so the field simply stays empty rather
    than inventing a clean bill of health.
    """
    # A Story Atom project answers from its packaged graph: every performable
    # line, which picture delivers it, which clip owns it, and what was lost
    # at which hop (pipeline/storyatom/dialogue_coverage.py). The vendor's
    # hop-count file below only measured scene->panel->frame and shipped
    # ``lost: 0`` for a film whose clips spoke two of six lines.
    try:
        from pipeline.storyatom.dialogue_coverage import coverage_for_project

        coverage = coverage_for_project(project_dir)
    except Exception:  # noqa: BLE001 - coverage is a read, never a reason to fail a snapshot
        logger.warning("workspace_dialogue_coverage_failed dir=%s", project_dir, exc_info=True)
        coverage = None
    if coverage is not None and coverage.authored:
        report = coverage.as_report()
        report["url"] = _project_file_url(project_dir, _DIALOGUE_COVERAGE_REL)
        return report
    path = project_dir / _DIALOGUE_COVERAGE_REL
    payload = load_json(path, None)
    if not isinstance(payload, dict) or not payload:
        return None
    losses = [str(item) for item in (payload.get("losses") or []) if str(item).strip()]
    return {
        # The lines carry their own severity prefix, written by
        # storyatom.dialogue_coverage_losses. Kept as prose rather than
        # re-parsed: severity is the vendor's call, not the shell's.
        "losses": losses,
        "lost": len(losses),
        "stage": str(payload.get("stage") or ""),
        "phase": str(payload.get("phase") or ""),
        "url": _project_file_url(project_dir, _DIALOGUE_COVERAGE_REL),
    }


def _audio_tracks(project_dir: Path) -> list[dict[str, Any]]:
    """The song (A1) and voiceover (VO) tracks the timeline shows and the cut mixes."""
    try:
        from pipeline.media.audio_tracks import list_audio_tracks

        return [
            {
                "id": track["track"],
                "kind": track.get("kind"),
                "name": track.get("name") or Path(track["path"]).name,
                "url": _project_file_url(project_dir, track["path"]),
                "durationSec": track.get("duration_sec"),
                "offsetSec": track.get("offset_sec") or 0,
                "bpm": track.get("bpm"),
            }
            for track in list_audio_tracks(project_dir)
        ]
    except Exception as exc:  # A bad track never blocks opening the project.
        logger.warning("audio track projection failed for %s: %s", project_dir, exc)
        return []


def _studio(project_dir: Path) -> dict[str, Any] | None:
    """The showcase's view of the project's files (pipeline/studio_view.py)."""
    try:
        from pipeline.studio_view import studio_view

        return studio_view(project_dir)
    except Exception as exc:  # The rest of the workspace still opens.
        logger.warning("studio view failed for %s: %s", project_dir, exc)
        return None


def _build_workspace_snapshot_uncached(project_id: str, project_dir: Path) -> dict[str, Any]:
    try:
        # Under file-first contract: check if derived SQLite indexes need self-healing from canonical files
        try:
            from core.local_project import LocalProject
            lp = LocalProject(project_dir)
            store_candidates = list((project_dir / "story_atom").glob("*/store.db")) if (project_dir / "story_atom").is_dir() else []
            sqlite_missing = not lp.db_path.is_file()
            store_missing = not store_candidates or not store_candidates[0].is_file()
            has_canonical = (lp.graph_dir / "project_graph.json").is_file() or (lp.story_dir / "cast.json").is_file()
            if (sqlite_missing or store_missing) and has_canonical:
                logger.info("Self-healing derived SQLite indexes from canonical project files for %s", project_id)
                lp.rebuild_all_indexes()
        except Exception:
            logger.warning("Auto-rebuilding derived indexes failed for %s", project_id, exc_info=True)

        manifest = load_json(project_dir / "project_manifest.json", {})
        onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
        completion_state = phase_completion_state(project_dir, manifest)
        graph_for_artifacts = _graph_data(project_dir)
        artifact_progress = pipeline_artifact_progress(project_dir, manifest, graph_for_artifacts)
        project = _build_project_summary(project_id, project_dir, manifest, onboarding, completion_state=completion_state)
        # Story Atom is the only story model; a project that opens is a Story
        # Atom project, so there is nothing left to classify and nothing to
        # take over. Both keys stay so the Studio contract does not move.
        project["storySource"] = "story_atom"
        project["legacyTakeoverAvailable"] = False
        creative_concept = _build_creative_concept(project_dir, manifest, onboarding)
        # Outline sockets: each element points at a Story Atom field and renders
        # what is there. This does NOT pass through graph-v5 — it reads the
        # vendor graph directly, so a field Story Atom writes can reach the
        # screen without a second schema having to model it first.
        socket_surfaces = surfaces_for_project(
            project_dir,
            ("outline", "entities", "script", "media"),
        )
        outline_sockets = socket_surfaces["outline"]
        # Who each entity IS, straight off Story Atom. What we have RENDERED of
        # them still comes from `_build_entities` below: Story Atom mints media
        # per picture, never per cast member, age, state, prop or location, so
        # an entity card is half socket and half production state by nature.
        entity_sockets = socket_surfaces["entities"]
        script_sockets = socket_surfaces["script"]
        media_sockets = socket_surfaces["media"]
        skeleton_plan = _build_skeleton_plan(
            project_dir,
            outline_surface=outline_sockets,
            entity_surface=entity_sockets,
            script_surface=script_sockets,
        )
        entities = _build_entities(
            project_dir,
            manifest,
            entity_surface=entity_sockets,
        )
        timeline_frames = _build_timeline_frames(
            project_dir,
            manifest,
            media_surface=media_sockets,
            script_surface=script_sockets,
        )
        beat_frame_sets = _build_beat_frame_sets(timeline_frames)
        storyboard_frames = _build_storyboard_frames(
            project_dir,
            manifest,
            media_surface=media_sockets,
            script_surface=script_sockets,
        )
        # Both frame surfaces, because dialogue is linked to frames and a comic
        # has no timeline ones: it renders no clips, so the index was empty and
        # every line was dropped for want of a frame to hang on. Live on
        # 2026-08-05 a comic with four authored lines and drawn speech balloons
        # reported zero dialogue blocks. The studio already captions off
        # storyboard frames (dialogueDisplay.frameForOutlineItem), so only the
        # read model was missing them.
        dialogue_blocks = _build_dialogue_blocks(
            project_dir,
            timeline_frames,
            storyboard_frames,
            script_surface=script_sockets,
        )
        comic_pages = _build_comic_pages(
            project_dir,
            media_surface=media_sockets,
        )
        creative_output = read_text(project_dir / "creative_output" / "creative_output.md")
        outline_package = None
        scripts_package = None
        try:
            from pipeline.storyatom.presentation import (
                load_outline_package,
                load_scripts_package,
                overlay_outline_sockets,
                packet_snapshot,
            )

            outline_packet = load_outline_package(project_dir)
            scripts_packet = load_scripts_package(project_dir)
            outline_package = packet_snapshot(outline_packet)
            scripts_package = packet_snapshot(scripts_packet)
            if outline_package is not None:
                # Chronicle events name their lane by id; the lane's authored
                # name ("present storm night", relation "prior") lives on the
                # lane_ node. Carry it so the Outline can head each timeline.
                outline_package["lanes"] = _outline_lanes(project_dir)
            outline_sockets = overlay_outline_sockets(outline_sockets, outline_packet)
        except Exception:  # noqa: BLE001 - packets must never blank the workspace
            logger.warning("storyatom_presentation_failed dir=%s", project_dir, exc_info=True)
        # Script + media sockets: the Story Atom graph is the authoring source.
        # Prefer the wave-7 scripts packet when Story Atom has written it —
        # that is the frames-ready text the image-generation gate reviews.
        script_text = str((scripts_package or {}).get("text") or "").strip()
        if not script_text:
            script_text = script_markdown_from_surface(script_sockets)
        # The Story Atom graph is the authoring source, so it writes the script
        # when it can. The socket walk above builds from `script.scenes` and
        # `script.beats`, and a comic has neither — its structure is pages and
        # panels — so a twelve-panel issue came out as a heading and a few
        # lines of movement prose while the graph held the whole issue.
        story_atom_ready = bool((scripts_package or {}).get("text"))
        if not story_atom_ready:
            try:
                from pipeline.storyatom.graph_handle import open_story_atom_graph

                story_atom = open_story_atom_graph(project_dir)
                if story_atom.ready:
                    story_atom_ready = True
                    authored = story_atom.script_markdown()
                    if len(authored.strip()) > len("# Script"):
                        script_text = authored
            except Exception:  # noqa: BLE001 - a script must never blank the workspace
                logger.warning("story_atom_script_failed dir=%s", project_dir, exc_info=True)
        if not story_atom_ready and not script_sockets.get("ready") and not script_text.strip():
            # Nothing authored yet: show whatever prose the project already has
            # rather than an empty Script tab.
            script_text = creative_output
        report_path = project_dir / "reports" / "project_report.md"
        video_projection = project_dir / "reports" / "video_prompt_projection.md"
        final_export = _resolve_existing_rel_path(
            project_dir,
            [
                "video/export/*_final.mp4",
                "video/export/*_final.mov",
                "video/export/*_final.webm",
                "video/export/*.mp4",
                "video/export/*.mov",
                "video/export/*.webm",
            ],
            _manifest_export_path(manifest),
        )
        comic_exports = comic_export_rels(project_dir)
        cover_summary = project_dir / "reports" / "project_cover_summary.md"
        cover_meta = project_dir / "reports" / "project_cover_meta.json"
        manifest_cover = _manifest_project_cover(manifest)
        cover_known = _project_cover_known(project_dir, manifest=manifest, completion_state=completion_state)
        cover_image_rel = _project_cover_rel(project_dir, manifest=manifest, completion_state=completion_state)
        cover_summary_rel = Path(str(manifest_cover.get("summaryPath") or _PROJECT_COVER_SUMMARY_REL)).as_posix().lstrip("./")
        cover_meta_rel = Path(str(manifest_cover.get("metaPath") or _PROJECT_COVER_META_REL)).as_posix().lstrip("./")
        ui_phase_report = ui_phase_report_path(project_dir)
        dialogue_coverage = _build_dialogue_coverage(project_dir)
        workspace_state = load_workspace_state(project_dir)

        recovery = _compact_storyatom_recovery(
            project_dir,
            (workspace_state or {}).get("approvals")
            if isinstance(workspace_state, dict)
            else None,
        )
        pipeline_blocked = derive_pipeline_blocked(manifest, artifact_progress)
        from pipeline.storyatom.presentation import authoring_store_projection, project_document
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        document = None
        try:
            document_graph = open_story_atom_graph(project_dir)
            store_view = authoring_store_projection(project_dir, project_id)
            use_live_store = bool(
                store_view.get('hasStore') and
                (not document_graph.ready or store_view.get('hasInFlightCall')
                 or store_view.get('hasUnacceptedCall'))
            )
            projected_nodes = store_view['nodes'] if use_live_store else document_graph.nodes('')
            projected_edges = store_view['edges'] if use_live_store else document_graph.graph.get('edges') or []
            receipt = {key: store_view[key] for key in
                       ('commitSequence', 'storeRevision', 'completedCallCount', 'receipt')}
            document = project_document(
                project_id=project_id, status=str(project.get('status') or ''),
                nodes=projected_nodes, outline_surface=outline_sockets,
                outline_packet=outline_package, scripts_packet=scripts_package,
                edges=projected_edges, commit_receipt=receipt,
                dialogue_extraction=store_view.get('dialogueExtraction'),
            )
        except Exception:  # An additive projection must not blank legacy workspaces.
            logger.exception("PROJECT_DOCUMENT_PROJECTION_FAILED project_id=%s", project_id)
        return {
            "project": project,
            "projectDocument": document,
            "creativeConcept": creative_concept,
            "skeletonPlan": skeleton_plan,
            "outlineSockets": outline_sockets,
            "outlinePackage": outline_package,
            "entitySockets": entity_sockets,
            "scriptSockets": script_sockets,
            "scriptsPackage": scripts_package,
            "mediaSockets": media_sockets,
            "scriptText": script_text,
            "entities": entities,
            "storyboardFrames": storyboard_frames,
            "timelineFrames": timeline_frames,
            "comicPages": comic_pages,
            "audioTracks": _audio_tracks(project_dir),
            "cut": read_cut(project_dir) or [],
            "studio": _studio(project_dir),
            "beatFrameSets": beat_frame_sets,
            "timelineBeatSlots": [
                {
                    "beatId": item["beatId"],
                    "sequence": item["sequence"],
                    "frameIds": item["frameIds"],
                    "selectedFrameId": item["selectedFrameId"],
                    "ready": item["ready"],
                }
                for item in beat_frame_sets
            ],
            "dialogueBlocks": dialogue_blocks,
            "workers": [],
            "messages": _build_chat_history(project_dir),
            "workflow": workspace_state,
            "recovery": recovery,
            # Surface manifest.phase_N.status='blocked' as a top-level field so
            # the UI can render an actionable "Phase X blocked: <reason>" banner
            # instead of parking on a stale RENDERING pill. Centralised in
            # derive_pipeline_blocked so the gateway, sidecar, and any future
            # consumer agree on the shape — see also CONCURRENCY_ROADMAP B3.
            "pipelineBlocked": pipeline_blocked,
            "executionState": derive_workspace_execution_state(
                project,
                recovery,
                pipeline_blocked,
            ),
            "progression": _workspace_progression(
                project_dir,
                (workspace_state or {}).get("approvals")
                if isinstance(workspace_state, dict)
                else None,
            ),
            # AUDIT-2 follow-up: surface stale-schema notification so the
            # Morpheus chat / studio can render an "Update" callout. Empty
            # when the project is fully on-spec; carries counts + summary
            # text when fields exist in the outline but aren't lifted onto
            # the structured graph nodes.
            "schemaUpdate": detect_schema_staleness(project_dir),
            "reports": {
                "projectReport": _project_file_url(project_dir, report_path.relative_to(project_dir)) if report_path.exists() else None,
                "videoPromptProjection": _project_file_url(project_dir, video_projection.relative_to(project_dir)) if video_projection.exists() else None,
                "finalExport": _project_file_url(project_dir, final_export),
                # Comic deliverables (Stage 6 comic scope) — written by the
                # ensemble export pass to comic/export/; None until exported.
                "comicPagesZip": _project_file_url(project_dir, comic_exports["pagesZip"]),
                "comicPdf": _project_file_url(project_dir, comic_exports["pdf"]),
                "projectCover": _project_file_url(project_dir, cover_image_rel) if cover_known else None,
                "projectCoverSummary": _project_file_url(project_dir, cover_summary_rel) if cover_known or cover_summary.exists() else None,
                "projectCoverMeta": _project_file_url(project_dir, cover_meta_rel) if cover_known or cover_meta.exists() else None,
                "greenlightReport": _project_file_url(project_dir, ui_phase_report.relative_to(project_dir)) if ui_phase_report.exists() else None,
                "uiPhaseReport": _project_file_url(project_dir, ui_phase_report.relative_to(project_dir)) if ui_phase_report.exists() else None,
                "dialogueCoverage": dialogue_coverage,
            },
        }
    except Exception:
        logger.exception(
            "workspace_snapshot_failed project_id=%s dir=%s",
            project_id,
            project_dir,
        )
        return {
            "project": {"id": project_id, "title": "", "status": "initializing"},
            "creativeConcept": None,
            "skeletonPlan": None,
            "outlineSockets": {"surface": "outline", "values": {}, "labels": {}, "unresolved": [], "ready": False},
            "outlinePackage": None,
            "entitySockets": {"surface": "entities", "values": {}, "labels": {}, "unresolved": [], "ready": False},
            "scriptSockets": {"surface": "script", "values": {}, "labels": {}, "unresolved": [], "ready": False},
            "scriptsPackage": None,
            "mediaSockets": {"surface": "media", "values": {}, "labels": {}, "unresolved": [], "ready": False},
            "scriptText": None,
            "entities": {"cast": [], "locations": [], "props": []},
            "storyboardFrames": [],
            "timelineFrames": [],
            "comicPages": [],
            "audioTracks": [],
            "cut": [],
            "studio": None,
            "beatFrameSets": [],
            "timelineBeatSlots": [],
            "dialogueBlocks": [],
            "workers": [],
            "messages": [],
            "workflow": None,
            "recovery": None,
            "pipelineBlocked": None,
            "progression": None,
            "executionState": {
                "state": "blocked",
                "readiness": None,
                "reasonCode": "workspace_unavailable",
                "displayMessage": "The workspace is temporarily unavailable.",
                "action": "wait",
                "retryable": True,
                "source": "workspace",
            },
            "schemaUpdate": {"stale": False},
            "reports": {
                "projectReport": None,
                "videoPromptProjection": None,
                "finalExport": None,
                "comicPagesZip": None,
                "comicPdf": None,
                "projectCover": None,
                "projectCoverSummary": None,
                "projectCoverMeta": None,
                "greenlightReport": None,
                "uiPhaseReport": None,
                "dialogueCoverage": None,
            },
            "_incomplete": True,
        }


def build_workspace_snapshot(project_id: str, project_dir: Path) -> dict[str, Any]:
    try:
        cache_key = _workspace_snapshot_cache_key(project_dir)
        signature = _workspace_snapshot_signature(project_dir)
        cached = _WORKSPACE_SNAPSHOT_CACHE.get(cache_key)
        now = time.monotonic()
        if cached is not None:
            cached_at, cached_signature, snapshot = cached
            if cached_signature == signature and (now - cached_at) < _WORKSPACE_SNAPSHOT_TTL_SECONDS:
                return snapshot
            if cached_signature == signature:
                _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (now, cached_signature, snapshot)
                return snapshot
    except Exception as exc:
        logger.warning(
            "build_workspace_snapshot cache lookup failed for project %s: %s",
            project_id,
            exc,
        )
        now = time.monotonic()
        cache_key = None

    # Every focused builder below reads the same Story Atom package through a
    # different projection. Mature packages are large enough that repeatedly
    # decoding them can exceed the UI's 75s open timeout. Scope the decoded
    # graph to this one snapshot; filesystem signatures still govern the
    # outer snapshot cache and the next request sees any changed checkpoint.
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        snapshot = _build_workspace_snapshot_uncached(project_id, project_dir)

    if cache_key is not None:
        try:
            _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (now, signature, snapshot)
            if len(_WORKSPACE_SNAPSHOT_CACHE) > _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE:
                oldest = sorted(_WORKSPACE_SNAPSHOT_CACHE, key=lambda k: _WORKSPACE_SNAPSHOT_CACHE[k][0])
                for k in oldest[: len(_WORKSPACE_SNAPSHOT_CACHE) - _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE]:
                    _WORKSPACE_SNAPSHOT_CACHE.pop(k, None)
        except Exception as exc:
            logger.warning(
                "build_workspace_snapshot cache store failed for project %s: %s",
                project_id,
                exc,
            )

    return snapshot
