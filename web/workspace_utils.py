from __future__ import annotations

import re
from typing import Any


def _safe_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        try:
            return int(float(str(value).strip()))
        except Exception:
            return fallback


def _safe_float(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return fallback


def _graph_registry(graph: dict[str, Any], registry_name: str) -> dict[str, dict[str, Any]]:
    registry = graph.get(registry_name) or {}
    if not isinstance(registry, dict):
        return {}
    return {str(key): value for key, value in registry.items() if isinstance(value, dict)}


def _sentence_limited_summary(*parts: Any) -> str:
    fragments: list[str] = []
    for part in parts:
        text = str(part or "").strip()
        if text:
            fragments.append(text)
    if not fragments:
        return ""
    summary = " ".join(fragments)
    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+", summary) if item.strip()]
    if not sentences:
        sentences = [summary]
    return " ".join(sentences[:2]).strip()
