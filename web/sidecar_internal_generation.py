"""Internal generation bridge helpers for the sidecar app."""
from __future__ import annotations

import asyncio
import json
import shutil
import time
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import HTTPException

from core.telemetry import activate_run_context
from media.paths import (
    cast_id_from_composite_path,
    entity_descriptor_from_relative_path,
    frame_id_from_frame_image_path,
    frame_id_from_frame_video_path,
    normalize_media_path_text,
    prop_generated_dir,
    prop_variants_dir,
)
from pipeline.handlers import (
    PROP_REFERENCE_ASPECT_RATIO,
    CastImageInput,
    FrameInput,
    LocationGridInput,
    VideoClipInput,
    XAIImageInput,
    get_handler,
)
from pipeline.llm.xai_client import XAI_BASE_URL
from pipeline.storyatom.packages.video_capabilities import default_video_capabilities
from pipeline.video_api_audit import (
    file_metadata,
    request_model_to_dict,
    write_video_api_input_audit,
)
from web.sidecar_generation_helpers import publish_location_grid_bundle


NANO_BANANA_MEDIA_TOOL_MODEL_CHAIN = [
    "google/nano-banana-2-lite",
    "google/nano-banana-pro",
]


@dataclass(frozen=True)
class InternalGenerationUtilityDependencies:
    project_dir: Callable[[], Path]
    upload_to_replicate: Callable[[Path], Awaitable[str]]
    refine_video_prompt: Callable[[dict[str, Any], Path], Awaitable[dict[str, Any]]] | None = None
    refine_all_video_prompts: Callable[..., Awaitable[Any]] | None = None


@dataclass(frozen=True)
class InternalGenerationHandlerDependencies:
    project_dir: Callable[[], Path]
    current_project_dir: Callable[[], Path]
    get_http_client: Callable[[], Any]
    replicate_api_token: Callable[[], str]
    xai_api_key: Callable[[], str]
    resolve_output: Callable[[str], Path]
    infer_xai_image_aspect_ratio: Callable[..., str]
    upload_to_replicate: Callable[[Path], Awaitable[str]]
    generate_with_fallback: Callable[..., Awaitable[dict[str, Any]]]
    replicate_predict: Callable[[str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]]
    poll_replicate_prediction: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
    download_file: Callable[[str, Path], Awaitable[None]]
    entity_type_for_asset_kind: Callable[[str], str]
    entity_reference_is_locked: Callable[[Path, str, str, Path], bool]
    temp_handler_output_dir: Callable[[Path, str, str], Path]
    publish_handler_output: Callable[..., Path]
    publish_batch_handler_output: Callable[..., bool]
    batch_response: Callable[[list[dict[str, Any]]], dict[str, Any]]
    normalize_video_request_duration: Callable[[float | int | None], int]
    emit_event: Callable[..., Any]
    log: Callable[..., None]
    monotonic: Callable[[], float] = time.monotonic
    handler_factory: Callable[..., Any] = get_handler


ASPECT_RATIO_BY_SIZE = {
    "landscape_16_9": "16:9",
    "landscape_4_3": "4:3",
    "landscape_3_2": "3:2",
    "portrait_9_16": "9:16",
    "portrait_3_4": "3:4",
    "portrait_2_3": "2:3",
    "square": "1:1",
    "square_hd": "1:1",
}

# Video extension on xAI's own API rather than Replicate's proxy of it, so
# all video generation reaches the same vendor.
#
# NOT grok-imagine-video-1.5, and that is documented rather than a shortcut:
# 1.5's modality is "Text, Image, Audio -> Video" and it takes no video input,
# while grok-imagine-video is "Text, Image, Video -> Video". docs.x.ai's
# extension example names this model for that reason, and asking 1.5 to extend
# returns `failed_precondition` ("the requested operation is not available for
# the selected model ... such as video extension").
#
#   POST /v1/videos/extensions {"model", "prompt", "duration", "video": {"url"}}
#     -> {"request_id"}; poll GET /v1/videos/{request_id} for {"video":{"url"}}
#
# `duration` is the length of the EXTENSION only (2-10s, default 6) — the
# returned clip is input + extension. aspect_ratio and resolution are not
# accepted: the output matches the input, capped at 720p.
VIDEO_EXTENSION_MODEL = default_video_capabilities().continuation_model
XAI_VIDEO_EXTENSIONS_PATH = "/videos/extensions"
# The extension output inherits the input clip's resolution, and this lane's
# inputs are the 480p clips VideoClipHandler renders.
VIDEO_EXTENSION_RESOLUTION = "480p"
# Poll cadence for the async video endpoints. Module-level so tests can drive
# the two-step flow without waiting on real seconds; xAI's own examples sleep 5.
XAI_VIDEO_POLL_INTERVAL_S = 5.0
XAI_VIDEO_MAX_POLLS = 240
VIDEO_TRANSITION_MODEL = "bytedance/seedance-2.0-fast"


def _aspect_ratio_for_size(size: str) -> str:
    return ASPECT_RATIO_BY_SIZE.get(size, "16:9")


def _project_id_for_output(project_dir: Path, output: Path | None) -> str:
    """Project id owning a generation, derived from its resolved output path.

    Project directories are named by project id (``PROJECTS_ROOT/<project_id>``,
    see web/sidecar_app.py ``_ensure_project_dir_async``). When the request's
    output path points into a sibling project (hosted sidecars serve multiple
    projects while ``deps.project_dir()`` only tracks the default), the path
    component wins; otherwise fall back to the resolved project dir's name.
    """
    if output is not None:
        try:
            return Path(output).resolve().relative_to(project_dir.resolve().parent).parts[0]
        except (ValueError, IndexError, OSError):
            pass
    return project_dir.name


@contextmanager
def _media_cost_attribution(project_dir: Path, output: Path | None = None):
    """Bind project attribution for cost rows written during one generation.

    Media generation executes in the sidecar process, where the pipeline
    worker's MORPHEUSWIRE_CURRENT_* env attribution (planted only on the
    orchestrator subprocess) is invisible. Without this binding, every
    Replicate/xAI media cost row lands in morpheuswire_token_usage with NULL
    project/team/user and never surfaces in team-scoped Admin Console queries
    or the live pipeline probe (`cost_observability_media_assets_without_cost_rows`).

    Team and owner are resolved from the project id at write time by
    UsageTracker._attribution_for_project, so only the project needs binding
    here. Requests that already carry a usage context (gateway UI routes via
    set_project_context) are left untouched.
    """
    try:
        from core.usage_tracking import activate_usage_context, get_current_context
    except Exception:  # pragma: no cover - tracking is advisory  # noqa: bare-except-ok
        yield
        return
    if str(get_current_context().project_id or "").strip():
        yield
        return
    project_id = _project_id_for_output(project_dir, output)
    if not project_id:
        yield
        return
    with activate_usage_context(project_id=project_id):
        yield


