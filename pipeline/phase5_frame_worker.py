"""Phase 5 final-frame worker shim.

The worker used to fork `pipeline/agent/skills/sw_generate_frame` per
frame and parse markers out of its stdout. That skill is the agent's
CLI surface — it carries CLI-shaped defenses including a silent
`os.path.exists()` filter that drops graph-declared references not
present on local disk, which produced visible cast desync in the
final film (an entire Lin-only scene rendered as a generic male
because `cast_lin_reading.png` wasn't on the worker's disk at the
moment Phase 5 issued the request).

The deterministic alternative lives in `pipeline/frame_compose.py`:
honor the reference set the graph declared, hydrate misses on demand
from `morpheuswire_project_assets`, raise on contract violation. This
file is the thin worker-facing shim that wires the worker's
persistence client and event log into the library and translates the
result back into the dict shape `legacy_runner` already expects so the
orchestration above stays unchanged.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pipeline.frame_compose import (
    SENSITIVE_FRAME_TOKENS as _COMPOSE_SENSITIVE_TOKENS,
    FrameComposeContext,
    FrameComposeError,
    FrameComposeResult,
    compose_frame,
    frame_prompt_requires_sensitive_context as _compose_requires_sensitive,
)


# Re-export the sensitive-token list under the historical name so
# downstream imports (originally from pipeline.legacy_runner, now from
# pipeline.phases.phase_5_frames) keep working. The canonical set lives
# in `pipeline/frame_compose.py`.
SENSITIVE_FRAME_TOKENS = tuple(sorted(_COMPOSE_SENSITIVE_TOKENS))


@dataclass(frozen=True)
class FinalFrameWorkerContext:
    project_dir: Path
    skills_dir: Path
    env: dict[str, str]
    # `stream_subprocess` is no longer used on the happy path, but the
    # phase-5 driver in pipeline.phases.phase_5_frames constructs the
    # context once and threads it through every frame. Keep the field
    # for shape compatibility — a future cleanup can drop it once no
    # caller needs the skill subprocess.
    stream_subprocess: Callable[..., Any] | None = None
    python_executable: str | None = None
    # Optional persistence client (`AssetsPersistence`-shaped) the shim
    # uses to hydrate references on demand when the worker's bulk
    # hydrate missed an asset. When None, the shim still composes frames
    # but skips on-demand recovery — useful for tests that stub the
    # sidecar.
    persistence: Any | None = None
    # Event sink — receives `(event_type, fields)` tuples for ACTIVITY /
    # CHECKPOINT events the library emits. The phase-5 driver passes None
    # today; the worker process surfaces these to the UI through its
    # own marker stream when wired.
    emit_event: Callable[[str, dict[str, Any]], None] | None = None


def frame_prompt_requires_sensitive_context(prompt_data: dict[str, Any]) -> bool:
    """Match the library's sensitive-context heuristic."""
    return _compose_requires_sensitive(prompt_data)


def _make_ensure_asset_local(
    persistence: Any | None,
) -> Callable[[Path, str], Path | None]:
    """Build the on-demand hydrate callback the library invokes on a ref miss.

    The library asks: "the graph declared `cast/variants/cast_lin_reading.png`
    but it's not on disk locally — can you fetch it?" The answer comes from
    `persistence.mirror_remote_asset_to_cache`, which downloads the
    Supabase Storage object into the local mirror cache and returns its
    absolute path. If the persistence client wasn't wired (test stubs,
    standalone runs), this resolver returns None and the library raises
    a structured contract violation instead of silently dropping the ref.
    """

    if persistence is None:
        def _no_hydrate(project_dir: Path, rel_path: str) -> Path | None:
            return None
        return _no_hydrate

    def _hydrate(project_dir: Path, rel_path: str) -> Path | None:
        try:
            return asyncio.run(
                persistence.mirror_remote_asset_to_cache(project_dir, rel_path)
            )
        except FileNotFoundError:
            # Asset row genuinely doesn't exist — graph references
            # something never produced. Surface this distinctly from
            # transient hydrate failures so the library can fail loud.
            return None
        except Exception:  # noqa: BLE001
            # Transient hydrate failures (network, 5xx, asyncio
            # contention) are surfaced as "ref couldn't be made local
            # right now" — the library decides whether that's critical
            # based on the ref category. Do not swallow into a silent
            # "skip the ref" path.
            return None

    return _hydrate


