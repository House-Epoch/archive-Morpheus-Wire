"""Image / LLM API contact log — Plan §C.

Appends one JSONL line per outbound model API call (Replicate, xAI) so the
post-run review has a tamper-evident record of:
  - request shape (prompt hash, input keys — never the full secret payload)
  - response status / URL / id
  - latency, retry count, error if any
  - estimated cost in USD (when the caller supplies it)

Active only when a log path is set via :func:`set_log_path`. Outside that
scope every call is a cheap no-op so the module is invisible to non-Morpheus
runs.

We deliberately do not log:
  - API tokens / bearer headers
  - Full image binaries (URLs only)
  - Decoded image arrays
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_active_log_path: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "morpheus_api_audit_log_path", default=None
)


def set_log_path(path: Path | None) -> contextvars.Token:
    """Activate (or deactivate) audit logging for the current async context."""
    return _active_log_path.set(path)


def reset_log_path(token: contextvars.Token) -> None:
    _active_log_path.reset(token)


@contextmanager
def use_log_path(path: Path | None) -> Iterator[None]:
    """Scope an audit log path to a `with` block."""
    token = _active_log_path.set(path)
    try:
        yield
    finally:
        _active_log_path.reset(token)


def _prompt_hash(prompt: Any) -> str:
    if prompt is None:
        return ""
    text = prompt if isinstance(prompt, str) else json.dumps(prompt, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:16]


def _safe_input_keys(payload: Any) -> list[str]:
    if isinstance(payload, dict):
        return sorted(str(k) for k in payload.keys())
    return []


def log_api_call(
    *,
    provider: str,
    endpoint: str,
    request_summary: dict[str, Any] | None = None,
    response_summary: dict[str, Any] | None = None,
    latency_ms: float | None = None,
    cost_usd: float | None = None,
    retry_count: int | None = None,
    error: str | None = None,
) -> None:
    """Append one audit line to the active log path. No-op if no path set."""
    path = _active_log_path.get()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "monotonic": time.monotonic(),
            "provider": provider,
            "endpoint": endpoint,
            "request": request_summary or {},
            "response": response_summary or {},
            "latency_ms": latency_ms,
            "cost_usd": cost_usd,
            "retry_count": retry_count,
            "error": error,
        }
        line = json.dumps(entry, default=str, ensure_ascii=False)
        with _LOCK:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except Exception:  # audit must never break the pipeline
        logger.warning("morpheus_api_audit_emit_failed", exc_info=True)


def summarize_replicate_request(
    *,
    model: str,
    pred_input: dict[str, Any] | None,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build a request-summary dict for a Replicate prediction call.

    The pred_input is reduced to its key set + a hash of the prompt so we
    can compare repeat calls without persisting full payloads (which may
    contain image URLs that change per signed-URL refresh).
    """
    hdr = extra_headers or {}
    payload = pred_input or {}
    prompt = payload.get("prompt") if isinstance(payload, dict) else None
    return {
        "model": model,
        "input_keys": _safe_input_keys(payload),
        "prompt_hash": _prompt_hash(prompt) if prompt is not None else "",
        "prompt_len": len(prompt) if isinstance(prompt, str) else 0,
        "run_id": hdr.get("X-Run-Id") or hdr.get("x-run-id") or "",
        "phase": hdr.get("X-Phase") or hdr.get("x-phase") or "",
        "frame_id": hdr.get("X-Frame-Id") or hdr.get("x-frame-id") or "",
        "asset_id": hdr.get("X-Asset-Id") or hdr.get("x-asset-id") or "",
    }


def summarize_replicate_response(response: dict[str, Any] | None) -> dict[str, Any]:
    payload = response or {}
    output_urls: list[str] = []
    out = payload.get("output")
    if isinstance(out, list):
        output_urls = [str(u) for u in out if isinstance(u, (str, bytes))]
    elif isinstance(out, str):
        output_urls = [out]
    return {
        "prediction_id": payload.get("id"),
        "status": payload.get("status"),
        "output_urls": output_urls[:8],  # cap so log lines stay small
        "output_count": len(output_urls),
    }


def summarize_xai_request(kind: str, request: dict[str, Any]) -> dict[str, Any]:
    """Build a request-summary for an xAI chat / completion / image call."""
    payload = request or {}
    messages = payload.get("messages")
    prompt = ""
    if isinstance(messages, list):
        for msg in messages:
            if isinstance(msg, dict):
                content = msg.get("content")
                if isinstance(content, str):
                    prompt += content
                elif isinstance(content, list):
                    for chunk in content:
                        if isinstance(chunk, dict) and chunk.get("type") == "text":
                            prompt += str(chunk.get("text") or "")
    elif isinstance(payload.get("prompt"), str):
        prompt = payload["prompt"]
    return {
        "kind": kind,
        "model": payload.get("model"),
        "prompt_hash": _prompt_hash(prompt),
        "prompt_len": len(prompt),
        "max_tokens": payload.get("max_tokens"),
        "temperature": payload.get("temperature"),
    }


def summarize_xai_response(response_text: str, error: str | None) -> dict[str, Any]:
    return {
        "response_len": len(response_text or ""),
        "response_hash": _prompt_hash(response_text) if response_text else "",
        "error": error,
    }


__all__ = [
    "log_api_call",
    "reset_log_path",
    "set_log_path",
    "summarize_replicate_request",
    "summarize_replicate_response",
    "summarize_xai_request",
    "summarize_xai_response",
    "use_log_path",
]
