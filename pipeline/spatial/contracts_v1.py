"""G-H3 — load and validate morpheus_spatial_v1 contract fixtures.

Fixtures live under ``docs/contracts/morpheus_spatial_v1/``. MapCog CI should
load the same directory (copy or subtree). Breaking changes require ``v2``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

# Repo-relative default; tests may pass absolute path.
_CONTRACTS_REL = Path("docs") / "contracts" / "morpheus_spatial_v1"

FIXTURE_NAMES: tuple[str, ...] = (
    "health_response.json",
    "scope_scene_request.json",
    "scope_scene_response.json",
    "worlds_build_request.json",
    "worlds_build_response.json",
    "acts_place_request.json",
    "acts_place_response.json",
    "acts_camera_request.json",
    "acts_camera_response.json",
    "error_camera_in_place.json",
)


def contracts_dir(repo_root: Path | str | None = None) -> Path:
    if repo_root is None:
        # pipeline/spatial/contracts_v1.py → repo root is parents[2]
        return Path(__file__).resolve().parents[2] / _CONTRACTS_REL
    return Path(repo_root) / _CONTRACTS_REL


def load_fixture(name: str, *, repo_root: Path | str | None = None) -> dict[str, Any]:
    path = contracts_dir(repo_root) / name
    if not path.is_file():
        raise FileNotFoundError(f"Missing contract fixture: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Fixture root must be object: {name}")
    return data


def list_fixtures(*, repo_root: Path | str | None = None) -> list[Path]:
    root = contracts_dir(repo_root)
    return [root / name for name in FIXTURE_NAMES]


def _walk_for_camera_kind(obj: Any, path: str = "$") -> list[str]:
    """Return paths where kind==camera appears (forbidden on place forms)."""
    hits: list[str] = []
    if isinstance(obj, dict):
        kind = obj.get("kind")
        if isinstance(kind, str) and kind.strip().lower() == "camera":
            hits.append(path)
        for key, value in obj.items():
            hits.extend(_walk_for_camera_kind(value, f"{path}.{key}"))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            hits.extend(_walk_for_camera_kind(value, f"{path}[{i}]"))
    return hits


def validate_fixture(name: str, data: dict[str, Any] | None = None, *, repo_root: Path | str | None = None) -> list[str]:
    """Return list of validation errors (empty = ok)."""
    if data is None:
        data = load_fixture(name, repo_root=repo_root)
    errors: list[str] = []
    base = name.replace(".json", "")

    if base == "health_response":
        if data.get("status") not in {"ok", "healthy"}:
            errors.append("health.status must be ok|healthy")
        if data.get("service") != "mapcog-spatial":
            errors.append("health.service must be mapcog-spatial")
        return errors

    if base == "error_camera_in_place":
        if data.get("ok") is not False:
            errors.append("error.ok must be false")
        if data.get("code") != "CAMERA_IN_PLACE_FORM":
            errors.append("error.code must be CAMERA_IN_PLACE_FORM")
        where = data.get("where") or {}
        if where.get("route") != "/v1/acts/place":
            errors.append("error.where.route must be /v1/acts/place")
        return errors

    if base.endswith("_request"):
        if "project_token" not in data:
            errors.append(f"{base}: missing project_token")
        if base == "scope_scene_request":
            if data.get("mode") != "draft":
                errors.append("scope request mode must be draft")
            if not data.get("locations"):
                errors.append("scope request locations required")
            if not data.get("scene_id"):
                errors.append("scope request scene_id required")
        if base == "worlds_build_request":
            graph = data.get("graph") or {}
            if not (graph.get("locations") or graph.get("world")):
                errors.append("build request needs graph.world or graph.locations")
        if base == "acts_place_request":
            if "world_version" not in data:
                errors.append("place request needs world_version")
            cam_hits = _walk_for_camera_kind(data)
            if cam_hits:
                errors.append(f"place request must not contain kind=camera at {cam_hits}")
            # also reject top-level cameras key
            if "cameras" in data or "camera" in data:
                errors.append("place request must not have top-level camera fields")
            for beat in data.get("beats") or []:
                if isinstance(beat, dict) and ("camera" in beat or "cameras" in beat):
                    errors.append("place beat must not include camera fields")
        if base == "acts_camera_request":
            if "world_version" not in data:
                errors.append("camera request needs world_version")
            if not data.get("frames"):
                errors.append("camera request needs frames[]")
        return errors

    if base.endswith("_response"):
        if data.get("ok") is not True:
            errors.append(f"{base}: ok must be true")
        if base == "scope_scene_response":
            if data.get("status") != "draft":
                errors.append("scope response status must be draft (not a world pin)")
            if not data.get("scope_ref"):
                errors.append("scope response needs scope_ref")
            if "world_version" in data and data.get("world_version") not in (None, "", 0):
                # draft must not pin world
                errors.append("scope draft response must not set world_version pin")
        if base == "worlds_build_response":
            if data.get("world_version") is None:
                errors.append("build response needs world_version")
            cref = data.get("construct_ref_map")
            if not isinstance(cref, dict) or not cref:
                errors.append("build response needs non-empty construct_ref_map")
            if "unmapped_location_ids" not in data:
                errors.append("build response needs unmapped_location_ids list")
        if base == "acts_place_response":
            if data.get("world_version") is None:
                errors.append("place response needs world_version")
            beats = data.get("beats") or []
            if not beats:
                errors.append("place response needs beats[]")
            for beat in beats:
                if not isinstance(beat, dict):
                    continue
                resolved = beat.get("resolved") or {}
                # resolved cast must not invent cameras
                if "camera" in resolved or "cameras" in resolved:
                    errors.append("place resolved must not include cameras")
        if base == "acts_camera_response":
            frames = data.get("frames") or []
            if not frames:
                errors.append("camera response needs frames[]")
            for fr in frames:
                if not isinstance(fr, dict):
                    continue
                if not fr.get("stamp") and not fr.get("previs"):
                    errors.append(f"frame {fr.get('frame_id')} needs stamp or previs")
        return errors

    errors.append(f"unknown fixture kind: {name}")
    return errors


def validate_all(*, repo_root: Path | str | None = None) -> dict[str, list[str]]:
    """Validate every known fixture; map name → errors."""
    out: dict[str, list[str]] = {}
    for name in FIXTURE_NAMES:
        out[name] = validate_fixture(name, repo_root=repo_root)
    return out


def assert_all_valid(*, repo_root: Path | str | None = None) -> None:
    results = validate_all(repo_root=repo_root)
    bad = {k: v for k, v in results.items() if v}
    if bad:
        lines = [f"{name}: {errs}" for name, errs in bad.items()]
        raise AssertionError("Contract fixture validation failed:\n" + "\n".join(lines))


__all__ = [
    "FIXTURE_NAMES",
    "assert_all_valid",
    "contracts_dir",
    "list_fixtures",
    "load_fixture",
    "validate_all",
    "validate_fixture",
]
