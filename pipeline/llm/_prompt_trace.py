"""JSONL trace of xAI + Replicate prompts for E2E debrief PDFs.

Gated by `MORPHEUSWIRE_PROMPT_TRACE_DIR`. When unset, every call is a no-op
and the trace module is invisible. When set, every chat / prediction call
appends one JSON line so an E2E run can be rendered to PDF afterwards.
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import threading
import time
import traceback
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_TRACE_DIR_ENV = "MORPHEUSWIRE_PROMPT_TRACE_DIR"


def _trace_path() -> Path | None:
    raw = os.getenv(_TRACE_DIR_ENV, "").strip()
    if not raw:
        return None
    root = Path(raw)
    root.mkdir(parents=True, exist_ok=True)
    return root / "prompts.jsonl"


def _caller_phase() -> str:
    """Walk the stack and return the most specific phase / handler module name.

    Phase modules take priority over generic infra (handlers/base.py) because
    the phase tag is what the PDF groups by. Specific handlers (frame.py,
    video_clip.py, cast_image.py) take priority over base.py within /handlers/.
    """
    frames = list(reversed(traceback.extract_stack()))
    # Pass 1: phase module wins.
    for frame in frames:
        name = Path(frame.filename).name
        if name.startswith("phase") and name.endswith(".py"):
            return name[:-3]
    # Pass 2: specific handler beats handlers/base.py.
    for frame in frames:
        if "/handlers/" not in frame.filename:
            continue
        name = Path(frame.filename).name
        if name in ("base.py", "__init__.py", "_placeholders.py", "models.py"):
            continue
        if name.endswith(".py"):
            return f"handler:{name[:-3]}"
    # Pass 3: any handler.
    for frame in frames:
        if "/handlers/" in frame.filename:
            name = Path(frame.filename).name
            if name.endswith(".py"):
                return f"handler:{name[:-3]}"
    return "unknown"


def _truncate(value: Any, *, max_chars: int = 20_000) -> Any:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    if len(text) <= max_chars:
        return value if isinstance(value, str) else value
    head = text[:max_chars]
    return head + f"…<truncated {len(text) - max_chars} chars>"


def _extract_text(response: Any) -> str:
    """Best-effort text extraction from an OpenAI SDK response."""
    text = getattr(response, "output_text", None)
    if isinstance(text, str) and text:
        return text
    choices = getattr(response, "choices", None) or []
    if choices:
        msg = getattr(choices[0], "message", None)
        content = getattr(msg, "content", None) if msg is not None else None
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            if parts:
                return "".join(parts)
    return ""


def install_xai_trace(client: Any, *, is_async: bool) -> None:
    """Wrap OpenAI SDK methods on `client` to write trace entries.

    Idempotent: a second call on the same client is a no-op. Wrapping happens
    even when `MORPHEUSWIRE_PROMPT_TRACE_DIR` is unset — the trace functions
    early-return in that case, so the runtime cost is one extra function
    call per request.
    """
    chat = getattr(client, "chat", None)
    completions = getattr(chat, "completions", None) if chat is not None else None
    if completions is not None and not getattr(completions, "_mw_trace_installed", False):
        completions.create = _wrap_create(completions.create, kind="xai.chat", is_async=is_async)
        completions._mw_trace_installed = True

    responses = getattr(client, "responses", None)
    if responses is not None and not getattr(responses, "_mw_trace_installed", False):
        responses.create = _wrap_create(responses.create, kind="xai.responses", is_async=is_async)
        responses._mw_trace_installed = True


def _wrap_create(orig: Any, *, kind: str, is_async: bool) -> Any:
    if is_async:
        @functools.wraps(orig)
        async def wrapper(**kwargs: Any) -> Any:
            return await _trace_async(orig, kwargs, kind)
        return wrapper

    @functools.wraps(orig)
    def wrapper(**kwargs: Any) -> Any:
        return _trace_sync(orig, kwargs, kind)
    return wrapper


async def _trace_async(orig: Any, kwargs: dict[str, Any], kind: str) -> Any:
    try:
        response = await orig(**kwargs)
    except Exception as exc:
        _record_xai_event(kind, kwargs, response_text="", error=f"{type(exc).__name__}: {exc}")
        raise
    _record_xai_event(kind, kwargs, response_text=_extract_text(response))
    return response


def _trace_sync(orig: Any, kwargs: dict[str, Any], kind: str) -> Any:
    try:
        response = orig(**kwargs)
    except Exception as exc:
        _record_xai_event(kind, kwargs, response_text="", error=f"{type(exc).__name__}: {exc}")
        raise
    _record_xai_event(kind, kwargs, response_text=_extract_text(response))
    return response


def _record_xai_event(kind: str, request: dict[str, Any], *, response_text: str, error: str | None = None) -> None:
    # Plan §C — emit a structured audit entry independent of the legacy
    # trace dir env gate.
    try:
        from core import api_audit
        api_audit.log_api_call(
            provider="xai",
            endpoint=kind,
            request_summary=api_audit.summarize_xai_request(kind, request),
            response_summary=api_audit.summarize_xai_response(response_text, error),
            error=error,
        )
    except Exception:
        pass

    path = _trace_path()
    if path is None:
        return
    messages = request.get("messages") or request.get("input") or []
    if not isinstance(messages, list):
        messages = [{"role": "user", "content": str(messages)}]
    entry = {
        "ts": time.time(),
        "kind": kind,
        "caller": _caller_phase(),
        "model": str(request.get("model", "")),
        "cache_key": (
            (request.get("extra_headers") or {}).get("x-grok-conv-id")
            or request.get("prompt_cache_key")
            or ""
        ),
        "system": next(
            (m.get("content", "") for m in messages if isinstance(m, dict) and m.get("role") == "system"),
            "",
        ),
        "messages": [
            {
                "role": m.get("role") if isinstance(m, dict) else "user",
                "content": _truncate(m.get("content", "") if isinstance(m, dict) else m),
            }
            for m in messages
        ],
        "response_format": request.get("response_format"),
        "temperature": request.get("temperature"),
        "max_tokens": request.get("max_tokens"),
        "response_text": _truncate(response_text or ""),
        "error": error,
    }
    line = json.dumps(entry, default=str)
    with _LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def record_replicate_call(
    *,
    model: str,
    pred_input: dict[str, Any],
    response: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
    error: str | None = None,
) -> None:
    # Plan §C — write a structured audit line independent of the legacy
    # MORPHEUSWIRE_PROMPT_TRACE_DIR-gated trace. Cost/latency/URLs only,
    # no raw image binaries or secrets.
    try:
        from core import api_audit
        api_audit.log_api_call(
            provider="replicate",
            endpoint="predictions.create",
            request_summary=api_audit.summarize_replicate_request(
                model=model, pred_input=pred_input, extra_headers=extra_headers
            ),
            response_summary=api_audit.summarize_replicate_response(response),
            error=error,
        )
    except Exception:
        pass

    path = _trace_path()
    if path is None:
        return
    hdr = extra_headers or {}
    entry = {
        "ts": time.time(),
        "kind": "replicate.predict",
        "caller": _caller_phase(),
        "model": model,
        "run_id": hdr.get("X-Run-Id") or hdr.get("x-run-id") or "",
        "phase": hdr.get("X-Phase") or hdr.get("x-phase") or "",
        "frame_id": hdr.get("X-Frame-Id") or hdr.get("x-frame-id") or "",
        "asset_id": hdr.get("X-Asset-Id") or hdr.get("x-asset-id") or "",
        "input": {k: _truncate(v) for k, v in pred_input.items()},
        "prediction_id": (response or {}).get("id"),
        "status": (response or {}).get("status"),
        "error": error,
    }
    line = json.dumps(entry, default=str)
    with _LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