def _failure_blob(exc: FrameComposeError) -> tuple[str, str]:
    """Render a structured failure into the legacy stdout/stderr pair.

    legacy_runner.py logs the tail of these strings when a frame fails
    so operators can diagnose from Railway logs. Match the format the
    old subprocess produced so existing dashboards / grep patterns
    keep working.
    """
    lines = [
        "FAILED: Frame generation failed",
        f"  failure_type: {exc.error_type}",
        f"  frame_id: {exc.frame_id}",
        f"  detail: {exc.detail}",
        f"  is_retryable: {exc.is_retryable}",
    ]
    if exc.missing_refs:
        lines.append(f"  missing_refs: {','.join(exc.missing_refs)}")
    if exc.rephrase_hints:
        lines.append("  rephrase_hints:")
        for hint in exc.rephrase_hints:
            lines.append(f"    - {hint}")
    if exc.prediction_id:
        lines.append(f"  prediction_id: {exc.prediction_id}")
    return "\n".join(lines), ""


def _is_upstream_transient(exc: FrameComposeError) -> bool:
    """Match the prior retry trigger: one retry on UPSTREAM_TRANSIENT."""
    if not exc.is_retryable:
        return False
    return exc.error_type in {"UPSTREAM_TRANSIENT", "HTTPError"}


def run_final_frame_worker(
    frame_id: str,
    prompt_data: dict[str, Any],
    out_rel: str,
    context: FinalFrameWorkerContext,
) -> dict[str, Any]:
    """Generate one final frame and return structured result data.

    The return dict matches the prior subprocess-based shape so
    `legacy_runner._handle_worker_completion` doesn't change:

      * ``returncode == 0`` on success
      * ``returncode != 0`` on failure, with stderr/stdout populated
        for the legacy log-tail diagnostic
      * ``reference_images`` carries the paths that were actually
        bound at generation time (resolved, post-hydrate)
    """
    project_dir = context.project_dir
    out_path = project_dir / out_rel

    sidecar_url = (
        context.env.get("SW_SERVER_URL")
        or os.environ.get("SW_SERVER_URL")
        or "http://localhost:8000"
    )
    run_id = (
        context.env.get("MORPHEUSWIRE_RUN_ID")
        or context.env.get("MORPHEUSWIRE_RUN_ID")
        or os.environ.get("MORPHEUSWIRE_RUN_ID", "")
        or os.environ.get("MORPHEUSWIRE_RUN_ID", "")
    )
    phase = (
        context.env.get("MORPHEUSWIRE_PHASE")
        or context.env.get("MORPHEUSWIRE_PHASE")
        or os.environ.get("MORPHEUSWIRE_PHASE", "")
        or os.environ.get("MORPHEUSWIRE_PHASE", "")
    )

    compose_ctx = FrameComposeContext(
        project_dir=project_dir,
        sidecar_url=sidecar_url,
        run_id=run_id,
        phase=phase,
        ensure_asset_local=_make_ensure_asset_local(context.persistence),
        emit_event=context.emit_event,
    )

    declared_refs = list(prompt_data.get("reference_images") or [])

    def _run_once() -> tuple[FrameComposeResult | None, FrameComposeError | None]:
        try:
            res = compose_frame(
                frame_id=frame_id,
                prompt_data=prompt_data,
                out_rel=out_rel,
                context=compose_ctx,
            )
            return res, None
        except FrameComposeError as exc:
            return None, exc

    result, error = _run_once()

    if error is not None and _is_upstream_transient(error):
        # One retry — preserves the legacy behavior where the worker
        # got a second crack at a transient upstream failure (5xx on
        # Replicate, sidecar coldstart, etc.).
        result, error = _run_once()

    if result is not None:
        return {
            "frame_id": frame_id,
            "out_rel": result.out_rel,
            "out_path": result.out_path,
            "reference_images": result.reference_images_resolved,
            "reference_images_soft_missing": result.reference_images_soft_missing,
            "model_used": result.model_used,
            "duration_ms": result.duration_ms,
            "returncode": 0,
            "stdout": "",
            "stderr": "",
        }

    assert error is not None
    stdout_text, stderr_text = _failure_blob(error)
    return {
        "frame_id": frame_id,
        "out_rel": out_rel,
        "out_path": out_path,
        "reference_images": declared_refs,
        "reference_images_soft_missing": [],
        "model_used": "",
        "duration_ms": 0,
        "returncode": 1,
        "stdout": stdout_text,
        "stderr": stderr_text,
    }


__all__ = [
    "SENSITIVE_FRAME_TOKENS",
    "FinalFrameWorkerContext",
    "frame_prompt_requires_sensitive_context",
    "run_final_frame_worker",
]
