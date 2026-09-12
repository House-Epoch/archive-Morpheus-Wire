from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile

from core.visual_references import (
    IMAGE_SUFFIXES,
    apply_visual_references_to_onboarding,
)
from pipeline.source_normalization import persist_normalized_source


@dataclass(frozen=True)
class ConceptRouteDependencies:
    assert_project: Callable[[str], Path]
    creative_concept_payload: Callable[[str], dict[str, Any]]
    load_json: Callable[[Path, Any], Any]
    mark_project_file_change: Callable[..., None]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]
    get_projects_persistence: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    log_exception: Callable[..., None]
    read_source_document_text: Callable[[Path], str]
    project_file_url: Callable[[str | Path | None], str | None]
    # Starts a pipeline job (job_key, phase numbers). Used by the media-style
    # route to run the restyle conversion as a worker job rather than holding
    # the request open for minutes of provider calls. Optional so existing
    # test harnesses that build these deps keep working.
    spawn_pipeline_job: Callable[..., Awaitable[dict[str, Any]]] | None = None
    # Media-style mutation changes the inputs of every paid image/video lane.
    # The route performs a fail-closed read before enqueue; the mutation target
    # is persisted on the queue row and applied only by its claimed worker
    # while that worker owns the durable project execution fence.
    active_project_jobs: Callable[[str], Awaitable[list[dict[str, Any]] | None]] | None = None