# Keep in sync with core.usage_tracking.USAGE_JOB_ID_HEADER (not imported at
# module scope so this module stays importable when tracking deps are absent;
# tests assert the two constants match).
USAGE_JOB_ID_HEADER = "X-MorpheusWire-Usage-Job-Id"
BILLING_ITEM_ID_HEADER = "X-MorpheusWire-Billing-Item-Id"


async def usage_job_binding_middleware(request: Any, call_next: Callable[[Any], Awaitable[Any]]) -> Any:
    """Bind the pipeline run's usage_job id for the duration of one request.

    The worker opens a `pipeline_run` usage_job and plants its id on the
    orchestrator subprocess env (MORPHEUSWIRE_CURRENT_USAGE_JOB_ID); internal-
    API clients forward it via `core.usage_tracking.usage_job_forward_headers`.
    Binding it into the sidecar's UsageContext lets UsageTracker stamp
    morpheuswire_token_usage.usage_job_id on the media cost rows written here,
    so the Admin Console per-job cost overlay (join token_usage → usage_jobs
    on usage_job_id) can attach media spend to the run. Project attribution
    alone (`_media_cost_attribution`) cannot provide this — usage_jobs.run_id
    holds the worker job_key, not a joinable run UUID.
    """
    usage_job_id = str(request.headers.get(USAGE_JOB_ID_HEADER) or "").strip()
    billing_item_id = str(request.headers.get(BILLING_ITEM_ID_HEADER) or "").strip()
    if not usage_job_id and not billing_item_id:
        return await call_next(request)
    try:
        from core.usage_tracking import activate_usage_context
    except Exception:  # pragma: no cover - tracking is advisory  # noqa: bare-except-ok
        return await call_next(request)
    with activate_usage_context(
        usage_job_id=usage_job_id or None,
        billing_item_id=billing_item_id or None,
    ):
        return await call_next(request)


def _record_media_generation_cost(
    *,
    model: str,
    handler: str,
    duration_seconds: float,
    prediction_id: str,
    output: Path,
    provider: str = "replicate",
    resolution: str = "",
) -> None:
    """Cost row for sidecar-local video predictions (transition / extension).

    These run through ``deps.replicate_predict`` (or, for the extension lane,
    xAI's own API) directly rather than a BaseHandler model chain, so the
    ``_track_replicate_cost`` path never fires for them — without this they
    record no cost row at all.

    ``provider`` picks the rate-card half, and ``resolution`` applies the
    SKU's own tier: every Grok video row is a 480p base and a 720p clip
    recorded unscaled under-bills (see handlers/base._VIDEO_RESOLUTION_MULTIPLIERS).
    """
    try:
        from core.cost_tracking import get_cost_tracker
        from core.usage_tracking import get_current_context
    except Exception:  # pragma: no cover - tracking is advisory  # noqa: bare-except-ok
        return
    billable_seconds = duration_seconds if duration_seconds > 0 else 5.0
    try:
        from pipeline.handlers.base import _video_resolution_multiplier

        tier = _video_resolution_multiplier(model, resolution) if resolution else 1.0
    except Exception:  # pragma: no cover - never block a cost row on this  # noqa: bare-except-ok
        tier = 1.0
    get_cost_tracker().record_replicate(
        model=model,
        request_kind="video",
        per_call_multiplier=billable_seconds * tier,
        provider=provider,
        metadata={
            "media_generation": True,
            "generation_kind": "video",
            "handler": handler,
            "provider": provider,
            "prediction_id": prediction_id or None,
            "output_asset_path": output.name,
            "duration_seconds": billable_seconds,
            "resolution": resolution or None,
        },
        context=get_current_context(),
    )


async def _xai_video_request(
    path: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    *,
    client: Any,
    poll_interval_s: float | None = None,
    max_polls: int | None = None,
) -> dict[str, Any]:
    """Submit an xAI video job and poll it to a terminal state.

    Both video endpoints share one async shape: the POST returns only a
    ``request_id`` and the clip arrives on ``GET /v1/videos/{request_id}``
    once ``status`` is ``done``. Documented statuses are pending / done /
    expired / failed; anything else means keep waiting, because treating an
    unrecognised status as terminal abandons a job that is still rendering
    and still billing.

    Returns the completed body. On a terminal miss it returns that body too
    (with its ``error`` object intact) so the caller can report the provider's
    own code rather than a generic failure.
    """
    interval = XAI_VIDEO_POLL_INTERVAL_S if poll_interval_s is None else poll_interval_s
    polls = XAI_VIDEO_MAX_POLLS if max_polls is None else max_polls
    response = await client.post(f"{XAI_BASE_URL}{path}", json=payload, headers=headers)
    response.raise_for_status()
    submitted = response.json()
    request_id = str(
        (submitted or {}).get("request_id") or (submitted or {}).get("id") or ""
    ).strip()
    if not request_id:
        return {"status": "failed", "error": {"message": "no request_id in submit response"}}

    poll_headers = {"Authorization": headers.get("Authorization", "")}
    for _ in range(polls):
        await asyncio.sleep(interval)
        result = await client.get(f"{XAI_BASE_URL}/videos/{request_id}", headers=poll_headers)
        result.raise_for_status()
        body = result.json()
        if not isinstance(body, dict):
            continue
        body.setdefault("request_id", request_id)
        status = str(body.get("status") or "").strip().lower()
        if status == "done" or status in {"failed", "expired"}:
            return body
    return {
        "status": "timeout",
        "request_id": request_id,
        "error": {"message": f"still pending after {polls} polls"},
    }


async def upload_to_replicate(req: Any, *, deps: InternalGenerationUtilityDependencies) -> dict[str, str]:
    file_path = Path(req.file_path)
    if not file_path.is_absolute():
        file_path = deps.project_dir() / file_path
    url = await deps.upload_to_replicate(file_path)
    return {"url": url}


