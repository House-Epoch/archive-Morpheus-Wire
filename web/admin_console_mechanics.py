"""Mechanical project breakdowns for Admin Console cost reporting."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.project_paths import default_projects_root

TEXT_SOURCE_EXTENSIONS = {
    ".csv",
    ".fdx",
    ".fountain",
    ".json",
    ".md",
    ".srt",
    ".txt",
    ".vtt",
    ".xml",
    ".yaml",
    ".yml",
}
IMAGE_EXTENSIONS = {".avif", ".jpeg", ".jpg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mov", ".mp4", ".webm"}
SYSTEM_SOURCE_NAMES = {"context_review.md", "onboarding_config.json", "scene_map.json"}
MAX_TEXT_READ_BYTES = 5_000_000


def provider_cost_bucket(provider: str) -> str:
    normalized = provider.lower()
    if "replicate" in normalized:
        return "replicate"
    if "xai" in normalized or "grok" in normalized:
        return "xai"
    if "eleven" in normalized:
        return "elevenlabs"
    if "openai" in normalized:
        return "openai"
    if "google" in normalized or "gemini" in normalized:
        return "google"
    return "other"


def resolve_local_project_dir(
    project: dict[str, Any],
    *,
    projects_root: Path | None = None,
) -> Path | None:
    """Resolve a project directory across current and legacy layouts."""
    root = (projects_root or default_projects_root()).expanduser()
    project_id = str(project.get("id") or project.get("project_id") or "").strip()
    if not project_id:
        return None

    candidates: list[Path] = []
    owner_user_id = str(project.get("owner_user_id") or "").strip()
    if owner_user_id:
        candidates.append(root / owner_user_id / project_id)
    candidates.append(root / project_id)

    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.exists() and resolved.is_dir():
            return resolved

    if not root.exists():
        return None
    try:
        resolved_root = root.resolve()
        for owner_dir in resolved_root.iterdir():
            if not owner_dir.is_dir() or owner_dir.name == "_template":
                continue
            candidate = (owner_dir / project_id).resolve()
            if not str(candidate).startswith(str(owner_dir.resolve())):
                continue
            if candidate.exists() and candidate.is_dir():
                return candidate
    except OSError:
        return None
    return None


def collect_project_mechanics(project_dir: Path | None) -> dict[str, Any]:
    """Collect local, file-system derived project metrics without side effects."""
    metrics: dict[str, Any] = {
        "local_project_available": False,
        "onboarding_bytes": 0,
        "onboarding_config_chars": 0,
        "onboarding_text_chars": 0,
        "source_file_count": 0,
        "source_text_bytes": 0,
        "source_text_chars": 0,
        "source_binary_bytes": 0,
        "creative_output_bytes": 0,
        "manifest_bytes": 0,
        "graph_bytes": 0,
        "manifest_frame_count": 0,
        "graph_frame_count": 0,
        "frame_prompt_packet_count": 0,
        "graph_node_count": 0,
        "cast_count": 0,
        "location_count": 0,
        "prop_count": 0,
        "reference_asset_count": 0,
        "composed_frame_count": 0,
        "video_asset_count": 0,
        "total_input_text_bytes": 0,
        "total_input_text_chars": 0,
        "estimated_input_tokens": 0,
    }
    if project_dir is None or not project_dir.exists():
        return metrics

    metrics["local_project_available"] = True
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding = _read_json(onboarding_path)
    if onboarding_path.exists():
        metrics["onboarding_bytes"] = _size(onboarding_path)
        onboarding_text = _read_text(onboarding_path)
        metrics["onboarding_config_chars"] = len(onboarding_text)
        metrics["onboarding_text_chars"] = _count_json_string_chars(onboarding)

    source_metrics = _collect_source_metrics(project_dir / "source_files")
    metrics.update(source_metrics)

    creative_path = project_dir / "creative_output" / "creative_output.md"
    metrics["creative_output_bytes"] = _size(creative_path)

    manifest_path = project_dir / "project_manifest.json"
    manifest = _read_json(manifest_path)
    metrics["manifest_bytes"] = _size(manifest_path)
    frames = manifest.get("frames") if isinstance(manifest, dict) else None
    if isinstance(frames, list):
        metrics["manifest_frame_count"] = len(frames)

    _collect_story_atom_graph_metrics(project_dir, metrics)

    metrics["reference_asset_count"] = _count_files(
        project_dir,
        ("cast", "locations", "props", "references", "reference_pack", "reference_assets"),
        IMAGE_EXTENSIONS,
    )
    metrics["composed_frame_count"] = _count_files(project_dir, ("frames/composed",), IMAGE_EXTENSIONS)
    metrics["video_asset_count"] = _count_files(project_dir, ("videos", "frames/videos", "video"), VIDEO_EXTENSIONS)

    metrics["total_input_text_bytes"] = int(metrics["onboarding_bytes"]) + int(metrics["source_text_bytes"])
    metrics["total_input_text_chars"] = int(metrics["onboarding_text_chars"]) + int(metrics["source_text_chars"])
    metrics["estimated_input_tokens"] = round(int(metrics["total_input_text_chars"]) / 4)
    return metrics


def build_mechanical_breakdown(
    *,
    project_rows: list[dict[str, Any]],
    token_rows: list[dict[str, Any]],
    usage_job_rows: list[dict[str, Any]],
    pipeline_event_rows: list[dict[str, Any]],
    infra_rows: list[dict[str, Any]],
    projects_root: Path | None = None,
) -> dict[str, Any]:
    """Join cost, local input-size, and observability facts by project."""
    entries: dict[str, dict[str, Any]] = {}

    def ensure_entry(project_id: str, project: dict[str, Any] | None = None) -> dict[str, Any]:
        if project_id not in entries:
            row = project or {"id": project_id}
            local_metrics = collect_project_mechanics(
                resolve_local_project_dir(row, projects_root=projects_root)
            )
            entries[project_id] = {
                "project_id": project_id,
                "project_name": str(row.get("name") or row.get("title") or project_id),
                "status": str(row.get("status") or "unknown"),
                "owner_email": row.get("owner_email"),
                "cost": {
                    "external_api": 0.0,
                    "infra": 0.0,
                    "total": 0.0,
                    "replicate": 0.0,
                    "xai": 0.0,
                    "elevenlabs": 0.0,
                    "openai": 0.0,
                    "google": 0.0,
                    "other": 0.0,
                },
                "usage": {
                    "api_calls": 0,
                    "llm_calls": 0,
                    "media_generation_calls": 0,
                    "image_generations": 0,
                    "video_generations": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "reasoning_tokens": 0,
                    "cached_tokens": 0,
                    "observed_input_chars": 0,
                    "request_messages": 0,
                    "media_prompt_chars": 0,
                    "reference_images": 0,
                    "video_duration_seconds": 0.0,
                },
                "observability": {
                    "usage_jobs": 0,
                    "failed_usage_jobs": 0,
                    "pipeline_events": 0,
                    "warning_events": 0,
                    "error_events": 0,
                },
                "mechanics": local_metrics,
                "bars": {"cost_percent": 0.0, "input_percent": 0.0, "observability_percent": 0.0},
            }
        elif project:
            entry = entries[project_id]
            entry["project_name"] = str(project.get("name") or project.get("title") or entry["project_name"])
            entry["status"] = str(project.get("status") or entry["status"])
            entry["owner_email"] = project.get("owner_email") or entry.get("owner_email")
        return entries[project_id]

    for project in project_rows:
        project_id = str(project.get("id") or project.get("project_id") or "").strip()
        if project_id:
            ensure_entry(project_id, project)

    for row in token_rows:
        project_id = str(row.get("project_id") or "unknown")
        entry = ensure_entry(project_id)
        canonical = row.get("canonical_cost_usd")
        cost = _float(canonical if canonical is not None else row.get("estimated_cost_usd"))
        provider = str(row.get("provider") or "unknown")
        bucket = provider_cost_bucket(provider)
        entry["cost"][bucket] = round(float(entry["cost"].get(bucket, 0.0)) + cost, 6)
        entry["cost"]["external_api"] = round(float(entry["cost"]["external_api"]) + cost, 6)
        entry["usage"]["api_calls"] += 1
        if any(int(row.get(key) or 0) for key in ("input_tokens", "output_tokens", "reasoning_tokens", "cached_input_tokens")):
            entry["usage"]["llm_calls"] += 1
        entry["usage"]["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["usage"]["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["usage"]["reasoning_tokens"] += int(row.get("reasoning_tokens") or 0)
        entry["usage"]["cached_tokens"] += int(row.get("cached_input_tokens") or 0)
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        request_kind = str(row.get("request_kind") or "").lower()
        generation_kind = str(metadata.get("generation_kind") or request_kind).lower()
        is_media_generation = bool(metadata.get("media_generation")) or request_kind in {"image", "video"}
        if is_media_generation:
            entry["usage"]["media_generation_calls"] += 1
            if generation_kind == "video" or request_kind == "video":
                entry["usage"]["video_generations"] += 1
            else:
                entry["usage"]["image_generations"] += 1
            entry["usage"]["media_prompt_chars"] += _int(
                metadata.get("request_prompt_chars")
                or metadata.get("request_input_chars")
                or metadata.get("input_chars")
            )
            entry["usage"]["reference_images"] += _int(
                metadata.get("reference_image_count")
                or metadata.get("reference_count")
                or metadata.get("reference_payload_count")
            )
            entry["usage"]["video_duration_seconds"] += _float(metadata.get("duration_seconds"))
        entry["usage"]["observed_input_chars"] += _int(
            metadata.get("request_input_chars")
            or metadata.get("request_input_text_chars")
            or metadata.get("input_chars")
        )
        entry["usage"]["request_messages"] += _int(metadata.get("request_message_count"))

    for row in usage_job_rows:
        project_id = str(row.get("project_id") or "unknown")
        entry = ensure_entry(project_id)
        entry["observability"]["usage_jobs"] += 1
        if str(row.get("status") or "").lower() in {"failed", "error"}:
            entry["observability"]["failed_usage_jobs"] += 1

    for row in pipeline_event_rows:
        project_id = str(row.get("project_id") or "unknown")
        entry = ensure_entry(project_id)
        level = str(row.get("level") or "").lower()
        entry["observability"]["pipeline_events"] += 1
        if level == "warning":
            entry["observability"]["warning_events"] += 1
        elif level in {"error", "critical"}:
            entry["observability"]["error_events"] += 1

    for row in infra_rows:
        project_id = str(row.get("project_id") or "unknown")
        entry = ensure_entry(project_id)
        cost = _float(row.get("total_cost_usd"))
        entry["cost"]["infra"] = round(float(entry["cost"]["infra"]) + cost, 6)

    max_cost = 0.0
    max_input = 0
    max_observability = 0
    for entry in entries.values():
        entry["cost"]["total"] = round(float(entry["cost"]["external_api"]) + float(entry["cost"]["infra"]), 6)
        max_cost = max(max_cost, float(entry["cost"]["total"]))
        max_input = max(max_input, int(entry["mechanics"]["total_input_text_bytes"]))
        obs_score = (
            int(entry["observability"]["failed_usage_jobs"])
            + int(entry["observability"]["warning_events"])
            + int(entry["observability"]["error_events"])
        )
        max_observability = max(max_observability, obs_score)

    project_list = sorted(entries.values(), key=lambda entry: float(entry["cost"]["total"]), reverse=True)
    totals = _empty_totals()
    for entry in project_list:
        cost = entry["cost"]
        mechanics = entry["mechanics"]
        usage = entry["usage"]
        observability = entry["observability"]

        if max_cost:
            entry["bars"]["cost_percent"] = round(float(cost["total"]) / max_cost * 100, 2)
        if max_input:
            entry["bars"]["input_percent"] = round(int(mechanics["total_input_text_bytes"]) / max_input * 100, 2)
        obs_score = (
            int(observability["failed_usage_jobs"])
            + int(observability["warning_events"])
            + int(observability["error_events"])
        )
        if max_observability:
            entry["bars"]["observability_percent"] = round(obs_score / max_observability * 100, 2)

        for key in ("external_api", "infra", "total", "replicate", "xai", "elevenlabs", "openai", "google", "other"):
            cost[key] = round(float(cost[key]), 4)
        totals["external_api_cost"] += float(cost["external_api"])
        totals["infra_cost"] += float(cost["infra"])
        totals["total_cost"] += float(cost["total"])
        totals["api_calls"] += int(usage["api_calls"])
        totals["llm_calls"] += int(usage["llm_calls"])
        totals["media_generation_calls"] += int(usage["media_generation_calls"])
        totals["image_generations"] += int(usage["image_generations"])
        totals["video_generations"] += int(usage["video_generations"])
        totals["input_tokens"] += int(usage["input_tokens"])
        totals["output_tokens"] += int(usage["output_tokens"])
        totals["reasoning_tokens"] += int(usage["reasoning_tokens"])
        totals["cached_tokens"] += int(usage["cached_tokens"])
        totals["observed_input_chars"] += int(usage["observed_input_chars"])
        totals["request_messages"] += int(usage["request_messages"])
        totals["media_prompt_chars"] += int(usage["media_prompt_chars"])
        totals["reference_images"] += int(usage["reference_images"])
        totals["video_duration_seconds"] += float(usage["video_duration_seconds"])
        totals["project_count"] += 1
        totals["local_project_count"] += 1 if mechanics["local_project_available"] else 0
        for key in (
            "onboarding_bytes",
            "onboarding_config_chars",
            "onboarding_text_chars",
            "source_file_count",
            "source_text_bytes",
            "source_text_chars",
            "source_binary_bytes",
            "total_input_text_bytes",
            "total_input_text_chars",
            "estimated_input_tokens",
            "manifest_frame_count",
            "graph_frame_count",
            "frame_prompt_packet_count",
            "composed_frame_count",
            "video_asset_count",
        ):
            totals[key] += int(mechanics[key])
        totals["usage_jobs"] += int(observability["usage_jobs"])
        totals["failed_usage_jobs"] += int(observability["failed_usage_jobs"])
        totals["pipeline_events"] += int(observability["pipeline_events"])
        totals["warning_events"] += int(observability["warning_events"])
        totals["error_events"] += int(observability["error_events"])

    for key in ("external_api_cost", "infra_cost", "total_cost"):
        totals[key] = round(float(totals[key]), 4)
    totals["video_duration_seconds"] = round(float(totals["video_duration_seconds"]), 2)
    return {"totals": totals, "projects": project_list}


def _collect_source_metrics(source_dir: Path) -> dict[str, int]:
    metrics = {
        "source_file_count": 0,
        "source_text_bytes": 0,
        "source_text_chars": 0,
        "source_binary_bytes": 0,
    }
    if not source_dir.exists():
        return metrics
    for path in source_dir.rglob("*"):
        if not path.is_file() or path.name in SYSTEM_SOURCE_NAMES:
            continue
        size = _size(path)
        metrics["source_file_count"] += 1
        if path.suffix.lower() in TEXT_SOURCE_EXTENSIONS:
            metrics["source_text_bytes"] += size
            metrics["source_text_chars"] += len(_read_text(path))
        else:
            metrics["source_binary_bytes"] += size
    return metrics


def _count_files(project_dir: Path, rel_dirs: tuple[str, ...], extensions: set[str]) -> int:
    total = 0
    for rel_dir in rel_dirs:
        target = project_dir / rel_dir
        if not target.exists():
            continue
        try:
            total += sum(1 for path in target.rglob("*") if path.is_file() and path.suffix.lower() in extensions)
        except OSError:
            continue
    return total


def _collect_story_atom_graph_metrics(project_dir: Path, metrics: dict[str, Any]) -> None:
    """Graph metrics come from the Story Atom package, the only story model.

    Advisory numbers for the admin console: any failure leaves the zeroed
    defaults in place rather than failing the whole breakdown.
    """
    try:
        from pipeline.storyatom.graph_edit import resolve_project_graph_path
        from pipeline.storyatom.graph_handle import StoryAtomGraph

        graph_path = resolve_project_graph_path(project_dir)
        metrics["graph_bytes"] = _size(graph_path) if graph_path is not None else 0
        graph = StoryAtomGraph.open(project_dir)
        if not graph.ready:
            return
        counts = graph.counts()
        pictures = graph.pictures()
    except Exception:  # noqa: BLE001 - metrics are advisory
        return
    metrics["graph_node_count"] = int(counts.get("nodes") or 0)
    metrics["cast_count"] = int(counts.get("cast") or 0)
    metrics["location_count"] = int(counts.get("locations") or 0)
    metrics["prop_count"] = int(counts.get("props") or 0)
    metrics["graph_frame_count"] = len(pictures)
    metrics["frame_prompt_packet_count"] = sum(1 for picture in pictures if picture.image_prompt)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _read_text(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_TEXT_READ_BYTES:
            return path.read_bytes()[:MAX_TEXT_READ_BYTES].decode("utf-8", errors="ignore")
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _size(path: Path) -> int:
    try:
        return path.stat().st_size if path.exists() else 0
    except OSError:
        return 0


def _count_json_string_chars(value: Any) -> int:
    if isinstance(value, str):
        return len(value)
    if isinstance(value, dict):
        return sum(_count_json_string_chars(item) for item in value.values())
    if isinstance(value, list):
        return sum(_count_json_string_chars(item) for item in value)
    return 0


def _float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _empty_totals() -> dict[str, Any]:
    return {
        "project_count": 0,
        "local_project_count": 0,
        "external_api_cost": 0.0,
        "infra_cost": 0.0,
        "total_cost": 0.0,
        "api_calls": 0,
        "llm_calls": 0,
        "media_generation_calls": 0,
        "image_generations": 0,
        "video_generations": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "cached_tokens": 0,
        "observed_input_chars": 0,
        "request_messages": 0,
        "media_prompt_chars": 0,
        "reference_images": 0,
        "video_duration_seconds": 0.0,
        "onboarding_bytes": 0,
        "onboarding_config_chars": 0,
        "onboarding_text_chars": 0,
        "source_file_count": 0,
        "source_text_bytes": 0,
        "source_text_chars": 0,
        "source_binary_bytes": 0,
        "total_input_text_bytes": 0,
        "total_input_text_chars": 0,
        "estimated_input_tokens": 0,
        "manifest_frame_count": 0,
        "graph_frame_count": 0,
        "frame_prompt_packet_count": 0,
        "composed_frame_count": 0,
        "video_asset_count": 0,
        "usage_jobs": 0,
        "failed_usage_jobs": 0,
        "pipeline_events": 0,
        "warning_events": 0,
        "error_events": 0,
    }
