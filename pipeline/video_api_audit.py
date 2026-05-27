"""Mechanical audit logging for outbound video API inputs."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


VIDEO_API_INPUT_AUDIT_ENV = "MORPHEUSWIRE_VIDEO_API_INPUT_AUDIT"
VIDEO_API_INPUT_AUDIT_DIR_ENV = "MORPHEUSWIRE_VIDEO_API_INPUT_AUDIT_DIR"
VIDEO_API_INPUT_AUDIT_MAX_STRING_ENV = "MORPHEUSWIRE_VIDEO_API_INPUT_AUDIT_MAX_STRING_CHARS"
VIDEO_GENERATION_STEP_AUDIT_ENV = "MORPHEUSWIRE_VIDEO_GENERATION_STEP_AUDIT"
VIDEO_GENERATION_STEP_AUDIT_DIR_ENV = "MORPHEUSWIRE_VIDEO_GENERATION_STEP_AUDIT_DIR"


def video_api_input_audit_enabled() -> bool:
    value = os.getenv(VIDEO_API_INPUT_AUDIT_ENV, "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def video_generation_step_audit_enabled() -> bool:
    value = os.getenv(VIDEO_GENERATION_STEP_AUDIT_ENV, "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _max_string_chars() -> int:
    try:
        return max(1000, int(os.getenv(VIDEO_API_INPUT_AUDIT_MAX_STRING_ENV, "200000")))
    except (TypeError, ValueError):
        return 200000


def _safe_name(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value or "").strip())
    slug = slug.strip("._-")
    return slug[:90] or "unknown"


def _sanitize_string(value: str) -> Any:
    text = str(value)
    data_uri_match = re.match(r"^data:([^;,]+)?(;[^,]*)?,(.*)$", text, flags=re.S)
    if data_uri_match:
        payload = data_uri_match.group(3) or ""
        return {
            "kind": "data_uri",
            "mime_type": data_uri_match.group(1) or "",
            "header": text[: min(text.find(",") + 1, 160)] if "," in text else text[:160],
            "char_count": len(text),
            "payload_char_count": len(payload),
            "sha256": hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest(),
        }
    max_chars = _max_string_chars()
    if len(text) <= max_chars:
        return text
    return {
        "kind": "large_string",
        "char_count": len(text),
        "sha256": hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest(),
        "head": text[:max_chars],
        "truncated_chars": len(text) - max_chars,
    }


def sanitize_for_video_api_audit(value: Any) -> Any:
    """Return JSON-safe API input data without secrets or binary/base64 dumps."""
    if isinstance(value, str):
        return _sanitize_string(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for raw_key, raw_value in value.items():
            key = str(raw_key)
            if key.lower() in {"authorization", "api_key", "api-key", "token", "secret"}:
                sanitized[key] = "<redacted>"
            else:
                sanitized[key] = sanitize_for_video_api_audit(raw_value)
        return sanitized
    if isinstance(value, (list, tuple, set)):
        return [sanitize_for_video_api_audit(item) for item in value]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _sanitize_string(str(value))


def request_model_to_dict(req: Any) -> dict[str, Any]:
    """Return a best-effort dict from a Pydantic v1/v2 request object."""
    if req is None:
        return {}
    model_dump = getattr(req, "model_dump", None)
    if callable(model_dump):
        return dict(model_dump())
    dict_method = getattr(req, "dict", None)
    if callable(dict_method):
        return dict(dict_method())
    if isinstance(req, dict):
        return dict(req)
    raw = getattr(req, "__dict__", None)
    if isinstance(raw, dict):
        return dict(raw)
    return {"value": str(req)}


def file_metadata(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {"path": ""}
    file_path = Path(path)
    info: dict[str, Any] = {
        "path": str(file_path),
        "exists": file_path.exists(),
        "suffix": file_path.suffix,
        "mime_type": mimetypes.guess_type(str(file_path))[0] or "",
    }
    if file_path.exists():
        try:
            stat = file_path.stat()
            info.update(
                {
                    "size_bytes": stat.st_size,
                    "mtime_ns": stat.st_mtime_ns,
                }
            )
        except OSError as exc:
            info["stat_error"] = f"{type(exc).__name__}: {exc}"
    return info


def write_video_api_input_audit(
    project_dir: Path,
    *,
    event: str,
    payload: dict[str, Any],
    run_id: str = "",
    phase: str = "",
    frame_id: str = "",
    model: str = "",
    prediction_id: str = "",
) -> Path | None:
    """Write a JSONL row and a pretty JSON artifact for video API debugging."""
    if not video_api_input_audit_enabled():
        return None

    override_dir = os.getenv(VIDEO_API_INPUT_AUDIT_DIR_ENV, "").strip()
    audit_dir = Path(override_dir) if override_dir else Path(project_dir) / "logs" / "video_api_inputs"
    try:
        audit_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now(timezone.utc).isoformat()
        safe_event = _safe_name(event)
        safe_frame = _safe_name(frame_id or "no_frame")
        unique = uuid.uuid4().hex[:10]
        detail_path = audit_dir / f"{timestamp.replace(':', '').replace('+', 'Z')}_{safe_frame}_{safe_event}_{unique}.json"
        jsonl_path = audit_dir / "video_api_inputs.jsonl"

        entry = {
            "timestamp_utc": timestamp,
            "event": event,
            "run_id": run_id,
            "phase": phase,
            "frame_id": frame_id,
            "model": model,
            "prediction_id": prediction_id,
            "detail_path": str(detail_path),
            "payload": sanitize_for_video_api_audit(payload),
        }

        detail_path.write_text(json.dumps(entry, indent=2, ensure_ascii=False), encoding="utf-8")
        with jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return detail_path
    except Exception:
        return None


def write_video_generation_step_audit(
    project_dir: Path,
    *,
    event: str,
    payload: dict[str, Any],
    run_id: str = "",
    phase: str = "phase_6",
    frame_id: str = "",
    step_index: int | None = None,
) -> Path | None:
    """Write a JSONL row and detail artifact for Phase 6 video workflow steps."""
    if not video_generation_step_audit_enabled():
        return None

    override_dir = os.getenv(VIDEO_GENERATION_STEP_AUDIT_DIR_ENV, "").strip()
    audit_dir = Path(override_dir) if override_dir else Path(project_dir) / "logs" / "video_generation_steps"
    try:
        audit_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now(timezone.utc).isoformat()
        safe_event = _safe_name(event)
        safe_frame = _safe_name(frame_id or "no_frame")
        unique = uuid.uuid4().hex[:10]
        detail_path = audit_dir / f"{timestamp.replace(':', '').replace('+', 'Z')}_{safe_frame}_{safe_event}_{unique}.json"
        jsonl_path = audit_dir / "video_generation_steps.jsonl"

        entry = {
            "timestamp_utc": timestamp,
            "event": event,
            "run_id": run_id,
            "phase": phase,
            "frame_id": frame_id,
            "step_index": step_index,
            "detail_path": str(detail_path),
            "payload": sanitize_for_video_api_audit(payload),
        }

        detail_path.write_text(json.dumps(entry, indent=2, ensure_ascii=False), encoding="utf-8")
        with jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return detail_path
    except Exception:
        return None