async def refine_video_prompts(req: Any, *, deps: InternalGenerationUtilityDependencies) -> dict[str, int] | Any:
    project_dir = deps.project_dir()
    with _media_cost_attribution(project_dir):
        frame_ids = list(req.frame_ids or [])
        if not frame_ids:
            refine_all_video_prompts_fn = deps.refine_all_video_prompts
            if refine_all_video_prompts_fn is None:
                from pipeline.graph.prompt_assembler.refiner import refine_all_video_prompts

                refine_all_video_prompts_fn = refine_all_video_prompts
            return await refine_all_video_prompts_fn(
                project_dir,
                concurrency=req.concurrency,
            )

        refine_video_prompt_fn = deps.refine_video_prompt
        if refine_video_prompt_fn is None:
            from pipeline.graph.prompt_assembler.refiner import refine_video_prompt

            refine_video_prompt_fn = refine_video_prompt

        prompt_dir = project_dir / "video" / "prompts"
        results = {"refined": 0, "skipped": 0, "failed": 0}
        for frame_id in frame_ids:
            prompt_path = prompt_dir / f"{frame_id}_video.json"
            if not prompt_path.exists():
                results["skipped"] += 1
                continue

            data = json.loads(prompt_path.read_text(encoding="utf-8"))
            if data.get("refined_by") == "grok-vision":
                results["skipped"] += 1
                continue

            refined = await refine_video_prompt_fn(data, project_dir)
            prompt_path.write_text(
                json.dumps(refined, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            refined_by = str(refined.get("refined_by") or "")
            if refined_by == "grok-vision":
                results["refined"] += 1
            elif "failed" in refined_by:
                results["failed"] += 1
            else:
                results["skipped"] += 1
        return results


def _is_prop_output(project_dir: Path, output: Path) -> bool:
    """Whether ``output`` is a prop reference — hero upload or state grid."""
    try:
        rel = normalize_media_path_text(output.relative_to(project_dir))
    except ValueError:
        rel = normalize_media_path_text(output)
    rel = rel.lstrip("/")
    return rel.startswith((f"{prop_generated_dir()}/", f"{prop_variants_dir()}/"))


async def generate_image(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    cast_id = req.cast_id or cast_id_from_composite_path(output)
    descriptor = None
    try:
        descriptor = entity_descriptor_from_relative_path(output.relative_to(project_dir))
    except ValueError:
        descriptor = entity_descriptor_from_relative_path(output)
    asset_kind = str((descriptor or ("cast_asset", cast_id))[0])
    entity_id = str((descriptor or ("cast_asset", cast_id))[1] or cast_id)
    entity_type = deps.entity_type_for_asset_kind(asset_kind)
    # Props share the cast lane but render square, not portrait — see
    # PROP_REFERENCE_ASPECT_RATIO. The state grid is caught by the path check:
    # it lives under props/variants/, which carries no asset-kind descriptor,
    # so the descriptor alone would send it down the 9:16 cast default.
    is_prop = entity_type == "prop" or _is_prop_output(project_dir, output)
    if entity_type in {"cast", "prop"} and deps.entity_reference_is_locked(project_dir, entity_type, entity_id, output):
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "upscaled": False,
            "locked_reference": True,
        }

    handler = deps.handler_factory(
        "cast_image",
        replicate_token=deps.replicate_api_token(),
        xai_key=deps.xai_api_key(),
        http_client=deps.get_http_client(),
    )
    temp_output_dir = deps.temp_handler_output_dir(project_dir, entity_type, entity_id)
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
                _media_cost_attribution(project_dir, output):
            result = await handler.generate(CastImageInput(
                cast_id=cast_id,
                prompt=req.prompt,
                media_style=req.media_style or "",
                media_style_prefix=getattr(req, "media_style_prefix", "") or "",
                output_dir=temp_output_dir,
                seed=req.seed,
                run_id=req.run_id,
                phase=req.phase,
                aspect_ratio=PROP_REFERENCE_ASPECT_RATIO if is_prop else "",
            ))
    finally:
        await handler.close()

    if not result.success:
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        deps.emit_event(
            project_dir,
            event="asset_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            asset_id=cast_id,
            handler="cast_image",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    if entity_type in {"cast", "prop"} and deps.entity_reference_is_locked(project_dir, entity_type, entity_id, output):
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "upscaled": False,
            "locked_reference": True,
        }

    deps.publish_handler_output(result.image_path, output, handler="cast_image", asset_id=cast_id)
    shutil.rmtree(temp_output_dir, ignore_errors=True)

    deps.emit_event(
        project_dir,
        event="asset_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        asset_id=cast_id,
        handler="cast_image",
        details={"path": str(output), "model": result.model_used, "upscaled": result.upscaled},
    )
    return {
        "success": True,
        "path": str(output),
        "seed": req.seed,
        "prediction_id": "",
        "model": result.model_used,
        "upscaled": result.upscaled,
    }


async def generate_frame(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    frame_id = req.frame_id or frame_id_from_frame_image_path(output)

    def resolve_ref_path(ref: str) -> Path | None:
        path = Path(ref)
        if not path.is_absolute():
            path = project_dir / path
        return path if path.exists() else None

    ref_paths: list[Path] = []
    for ref in req.reference_images:
        path = resolve_ref_path(ref)
        if path:
            ref_paths.append(path)
        else:
            deps.log("FrameGen", f"WARNING: Reference image not found: {ref}")

    handler = deps.handler_factory(
        "frame",
        replicate_token=deps.replicate_api_token(),
        xai_key=deps.xai_api_key(),
        http_client=deps.get_http_client(),
    )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
                _media_cost_attribution(project_dir, output):
            result = await handler.generate(FrameInput(
                frame_id=frame_id,
                prompt=req.prompt,
                prompt_sheet_nodes_text=req.prompt_sheet_nodes_text,
                reference_images=ref_paths,
                output_dir=deps.current_project_dir(),
                seed=req.seed,
                output_format=req.output_format if req.output_format in ("jpg", "png") else "png",
                run_id=req.run_id,
                phase=req.phase,
                sensitive_context=req.sensitive_context,
            ))
    finally:
        await handler.close()

    if not result.success:
        deps.emit_event(
            project_dir,
            event="frame_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            frame_id=frame_id,
            handler="frame",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    deps.publish_handler_output(result.image_path, output, handler="frame", asset_id=frame_id)

    deps.emit_event(
        project_dir,
        event="frame_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=frame_id,
        handler="frame",
        details={
            "path": str(output),
            "model": result.model_used,
            "downshifted": result.downshifted,
            "reference_count": len(ref_paths),
        },
    )
    return {
        "success": True,
        "path": str(output),
        "seed": req.seed,
        "prediction_id": "",
        "model": result.model_used,
        "downshifted": result.downshifted,
    }


async def edit_image(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    t0 = deps.monotonic()
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)

    input_path = Path(req.input_path)
    if not input_path.is_absolute():
        input_path = project_dir / input_path
    if not input_path.exists():
        raise HTTPException(status_code=400, detail=f"Source image not found: {input_path}")

    source_uri = await deps.upload_to_replicate(input_path)

    # Reference images (slice E-8). Optional alignment inputs that ride
    # in the same image_input list. Some upstream image-edit models
    # (e.g. nano-banana-2-lite) accept multi-input for compositional context;
    # if the model rejects, the user sees a clear Replicate error on
    # first call rather than a silent drop.
    reference_uris: list[str] = []
    for raw in getattr(req, "reference_images", None) or []:
        ref_path = Path(raw)
        if not ref_path.is_absolute():
            ref_path = project_dir / ref_path
        if not ref_path.exists():
            raise HTTPException(status_code=400, detail=f"reference image not found: {ref_path}")
        reference_uris.append(await deps.upload_to_replicate(ref_path))

    aspect_ratio = _aspect_ratio_for_size(req.size)
    pred_input: dict[str, Any] = {
        "prompt": req.prompt,
        "image_input": [source_uri, *reference_uris],
        "aspect_ratio": aspect_ratio,
        "resolution": "1K",
        "output_format": req.output_format if req.output_format in ("jpg", "png") else "png",
    }
    if req.seed is not None:
        pred_input["seed"] = req.seed
    if req.image_search:
        pred_input["image_search"] = True
    if req.google_search:
        pred_input["google_search"] = True

    headers = {
        "Authorization": f"Bearer {deps.replicate_api_token()}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }

    with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
            _media_cost_attribution(project_dir, output):
        result = await deps.generate_with_fallback(
            pred_input,
            headers,
            output,
            req.prompt,
            [],
            aspect_ratio,
            t0,
            model_chain=NANO_BANANA_MEDIA_TOOL_MODEL_CHAIN,
        )

    grounding = []
    if req.image_search:
        grounding.append("image_search")
    if req.google_search:
        grounding.append("google_search")

    deps.log(
        "EditImage",
        f"Edited {input_path.name} \u2192 {output.name}"
        + (f" (grounding: {','.join(grounding)})" if grounding else ""),
    )
    result["source"] = str(input_path)
    result["grounding"] = grounding
    return result


async def fresh_generation(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    t0 = deps.monotonic()
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    reference_images = list(req.reference_images or [])
    aspect_ratio = _aspect_ratio_for_size(req.size)

    pred_input: dict[str, Any] = {
        "prompt": req.prompt,
        "aspect_ratio": aspect_ratio,
        "resolution": "1K",
        "output_format": req.output_format if req.output_format in ("jpg", "png") else "png",
    }
    if req.seed is not None:
        pred_input["seed"] = req.seed
    if req.image_search:
        pred_input["image_search"] = True
    if req.google_search:
        pred_input["google_search"] = True

    if reference_images:
        image_input = []
        for ref in reference_images:
            ref_path = Path(ref)
            if not ref_path.is_absolute():
                ref_path = project_dir / ref_path
            if ref_path.exists():
                data_uri = await deps.upload_to_replicate(ref_path)
                image_input.append(data_uri)
                deps.log("FreshGen", f"Attached reference: {ref_path.name}")
            else:
                deps.log("FreshGen", f"WARNING: Reference image not found: {ref}")
        if image_input:
            pred_input["image_input"] = image_input

    requested_model = str(getattr(req, "model", "") or "").strip()
    model_chain = [requested_model] if requested_model else NANO_BANANA_MEDIA_TOOL_MODEL_CHAIN

    headers = {
        "Authorization": f"Bearer {deps.replicate_api_token()}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }

    if requested_model:
        frame_id = output.stem
        audit_path = write_video_api_input_audit(
            project_dir,
            event="replicate_fresh_generation_prediction_input",
            run_id=req.run_id or "",
            phase=req.phase,
            frame_id=frame_id,
            model=requested_model,
            payload={
                "api": "replicate.predictions.create",
                "endpoint": f"https://api.replicate.com/v1/models/{requested_model}/predictions",
                "model": requested_model,
                "headers": headers,
                "json_body": {"input": pred_input},
                "input": pred_input,
                "request_components": {
                    "prompt": req.prompt,
                    "output_path": str(output),
                    "reference_images": reference_images,
                    "aspect_ratio": aspect_ratio,
                    "model_chain": model_chain,
                },
                "files": {
                    "reference_images": [
                        file_metadata(Path(ref) if Path(ref).is_absolute() else project_dir / ref)
                        for ref in reference_images
                    ],
                },
            },
        )
        if audit_path:
            deps.log("VideoApiInputAudit", f"replicate_fresh_generation_prediction_input -> {audit_path}")

    with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
            _media_cost_attribution(project_dir, output):
        result = await deps.generate_with_fallback(
            pred_input,
            headers,
            output,
            req.prompt,
            reference_images,
            aspect_ratio,
            t0,
            model_chain=model_chain,
        )

    grounding = []
    if req.image_search:
        grounding.append("image_search")
    if req.google_search:
        grounding.append("google_search")

    deps.log(
        "FreshGen",
        f"Generated \u2192 {output.name}" + (f" (grounding: {','.join(grounding)})" if grounding else ""),
    )
    result["reference_count"] = len(reference_images)
    result["grounding"] = grounding
    return result


async def generate_image_xai(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    aspect_ratio = deps.infer_xai_image_aspect_ratio(
        output,
        size=req.size,
        frame_id=req.frame_id or "",
        asset_id=req.asset_id or "",
    )

    ref_paths: list[Path] = []
    for ref in req.reference_images:
        path = Path(ref)
        if not path.is_absolute():
            path = project_dir / path
        if path.exists():
            ref_paths.append(path)
        else:
            deps.log("XAIImage", f"WARNING: Reference image not found: {ref}")

    handler = deps.handler_factory(
        "xai_image",
        replicate_token=deps.replicate_api_token(),
        xai_key=deps.xai_api_key(),
        http_client=deps.get_http_client(),
    )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
                _media_cost_attribution(project_dir, output):
            result = await handler.generate(XAIImageInput(
                prompt=req.prompt,
                output_path=output,
                reference_images=ref_paths,
                aspect_ratio=aspect_ratio,
                resolution=req.resolution,
                output_format=req.output_format if req.output_format in ("jpg", "png") else "png",
                model=req.model,
                frame_id=req.frame_id or "",
                asset_id=req.asset_id or "",
                run_id=req.run_id,
                phase=req.phase,
                sensitive_context=req.sensitive_context,
                rescue_reason=req.rescue_reason or "",
            ))
    finally:
        await handler.close()

    if not result.success:
        deps.emit_event(
            project_dir,
            event="xai_image_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            frame_id=req.frame_id or "",
            handler="xai_image",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "XAI_IMAGE_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    deps.emit_event(
        project_dir,
        event="xai_image_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=req.frame_id or "",
        handler="xai_image",
        details={
            "path": str(output),
            "model": result.model_used,
            "endpoint": result.endpoint,
            "reference_count": result.reference_count,
            "aspect_ratio": aspect_ratio,
        },
    )
    return {
        "success": True,
        "path": str(output),
        "model": result.model_used,
        "response_id": result.response_id or "",
        "endpoint": result.endpoint,
        "reference_count": result.reference_count,
        "aspect_ratio": aspect_ratio,
    }


async def generate_video(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    frame_id = req.frame_id or frame_id_from_frame_video_path(output)

    frame_image: Path | None = None
    if req.image_path:
        frame_image = Path(req.image_path)
        if not frame_image.is_absolute():
            frame_image = project_dir / frame_image

    ref_paths: list[Path] = []
    missing_ref_paths: list[str] = []
    for ref in req.reference_images:
        path = Path(ref)
        if not path.is_absolute():
            path = project_dir / path
        if path.exists():
            ref_paths.append(path)
        else:
            missing_ref_paths.append(str(path))

    duration = max(2, min(10, deps.normalize_video_request_duration(req.duration)))

    audit_path = write_video_api_input_audit(
        project_dir,
        event="sidecar_generate_video_request",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=frame_id,
        model="video_clip",
        payload={
            "api": "sidecar./internal/generate-video",
            "request_body": request_model_to_dict(req),
            "resolved": {
                "project_dir": str(project_dir),
                "output_path": str(output),
                "frame_id": frame_id,
                "duration_requested": req.duration,
                "duration_normalized": duration,
                "frame_image": file_metadata(frame_image),
                "reference_images_found": [file_metadata(path) for path in ref_paths],
                "reference_images_missing": missing_ref_paths,
            },
        },
    )
    if audit_path:
        deps.log("VideoApiInputAudit", f"sidecar_generate_video_request -> {audit_path}")

    if not frame_image or not frame_image.exists():
        raise HTTPException(
            status_code=400,
            detail="image_path is required and must exist for video generation",
        )

    handler = deps.handler_factory(
        "video_clip",
        replicate_token=deps.replicate_api_token(),
        xai_key=deps.xai_api_key(),
        http_client=deps.get_http_client(),
    )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
                _media_cost_attribution(project_dir, output):
            result = await handler.generate(VideoClipInput(
                frame_id=frame_id,
                dialogue_text=req.dialogue_text or "",
                motion_prompt=req.prompt,
                frame_image_path=frame_image,
                reference_images=ref_paths,
                prompt_sheet_video_text=req.prompt_sheet_video_text,
                suggested_duration=duration,
                output_dir=deps.current_project_dir(),
                run_id=req.run_id,
                phase=req.phase,
            ))
    finally:
        await handler.close()

    if not result.success:
        deps.emit_event(
            project_dir,
            event="video_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            frame_id=frame_id,
            handler="video_clip",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        if isinstance(error_detail, dict):
            error_detail = dict(error_detail)
            if result.error:
                error_detail.setdefault("error", result.error)
            if result.model_used:
                error_detail.setdefault("model", result.model_used)
        raise HTTPException(status_code=502, detail=error_detail)

    deps.publish_handler_output(result.video_path, output, handler="video_clip", asset_id=frame_id)

    deps.emit_event(
        project_dir,
        event="video_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=frame_id,
        handler="video_clip",
        details={"path": str(output), "model": result.model_used, "duration": result.duration},
    )
    return {
        "success": True,
        "path": str(output),
        "prediction_id": "",
        "model": result.model_used,
        "duration": result.duration or duration,
    }


def _normalize_transition_duration(value: float | int | None) -> int:
    try:
        duration = int(value) if value is not None else -1
    except (TypeError, ValueError):
        return -1
    if duration == -1:
        return -1
    return max(1, min(15, duration))


async def generate_video_transition(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    transition_id = str(getattr(req, "transition_id", "") or "").strip() or output.stem

    previous_video = Path(req.previous_video_path)
    if not previous_video.is_absolute():
        previous_video = project_dir / previous_video
    next_video = Path(req.next_video_path)
    if not next_video.is_absolute():
        next_video = project_dir / next_video

    duration = _normalize_transition_duration(req.duration)
    resolution = str(getattr(req, "resolution", "") or "480p").strip() or "480p"
    if resolution not in {"480p", "720p"}:
        resolution = "480p"
    model = str(getattr(req, "model", "") or VIDEO_TRANSITION_MODEL).strip() or VIDEO_TRANSITION_MODEL
    generate_audio = bool(getattr(req, "generate_audio", True))

    audit_path = write_video_api_input_audit(
        project_dir,
        event="sidecar_generate_video_transition_request",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=transition_id,
        model=model,
        payload={
            "api": "sidecar./internal/generate-video-transition",
            "request_body": request_model_to_dict(req),
            "resolved": {
                "project_dir": str(project_dir),
                "output_path": str(output),
                "transition_id": transition_id,
                "previous_video": file_metadata(previous_video),
                "next_video": file_metadata(next_video),
                "duration_requested": req.duration,
                "duration_normalized": duration,
                "resolution": resolution,
                "generate_audio": generate_audio,
            },
        },
    )
    if audit_path:
        deps.log("VideoApiInputAudit", f"sidecar_generate_video_transition_request -> {audit_path}")

    if not previous_video.exists() or not next_video.exists():
        raise HTTPException(
            status_code=400,
            detail="previous_video_path and next_video_path are required and must exist for transition generation",
        )

    try:
        previous_uri = await deps.upload_to_replicate(previous_video)
        next_uri = await deps.upload_to_replicate(next_video)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to upload transition videos: {exc}") from exc

    pred_input: dict[str, Any] = {
        "prompt": str(req.prompt or "").strip(),
        "reference_videos": [previous_uri, next_uri],
        "duration": duration,
        "resolution": resolution,
        "aspect_ratio": "16:9",
        "generate_audio": generate_audio,
    }
    extra_params = getattr(req, "extra_params", {})
    if isinstance(extra_params, dict):
        pred_input.update(extra_params)
        pred_input["duration"] = duration
        pred_input["resolution"] = resolution
        pred_input["generate_audio"] = generate_audio
        pred_input["reference_videos"] = [previous_uri, next_uri]

    headers = {
        "Authorization": f"Bearer {deps.replicate_api_token()}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }

    audit_path = write_video_api_input_audit(
        project_dir,
        event="replicate_video_transition_prediction_input",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=transition_id,
        model=model,
        payload={
            "api": "replicate.predictions.create",
            "endpoint": f"https://api.replicate.com/v1/models/{model}/predictions",
            "model": model,
            "headers": headers,
            "json_body": {"input": pred_input},
            "input": pred_input,
            "request_components": {
                "prompt": req.prompt or "",
                "duration_requested": req.duration,
                "duration_normalized": duration,
                "resolution": resolution,
                "generate_audio": generate_audio,
                "transition_id": transition_id,
                "previous_video_path": str(previous_video),
                "next_video_path": str(next_video),
                "output_path": str(output),
            },
            "files": {
                "previous_video": file_metadata(previous_video),
                "next_video": file_metadata(next_video),
            },
        },
    )
    if audit_path:
        deps.log("VideoApiInputAudit", f"replicate_video_transition_prediction_input -> {audit_path}")

    with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
            _media_cost_attribution(project_dir, output):
        try:
            pred_data = await deps.replicate_predict(model, pred_input, headers)
            prediction_id = pred_data.get("id")
            if pred_data.get("status") not in ("succeeded", "failed", "canceled"):
                pred_data = await deps.poll_replicate_prediction(prediction_id, headers)
        except httpx.HTTPError as exc:
            response = getattr(exc, "response", None)
            raise HTTPException(
                status_code=502,
                detail={
                    "error": "Video transition provider request failed",
                    "upstream_status": response.status_code if response is not None else None,
                },
            ) from exc

    if pred_data.get("status") != "succeeded":
        raise HTTPException(
            status_code=502,
            detail={
                "error": "Video transition generation failed",
                "prediction_id": prediction_id,
                "provider_status": pred_data.get("status"),
            },
        )

    out = pred_data.get("output")
    if isinstance(out, list):
        output_url = next((item for item in out if isinstance(item, str)), "")
    else:
        output_url = out if isinstance(out, str) else ""
    if not output_url:
        raise HTTPException(status_code=502, detail="Transition generation returned no output URL")

    output.parent.mkdir(parents=True, exist_ok=True)
    await deps.download_file(output_url, output)

    with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
            _media_cost_attribution(project_dir, output):
        _record_media_generation_cost(
            model=model,
            handler="video_transition",
            duration_seconds=float(duration),
            prediction_id=str(pred_data.get("id") or ""),
            output=output,
        )

    deps.emit_event(
        project_dir,
        event="video_transition_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        handler="video_transition",
        details={
            "path": str(output),
            "model": model,
            "duration": duration,
            "resolution": resolution,
            "source_count": 2,
        },
    )
    return {
        "success": True,
        "path": str(output),
        "prediction_id": pred_data.get("id", ""),
        "model": model,
        "duration": duration,
        "resolution": resolution,
        "generate_audio": generate_audio,
    }


async def extend_video(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    frame_id = str(getattr(req, "frame_id", "") or "").strip()
    input_video = Path(req.video_path)
    if not input_video.is_absolute():
        input_video = project_dir / input_video
    duration = deps.normalize_video_request_duration(req.duration)
    audit_path = write_video_api_input_audit(
        project_dir,
        event="sidecar_extend_video_request",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=frame_id,
        model=VIDEO_EXTENSION_MODEL,
        payload={
            "api": "sidecar./internal/extend-video",
            "request_body": request_model_to_dict(req),
            "resolved": {
                "project_dir": str(project_dir),
                "output_path": str(output),
                "input_video": file_metadata(input_video),
                "duration_requested": req.duration,
                "duration_normalized": duration,
            },
        },
    )
    if audit_path:
        deps.log("VideoApiInputAudit", f"sidecar_extend_video_request -> {audit_path}")
    if not input_video.exists():
        raise HTTPException(
            status_code=400,
            detail="video_path is required and must exist for video extension",
        )

    try:
        video_uri = await deps.upload_to_replicate(input_video)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to upload video for extension: {exc}") from exc

    # xAI's extension body: `video` is an object, not a bare URI, and the
    # `model`/`prompt` live at the top level rather than inside an `input`
    # envelope the way Replicate wants them.
    pred_input: dict[str, Any] = {
        "model": VIDEO_EXTENSION_MODEL,
        "video": {"url": video_uri},
        "duration": duration,
    }
    if req.prompt.strip():
        pred_input["prompt"] = req.prompt.strip()
    if isinstance(req.extra_params, dict):
        pred_input.update(req.extra_params)

    headers = {
        "Authorization": f"Bearer {deps.xai_api_key()}",
        "Content-Type": "application/json",
    }

    audit_path = write_video_api_input_audit(
        project_dir,
        event="xai_video_extension_request_input",
        run_id=req.run_id or "",
        phase=req.phase,
        frame_id=frame_id,
        model=VIDEO_EXTENSION_MODEL,
        payload={
            "api": "xai.videos.extensions",
            "endpoint": f"{XAI_BASE_URL}{XAI_VIDEO_EXTENSIONS_PATH}",
            "model": VIDEO_EXTENSION_MODEL,
            "provider": "xai",
            "headers": headers,
            "json_body": pred_input,
            "input": pred_input,
            "request_components": {
                "prompt": req.prompt or "",
                "extra_params": req.extra_params,
                "duration_requested": req.duration,
                "duration_normalized": duration,
                "frame_id": frame_id,
                "video_path": str(input_video),
                "output_path": str(output),
            },
            "files": {
                "input_video": file_metadata(input_video),
            },
        },
    )
    if audit_path:
        deps.log("VideoApiInputAudit", f"xai_video_extension_request_input -> {audit_path}")

    if not deps.xai_api_key():
        raise HTTPException(
            status_code=502,
            detail="XAI_API_KEY is required for video extension",
        )

    with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
            _media_cost_attribution(project_dir, output):
        try:
            pred_data = await _xai_video_request(
                XAI_VIDEO_EXTENSIONS_PATH,
                pred_input,
                headers,
                client=deps.get_http_client(),
            )
        except httpx.HTTPError as exc:
            response = getattr(exc, "response", None)
            raise HTTPException(
                status_code=502,
                detail={
                    "error": "Video extension provider request failed",
                    "upstream_status": response.status_code if response is not None else None,
                },
            ) from exc

    prediction_id = str(pred_data.get("request_id") or "")
    if pred_data.get("status") != "done":
        raise HTTPException(
            status_code=502,
            detail={
                "error": "Video extension generation failed",
                "prediction_id": prediction_id,
                "provider_status": pred_data.get("status"),
                "provider_error": pred_data.get("error"),
            },
        )

    video = pred_data.get("video")
    output_url = video.get("url") if isinstance(video, dict) else ""
    if not isinstance(output_url, str) or not output_url:
        raise HTTPException(status_code=502, detail="Video extension returned no output URL")

    output.parent.mkdir(parents=True, exist_ok=True)
    await deps.download_file(output_url, output)

    with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
            _media_cost_attribution(project_dir, output):
        _record_media_generation_cost(
            model=VIDEO_EXTENSION_MODEL,
            handler="video_extension",
            duration_seconds=float(duration),
            prediction_id=prediction_id,
            output=output,
            provider="xai",
            resolution=VIDEO_EXTENSION_RESOLUTION,
        )

    deps.emit_event(
        project_dir,
        event="video_extended",
        run_id=req.run_id or "",
        phase=req.phase,
        handler="video_extension",
        details={
            "path": str(output),
            "model": VIDEO_EXTENSION_MODEL,
            "duration": duration,
            "source": str(input_video),
        },
    )
    return {
        "success": True,
        "path": str(output),
        "prediction_id": prediction_id,
        "model": VIDEO_EXTENSION_MODEL,
        "duration": duration,
    }


async def generate_location_grid(req: Any, *, deps: InternalGenerationHandlerDependencies) -> dict[str, Any]:
    project_dir = deps.project_dir()
    output = deps.resolve_output(req.output_path)
    if deps.entity_reference_is_locked(project_dir, "location", req.location_id, output):
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "resolution": "",
            "locked_reference": True,
        }

    handler = deps.handler_factory(
        "location_grid",
        replicate_token=deps.replicate_api_token(),
        xai_key=deps.xai_api_key(),
        http_client=deps.get_http_client(),
    )
    temp_output_dir = deps.temp_handler_output_dir(project_dir, "location", req.location_id)
    spatial_construct = getattr(req, "spatial_construct", None)
    construct_env = None
    construct_hash = ""
    if spatial_construct:
        try:
            from pipeline.spatial.constructs import load_location_construct

            construct = load_location_construct(
                project_dir,
                location_id=req.location_id,
                ref=spatial_construct,
            )
            if construct is not None:
                construct_env = construct.engine_env
                construct_hash = construct.construct_hash
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=409,
                detail=f"native location construct invalid for {req.location_id}: {exc}",
            ) from exc
    try:
        from pipeline.spatial.runtime_defaults import native_spatial_required

        require_native = native_spatial_required()
    except Exception:  # noqa: BLE001
        require_native = True
    if require_native and construct_env is None:
        raise HTTPException(
            status_code=409,
            detail=f"native location construct required for {req.location_id}",
        )
    try:
        with activate_run_context(run_id=req.run_id or "", phase=req.phase), \
                _media_cost_attribution(project_dir, output):
            result = await handler.generate(LocationGridInput(
                location_id=req.location_id,
                prompt=req.prompt,
                template_type=req.template_type,
                media_style=req.media_style,
                output_dir=temp_output_dir,
                seed=req.seed,
                output_format=req.output_format,
                run_id=req.run_id,
                phase=req.phase,
                sensitive_context=req.sensitive_context,
                floorplan=getattr(req, "floorplan", None),
                root_floorplan=getattr(req, "root_floorplan", None),
                sub_anchor=getattr(req, "sub_anchor", None),
                cardinal_views=getattr(req, "cardinal_views", None),
                location_seed=getattr(req, "location_seed", None),
                spatial_construct=spatial_construct,
                construct_env=construct_env,
                construct_hash=construct_hash,
            ))
    finally:
        await handler.close()

    if not result.success:
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        deps.emit_event(
            project_dir,
            event="location_generation_failed",
            level="ERROR",
            run_id=req.run_id or "",
            phase=req.phase,
            asset_id=req.location_id,
            handler="location_grid",
            details={"error": result.error, "model": result.model_used},
        )
        error_detail = result.error_detail or {"error": result.error, "failure_type": "MODEL_ERROR"}
        raise HTTPException(status_code=502, detail=error_detail)

    if deps.entity_reference_is_locked(project_dir, "location", req.location_id, output):
        shutil.rmtree(temp_output_dir, ignore_errors=True)
        return {
            "success": True,
            "path": str(output),
            "seed": req.seed,
            "prediction_id": "",
            "model": "existing-locked-reference",
            "resolution": "",
            "locked_reference": True,
        }

    deps.publish_handler_output(
        result.image_path,
        output,
        handler="location_grid",
        asset_id=req.location_id,
    )
    bundle = publish_location_grid_bundle(
        project_dir=project_dir,
        requested_output=output,
        location_id=req.location_id,
        image_path=output,
        rough_grid_path=getattr(result, "rough_grid_path", None),
        variant_paths=getattr(result, "variant_paths", None),
        provenance_path=getattr(result, "provenance_path", None),
    )
    shutil.rmtree(temp_output_dir, ignore_errors=True)

    def _bundle_rel(path: Path | None) -> str | None:
        if path is None:
            return None
        try:
            return Path(path).relative_to(project_dir).as_posix()
        except ValueError:
            return Path(path).as_posix()

    artifact_bundle = {
        "contract_version": "1.0",
        "grid_mode": getattr(result, "grid_mode", ""),
        "primary": _bundle_rel(bundle.get("primary")),
        "rough_grid": _bundle_rel(bundle.get("rough_grid")),
        "variants": {
            key: _bundle_rel(path)
            for key, path in dict(bundle.get("variants") or {}).items()
        },
        "provenance": _bundle_rel(bundle.get("provenance")),
    }

    if construct_env is not None:
        try:
            from pipeline.graph.store import GraphStore
            from pipeline.spatial.constructs import attach_location_construct_artifacts

            store = GraphStore(project_dir)
            graph = store.load() if store.exists() else None
            artifact_paths: dict[str, Path] = {}
            if bundle.get("primary"):
                artifact_paths["location_grid"] = Path(bundle["primary"])
            if bundle.get("rough_grid"):
                artifact_paths["native_previs_grid"] = Path(bundle["rough_grid"])
            for key, path in dict(bundle.get("variants") or {}).items():
                artifact_paths[f"view:{key}"] = Path(path)
            if bundle.get("provenance"):
                artifact_paths["grid_provenance"] = Path(bundle["provenance"])
            updated = attach_location_construct_artifacts(
                project_dir,
                location_id=req.location_id,
                artifacts=artifact_paths,
                graph=graph,
                save_graph=graph is not None,
            )
            if updated is None:
                raise RuntimeError("construct disappeared before artifact attach")
            artifact_bundle["construct_hash"] = updated.construct_hash
            artifact_bundle["construct_path"] = updated.construct_path
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=409,
                detail=f"failed to attach location artifact lineage: {exc}",
            ) from exc

    deps.emit_event(
        project_dir,
        event="location_generated",
        run_id=req.run_id or "",
        phase=req.phase,
        asset_id=req.location_id,
        handler="location_grid",
        details={
            "path": str(output),
            "model": result.model_used,
            "resolution": result.resolution,
            "grid_mode": getattr(result, "grid_mode", ""),
            "variant_count": len(artifact_bundle["variants"]),
            "rough_grid": bool(artifact_bundle["rough_grid"]),
        },
    )
    return {
        "success": True,
        "path": str(output),
        "seed": req.seed,
        "prediction_id": "",
        "model": result.model_used,
        "resolution": result.resolution,
        "grid_mode": getattr(result, "grid_mode", ""),
        "artifact_bundle": artifact_bundle,
    }


async def batch_generate_location_grid(
    req: Any,
    *,
    deps: InternalGenerationHandlerDependencies,
) -> dict[str, Any]:
    handler = deps.handler_factory(
        "location_grid",
        replicate_token=deps.replicate_api_token(),
        http_client=deps.get_http_client(),
    )
    try:
        inputs = []
        for item in req.items:
            spatial_construct = getattr(item, "spatial_construct", None)
            construct_env = None
            construct_hash = ""
            if spatial_construct:
                from pipeline.spatial.constructs import load_location_construct

                construct = load_location_construct(
                    deps.current_project_dir(),
                    location_id=item.location_id,
                    ref=spatial_construct,
                )
                if construct is not None:
                    construct_env = construct.engine_env
                    construct_hash = construct.construct_hash
            try:
                from pipeline.spatial.runtime_defaults import native_spatial_required

                require_native = native_spatial_required()
            except Exception:  # noqa: BLE001
                require_native = True
            if require_native and construct_env is None:
                raise HTTPException(
                    status_code=409,
                    detail=f"native location construct required for {item.location_id}",
                )
            inputs.append(LocationGridInput(
                location_id=item.location_id,
                prompt=item.prompt,
                template_type=item.template_type,
                media_style=item.media_style,
                output_dir=deps.current_project_dir(),
                seed=item.seed,
                output_format=item.output_format,
                run_id=item.run_id,
                phase=item.phase,
                floorplan=getattr(item, "floorplan", None),
                root_floorplan=getattr(item, "root_floorplan", None),
                sub_anchor=getattr(item, "sub_anchor", None),
                cardinal_views=getattr(item, "cardinal_views", None),
                location_seed=getattr(item, "location_seed", None),
                spatial_construct=spatial_construct,
                construct_env=construct_env,
                construct_hash=construct_hash,
            ))
        first_output = deps.resolve_output(req.items[0].output_path) if req.items else None
        with _media_cost_attribution(deps.current_project_dir(), first_output):
            batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = deps.resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if deps.publish_batch_handler_output(
                entry,
                result.image_path,
                output,
                handler="location_grid",
                asset_id=item.location_id,
            ):
                entry["model"] = result.model_used
                entry["resolution"] = getattr(result, "resolution", "")
                grid_mode = str(getattr(result, "grid_mode", "") or "")
                if grid_mode:
                    entry["grid_mode"] = grid_mode
                    entry["artifact_bundle"] = {
                        "contract_version": "1.0",
                        "grid_mode": grid_mode,
                        "primary": str(output),
                        "rough_grid": str(getattr(result, "rough_grid_path", "") or ""),
                        "variants": {
                            key: str(path)
                            for key, path in dict(
                                getattr(result, "variant_paths", {}) or {}
                            ).items()
                        },
                        "provenance": str(
                            getattr(result, "provenance_path", "") or ""
                        ),
                    }
                    try:
                        from pipeline.graph.store import GraphStore
                        from pipeline.spatial.constructs import (
                            attach_location_construct_artifacts,
                        )

                        project_dir = deps.current_project_dir()
                        store = GraphStore(project_dir)
                        graph = store.load() if store.exists() else None
                        artifacts: dict[str, Path] = {"location_grid": output}
                        rough = getattr(result, "rough_grid_path", None)
                        if rough:
                            artifacts["native_previs_grid"] = Path(rough)
                        for key, path in dict(
                            getattr(result, "variant_paths", {}) or {}
                        ).items():
                            artifacts[f"view:{key}"] = Path(path)
                        provenance = getattr(result, "provenance_path", None)
                        if provenance:
                            artifacts["grid_provenance"] = Path(provenance)
                        updated = attach_location_construct_artifacts(
                            project_dir,
                            location_id=item.location_id,
                            artifacts=artifacts,
                            graph=graph,
                            save_graph=graph is not None,
                        )
                        if updated is not None:
                            entry["artifact_bundle"]["construct_hash"] = (
                                updated.construct_hash
                            )
                            entry["artifact_bundle"]["construct_path"] = (
                                updated.construct_path
                            )
                    except Exception as exc:  # noqa: BLE001
                        entry["success"] = False
                        entry["error"] = f"location lineage attach failed: {exc}"
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return deps.batch_response(results)


async def batch_generate_image(
    req: Any,
    *,
    deps: InternalGenerationHandlerDependencies,
) -> dict[str, Any]:
    handler = deps.handler_factory(
        "cast_image",
        replicate_token=deps.replicate_api_token(),
        http_client=deps.get_http_client(),
    )
    try:
        inputs = []
        for item in req.items:
            output = deps.resolve_output(item.output_path)
            cast_id = item.cast_id or cast_id_from_composite_path(output)
            inputs.append(CastImageInput(
                cast_id=cast_id,
                prompt=item.prompt,
                media_style=item.media_style or "",
                media_style_prefix=getattr(item, "media_style_prefix", "") or "",
                output_dir=deps.current_project_dir(),
                seed=item.seed,
            ))
        first_output = deps.resolve_output(req.items[0].output_path) if req.items else None
        with _media_cost_attribution(deps.current_project_dir(), first_output):
            batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = deps.resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if deps.publish_batch_handler_output(
                entry,
                result.image_path,
                output,
                handler="cast_image",
                asset_id=item.cast_id or cast_id_from_composite_path(output),
            ):
                entry["model"] = result.model_used
                entry["upscaled"] = getattr(result, "upscaled", False)
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return deps.batch_response(results)


async def batch_generate_frame(
    req: Any,
    *,
    deps: InternalGenerationHandlerDependencies,
) -> dict[str, Any]:
    project_dir = deps.project_dir()
    handler = deps.handler_factory(
        "frame",
        replicate_token=deps.replicate_api_token(),
        http_client=deps.get_http_client(),
    )
    try:
        def resolve_batch_ref(ref: str) -> Path | None:
            path = Path(ref)
            if not path.is_absolute():
                path = project_dir / path
            return path if path.exists() else None

        inputs = []
        for item in req.items:
            output = deps.resolve_output(item.output_path)
            frame_id = item.frame_id or frame_id_from_frame_image_path(output)
            ref_paths: list[Path] = [
                path
                for ref in item.reference_images
                if (path := resolve_batch_ref(ref))
            ]
            inputs.append(FrameInput(
                frame_id=frame_id,
                prompt=item.prompt,
                prompt_sheet_nodes_text=item.prompt_sheet_nodes_text,
                reference_images=ref_paths,
                output_dir=deps.current_project_dir(),
                seed=item.seed,
                output_format=item.output_format if item.output_format in ("jpg", "png") else "png",
                run_id=item.run_id,
                phase=item.phase,
            ))
        first_output = deps.resolve_output(req.items[0].output_path) if req.items else None
        with _media_cost_attribution(project_dir, first_output):
            batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = deps.resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if deps.publish_batch_handler_output(
                entry,
                result.image_path,
                output,
                handler="frame",
                asset_id=item.frame_id or frame_id_from_frame_image_path(output),
            ):
                entry["model"] = result.model_used
                entry["downshifted"] = getattr(result, "downshifted", False)
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return deps.batch_response(results)


async def batch_generate_video(
    req: Any,
    *,
    deps: InternalGenerationHandlerDependencies,
) -> dict[str, Any]:
    project_dir = deps.project_dir()
    handler = deps.handler_factory(
        "video_clip",
        replicate_token=deps.replicate_api_token(),
        http_client=deps.get_http_client(),
    )
    try:
        inputs = []
        for item in req.items:
            output = deps.resolve_output(item.output_path)
            frame_id = item.frame_id or frame_id_from_frame_video_path(output)
            frame_image: Path | None = None
            if item.image_path:
                frame_image = Path(item.image_path)
                if not frame_image.is_absolute():
                    frame_image = project_dir / frame_image
            ref_paths: list[Path] = []
            for ref in item.reference_images:
                path = Path(ref)
                if not path.is_absolute():
                    path = project_dir / path
                if path.exists():
                    ref_paths.append(path)
            duration = deps.normalize_video_request_duration(item.duration)
            inputs.append(VideoClipInput(
                frame_id=frame_id,
                dialogue_text=item.dialogue_text or "",
                motion_prompt=item.prompt,
                frame_image_path=frame_image,
                reference_images=ref_paths,
                prompt_sheet_video_text=item.prompt_sheet_video_text,
                suggested_duration=duration,
                output_dir=deps.current_project_dir(),
                run_id=item.run_id,
                phase=item.phase,
            ))
        first_output = deps.resolve_output(req.items[0].output_path) if req.items else None
        with _media_cost_attribution(project_dir, first_output):
            batch = await handler.generate_batch(inputs, req.max_concurrent)
    finally:
        await handler.close()

    results: list[dict[str, Any]] = []
    for item, result in zip(req.items, batch.results):
        output = deps.resolve_output(item.output_path)
        entry: dict[str, Any] = {"success": result.success, "path": str(output)}
        if result.success:
            if deps.publish_batch_handler_output(
                entry,
                result.video_path,
                output,
                handler="video_clip",
                asset_id=item.frame_id or frame_id_from_frame_video_path(output),
            ):
                entry["model"] = result.model_used
                entry["duration"] = getattr(result, "duration", 0)
        else:
            entry["error"] = result.error
            entry["error_detail"] = result.error_detail
        results.append(entry)

    return deps.batch_response(results)
