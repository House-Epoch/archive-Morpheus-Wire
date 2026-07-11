"""Load and validate the native Morpheuse spatial contract examples.

The fixtures are the stable, service-free interchange surface between graph
authoring, location construction, exact frame solving, persistence, and image
generation. They intentionally describe persisted native data rather than HTTP
requests to a separate spatial process.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_CONTRACTS_REL = Path("docs") / "contracts" / "morpheus_spatial_v1"

FIXTURE_NAMES: tuple[str, ...] = (
    "native_health.json",
    "location_construct.json",
    "spatial_world.json",
    "act_frame_v2.json",
    "frame_grounding_pack.json",
)


def contracts_dir(repo_root: Path | str | None = None) -> Path:
    if repo_root is None:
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


def _digest(value: Any, label: str, errors: list[str]) -> None:
    text = str(value or "")
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text.lower()):
        errors.append(f"{label} must be a SHA-256 hex digest")


def validate_fixture(
    name: str,
    data: dict[str, Any] | None = None,
    *,
    repo_root: Path | str | None = None,
) -> list[str]:
    """Return validation errors for one persisted native contract example."""
    if data is None:
        data = load_fixture(name, repo_root=repo_root)
    errors: list[str] = []
    base = name.removesuffix(".json")
    try:
        if base == "native_health":
            if data.get("ok") is not True:
                errors.append("native health must be ok")
            if data.get("backend") != "native3d":
                errors.append("native health backend must be native3d")
            if data.get("in_process") is not True or data.get("packaged") is not True:
                errors.append("native provider must be packaged and in process")
            return errors

        if base == "location_construct":
            from pipeline.spatial.constructs import LocationConstruct, content_hash

            model = LocationConstruct.model_validate(data)
            if model.schema_version != "morpheus.location_construct/v1":
                errors.append("invalid location construct schema")
            if model.coordinate_system.get("z_axis") != "+north":
                errors.append("canonical construct must use +Z north")
            if model.engine_coordinate_system.get("z_axis") != "+south":
                errors.append("engine boundary must be declared as +Z south")
            if not model.authored_floorplan or not model.engine_env:
                errors.append("construct requires authored floorplan and exact engine env")
            _digest(model.source_hash, "source_hash", errors)
            _digest(model.construct_hash, "construct_hash", errors)
            if model.source_hash != content_hash(model.authored_floorplan):
                errors.append("source_hash does not match authored_floorplan")
            hash_payload = model.model_dump(mode="json")
            hash_payload.pop("construct_hash", None)
            hash_payload.pop("artifacts", None)
            if model.construct_hash != content_hash(hash_payload):
                errors.append("construct_hash does not match immutable construct content")
            return errors

        if base == "spatial_world":
            from pipeline.graph.schema_support import SpatialWorldState
            from pipeline.spatial.constructs import content_hash

            model = SpatialWorldState.model_validate(data)
            if model.provider != "native3d" or model.status != "built":
                errors.append("spatial world must identify a built native3d world")
            if not model.construct_ref_map:
                errors.append("spatial world requires construct refs")
            _digest(model.world_hash, "world_hash", errors)
            for location_id, ref in model.construct_ref_map.items():
                if ref.location_id != location_id:
                    errors.append(f"construct map key mismatch for {location_id}")
                _digest(ref.construct_hash, f"{location_id}.construct_hash", errors)
            expected_world_hash = content_hash({
                key: model.construct_ref_map[key].construct_hash
                for key in sorted(model.construct_ref_map)
            })
            if model.world_hash != expected_world_hash:
                errors.append("world_hash does not match construct hash index")
            return errors

        if base == "act_frame_v2":
            from pipeline.spatial.act_frame import ActFramePayload

            model = ActFramePayload.model_validate(data)
            if model.schema_version != 2 or model.source != "native3d":
                errors.append("act frame must be native schema v2")
            for field_name in ("location_construct_hash", "intent_hash", "solve_hash"):
                _digest(getattr(model, field_name), field_name, errors)
            if not model.camera.get("authored_intent"):
                errors.append("act frame must retain authored camera intent")
            if not model.camera.get("eye") or not model.camera.get("look_at"):
                errors.append("act frame must retain resolved camera eye/look-at")
            if not model.cast_placement and not model.prop_placement:
                errors.append("act frame must retain exact world placements")
            if not model.clean_pov_path or "clean_pov" not in model.artifacts:
                errors.append("act frame requires a content-addressed clean POV")
            return errors

        if base == "frame_grounding_pack":
            if data.get("schema_version") != "morpheus.frame_grounding/v2":
                errors.append("invalid frame grounding schema")
            for field_name in (
                "location_construct_hash",
                "intent_hash",
                "solve_hash",
                "act_frame_hash",
            ):
                _digest(data.get(field_name), field_name, errors)
            if not data.get("camera") or not data.get("placements"):
                errors.append("grounding pack requires camera and placements")
            if not data.get("artifacts") or not data.get("act_frame_path"):
                errors.append("grounding pack requires artifact and act-frame lineage")
            return errors

        errors.append(f"unknown fixture kind: {name}")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"schema validation failed: {type(exc).__name__}: {exc}")
    return errors


def validate_all(*, repo_root: Path | str | None = None) -> dict[str, list[str]]:
    return {
        name: validate_fixture(name, repo_root=repo_root)
        for name in FIXTURE_NAMES
    }


def assert_all_valid(*, repo_root: Path | str | None = None) -> None:
    bad = {name: errors for name, errors in validate_all(repo_root=repo_root).items() if errors}
    if bad:
        lines = [f"{name}: {errors}" for name, errors in bad.items()]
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