def _concept_upload_target(project_dir: Path, filename: str | None) -> Path:
    """Return a source-file target for a single untrusted multipart filename."""
    raw_name = str(filename or "upload.bin").strip()
    windows_name = PureWindowsPath(raw_name)
    if (
        not raw_name
        or raw_name in {".", ".."}
        or "\x00" in raw_name
        or "/" in raw_name
        or "\\" in raw_name
        or Path(raw_name).is_absolute()
        or windows_name.is_absolute()
        or windows_name.drive
    ):
        raise HTTPException(status_code=400, detail="invalid_concept_upload_filename")

    project_root = Path(project_dir).resolve()
    source_dir = project_root / "source_files"
    source_root = source_dir.resolve()
    if source_root != source_dir:
        raise HTTPException(status_code=400, detail="invalid_concept_upload_path")

    target = (source_root / raw_name).resolve()
    try:
        target.relative_to(source_root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_concept_upload_path") from exc
    return target


def create_concept_router(deps: ConceptRouteDependencies) -> APIRouter:
    router = APIRouter()

    async def _priced_style_quote(project_dir: Path, quote: Any) -> dict[str, Any]:
        """Quote the same prospective restyle+clip plans spawn will authorize."""
        from core.financials import job_credits_billed
        from web.media_style_service import MODE_RESTYLE

        payload = quote.to_json()
        if quote.mode != MODE_RESTYLE:
            payload.update(
                {
                    "totalCredits": 0,
                    "clipCredits": 0,
                    "jobCeilingUsd": 0.0,
                    "requiredHoldCredits": 0,
                    "affordabilityKnown": True,
                }
            )
            return payload

        def _price() -> tuple[int, int, float, int]:
            from core.economy import (
                job_preflight_cost_for_phases,
                required_hold_credits_for_job,
            )
            from pipeline.storyatom.adapter import current_authoring_revision
            from web.sidecar_queue_jobs import (
                build_media_restyle_spend_plans,
                combined_spend_plan_ceiling_usd,
            )

            revision = current_authoring_revision(project_dir)
            plans = build_media_restyle_spend_plans(
                project_dir,
                expected_authoring_revision=revision,
                target_media_style=quote.media_style,
            )
            combined_plan_usd = combined_spend_plan_ceiling_usd(plans)
            phase_estimate, min_hold_credits = job_preflight_cost_for_phases(
                "media_restyle", [6]
            )
            job_ceiling_usd = max(float(phase_estimate), combined_plan_usd)
            required_hold_credits = required_hold_credits_for_job(
                job_ceiling_usd,
                min_hold_credits=min_hold_credits,
            )
            clip_usd = sum(
                float(getattr(plan, "estimated_max_usd", 0.0) or 0.0)
                for plan in plans
                if str(getattr(plan, "stage", "") or "") == "clips"
            )
            clip_credits = job_credits_billed(clip_usd) if clip_usd > 0 else 0
            return (
                int(quote.restyle_credits + clip_credits),
                int(clip_credits),
                job_ceiling_usd,
                required_hold_credits,
            )

        try:
            (
                total_credits,
                clip_credits,
                job_ceiling_usd,
                required_hold_credits,
            ) = await asyncio.to_thread(_price)
        except Exception:  # noqa: BLE001 - uncertainty must be explicit to UI
            payload.update(
                {
                    "totalCredits": None,
                    "clipCredits": None,
                    "jobCeilingUsd": None,
                    "requiredHoldCredits": None,
                    "affordabilityKnown": False,
                    "affordabilityReason": "current_revision_plan_unavailable",
                }
            )
        else:
            payload.update(
                {
                    "totalCredits": total_credits,
                    "clipCredits": clip_credits,
                    "jobCeilingUsd": job_ceiling_usd,
                    "requiredHoldCredits": required_hold_credits,
                    "affordabilityKnown": True,
                }
            )
        return payload

    @router.get("/api/projects/{project_id}/concept")
    async def get_project_concept(project_id: str) -> dict[str, Any]:
        return deps.creative_concept_payload(project_id)

    @router.get("/api/projects/{project_id}/media-style")
    async def get_project_media_style(project_id: str) -> dict[str, Any]:
        """Current style, what a change would cost, and any branches held."""
        from web.media_style_service import media_style_state

        project_dir = deps.assert_project(project_id)
        return media_style_state(project_dir)

    @router.get("/api/projects/{project_id}/media-style/quote")
    async def quote_project_media_style(project_id: str, style: str) -> dict[str, Any]:
        from web.media_style_service import MediaStyleError, quote_style_change

        project_dir = deps.assert_project(project_id)
        try:
            quote = quote_style_change(project_dir, style)
        except MediaStyleError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return await _priced_style_quote(project_dir, quote)

    @router.post("/api/projects/{project_id}/media-style")
    async def set_project_media_style(
        project_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Queue an owned style mutation and, when needed, its paid restyle.

        The request is read/quote only. The exact target is durable on the job
        row; the claimed worker archives, switches and restores/stales while it
        owns the project lease, then continues to providers only after sync.
        """
        from web.media_style_service import (
            MODE_NOOP,
            MODE_RESTYLE,
            MediaStyleError,
            quote_style_change,
        )

        project_dir = deps.assert_project(project_id)
        style = str(payload.get("mediaStyle") or payload.get("media_style") or "").strip()
        try:
            quote = quote_style_change(project_dir, style)
        except MediaStyleError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if quote.mode == MODE_NOOP:
            payload_out = await _priced_style_quote(project_dir, quote)
            payload_out.update(
                {
                    "needsRestyleJob": False,
                    "mutationPending": False,
                    "targetMediaStyle": quote.media_style,
                    "unchanged": True,
                }
            )
            return payload_out
        if deps.active_project_jobs is None or deps.spawn_pipeline_job is None:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "project_mutation_fence_unavailable",
                    "project_id": project_id,
                    "message": "Media style cannot change safely right now. Retry shortly.",
                },
            )

        # Give the caller an immediate typed conflict. Durable queue ownership
        # closes the TOCTOU window: if a different claim wins after this read,
        # this mutation stays parked until its worker owns the project.
        active_jobs = await deps.active_project_jobs(project_id)
        if active_jobs is None:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "queue_state_unavailable",
                    "project_id": project_id,
                    "message": "Cannot verify project job ownership. Retry shortly.",
                },
            )
        if active_jobs:
            active = active_jobs[0]
            active_job_key = str(active.get("job_key") or "").strip()
            active_payload = (
                active.get("payload")
                if isinstance(active.get("payload"), dict)
                else {}
            )
            active_target = str(
                active_payload.get("target_media_style")
                or active_payload.get("targetMediaStyle")
                or ""
            ).strip()
            style_job = active_job_key in {"media_style_change", "media_restyle"}
            if not style_job or active_target != style:
                detail: dict[str, Any] = {
                    "error": (
                        "media_style_target_conflict"
                        if style_job
                        else "project_job_active"
                    ),
                    "project_id": project_id,
                    "job_key": active_job_key or None,
                    "status": str(active.get("status") or "active"),
                    "message": (
                        "A different media-style target is already queued."
                        if style_job
                        else "Finish or stop the active project job before changing media style."
                    ),
                }
                if style_job:
                    detail.update(
                        {
                            "requestedTargetMediaStyle": style,
                            "activeTargetMediaStyle": active_target or None,
                        }
                    )
                raise HTTPException(status_code=409, detail=detail)

        restyle = quote.mode == MODE_RESTYLE
        job = await deps.spawn_pipeline_job(
            "media_restyle" if restyle else "media_style_change",
            6,
            display_name=(
                "Media Style Conversion" if restyle else "Media Style Change"
            ),
            running_message=(
                f"Converting {quote.image_count} image(s) to {quote.media_style}"
                if restyle
                else f"Switching media style to {quote.media_style}"
            ),
            target_media_style=quote.media_style,
        )
        payload_out = await _priced_style_quote(project_dir, quote)
        payload_out.update(
            {
                "needsRestyleJob": restyle,
                "mutationPending": True,
                "targetMediaStyle": quote.media_style,
                "job": job,
            }
        )
        return payload_out

    @router.post("/api/projects/{project_id}/concept/upload")
    async def upload_project_concept_file(
        project_id: str,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        source_dir = project_dir / "source_files"
        source_dir.mkdir(parents=True, exist_ok=True)
        target = _concept_upload_target(project_dir, file.filename)
        content = await file.read()
        target.write_bytes(content)
        rel_path = target.relative_to(project_dir.resolve())
        deps.mark_project_file_change(project_dir, rel_path, source="ui_concept_upload")
        await deps.sync_project_asset_if_needed(project_dir, rel_path)

        onboarding_path = source_dir / "onboarding_config.json"
        onboarding = deps.load_json(onboarding_path, {})
        if not isinstance(onboarding, dict):
            onboarding = {}
        source_files = [
            str(item)
            for item in (onboarding.get("sourceFiles") or [])
            if isinstance(item, str) and item.strip()
        ]
        rel_text = rel_path.as_posix()
        if rel_text not in source_files:
            onboarding["sourceFiles"] = [*source_files, rel_text]
            onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
            rel_onboarding = onboarding_path.relative_to(project_dir)
            deps.mark_project_file_change(
                project_dir,
                rel_onboarding,
                source="ui_concept_upload",
            )
            await deps.sync_project_asset_if_needed(project_dir, rel_onboarding)

        is_image = target.suffix.lower() in IMAGE_SUFFIXES
        extracted_text = "" if is_image else deps.read_source_document_text(target)
        normalized_source = None
        if extracted_text.strip():
            normalized_source = persist_normalized_source(project_dir, target, extracted_text)
            normalized_sources = [
                item
                for item in (onboarding.get("normalizedSources") or [])
                if isinstance(item, dict)
                and item.get("document_id") != normalized_source.get("document_id")
            ]
            onboarding["normalizedSources"] = [*normalized_sources, normalized_source]
            onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
            for normalized_rel in (
                normalized_source["normalized_path"],
                "source_files/source_index.json",
                onboarding_path.relative_to(project_dir),
            ):
                await deps.sync_project_asset_if_needed(project_dir, normalized_rel)

        return {
            "text": extracted_text,
            "path": rel_text,
            "isImage": is_image,
            "imageUrl": deps.project_file_url(rel_path) if is_image else None,
            "normalizedSource": normalized_source,
        }

    @router.post("/api/projects/{project_id}/concept")
    async def set_project_concept(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        onboarding_path = project_dir / "source_files" / "onboarding_config.json"
        onboarding_path.parent.mkdir(parents=True, exist_ok=True)
        onboarding = deps.load_json(onboarding_path, {})
        onboarding["extraDetails"] = (
            payload.get("synopsis")
            or payload.get("sourceText")
            or onboarding.get("extraDetails", "")
        )
        if payload.get("genre"):
            onboarding["genre"] = [
                item.strip()
                for item in str(payload["genre"]).split(",")
                if item.strip()
            ]
        elif payload.get("genres"):
            genres = payload.get("genres") or []
            if isinstance(genres, str):
                onboarding["genre"] = [
                    item.strip()
                    for item in genres.split(",")
                    if item.strip()
                ]
            else:
                onboarding["genre"] = [
                    str(item).strip()
                    for item in genres
                    if str(item).strip()
                ]
        if payload.get("tone"):
            onboarding["mood"] = [
                item.strip()
                for item in str(payload["tone"]).split(",")
                if item.strip()
            ]
        if payload.get("mediaStyle"):
            style_slug = str(payload["mediaStyle"]).strip()
            onboarding["mediaStyle"] = style_slug
            from pipeline.media_style import MEDIA_STYLE_PREFIX as _STYLE_PREFIX_TABLE

            if style_slug in _STYLE_PREFIX_TABLE:
                onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE[style_slug]
            elif not onboarding.get("mediaStylePrefix"):
                onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE.get("live_clear", "")
        # Prefer explicit frameBudget (wizard produce target). beatCount /
        # frameCount remain for older clients.
        if payload.get("frameBudget") is not None:
            frame_budget = payload.get("frameBudget")
            if frame_budget in ("", None, "auto"):
                onboarding["frameBudget"] = "auto"
                onboarding["beatBudget"] = "auto"
            else:
                try:
                    normalized_frames = max(1, int(frame_budget))
                except (TypeError, ValueError):
                    normalized_frames = 1
                onboarding["frameBudget"] = normalized_frames
                onboarding["beatBudget"] = (normalized_frames + 5) // 6
            onboarding["framesPerBeat"] = 6
        else:
            beat_count = payload.get("beatCount")
            if beat_count is not None:
                if beat_count in ("", None, "auto"):
                    onboarding["beatBudget"] = "auto"
                    onboarding["frameBudget"] = "auto"
                else:
                    try:
                        normalized_beats = max(1, int(beat_count))
                    except (TypeError, ValueError):
                        normalized_beats = 1
                    onboarding["beatBudget"] = normalized_beats
                    onboarding["frameBudget"] = normalized_beats * 6
                onboarding["framesPerBeat"] = 6
            elif payload.get("frameCount") is not None:
                # Compatibility for archived v1 clients: frameCount retains its
                # original meaning while we expose a display-only derived beat cap.
                frame_count = payload.get("frameCount")
                if frame_count in ("", None, "auto"):
                    onboarding["frameBudget"] = "auto"
                    onboarding["beatBudget"] = "auto"
                else:
                    try:
                        normalized_frames = max(1, int(frame_count))
                    except (TypeError, ValueError):
                        normalized_frames = 1
                    onboarding["frameBudget"] = normalized_frames
                    onboarding["beatBudget"] = (normalized_frames + 5) // 6
                onboarding["framesPerBeat"] = 6
        if payload.get("projectScopes") is not None or payload.get("projectScope") is not None:
            raw_scopes = payload.get("projectScopes")
            requested = (
                [str(item or "").strip().lower() for item in raw_scopes]
                if isinstance(raw_scopes, (list, tuple))
                else []
            )
            if not any(requested):
                requested = [str(payload.get("projectScope") or "film").strip().lower()]
            scopes = [
                item
                for item in dict.fromkeys(requested)
                if item in {"film", "short_story", "comic", "trailer"}
            ] or ["film"]
            onboarding["projectScopes"] = scopes
            # Legacy single-scope readers keep seeing the primary scope.
            onboarding["projectScope"] = scopes[0]
        from pipeline.ensemble.spec import PIPELINE_ENGINE
        from pipeline.project_runtime_config import STORY_ENGINE_STORYATOM

        onboarding["pipelineEngine"] = PIPELINE_ENGINE
        # Morpheuswire.io stages 1/3 default: Story Atom. Respect an explicit
        # client/opt-in value when already present on the onboarding payload.
        if not str(onboarding.get("storyEngine") or onboarding.get("story_engine") or "").strip():
            onboarding["storyEngine"] = STORY_ENGINE_STORYATOM
        if "expandPrompt" in payload or "expand_prompt" in payload:
            raw_expand = payload.get("expandPrompt", payload.get("expand_prompt"))
            if isinstance(raw_expand, bool):
                onboarding["expandPrompt"] = raw_expand
            else:
                onboarding["expandPrompt"] = str(raw_expand or "").strip().lower() in {
                    "1",
                    "true",
                    "yes",
                    "on",
                }
        if payload.get("creativityLevel"):
            creativity = str(payload["creativityLevel"]).strip().lower()
            if creativity == "unbounded":
                creativity = "creative"
            if creativity not in {"strict", "balanced", "creative"}:
                creativity = "balanced"
            from core.morpheuswire_contracts import creative_freedom_contract, default_dialogue_workflow

            freedom = creative_freedom_contract(creativity)
            onboarding["creativeFreedom"] = creativity
            onboarding["creativeFreedomPermission"] = freedom["permission"]
            onboarding["creativeFreedomFailureModes"] = freedom["failure_modes"]
            onboarding["dialoguePolicy"] = freedom["dialogue_policy"]
            onboarding["dialogueWorkflow"] = default_dialogue_workflow()

        from pipeline.media_style import (
            MEDIA_STYLE_PREFIX as _STYLE_PREFIX_TABLE,
            default_media_style_for_scope,
        )

        if not onboarding.get("mediaStyle"):
            # Runs after the scope block above, so the project's own form picks
            # the starting style: a comic is drawn, and defaulting it to
            # live-action photography rendered every page photographic.
            onboarding["mediaStyle"] = default_media_style_for_scope(
                onboarding.get("projectScope")
            )
        if not onboarding.get("mediaStylePrefix"):
            style_slug = onboarding["mediaStyle"]
            onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE.get(
                style_slug,
                _STYLE_PREFIX_TABLE.get("live_clear", ""),
            )

        if not onboarding.get("conceptSubmittedAt"):
            onboarding["conceptSubmittedAt"] = datetime.now(timezone.utc).isoformat()
        onboarding.pop("initialDescription", None)
        visual_reference_paths: list[Path] = []
        if "visualReferences" in payload:
            _refs, visual_reference_paths = apply_visual_references_to_onboarding(
                project_dir,
                onboarding,
                payload.get("visualReferences"),
                source="onboarding",
            )
        onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
        rel_onboarding = onboarding_path.relative_to(project_dir)
        deps.mark_project_file_change(project_dir, rel_onboarding, source="ui_concept_update")
        await deps.sync_project_asset_if_needed(project_dir, rel_onboarding)
        for rel_visual_path in visual_reference_paths:
            deps.mark_project_file_change(project_dir, rel_visual_path, source="ui_concept_update")
            await deps.sync_project_asset_if_needed(project_dir, rel_visual_path)

        pitch_path = project_dir / "source_files" / "pitch.md"
        pitch_path.parent.mkdir(parents=True, exist_ok=True)
        source_text = (
            payload.get("sourceText")
            or payload.get("synopsis")
            or payload.get("extraDetails")
            or payload.get("description")
            or ""
        )
        if str(source_text).strip():
            pitch_path.write_text(str(source_text).strip() + "\n", encoding="utf-8")
            rel_pitch = pitch_path.relative_to(project_dir)
            rel_pitch_text = rel_pitch.as_posix()
            source_files = [
                str(item)
                for item in (onboarding.get("sourceFiles") or [])
                if isinstance(item, str) and item.strip()
            ]
            if rel_pitch_text not in source_files:
                onboarding["sourceFiles"] = [*source_files, rel_pitch_text]
            normalized_source = persist_normalized_source(
                project_dir, pitch_path, pitch_path.read_text(encoding="utf-8"),
                authority=(
                    "derived" if any(
                        isinstance(item, dict)
                        and item.get("sourcePath") != rel_pitch_text
                        and item.get("authority", "canonical") == "canonical"
                        for item in onboarding.get("normalizedSources") or []
                    ) else "canonical"
                ),
            )
            normalized_sources = [
                item
                for item in (onboarding.get("normalizedSources") or [])
                if isinstance(item, dict)
                and item.get("document_id") != normalized_source.get("document_id")
            ]
            onboarding["normalizedSources"] = [*normalized_sources, normalized_source]
            onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
            deps.mark_project_file_change(project_dir, rel_pitch, source="ui_concept_update")
            await deps.sync_project_asset_if_needed(project_dir, rel_pitch)
            await deps.sync_project_asset_if_needed(
                project_dir, normalized_source["normalized_path"]
            )
            await deps.sync_project_asset_if_needed(project_dir, "source_files/source_index.json")
            await deps.sync_project_asset_if_needed(project_dir, rel_onboarding)

        persistence = deps.get_projects_persistence(deps.get_http_client())
        if persistence is not None:
            try:
                await persistence.ensure_project(project_dir, include_graph_snapshot=True)
            except Exception as exc:  # noqa: BLE001 - persistence mirror is advisory
                deps.log_exception(
                    "SupabasePersistence",
                    "concept_project_ensure_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_dir.name,
                )
            # `user_projects.concept` persists onboarding_config, and it was
            # written exactly once -- at project creation, where the Studio
            # deliberately sends no scope because the onboarding wizard's scope
            # step is the authority. Every scope the wizard then wrote landed on
            # disk only, so the durable row kept saying "film" for the life of
            # the project: the dashboard listed a comic with film status copy,
            # any summary served off the row (cold pod, unhydrated replica) gave
            # the workspace the film tab strip and the video timeline, and
            # re-entering the wizard pre-selected Film -- re-submitting from
            # there overwrote the user's comic selection on disk.
            update_row = getattr(persistence, "update_user_project_listing_fields", None)
            if callable(update_row):
                try:
                    await update_row(project_dir.name, {"concept": onboarding})
                except Exception as exc:  # noqa: BLE001 - row mirror is advisory
                    deps.log_exception(
                        "SupabasePersistence",
                        "concept_user_project_row_update_failed",
                        exc,
                        level=logging.WARNING,
                        project_id=project_dir.name,
                    )

        try:
            await deps.ensure_pipeline_catchup(project_id)
        except Exception as exc:  # noqa: BLE001 - catch-up is advisory here
            deps.log_exception(
                "PipelineCatchup",
                "concept_update_catchup_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )
        return deps.creative_concept_payload(project_id)

    return router
