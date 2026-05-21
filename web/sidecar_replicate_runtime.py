"""Runtime wiring for sidecar Replicate bridge helpers."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from web import sidecar_replicate as _replicate


IMAGE_MODEL_CHAIN = _replicate.IMAGE_MODEL_CHAIN
REPLICATE_ERROR_CODES = _replicate.REPLICATE_ERROR_CODES
gateway_retry = _replicate.gateway_retry
retryable_status = _replicate.retryable_status


@dataclass(frozen=True)
class SidecarReplicateRuntimeDependencies:
    get_http_client: Callable[[], httpx.AsyncClient | None]
    log: Callable[..., None]
    log_event: Callable[..., None]
    log_exception: Callable[..., None]
    log_exception_with_context: Callable[..., None]
    replicate_trace_fields: Callable[[dict[str, Any]], dict[str, Any]]
    tail_text: Callable[[str], str]
    project_dir: Callable[[], Path]
    current_run_id: Callable[[], str | None]
    current_phase: Callable[[], str | None]
    emit_event: Callable[..., Any]


def _api_deps(deps: SidecarReplicateRuntimeDependencies) -> _replicate.ReplicateApiDependencies:
    return _replicate.ReplicateApiDependencies(
        get_http_client=deps.get_http_client,
        log=deps.log,
        log_event=deps.log_event,
        log_exception=deps.log_exception,
        log_exception_with_context=deps.log_exception_with_context,
        replicate_trace_fields=deps.replicate_trace_fields,
        tail_text=deps.tail_text,
    )


def _composition_deps(
    deps: SidecarReplicateRuntimeDependencies,
) -> _replicate.CompositionLedgerDependencies:
    return _replicate.CompositionLedgerDependencies(
        project_dir=deps.project_dir,
        current_run_id=deps.current_run_id,
        current_phase=deps.current_phase,
        log=deps.log,
    )


def _prediction_error_deps(
    deps: SidecarReplicateRuntimeDependencies,
) -> _replicate.PredictionErrorDependencies:
    return _replicate.PredictionErrorDependencies(
        project_dir=deps.project_dir,
        current_run_id=deps.current_run_id,
        current_phase=deps.current_phase,
        emit_event=deps.emit_event,
        log=deps.log,
    )


def extract_replicate_error_code(error_msg: str) -> str:
    return _replicate.extract_replicate_error_code(error_msg)


def classify_replicate_error(error_msg: str, logs: str) -> dict[str, Any]:
    return _replicate.classify_replicate_error(error_msg, logs)


def is_retryable_prediction_failure(error_detail: dict[str, Any], error_msg: str) -> bool:
    return _replicate.is_retryable_prediction_failure(error_detail, error_msg)


def can_use_pro_capacity_rescue(model: str, pred_input: dict[str, Any], error_detail: dict[str, Any]) -> bool:
    return _replicate.can_use_pro_capacity_rescue(model, pred_input, error_detail)


def build_pro_capacity_rescue_input(pred_input: dict[str, Any]) -> dict[str, Any]:
    return _replicate.build_pro_capacity_rescue_input(pred_input)


def adapt_input_for_model(model: str, base_input: dict[str, Any]) -> dict[str, Any]:
    return _replicate.adapt_input_for_model(model, base_input)


async def generate_with_fallback(
    pred_input: dict[str, Any],
    headers: dict[str, Any],
    output: Path,
    prompt: str,
    reference_images: list[str],
    aspect_ratio: str,
    t0: float,
    *,
    deps: SidecarReplicateRuntimeDependencies,
    model_chain: list[str] | None = None,
) -> dict[str, Any]:
    return await _replicate.generate_with_fallback(
        pred_input,
        headers,
        output,
        prompt,
        reference_images,
        aspect_ratio,
        t0,
        deps=_replicate.GenerateFallbackDependencies(
            log=deps.log,
            replicate_predict=lambda model, adapted, request_headers: replicate_predict(
                model,
                adapted,
                request_headers,
                deps=deps,
            ),
            poll_replicate_prediction=lambda prediction_id, request_headers: poll_replicate_prediction(
                prediction_id,
                request_headers,
                deps=deps,
            ),
            build_prediction_error=lambda pred_data, original_prompt: build_prediction_error(
                pred_data,
                original_prompt,
                deps=deps,
            ),
            log_composition=lambda **payload: log_composition(**payload, deps=deps),
            download_file=lambda url, path: download_file(url, path, deps=deps),
        ),
        model_chain=model_chain,
    )


def log_composition(
    *,
    output_path: str,
    prompt: str,
    model: str,
    prediction_id: str,
    reference_images: list[str],
    success: bool,
    deps: SidecarReplicateRuntimeDependencies,
    aspect_ratio: str = "",
    seed: Any = None,
    error: str | None = None,
    duration_ms: int | None = None,
) -> None:
    _replicate.log_composition(
        output_path=output_path,
        prompt=prompt,
        model=model,
        prediction_id=prediction_id,
        reference_images=reference_images,
        success=success,
        deps=_composition_deps(deps),
        aspect_ratio=aspect_ratio,
        seed=seed,
        error=error,
        duration_ms=duration_ms,
    )


def build_prediction_error(
    pred_data: dict[str, Any],
    original_prompt: str,
    *,
    deps: SidecarReplicateRuntimeDependencies,
) -> dict[str, Any]:
    return _replicate.build_prediction_error(
        pred_data,
        original_prompt,
        deps=_prediction_error_deps(deps),
    )


async def replicate_predict(
    model: str,
    pred_input: dict[str, Any],
    headers: dict[str, Any],
    *,
    deps: SidecarReplicateRuntimeDependencies,
) -> dict[str, Any]:
    return await _replicate.replicate_predict(model, pred_input, headers, deps=_api_deps(deps))


async def upload_to_replicate(
    file_path: Path,
    *,
    deps: SidecarReplicateRuntimeDependencies,
) -> str:
    return await _replicate.upload_to_replicate(file_path, deps=_api_deps(deps))


async def poll_replicate_prediction(
    prediction_id: str,
    headers: dict[str, Any],
    *,
    deps: SidecarReplicateRuntimeDependencies,
) -> dict[str, Any]:
    return await _replicate.poll_replicate_prediction(
        prediction_id,
        headers,
        deps=_api_deps(deps),
    )


async def download_file(
    url: str,
    output: Path,
    *,
    deps: SidecarReplicateRuntimeDependencies,
) -> None:
    await _replicate.download_file(url, output, deps=_api_deps(deps))
