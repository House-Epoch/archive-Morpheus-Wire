"""Deterministic frame composition for Phase 5.

Phase 5 used to fork `pipeline/agent/skills/sw_generate_frame` as a
subprocess per frame. That skill was designed for the conversational
agent (the user types "regenerate this frame", the agent picks a CLI
invocation) and carries CLI-shaped defenses — including a silent
`os.path.exists()` filter on reference images that drops any reference
not present on local disk.

In the pipeline path the graph IS the contract: when it declares that
frame f_017 uses `cast/variants/cast_lin_reading.png`, that reference
must bind through to generation or the frame must fail loud. There is
no "best-effort" rendering of a graph-declared frame — a silent drop
becomes silent visual drift in the final film.

This module is the deterministic alternative: read the prompt data
(authored by the prompt assembler from the graph), resolve every
reference strictly, hydrate misses from `morpheuswire_project_assets`
on demand (graph already knows the storage path), POST to the
sidecar's `/internal/generate-frame`, and raise on any contract
violation instead of degrading.

The skill at `pipeline/agent/skills/sw_generate_frame` stays put — it
remains the right shape for the agent path. The pipeline just stops
calling it.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

import httpx

from core.usage_tracking import usage_job_forward_headers


# Reference paths beginning with these prefixes carry character identity
# and must be present at generation time. A missing cast reference is a
# contract violation — the frame is failed, not silently composed.
_CRITICAL_REF_PREFIXES: tuple[str, ...] = ("cast/",)

# Reference paths beginning with these prefixes degrade gracefully: the
# frame can still compose meaningfully without them, but we record the
# miss so operators can spot a pattern.
_SOFT_REF_PREFIXES: tuple[str, ...] = (
    "props/",
    "locations/",
    "frames/composed/",
    "frames/blocking/",
)


SENSITIVE_FRAME_TOKENS: frozenset[str] = frozenset({
    "vial",
    "dropper",
    "drugged",
    "drug",
    "intimate coercion",
    "peer pressure",
    "naked",
    "nude",
    "explicit",
})


class FrameComposeError(Exception):
    """Raised when frame composition cannot satisfy the graph contract."""

    def __init__(
        self,
        *,
        error_type: str,
        frame_id: str,
        detail: str,
        missing_refs: list[str] | None = None,
        is_retryable: bool = False,
        rephrase_hints: list[str] | None = None,
        prediction_id: str = "",
    ) -> None:
        super().__init__(f"{error_type}: {detail}")
        self.error_type = error_type
        self.frame_id = frame_id
        self.detail = detail
        self.missing_refs = list(missing_refs or [])
        self.is_retryable = bool(is_retryable)
        self.rephrase_hints = list(rephrase_hints or [])
        self.prediction_id = prediction_id


@dataclass(frozen=True)
class FrameComposeResult:
    frame_id: str
    out_rel: str
    out_path: Path
    reference_images_resolved: list[str]
    reference_images_soft_missing: list[str]
    model_used: str
    seed: int | None
    downshifted: bool
    duration_ms: int


@dataclass(frozen=True)
class FrameComposeContext:
    """Caller-supplied dependencies for `compose_frame`.

    The pipeline owns the graph and emits events; this library owns the
    deterministic call into the sidecar. Keep dependencies injectable so
    the worker can pass its own hydrate / event helpers without dragging
    the web layer into pipeline imports.
    """

    project_dir: Path
    sidecar_url: str
    run_id: str
    phase: str

    # Given (project_dir, logical_path) make sure `project_dir/logical_path`
    # exists on disk locally, hydrating from `morpheuswire_project_assets` if
    # the file is missing. Returns the local Path on success, None when the
    # asset row does not exist (graph references something never produced).
    #
    # Implementation lives in the worker's persistence layer (
    # `web/sidecar_upload_helpers.sync_project_asset_if_needed`); injected
    # so this module stays free of web/* imports.
    ensure_asset_local: Callable[[Path, str], Path | None]

    # Optional event emitter — receives `(event_type, fields)` tuples for
    # ACTIVITY / CHECKPOINT events. The worker's job-progress recorder
    # writes these into `morpheuswire_pipeline_jobs.payload` so the UI sees
    # the same `currentActivity` / `lastCompleted` it saw under the skill
    # subprocess regime.
    emit_event: Callable[[str, dict[str, Any]], None] | None = None

    # HTTP client knobs. Defaults match the skill's prior behavior.
    request_timeout_seconds: float = 900.0
    connect_timeout_seconds: float = 30.0


def frame_prompt_requires_sensitive_context(prompt_data: dict[str, Any]) -> bool:
    """Match the sensitive-context heuristic the skill used before."""
    parts = [
        str(prompt_data.get("prompt", "")),
        str(prompt_data.get("prompt_sheet_nodes_text", "")),
        str(prompt_data.get("negative_prompt", "")),
        str(prompt_data.get("beat_id", "")),
        str(prompt_data.get("scene_id", "")),
    ]
    haystack = " ".join(parts).lower()
    return any(token in haystack for token in SENSITIVE_FRAME_TOKENS)


def _classify_ref(rel_path: str) -> str:
    """Return 'critical' / 'soft' / 'other' for a graph-declared ref path."""
    normalized = str(rel_path or "").strip().lstrip("./")
    if not normalized:
        return "other"
    for prefix in _CRITICAL_REF_PREFIXES:
        if normalized.startswith(prefix):
            return "critical"
    for prefix in _SOFT_REF_PREFIXES:
        if normalized.startswith(prefix):
            return "soft"
    return "other"


def _resolve_references(
    *,
    project_dir: Path,
    declared_refs: Iterable[str],
    ensure_asset_local: Callable[[Path, str], Path | None],
    frame_id: str,
    emit_event: Callable[[str, dict[str, Any]], None] | None,
) -> tuple[list[str], list[str], list[str]]:
    """Resolve every declared reference to an absolute local path.

    Returns (resolved_absolute_paths, soft_missing_rels, critical_missing_rels).
    A critical miss means a cast reference the graph requires couldn't be
    hydrated even on demand — the caller raises on that.
    """
    resolved: list[str] = []
    soft_missing: list[str] = []
    critical_missing: list[str] = []

    for raw in declared_refs:
        rel = str(raw or "").strip()
        if not rel:
            continue

        # Absolute paths are taken as-is (project_cover sometimes passes
        # them; the graph itself stores relative paths).
        if os.path.isabs(rel):
            if Path(rel).exists():
                resolved.append(rel)
            else:
                kind = _classify_ref(rel)
                (critical_missing if kind == "critical" else soft_missing).append(rel)
            continue

        local = project_dir / rel
        if local.exists():
            resolved.append(str(local))
            continue

        # On-demand hydrate: the graph references this asset, so it must
        # exist in `morpheuswire_project_assets`. Pulling it now keeps the
        # graph as the single source of truth.
        try:
            hydrated = ensure_asset_local(project_dir, rel)
        except Exception as exc:  # noqa: BLE001
            if emit_event:
                emit_event(
                    "ref_hydrate_failed",
                    {"frame_id": frame_id, "rel_path": rel, "error": str(exc)},
                )
            hydrated = None

        if hydrated is not None and Path(hydrated).exists():
            resolved.append(str(hydrated))
            continue

        kind = _classify_ref(rel)
        if kind == "critical":
            critical_missing.append(rel)
        else:
            soft_missing.append(rel)
        if emit_event:
            emit_event(
                "ref_missing",
                {
                    "frame_id": frame_id,
                    "rel_path": rel,
                    "classification": kind,
                },
            )

    return resolved, soft_missing, critical_missing


def _parse_error_envelope(resp: httpx.Response) -> dict[str, Any]:
    try:
        payload = resp.json()
    except Exception:  # noqa: BLE001
        return {"error": resp.text or f"HTTP {resp.status_code}", "failure_type": "MODEL_ERROR"}
    detail = payload.get("detail", payload)
    if isinstance(detail, str):
        return {"error": detail, "failure_type": "MODEL_ERROR"}
    if isinstance(detail, dict):
        return detail
    return {"error": str(detail), "failure_type": "MODEL_ERROR"}


def compose_frame(
    *,
    frame_id: str,
    prompt_data: dict[str, Any],
    out_rel: str,
    context: FrameComposeContext,
) -> FrameComposeResult:
    """Compose one frame.

    `prompt_data` is the dict the prompt assembler writes to
    `frames/prompts/<frame_id>_image.json`. The graph already populated
    every field. This function never makes a soft decision about
    *whether* to use a declared reference — only whether it can be
    resolved. Missing cast references raise FrameComposeError; missing
    soft refs are recorded on the result.
    """
    started = time.monotonic()
    project_dir = context.project_dir
    out_abs = (
        Path(out_rel)
        if os.path.isabs(out_rel)
        else project_dir / out_rel
    )
    out_abs.parent.mkdir(parents=True, exist_ok=True)

    declared_refs = list(prompt_data.get("reference_images") or [])
    resolved_refs, soft_missing, critical_missing = _resolve_references(
        project_dir=project_dir,
        declared_refs=declared_refs,
        ensure_asset_local=context.ensure_asset_local,
        frame_id=frame_id,
        emit_event=context.emit_event,
    )

    if context.emit_event:
        context.emit_event(
            "ACTIVITY",
            {
                "kind": "frame",
                "id": frame_id or out_abs.name,
                "action": "generate",
                "endpoint": "generate-frame",
            },
        )

    if critical_missing:
        # Hard contract violation. The graph promised cast identity; we
        # cannot deliver it. Fail loud — the worker can retry the frame
        # after a fresh hydrate pass.
        if context.emit_event:
            context.emit_event(
                "CHECKPOINT",
                {
                    "kind": "frame",
                    "id": frame_id,
                    "status": "failed",
                    "error_type": "MISSING_CAST_REF",
                    "duration_ms": int((time.monotonic() - started) * 1000),
                },
            )
        raise FrameComposeError(
            error_type="MISSING_CAST_REF",
            frame_id=frame_id,
            detail=(
                f"Frame {frame_id} requires cast reference(s) {critical_missing!r} "
                "but they could not be resolved from the asset table. "
                "Hydrate may have failed transiently; retry the frame."
            ),
            missing_refs=critical_missing,
            is_retryable=True,
        )

    body: dict[str, Any] = {
        "prompt": prompt_data["prompt"],
        "prompt_sheet_nodes_text": prompt_data.get("prompt_sheet_nodes_text", "") or "",
        "size": prompt_data.get("size", "landscape_16_9") or "landscape_16_9",
        "output_path": str(out_abs),
        "output_format": "png",
        "reference_images": resolved_refs,
        "frame_id": frame_id or None,
        "run_id": context.run_id or None,
        "phase": context.phase,
        "sensitive_context": frame_prompt_requires_sensitive_context(prompt_data),
    }
    seed = prompt_data.get("seed")
    if isinstance(seed, int):
        body["seed"] = seed

    timeout = httpx.Timeout(
        context.request_timeout_seconds,
        connect=context.connect_timeout_seconds,
    )
    url = f"{context.sidecar_url.rstrip('/')}/internal/generate-frame"

    try:
        resp = httpx.post(url, json=body, headers=usage_job_forward_headers(), timeout=timeout)
    except httpx.HTTPError as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        if context.emit_event:
            context.emit_event(
                "CHECKPOINT",
                {
                    "kind": "frame",
                    "id": frame_id,
                    "status": "failed",
                    "error_type": "HTTPError",
                    "duration_ms": duration_ms,
                },
            )
        raise FrameComposeError(
            error_type="HTTPError",
            frame_id=frame_id,
            detail=f"sidecar request failed: {exc}",
            is_retryable=True,
        ) from exc

    if resp.status_code == 502:
        duration_ms = int((time.monotonic() - started) * 1000)
        detail = _parse_error_envelope(resp)
        failure_type = str(detail.get("failure_type") or "MODEL_ERROR")
        if context.emit_event:
            context.emit_event(
                "CHECKPOINT",
                {
                    "kind": "frame",
                    "id": frame_id,
                    "status": "failed",
                    "error_type": failure_type,
                    "duration_ms": duration_ms,
                },
            )
        raise FrameComposeError(
            error_type=failure_type,
            frame_id=frame_id,
            detail=str(detail.get("error") or "model returned 502"),
            is_retryable=bool(detail.get("is_retryable", False)),
            rephrase_hints=list(detail.get("rephrase_hints") or []),
            prediction_id=str(detail.get("prediction_id") or ""),
        )

    if resp.status_code >= 400:
        duration_ms = int((time.monotonic() - started) * 1000)
        detail = _parse_error_envelope(resp)
        if context.emit_event:
            context.emit_event(
                "CHECKPOINT",
                {
                    "kind": "frame",
                    "id": frame_id,
                    "status": "failed",
                    "error_type": "HTTPError",
                    "duration_ms": duration_ms,
                },
            )
        raise FrameComposeError(
            error_type="HTTPError",
            frame_id=frame_id,
            detail=(
                f"sidecar returned {resp.status_code}: "
                f"{detail.get('error') or resp.text}"
            ),
            is_retryable=False,
        )

    try:
        data = resp.json() if resp.content else {}
    except Exception:  # noqa: BLE001
        data = {}
    if not isinstance(data, dict):
        data = {}

    duration_ms = int((time.monotonic() - started) * 1000)
    model_used = str(data.get("model") or "")
    response_seed = data.get("seed")
    if not isinstance(response_seed, int):
        response_seed = seed if isinstance(seed, int) else None

    if context.emit_event:
        try:
            rel = str(out_abs.relative_to(project_dir))
        except Exception:  # noqa: BLE001
            rel = out_abs.name
        context.emit_event(
            "CHECKPOINT",
            {
                "kind": "frame",
                "id": frame_id,
                "status": "succeeded",
                "path": rel,
                "model": model_used,
                "duration_ms": duration_ms,
            },
        )

    return FrameComposeResult(
        frame_id=frame_id,
        out_rel=out_rel,
        out_path=out_abs,
        reference_images_resolved=resolved_refs,
        reference_images_soft_missing=soft_missing,
        model_used=model_used,
        seed=response_seed,
        downshifted=bool(data.get("downshifted")),
        duration_ms=duration_ms,
    )


__all__ = [
    "FrameComposeContext",
    "FrameComposeError",
    "FrameComposeResult",
    "SENSITIVE_FRAME_TOKENS",
    "compose_frame",
    "frame_prompt_requires_sensitive_context",
]
