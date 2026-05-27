from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.morpheuswire_contracts import derive_output_size_from_frame_budget, normalize_frame_budget


def read_onboarding_config(base: Path) -> dict[str, Any]:
    config_path = base / "source_files" / "onboarding_config.json"
    if not config_path.exists():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def compact_identifier_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def posture_from_pose_name(pose_name: str) -> str | None:
    if not pose_name:
        return None
    prefix = pose_name.split("_", 1)[0].lower()
    mapping = {
        "standing": "standing",
        "sitting": "sitting",
        "crouching": "crouching",
        "kneeling": "kneeling",
        "lying": "lying",
        "walking": "walking",
        "running": "running",
        "leaning": "leaning",
        "hunched": "hunched",
    }
    return mapping.get(prefix)


def project_output_size(base: Path, manifest: dict[str, Any] | None = None) -> str:
    config = read_onboarding_config(base)
    frame_budget = (
        config.get("frameBudget")
        or config.get("frame_budget")
        or (manifest or {}).get("frameBudget")
        or (manifest or {}).get("frame_budget")
    )
    if frame_budget not in (None, "", []):
        return derive_output_size_from_frame_budget(frame_budget)
    return "auto"


def project_frame_budget(base: Path, manifest: dict[str, Any] | None = None) -> int | None:
    config = read_onboarding_config(base)
    raw = (
        config.get("frameBudget")
        or config.get("frame_budget")
        or (manifest or {}).get("frameBudget")
        or (manifest or {}).get("frame_budget")
    )
    if raw in (None, "", []):
        return None
    try:
        return normalize_frame_budget(raw)
    except ValueError:
        return None


def count_protagonists(manifest: dict[str, Any], base: Path) -> int:
    cast_entries = manifest.get("cast") or []
    manifest_count = sum(
        1
        for entry in cast_entries
        if isinstance(entry, dict) and str(entry.get("role", "")).strip().lower() == "protagonist"
    )
    if manifest_count:
        return manifest_count

    cast_dir = base / "cast"
    protagonist_count = 0
    for cast_file in cast_dir.glob("*.json"):
        try:
            cast_data = json.loads(cast_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if str(cast_data.get("role", "")).strip().lower() == "protagonist":
            protagonist_count += 1
    return protagonist_count


def resolve_regen_image_size(
    prompt_data: dict[str, Any],
    *,
    prompt_file: Path,
    warn: Callable[[str], None] | None = None,
) -> str:
    size = str(prompt_data.get("size", "")).strip()
    legacy_size = str(prompt_data.get("image_size", "")).strip()

    if size and legacy_size and size != legacy_size:
        raise ValueError(
            f"{prompt_file.name} defines conflicting size keys: size={size!r}, image_size={legacy_size!r}"
        )
    if size:
        return size
    if legacy_size:
        if warn is not None:
            warn(f"  {prompt_file.name}: using legacy prompt key 'image_size' ({legacy_size})")
        return legacy_size
    raise ValueError(f"{prompt_file.name} is missing both 'size' and legacy 'image_size'")


def refine_status_kind(refined_by: str) -> str:
    value = (refined_by or "").strip().lower()
    if value in {"grok-vision", "rep-video"}:
        return "refined"
    if value.startswith("skipped:"):
        return "skipped"
    if value.startswith("failed:"):
        return "failed"
    return "unknown"
