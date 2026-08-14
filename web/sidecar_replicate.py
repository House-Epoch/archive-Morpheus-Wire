from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import mimetypes
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import HTTPException
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from core.cost_tracking import get_cost_tracker
from core.media_safety import prediction_has_safety_flag, safety_flag_error


IMAGE_MODEL_CHAIN = [
    "google/nano-banana-2-lite",
    "google/nano-banana-pro",
]

REPLICATE_ERROR_CODES = {
    "E005": "NSFW/safety filter triggered - the prompt or generated output was flagged as sensitive content",
    "E004": "Model timeout - prediction took too long",
    "E003": "Service unavailable or model at capacity - retry later",
    "PA": "Prediction interrupted before execution - retry later",
}


def retryable_status(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (429, 500, 503)
    return False


def _safe_response_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except Exception:  # noqa: bare-except-ok - non-JSON body falls back to text preview
        return {"text": response.text[:1200]}


gateway_retry = retry(
    retry=retry_if_exception(retryable_status),
    wait=wait_exponential(min=2, max=30),
    stop=stop_after_attempt(3),
    reraise=True,
)


# Per-request HTTP timeouts for Replicate traffic. The shared AsyncClient
# (web.sidecar_app lifespan) carries a safe default, but these explicit
# overrides make the intent obvious per call class and, critically, ensure a
# black-holed TCP connection fails the generation coroutine instead of hanging
# it forever (the client was previously created with timeout=None).
_REPLICATE_CONNECT_TIMEOUT_S = 10.0
# The create POST carries `Prefer: wait`, so Replicate holds the socket open
# up to its ~60s server-side wait window before replying inline; keep the read
# timeout comfortably above that so a legitimate wait is never killed. `write`
# is generous because reference images ride along as (potentially multi-MB)
# base64 data URIs in the request body.
_REPLICATE_CREATE_TIMEOUT = httpx.Timeout(
    120.0, connect=_REPLICATE_CONNECT_TIMEOUT_S, write=60.0
)
# Poll GETs and streamed downloads return promptly (or chunk steadily); a 60s
# read budget is generous while still bounding a stalled connection.
_REPLICATE_POLL_TIMEOUT = httpx.Timeout(60.0, connect=_REPLICATE_CONNECT_TIMEOUT_S)
_REPLICATE_DOWNLOAD_TIMEOUT = httpx.Timeout(60.0, connect=_REPLICATE_CONNECT_TIMEOUT_S)


@dataclass(frozen=True)
class ReplicateApiDependencies:
    get_http_client: Callable[[], httpx.AsyncClient | None]
    log: Callable[..., None]
    log_event: Callable[..., None]
    log_exception: Callable[..., None]
    log_exception_with_context: Callable[..., None]
    replicate_trace_fields: Callable[[dict[str, Any]], dict[str, Any]]
    tail_text: Callable[[str], str]


@dataclass(frozen=True)
class CompositionLedgerDependencies:
    project_dir: Callable[[], Path]
    current_run_id: Callable[[], str | None]
    current_phase: Callable[[], str | None]
    log: Callable[..., None]


@dataclass(frozen=True)
class PredictionErrorDependencies:
    project_dir: Callable[[], Path]
    current_run_id: Callable[[], str | None]
    current_phase: Callable[[], str | None]
    emit_event: Callable[..., Any]
    log: Callable[..., None]


@dataclass(frozen=True)
class GenerateFallbackDependencies:
    log: Callable[..., None]
    replicate_predict: Callable[[str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]]
    poll_replicate_prediction: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
    build_prediction_error: Callable[[dict[str, Any], str], dict[str, Any]]
    log_composition: Callable[..., None]
    download_file: Callable[[str, Path], Awaitable[None]]


def extract_replicate_error_code(error_msg: str) -> str:
    """Extract Replicate's symbolic error code from an error message."""
    error_msg = error_msg or ""
    import re as _re

    code_match = _re.search(r"\((E\d+)\)", error_msg)
    if code_match:
        return code_match.group(1)

    pa_match = _re.search(r"\(code:\s*([A-Z]+)\)", error_msg)
    if pa_match:
        return pa_match.group(1)

    return "UNKNOWN"


def classify_replicate_error(error_msg: str, logs: str) -> dict[str, Any]:
    """Parse Replicate error message and logs to classify the failure type."""
    error_msg = error_msg or ""
    logs = logs or ""
    error_code = extract_replicate_error_code(error_msg)

    is_safety = (
        "NSFW" in logs
        or "flagged as sensitive" in error_msg
        or error_code == "E005"
        or "Content Blocked" in error_msg
        or "IMAGE_SAFETY" in error_msg
        or "blockReason" in error_msg
    )
    is_timeout = "timeout" in error_msg.lower() or error_code == "E004"
    is_capacity = (
        "high demand" in error_msg.lower()
        or "at capacity" in error_msg.lower()
        or error_code in {"E003", "PA"}
    )
    is_retryable_transient = "please retry" in error_msg.lower() or is_capacity

    if is_safety:
        failure_type = "SAFETY_FILTER"
    elif is_timeout:
        failure_type = "TIMEOUT"
    elif is_retryable_transient:
        failure_type = "UPSTREAM_TRANSIENT"
    else:
        failure_type = "MODEL_ERROR"

    trigger_hints = []
    if is_safety:
        trigger_hints = [
            "Avoid: blood, wound, gunshot, gore, corpse, dead body, kill",
            "Avoid: weapon aimed at camera, violence in progress",
            "Rephrase: 'injured soldier' -> 'battle-worn soldier with torn uniform'",
            "Rephrase: 'gunshot wound' -> 'damaged combat gear'",
            "Rephrase: 'blood' -> 'dirt and grime'",
            "Tip: Focus on emotion and atmosphere rather than explicit injury",
            "Tip: Use 'war photography' or 'documentary style' framing",
        ]

    return {
        "failure_type": failure_type,
        "error_code": error_code,
        "description": REPLICATE_ERROR_CODES.get(error_code, error_msg),
        "is_retryable": is_safety or is_retryable_transient,
        "rephrase_hints": trigger_hints,
    }


def is_retryable_prediction_failure(error_detail: dict[str, Any], error_msg: str) -> bool:
    """Return True when Replicate explicitly indicates the prediction should be retried."""
    return bool(error_detail.get("is_retryable")) or "please retry" in (error_msg or "").lower()


def can_use_pro_capacity_rescue(model: str, pred_input: dict[str, Any], error_detail: dict[str, Any]) -> bool:
    """Use Replicate Pro's fallback model path only for transient 4K failures."""
    return (
        model == "google/nano-banana-pro"
        and pred_input.get("resolution") == "4K"
        and error_detail.get("failure_type") == "UPSTREAM_TRANSIENT"
    )


def build_pro_capacity_rescue_input(pred_input: dict[str, Any]) -> dict[str, Any]:
    rescue = dict(pred_input)
    rescue["resolution"] = "1K"
    rescue["allow_fallback_model"] = True
    rescue.setdefault("safety_filter_level", "block_only_high")
    return rescue


def adapt_input_for_model(model: str, base_input: dict[str, Any]) -> dict[str, Any]:
    """Adapt prediction input params for each model's supported schema."""
    inp = dict(base_input)
    if model in {"google/nano-banana-2", "google/nano-banana-2-lite"}:
        inp.pop("safety_filter_level", None)
        inp.pop("allow_fallback_model", None)
    elif model == "google/nano-banana-pro":
        inp.pop("google_search", None)
        inp.pop("image_search", None)
        inp.setdefault("safety_filter_level", "block_only_high")
    elif model == "google/nano-banana":
        allowed = {"prompt", "image_input", "aspect_ratio", "output_format"}
        inp = {k: v for k, v in inp.items() if k in allowed}
    return inp


async def generate_with_fallback(
    pred_input: dict[str, Any],
    headers: dict[str, Any],
    output: Path,
    prompt: str,
    reference_images: list[str],
    aspect_ratio: str,
    t0: float,
    *,
    deps: GenerateFallbackDependencies,
    model_chain: list[str] | None = None,
) -> dict[str, Any]:
    """Try each image model in the fallback chain until one succeeds."""
    max_retries = 3
    last_error: Any = None
    last_error_status: int | None = None
    chain = [
        str(model).strip()
        for model in (model_chain or IMAGE_MODEL_CHAIN)
        if str(model or "").strip()
    ]
    if not chain:
        chain = IMAGE_MODEL_CHAIN

    for model in chain:
        adapted = adapt_input_for_model(model, pred_input)
        succeeded = False
        for attempt in range(1, max_retries + 1):
            try:
                deps.log("Fallback", f"Trying {model}..." + (f" (attempt {attempt})" if attempt > 1 else ""))
                pred_data = await deps.replicate_predict(model, adapted, headers)
            except httpx.HTTPStatusError as exc:
                deps.log("Fallback", f"{model} HTTP error: {exc.response.status_code}")
                deps.log_composition(
                    output_path=str(output),
                    prompt=prompt,
                    model=model,
                    prediction_id="",
                    reference_images=reference_images,
                    success=False,
                    aspect_ratio=aspect_ratio,
                    error=str(exc),
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )
                last_error = exc
                last_error_status = exc.response.status_code
                if exc.response.status_code in (502, 503, 429) and attempt < max_retries:
                    await asyncio.sleep(5 * attempt)
                    continue
                break

            prediction_id = pred_data.get("id", "")
            if pred_data.get("status") != "succeeded":
                pred_data = await deps.poll_replicate_prediction(prediction_id, headers)

            if prediction_has_safety_flag(pred_data):
                error_detail = safety_flag_error(pred_data)
                err_type = error_detail["failure_type"]
                deps.log("Fallback", f"{model} safety-flagged output: retryable")
                deps.log_composition(
                    output_path=str(output),
                    prompt=prompt,
                    model=model,
                    prediction_id=prediction_id,
                    reference_images=reference_images,
                    success=False,
                    aspect_ratio=aspect_ratio,
                    error=err_type,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )
                last_error = error_detail
                last_error_status = 502
                if attempt < max_retries:
                    await asyncio.sleep(5 * attempt)
                    continue
                break

            if pred_data.get("status") != "succeeded":
                error_detail = deps.build_prediction_error(pred_data, prompt)
                err_type = error_detail.get("failure_type", "UNKNOWN")
                err_msg = str(pred_data.get("error", ""))
                deps.log("Fallback", f"{model} failed: {err_type}")
                deps.log_composition(
                    output_path=str(output),
                    prompt=prompt,
                    model=model,
                    prediction_id=prediction_id,
                    reference_images=reference_images,
                    success=False,
                    aspect_ratio=aspect_ratio,
                    error=err_type,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )
                last_error = error_detail
                last_error_status = 503 if error_detail.get("failure_type") == "UPSTREAM_TRANSIENT" else 502
                if is_retryable_prediction_failure(error_detail, err_msg) and attempt < max_retries:
                    await asyncio.sleep(5 * attempt)
                    continue
                break
            succeeded = True
            break

        if not succeeded and can_use_pro_capacity_rescue(
            model,
            adapted,
            last_error if isinstance(last_error, dict) else {},
        ):
            rescue_input = build_pro_capacity_rescue_input(adapted)
            deps.log("Fallback", f"{model} transient 4K failure -> retrying with 1K + allow_fallback_model=true")
            try:
                pred_data = await deps.replicate_predict(model, rescue_input, headers)
                prediction_id = pred_data.get("id", "")
                if pred_data.get("status") != "succeeded":
                    pred_data = await deps.poll_replicate_prediction(prediction_id, headers)
                if pred_data.get("status") == "succeeded":
                    succeeded = True
                    deps.log("Fallback", f"{model} rescue path succeeded")
                else:
                    error_detail = deps.build_prediction_error(pred_data, prompt)
                    last_error = error_detail
                    last_error_status = 503 if error_detail.get("failure_type") == "UPSTREAM_TRANSIENT" else 502
                    deps.log("Fallback", f"{model} rescue path failed: {error_detail.get('failure_type', 'UNKNOWN')}")
            except httpx.HTTPStatusError as exc:
                last_error = exc
                last_error_status = 503 if exc.response.status_code in (429, 502, 503) else exc.response.status_code
                deps.log("Fallback", f"{model} rescue HTTP error: {exc.response.status_code}")
        if not succeeded:
            continue

        output_url = pred_data.get("output")
        if isinstance(output_url, list):
            output_url = output_url[0]

        seed_val = pred_data.get("metrics", {}).get("seed") or pred_data.get("input", {}).get("seed")
        await deps.download_file(output_url, output)

        # Admin Console cost row. The BaseHandler path records via
        # _track_replicate_cost; this sidecar-local fallback chain (media
        # tools: edit-image / fresh-generation) previously recorded nothing,
        # so those generations were invisible to cost observability.
        try:
            from core.usage_tracking import get_current_context
            usage_context = get_current_context()
        except Exception:  # noqa: bare-except-ok - cost tracking is advisory
            usage_context = None
        get_cost_tracker().record_replicate(
            model=model,
            request_kind="image",
            metadata={
                "media_generation": True,
                "generation_kind": "image",
                "handler": "sidecar_generate_with_fallback",
                "prediction_id": prediction_id or None,
                "output_asset_path": output.name,
                "aspect_ratio": aspect_ratio or None,
                "reference_image_count": len(reference_images),
                "request_prompt_chars": len(prompt or ""),
            },
            context=usage_context,
        )

        elapsed = int((time.monotonic() - t0) * 1000)
        deps.log_composition(
            output_path=str(output),
            prompt=prompt,
            model=model,
            prediction_id=prediction_id,
            reference_images=reference_images,
            success=True,
            aspect_ratio=aspect_ratio,
            seed=seed_val,
            duration_ms=elapsed,
        )

        return {
            "success": True,
            "path": str(output),
            "seed": seed_val,
            "prediction_id": prediction_id,
            "model": model,
        }

    if isinstance(last_error, httpx.HTTPStatusError):
        if last_error.response.status_code in (429, 502, 503):
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "Replicate image service is temporarily unavailable",
                    "failure_type": "UPSTREAM_TRANSIENT",
                    "is_retryable": True,
                    "upstream_status": last_error.response.status_code,
                },
            )
        raise HTTPException(
            status_code=last_error.response.status_code,
            detail={
                "error": "Replicate image generation failed",
                "failure_type": "UPSTREAM_ERROR",
                "upstream_status": last_error.response.status_code,
            },
        )
    raise HTTPException(
        status_code=last_error_status or 502,
        detail=last_error if isinstance(last_error, dict) else {"error": "All models failed"},
    )


