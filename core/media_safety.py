"""Helpers for detecting safety-flagged media generation payloads."""

from __future__ import annotations

from typing import Any


_FALSEY_FLAG_TEXT = {
    "",
    "0",
    "false",
    "none",
    "null",
    "safe",
    "pass",
    "passed",
    "allow",
    "allowed",
    "clean",
    "not_flagged",
    "not flagged",
    "not blocked",
}

_SAFETY_TEXT_MARKERS = (
    "nsfw",
    "safety filter",
    "safety_filter",
    "flagged as sensitive",
    "sensitive content",
    "content blocked",
    "content policy",
    "image_safety",
    "blocked by safety",
)

_IGNORED_KEYS = {
    "input",
    "prompt",
    "negativeprompt",
    "negative_prompt",
    "imageinput",
    "image_input",
    "referenceimages",
    "reference_images",
    "safetyfilterlevel",
    "safety_filter_level",
    "disablesafetychecker",
    "disable_safety_checker",
}


def _compact_key(key: str) -> str:
    return key.replace("-", "").replace("_", "").lower()


def _string_signals_safety(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in _FALSEY_FLAG_TEXT:
        return False
    return any(marker in normalized for marker in _SAFETY_TEXT_MARKERS)


def _is_truthy_flag_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _FALSEY_FLAG_TEXT:
            return False
        return True
    if isinstance(value, list):
        return any(_is_truthy_flag_value(item) for item in value)
    if isinstance(value, dict):
        return any(_is_truthy_flag_value(item) for item in value.values())
    return bool(value)


def _is_safety_context_key(key: str) -> bool:
    compact = _compact_key(key)
    if compact in _IGNORED_KEYS:
        return False
    return (
        "nsfw" in compact
        or "moderation" in compact
        or "safety" in compact
        or "blockreason" in compact
        or compact in {"flagged", "blocked", "unsafe"}
    )


def _key_value_is_safety_flag(key: str, value: Any) -> bool:
    compact = _compact_key(key)
    if compact in _IGNORED_KEYS:
        return False

    if "nsfw" in compact or compact in {"flagged", "blocked", "unsafe"}:
        return _is_truthy_flag_value(value)
    if "blockreason" in compact:
        return _is_truthy_flag_value(value)
    if "moderation" in compact or "safety" in compact:
        if isinstance(value, str):
            return _string_signals_safety(value) or _is_truthy_flag_value(value)
        return _contains_safety_flag(value, safety_context=True)
    if compact in {"error", "message", "reason", "description", "logs", "failuretype"}:
        return isinstance(value, str) and _string_signals_safety(value)

    return False


def _contains_safety_flag(value: Any, *, safety_context: bool = False) -> bool:
    if isinstance(value, dict):
        for raw_key, item in value.items():
            key = str(raw_key)
            if _compact_key(key) in _IGNORED_KEYS:
                continue
            if _key_value_is_safety_flag(key, item):
                return True
            if _contains_safety_flag(item, safety_context=safety_context or _is_safety_context_key(key)):
                return True
        return False

    if isinstance(value, list):
        return any(_contains_safety_flag(item, safety_context=safety_context) for item in value)

    if isinstance(value, str):
        return _string_signals_safety(value) if safety_context else False

    return _is_truthy_flag_value(value) if safety_context else False


def prediction_has_safety_flag(prediction: dict[str, Any]) -> bool:
    """Return True when a media model payload says the output was safety-blocked.

    The detector intentionally ignores the request ``input`` section, because
    accepted request parameters such as ``safety_filter_level`` are not output
    moderation signals.
    """
    if not isinstance(prediction, dict):
        return False
    return _contains_safety_flag(prediction)


def safety_flag_error(prediction: dict[str, Any] | None = None) -> dict[str, Any]:
    """Structured error used when a model returns a safety-flagged output."""
    prediction = prediction or {}
    return {
        "error": "Generated image was flagged by the upstream safety filter",
        "failure_type": "SAFETY_FILTER",
        "is_retryable": True,
        "prediction_id": str(prediction.get("id") or ""),
        "model": str(prediction.get("model") or ""),
    }
