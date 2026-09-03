from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from media.paths import (
    entity_descriptor_from_relative_path,
    location_grid_provenance_path,
    location_variant_path,
)


IMAGE_SIZE_ASPECT_MAP = {
    "landscape_16_9": "16:9",
    "landscape_4_3": "4:3",
    "landscape_3_2": "3:2",
    "portrait_9_16": "9:16",
    "portrait_3_4": "3:4",
    "portrait_2_3": "2:3",
    "square": "1:1",
    "square_hd": "1:1",
}

LOCKED_ENTITY_IMAGE_STATUSES = {"user_uploaded", "agent_locked"}


def resolve_output(project_dir: Path, output_path: str) -> Path:
    path = Path(output_path)
    if not path.is_absolute():
        path = project_dir / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def project_aspect_ratio(project_dir: Path) -> str:
    for name in ("onboarding_config.json", "project_manifest.json"):
        path = project_dir / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        project = data.get("project") if isinstance(data, dict) and isinstance(data.get("project"), dict) else {}
        for value in (
            data.get("aspectRatio") if isinstance(data, dict) else None,
            data.get("aspect_ratio") if isinstance(data, dict) else None,
            project.get("aspectRatio"),
            project.get("aspect_ratio"),
        ):
            aspect_ratio = str(value or "").strip()
            if aspect_ratio in {"16:9", "9:16", "4:3", "3:2", "1:1"}:
                return aspect_ratio
    return ""


def infer_xai_image_aspect_ratio(
    project_dir: Path,
    output: Path,
    *,
    size: str = "auto",
    frame_id: str = "",
    asset_id: str = "",
) -> str:
    requested = str(size or "").strip().lower()
    if requested in IMAGE_SIZE_ASPECT_MAP:
        return IMAGE_SIZE_ASPECT_MAP[requested]
    if ":" in requested and requested != "auto":
        return requested

    descriptor: tuple[str, str] | None = None
    try:
        descriptor = entity_descriptor_from_relative_path(output.relative_to(project_dir))
    except ValueError:
        descriptor = entity_descriptor_from_relative_path(output)

    asset_kind = str((descriptor or ("", ""))[0])
    entity_id = str((descriptor or ("", ""))[1])
    target_id = (asset_id or frame_id or entity_id).strip().lower()
    project_ar = project_aspect_ratio(project_dir)

    if asset_kind == "cast_asset" or target_id.startswith("cast_"):
        return "9:16"
    if asset_kind == "frame_image" or target_id.startswith("f_"):
        return "16:9"
    if asset_kind in {"location_asset", "prop_asset"} or target_id.startswith(("loc_", "prop_")):
        return project_ar or "16:9"
    return project_ar or "16:9"


def publish_handler_output(
    generated_path: Path | None,
    requested_output: Path,
    *,
    handler: str,
    asset_id: str,
) -> Path:
    if generated_path is None:
        raise HTTPException(
            status_code=502,
            detail={
                "error": f"{handler} succeeded without an output path",
                "asset_id": asset_id,
                "failure_type": "HANDLER_CONTRACT_ERROR",
            },
        )
    generated = Path(generated_path)
    if generated.resolve() != requested_output.resolve():
        requested_output.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(generated), str(requested_output))
    return requested_output


def _publish_bundle_file(source: Path | None, target: Path) -> Path | None:
    """Atomically publish one derivative while leaving the source bundle intact."""

    if source is None:
        return None
    source = Path(source)
    if not source.is_file():
        return None
    if source.resolve() == target.resolve():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=f".{target.name}.", suffix=".publish", dir=str(target.parent), delete=False
    ) as staged_file:
        staged = Path(staged_file.name)
    try:
        shutil.copy2(source, staged)
        staged.replace(target)
    finally:
        if staged.exists():
            staged.unlink()
    return target