def log_composition(
    output_path: str,
    prompt: str,
    model: str,
    prediction_id: str,
    reference_images: list[str],
    success: bool,
    *,
    deps: CompositionLedgerDependencies,
    aspect_ratio: str = "",
    seed: Any = None,
    error: str | None = None,
    duration_ms: int | None = None,
) -> None:
    """Write a composition ledger entry for every frame generation attempt."""
    out_p = Path(output_path)
    frame_id = out_p.stem.replace("_gen", "").split("_v")[0]
    timestamp = datetime.now().isoformat()

    prompts_dir = out_p.parent / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    prompt_file = prompts_dir / f"{out_p.stem}_prompt.txt"
    try:
        prompt_file.write_text(prompt, encoding="utf-8")
    except Exception as exc:
        deps.log("CompositionLedger", f"Failed to write prompt file: {exc}")

    ledger_dir = deps.project_dir() / "logs" / "production_coordinator"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = ledger_dir / "composition_ledger.jsonl"

    short_refs = [Path(r).name for r in reference_images]
    entry = {
        "timestamp": timestamp,
        "run_id": deps.current_run_id() or None,
        "phase": deps.current_phase() or None,
        "frame_id": frame_id,
        "output_path": output_path,
        "model": model,
        "prediction_id": prediction_id,
        "success": success,
        "prompt": prompt,
        "prompt_length": len(prompt),
        "prompt_language": "zh" if any("\u4e00" <= c <= "\u9fff" for c in prompt[:50]) else "en",
        "reference_images": short_refs,
        "ref_count": len(short_refs),
        "aspect_ratio": aspect_ratio,
        "seed": seed,
    }
    if error:
        entry["error"] = error
    if duration_ms is not None:
        entry["duration_ms"] = duration_ms

    try:
        with open(ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        status = "ok" if success else "failed"
        deps.log(
            "CompositionLedger",
            f"{status} {frame_id} [{model.split('/')[-1]}] refs={len(short_refs)} lang={entry['prompt_language']}",
        )
    except Exception as exc:
        deps.log("CompositionLedger", f"Failed to write ledger: {exc}")


def build_prediction_error(
    pred_data: dict[str, Any],
    original_prompt: str,
    *,
    deps: PredictionErrorDependencies,
) -> dict[str, Any]:
    """Build a structured error response from a failed Replicate prediction."""
    error_msg = pred_data.get("error", "Unknown error")
    logs = pred_data.get("logs", "")
    prediction_id = pred_data.get("id", "")
    model = pred_data.get("model", "")

    classification = classify_replicate_error(error_msg, logs)
    report = {
        "run_id": deps.current_run_id() or None,
        "phase": deps.current_phase() or None,
        "prediction_id": prediction_id,
        "model": model,
        "original_prompt": original_prompt,
        "error": error_msg,
        "failure_type": classification["failure_type"],
        "error_code": classification["error_code"],
        "is_retryable": classification["is_retryable"],
        "rephrase_hints": classification["rephrase_hints"],
        "timestamp": datetime.now().isoformat(),
    }

    project_dir = deps.project_dir()
    failures_dir = project_dir / "logs" / "prediction_failures"
    failures_dir.mkdir(parents=True, exist_ok=True)
    failure_path = failures_dir / f"{prediction_id or 'unknown'}.json"
    try:
        failure_path.write_text(json.dumps(report, indent=2))
        deps.log("PredictionError", f"{classification['failure_type']} -> {failure_path.name}")
        deps.emit_event(
            project_dir,
            event="prediction_failure",
            level="ERROR",
            run_id=report.get("run_id") or "",
            phase=report.get("phase") or "",
            handler=model,
            details={
                "prediction_id": prediction_id,
                "failure_type": classification["failure_type"],
                "error_code": classification["error_code"],
                "failure_path": str(failure_path),
            },
        )
    except Exception as exc:
        deps.log("PredictionError", f"Failed to write failure report: {exc}")

    return report


def _require_http_client(deps: ReplicateApiDependencies) -> httpx.AsyncClient:
    client = deps.get_http_client()
    if client is None:
        raise RuntimeError("Replicate HTTP client is not initialized")
    return client


def _is_loop_death(exc: BaseException) -> bool:
    """Shared AsyncClient used from a closed / foreign loop (Windows + chat-in-thread)."""
    if not isinstance(exc, RuntimeError):
        return False
    msg = str(exc).lower()
    return "event loop is closed" in msg or "different event loop" in msg


async def _request_with_loop_recovery(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    timeout: httpx.Timeout,
    **kwargs: Any,
) -> httpx.Response:
    """POST/GET via the shared client; on loop death, retry once on a fresh client.

    Chat runs in ``asyncio.to_thread``. xAI calls in that thread do
    ``asyncio.run()`` (temp loop, then close it). The sidecar's lifespan
    ``http_client`` keeps pooled connections bound to that dead loop.
    The next Replicate POST then dies on ``aread``/``aclose`` with
    ``RuntimeError: Event loop is closed`` — live on Wren's coat edit.
    Persistence already recreates stale-loop clients; this is the same
    defence for Replicate.
    """
    try:
        return await getattr(client, method)(url, timeout=timeout, **kwargs)
    except RuntimeError as exc:
        if not _is_loop_death(exc):
            raise
        logging.getLogger("Replicate").warning(
            "replicate_shared_client_loop_dead method=%s retrying_fresh", method
        )
        async with httpx.AsyncClient(timeout=timeout) as fresh:
            return await getattr(fresh, method)(url, timeout=timeout, **kwargs)


@gateway_retry
async def replicate_predict(
    model: str,
    pred_input: dict[str, Any],
    headers: dict[str, Any],
    *,
    deps: ReplicateApiDependencies,
) -> dict[str, Any]:
    """Create a Replicate prediction with retry on 429/500/503."""
    client = _require_http_client(deps)
    logger = logging.getLogger("Replicate")
    deps.log_event(
        logger,
        logging.DEBUG,
        "replicate_prediction_create",
        model=model,
        input_keys=sorted(str(key) for key in pred_input.keys()),
        **deps.replicate_trace_fields(headers),
    )
    try:
        try:
            from observability.api_call_logger import record_api_call_async
        except Exception:  # noqa: bare-except-ok - API-call audit is optional
            resp = await _request_with_loop_recovery(
                client,
                "post",
                f"https://api.replicate.com/v1/models/{model}/predictions",
                json={"input": pred_input},
                headers=headers,
                timeout=_REPLICATE_CREATE_TIMEOUT,
            )
        else:
            async with record_api_call_async(
                provider="replicate",
                api_name="sidecar.predictions.create",
                method="POST",
                endpoint=f"/v1/models/{model}/predictions",
                request_payload={"input": pred_input},
                metadata={
                    "model": model,
                    "input_keys": sorted(str(key) for key in pred_input.keys()),
                    **deps.replicate_trace_fields(headers),
                },
            ) as api_call:
                resp = await _request_with_loop_recovery(
                    client,
                    "post",
                    f"https://api.replicate.com/v1/models/{model}/predictions",
                    json={"input": pred_input},
                    headers=headers,
                    timeout=_REPLICATE_CREATE_TIMEOUT,
                )
                api_call.set_response(_safe_response_json(resp), status_code=resp.status_code)
        if resp.status_code in (429, 500, 503):
            resp.raise_for_status()
        elif resp.status_code >= 400:
            resp.raise_for_status()
        payload = resp.json()
        deps.log_event(
            logger,
            logging.INFO,
            "replicate_prediction_created",
            model=model,
            prediction_id=str(payload.get("id") or ""),
            status=str(payload.get("status") or ""),
            **deps.replicate_trace_fields(headers),
        )
        return payload
    except Exception as exc:
        response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
        deps.log_exception(
            logger,
            "replicate_prediction_create_failed",
            exc,
            model=model,
            input_keys=sorted(str(key) for key in pred_input.keys()),
            status_code=response.status_code if response is not None else None,
            response_bytes=len(response.content) if response is not None else 0,
            response_sha256=hashlib.sha256(response.content).hexdigest()
            if response is not None and response.content
            else None,
            **deps.replicate_trace_fields(headers),
        )
        raise


async def upload_to_replicate(file_path: Path, *, deps: ReplicateApiDependencies) -> str:
    """Convert a local file to a data URI for Replicate prediction inputs."""
    if not file_path.exists():
        raise HTTPException(status_code=400, detail=f"File not found: {file_path}")

    logger = logging.getLogger("Replicate")
    try:
        mime_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        file_bytes = file_path.read_bytes()
        size_mb = len(file_bytes) / (1024 * 1024)
        deps.log_event(
            logger,
            logging.DEBUG,
            "replicate_upload_prepare",
            file_path=str(file_path),
            file_name=file_path.name,
            mime_type=mime_type,
            size_bytes=len(file_bytes),
            size_mb=round(size_mb, 3),
        )
        if size_mb > 10:
            deps.log("Upload", f"WARNING: Large file ({size_mb:.1f} MB) being sent as data URI: {file_path.name}")
        b64 = base64.b64encode(file_bytes).decode()
        return f"data:{mime_type};base64,{b64}"
    except Exception as exc:
        deps.log_exception_with_context(
            "Replicate",
            "replicate_upload_prepare_failed",
            exc,
            file_path=str(file_path),
            file_name=file_path.name,
        )
        raise


async def poll_replicate_prediction(
    prediction_id: str,
    headers: dict[str, Any],
    *,
    deps: ReplicateApiDependencies,
) -> dict[str, Any]:
    """Poll a Replicate prediction until terminal state."""
    client = _require_http_client(deps)
    url = f"https://api.replicate.com/v1/predictions/{prediction_id}"
    logger = logging.getLogger("Replicate")
    for attempt in range(1, 121):
        await asyncio.sleep(5)
        try:
            try:
                from observability.api_call_logger import record_api_call_async
            except Exception:  # noqa: bare-except-ok - API-call audit is optional
                resp = await _request_with_loop_recovery(
                    client, "get", url, headers=headers, timeout=_REPLICATE_POLL_TIMEOUT
                )
                resp.raise_for_status()
                data = resp.json()
            else:
                async with record_api_call_async(
                    provider="replicate",
                    api_name="sidecar.predictions.poll",
                    method="GET",
                    endpoint=f"/v1/predictions/{prediction_id}",
                    request_payload={"prediction_id": prediction_id, "attempt": attempt},
                    metadata={
                        "prediction_id": prediction_id,
                        "attempt": attempt,
                        **deps.replicate_trace_fields(headers),
                    },
                ) as api_call:
                    resp = await _request_with_loop_recovery(
                        client, "get", url, headers=headers, timeout=_REPLICATE_POLL_TIMEOUT
                    )
                    api_call.set_response(_safe_response_json(resp), status_code=resp.status_code)
                    resp.raise_for_status()
                    data = resp.json()
        except Exception as exc:
            response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
            deps.log_exception(
                logger,
                "replicate_prediction_poll_failed",
                exc,
                prediction_id=prediction_id,
                attempt=attempt,
                status_code=response.status_code if response is not None else None,
                response_bytes=len(response.content) if response is not None else 0,
                response_sha256=hashlib.sha256(response.content).hexdigest()
                if response is not None and response.content
                else None,
                **deps.replicate_trace_fields(headers),
            )
            raise
        status = data.get("status")
        deps.log_event(
            logger,
            logging.INFO,
            "replicate_prediction_status",
            prediction_id=prediction_id,
            status=status,
            attempt=attempt,
            **deps.replicate_trace_fields(headers),
        )
        if status in ("succeeded", "failed", "canceled"):
            return data
    return {"status": "timeout", "error": "Polling timed out after 10 minutes"}


async def download_file(url: str, output: Path, *, deps: ReplicateApiDependencies) -> None:
    """Download a URL to a local path using atomic write."""
    client = _require_http_client(deps)
    tmp = output.with_suffix(output.suffix + ".tmp")
    async with client.stream("GET", url, timeout=_REPLICATE_DOWNLOAD_TIMEOUT) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as f:
            async for chunk in resp.aiter_bytes(8192):
                f.write(chunk)
    os.replace(tmp, output)
    deps.log("Download", f"Saved {output}")
