"""read_media_metadata — per-frame head media (kind, paths, asset row).

Resolves a frame_id to:
- rel_path under the project root
- local_abs_path (for inlining into vision-LLM calls as base64)
- asset row from persistence/assets (storage bucket + object path)
- local_exists flag (so the evaluator/operation can skip missing media)

Read-only. Returns a ContextSnapshot with a single frame's metadata.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from media.paths import frame_image_path
from persistence import get_assets_persistence

from pipeline.agent.context._envelope import ContextSnapshot


async def read_media_metadata(
    project_id: str,
    project_dir: Path,
    frame_id: str,
) -> ContextSnapshot:
    rel_path = frame_image_path(frame_id)
    local_abs = (project_dir / rel_path).resolve()
    local_exists = local_abs.exists()

    asset_row: dict[str, Any] | None = None
    assets = get_assets_persistence()
    if assets is not None:
        asset_row = await assets.get_asset_by_rel_path(project_id, rel_path)

    body: dict[str, Any] = {
        "frame_id": frame_id,
        "kind": "image",
        "rel_path": rel_path,
        "local_abs_path": local_abs.as_posix(),
        "local_exists": local_exists,
        "asset_row_id": (asset_row or {}).get("id"),
        "storage_bucket": (asset_row or {}).get("storage_bucket"),
        "storage_object_path": (asset_row or {}).get("storage_object_path"),
        "checksum_sha256": (asset_row or {}).get("checksum_sha256"),
    }
    return ContextSnapshot(
        kind="media_metadata",
        project_id=project_id,
        scope=frame_id,
        body=body,
    )