def publish_location_grid_bundle(
    *,
    project_dir: Path,
    requested_output: Path,
    location_id: str,
    image_path: Path | None,
    rough_grid_path: Path | None = None,
    variant_paths: dict[str, Path] | None = None,
    provenance_path: Path | None = None,
) -> dict[str, Any]:
    """Publish the final grid and every derivative generated with it.

    Single-location generation runs in a temporary directory to protect locked
    references.  Publishing only the composite used to delete the 3D build-up,
    dissected cells, and provenance when that directory was cleaned.  This
    function makes the bundle the unit of publication.
    """

    primary = publish_handler_output(
        image_path,
        requested_output,
        handler="location_grid",
        asset_id=location_id,
    )
    published: dict[str, Any] = {
        "primary": primary,
        "rough_grid": None,
        "variants": {},
        "provenance": None,
    }

    rough_target = project_dir / "locations" / f"rough_location_{location_id}_grid.png"
    published["rough_grid"] = _publish_bundle_file(rough_grid_path, rough_target)

    for key, source in (variant_paths or {}).items():
        target = project_dir / location_variant_path(location_id, str(key))
        result = _publish_bundle_file(source, target)
        if result is not None:
            published["variants"][str(key)] = result

    provenance_target = project_dir / location_grid_provenance_path(location_id)
    published["provenance"] = _publish_bundle_file(provenance_path, provenance_target)
    return published


def entity_type_for_asset_kind(asset_kind: str) -> str:
    if asset_kind == "location_asset":
        return "location"
    if asset_kind == "prop_asset":
        return "prop"
    return "cast"


def entity_reference_status(project_dir: Path, entity_type: str, entity_id: str) -> tuple[str, str]:
    """Reference lock status and canonical path from Story Atom production state.

    Cast / location / prop reference occupancy all live in the same
    ``graph/production_state.json`` artifact row, keyed by cid, so
    ``entity_type`` no longer selects a reader. It stays on the signature
    because every caller routes by entity type.
    """
    try:
        from pipeline.storyatom.production_state import (
            get_artifact,
            load_production_state,
        )

        row = get_artifact(load_production_state(project_dir), entity_id)
    except Exception:  # noqa: BLE001 - an unreadable state is "not locked"
        return "", ""

    status = str(row.get("status") or "").strip().lower()
    if status not in LOCKED_ENTITY_IMAGE_STATUSES and row.get("user_uploaded") is True:
        status = "user_uploaded"
    rel_path = str(
        row.get("image_artifact_id") or row.get("storage_object_path") or ""
    ).strip()
    return status, rel_path


def entity_reference_is_locked(project_dir: Path, entity_type: str, entity_id: str, output: Path) -> bool:
    status, rel_path = entity_reference_status(project_dir, entity_type, entity_id)
    if status not in LOCKED_ENTITY_IMAGE_STATUSES:
        return False
    try:
        requested_rel = output.relative_to(project_dir).as_posix()
    except ValueError:
        requested_rel = output.as_posix()
    return not rel_path or rel_path == requested_rel


def temp_handler_output_dir(project_dir: Path, category: str, entity_id: str) -> Path:
    root = project_dir / ".tmp" / "handler_outputs"
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{category}_{entity_id}_", dir=str(root)))


def publish_batch_handler_output(
    entry: dict[str, Any],
    generated_path: Path | None,
    requested_output: Path,
    *,
    handler: str,
    asset_id: str,
) -> bool:
    try:
        publish_handler_output(generated_path, requested_output, handler=handler, asset_id=asset_id)
        return True
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
        entry["success"] = False
        entry["error"] = detail.get("error") or f"{handler} output publish failed"
        entry["error_detail"] = detail
        return False
    except Exception as exc:
        entry["success"] = False
        entry["error"] = f"{handler} output publish failed"
        entry["error_detail"] = {
            "error": str(exc),
            "asset_id": asset_id,
            "failure_type": "OUTPUT_PUBLISH_ERROR",
        }
        return False


def batch_response(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    succeeded = sum(1 for entry in results if entry.get("success") is True)
    return {
        "results": results,
        "total": total,
        "succeeded": succeeded,
        "failed": total - succeeded,
    }
