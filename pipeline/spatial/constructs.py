"""Authoritative native location-construct compiler and persistence.

The location floorplan is compiled once into a content-addressed construct.
Every frame act references that exact hash; no frame path is allowed to rebuild
an unrelated heuristic room from prose.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Optional

from pydantic import BaseModel, Field

from pipeline.graph.schema_support import (
    LocationConstructRef,
    SpatialWorldState,
)

LOCATION_CONSTRUCT_SCHEMA = "morpheus.location_construct/v1"
CANONICAL_COORDINATE_SYSTEM = "morpheus_world_v1"
ENGINE_COORDINATE_SYSTEM = "native3d_engine_xz_v1"


class SpatialContractError(RuntimeError):
    """Raised when required authored spatial input is absent or invalid."""


class LocationConstruct(BaseModel):
    """Persisted, immutable geometry contract for one addressable location."""

    schema_version: str = LOCATION_CONSTRUCT_SCHEMA
    construct_id: str = ""
    location_id: str = ""
    parent_location_id: str = ""
    source_location_id: str = ""
    revision: int = 1
    coordinate_system: dict[str, Any] = Field(default_factory=lambda: {
        "id": CANONICAL_COORDINATE_SYSTEM,
        "units": "meters",
        "handedness": "right",
        "x_axis": "+east",
        "y_axis": "+up",
        "z_axis": "+north",
    })
    engine_coordinate_system: dict[str, Any] = Field(default_factory=lambda: {
        "id": ENGINE_COORDINATE_SYSTEM,
        "units": "meters",
        "handedness": "right",
        "x_axis": "+east",
        "y_axis": "+up",
        "z_axis": "+south",
    })
    view_anchor: dict[str, float] = Field(default_factory=dict)
    authored_floorplan: dict[str, Any] = Field(default_factory=dict)
    canonical_geometry: dict[str, Any] = Field(default_factory=dict)
    engine_env: dict[str, Any] = Field(default_factory=dict)
    location_views: dict[str, Any] = Field(default_factory=dict)
    source_hash: str = ""
    construct_hash: str = ""
    artifacts: dict[str, dict[str, Any]] = Field(default_factory=dict)
    provenance: dict[str, Any] = Field(default_factory=dict)


def _safe_segment(value: str) -> str:
    text = str(value or "").strip().replace("\\", "/").split("/")[-1]
    text = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in text)
    return text.strip("._") or "location"


def canonical_json_bytes(value: Any) -> bytes:
    """Stable JSON encoding used for all native spatial lineage hashes."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def content_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _construct_content_hash(value: Mapping[str, Any]) -> str:
    """Hash immutable geometry/provenance, excluding mutable artifact pointers."""
    payload = dict(value)
    payload.pop("construct_hash", None)
    payload.pop("artifacts", None)
    return content_hash(payload)


def file_hash(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        return dict(value)
    if hasattr(value, "model_dump"):
        return dict(value.model_dump(mode="json"))
    return {}


def _canonicalize_engine_coordinates(value: Any) -> Any:
    """Convert internal +Z-south meter coordinates to canonical +Z-north."""
    if isinstance(value, list):
        return [_canonicalize_engine_coordinates(item) for item in value]
    if not isinstance(value, Mapping):
        return copy.deepcopy(value)
    out: dict[str, Any] = {}
    for key, raw in value.items():
        item = _canonicalize_engine_coordinates(raw)
        if key in {"z", "z1", "z2", "z_m"} and isinstance(item, (int, float)):
            item = -float(item)
        out[str(key)] = item
    return out


def location_construct_dir(project_dir: Path | str, location_id: str) -> Path:
    return Path(project_dir) / "spatial" / "constructs" / _safe_segment(location_id)


def location_construct_path(project_dir: Path | str, location_id: str) -> Path:
    return location_construct_dir(project_dir, location_id) / "location_construct.json"


def compile_location_construct(
    location: Any,
    *,
    floorplan_owner: Any = None,
    registry: Optional[Mapping[str, Any]] = None,
) -> LocationConstruct:
    """Compile an authored floorplan to one immutable native construct.

    A sub-location without its own floorplan may intentionally share its
    parent's geometry. Its construct remains distinct through ``location_id``
    and ``view_anchor`` while recording the parent as ``source_location_id``.
    """
    owner = floorplan_owner or location
    location_id = str(
        getattr(location, "location_id", None)
        or _as_dict(location).get("location_id")
        or _as_dict(location).get("id")
        or ""
    ).strip()
    if not location_id:
        raise SpatialContractError("location construct requires location_id")
    source_location_id = str(
        getattr(owner, "location_id", None)
        or _as_dict(owner).get("location_id")
        or _as_dict(owner).get("id")
        or location_id
    ).strip()
    floorplan = getattr(owner, "floorplan", None)
    if floorplan is None:
        floorplan = _as_dict(owner).get("floorplan")
    if floorplan is None:
        raise SpatialContractError(
            f"location {location_id} has no authored floorplan; native3d will not infer one from prose"
        )

    from pipeline.graph.directional_bridge import build_env_from_floorplan
    from pipeline.graph.schema_support import Floorplan
    from pipeline.spatial.native3d import engine as native_engine

    if not isinstance(floorplan, Floorplan):
        floorplan = Floorplan.model_validate(_as_dict(floorplan))
    authored = floorplan.model_dump(mode="json")
    env = build_env_from_floorplan(floorplan, source_location_id, registry=registry)
    if not env or not isinstance(env, dict):
        raise SpatialContractError(f"floorplan compiler returned no geometry for {location_id}")

    parent_id = str(
        getattr(location, "parent_location_id", None)
        or _as_dict(location).get("parent_location_id")
        or ""
    ).strip()
    view_anchor: dict[str, float] = {}
    if parent_id:
        view_anchor = {
            "x": float(getattr(location, "position_x", 0.0) or 0.0),
            "z": float(getattr(location, "position_z", 0.0) or 0.0),
        }

    base = {
        "schema_version": LOCATION_CONSTRUCT_SCHEMA,
        "construct_id": f"construct:{location_id}:r1",
        "location_id": location_id,
        "parent_location_id": parent_id,
        "source_location_id": source_location_id,
        "revision": 1,
        "coordinate_system": {
            "id": CANONICAL_COORDINATE_SYSTEM,
            "units": "meters",
            "handedness": "right",
            "x_axis": "+east",
            "y_axis": "+up",
            "z_axis": "+north",
        },
        "engine_coordinate_system": {
            "id": ENGINE_COORDINATE_SYSTEM,
            "units": "meters",
            "handedness": "right",
            "x_axis": "+east",
            "y_axis": "+up",
            "z_axis": "+south",
        },
        "view_anchor": view_anchor,
        "authored_floorplan": authored,
        "canonical_geometry": _canonicalize_engine_coordinates(env),
        "engine_env": env,
        "location_views": native_engine.build_location(env),
        "source_hash": content_hash(authored),
        "artifacts": {},
        "provenance": {
            "compiler": "pipeline.spatial.constructs",
            "provider": "native3d",
            "source": "authored_floorplan",
        },
    }
    base["construct_hash"] = _construct_content_hash(base)
    return LocationConstruct.model_validate(base)


def persist_location_construct(
    project_dir: Path | str, construct: LocationConstruct
) -> LocationConstructRef:
    project_dir = Path(project_dir)
    path = location_construct_path(project_dir, construct.location_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        try:
            prior = LocationConstruct.model_validate(
                json.loads(path.read_text(encoding="utf-8"))
            )
            if prior.construct_hash == construct.construct_hash and prior.artifacts:
                construct.artifacts = dict(prior.artifacts)
        except Exception:  # noqa: BLE001
            pass
    path.write_text(
        json.dumps(construct.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    rel = str(path.relative_to(project_dir)).replace("\\", "/")
    return LocationConstructRef(
        location_id=construct.location_id,
        construct_id=construct.construct_id,
        construct_path=rel,
        construct_hash=construct.construct_hash,
        revision=construct.revision,
        coordinate_system=CANONICAL_COORDINATE_SYSTEM,
        status="built",
        artifacts=construct.artifacts,
    )


def load_location_construct(
    project_dir: Path | str,
    *,
    location_id: str = "",
    ref: LocationConstructRef | Mapping[str, Any] | None = None,
) -> Optional[LocationConstruct]:
    project_dir = Path(project_dir)
    ref_obj: Optional[LocationConstructRef] = None
    if ref is not None:
        ref_obj = ref if isinstance(ref, LocationConstructRef) else LocationConstructRef.model_validate(ref)
        location_id = location_id or ref_obj.location_id
    path = (
        project_dir / ref_obj.construct_path
        if ref_obj is not None and ref_obj.construct_path
        else location_construct_path(project_dir, location_id)
    )
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    construct = LocationConstruct.model_validate(raw)
    check = construct.model_dump(mode="json")
    expected = str(check.get("construct_hash") or "")
    if expected != _construct_content_hash(check):
        raise SpatialContractError(f"location construct hash mismatch: {path}")
    if ref_obj is not None and ref_obj.construct_hash and ref_obj.construct_hash != expected:
        raise SpatialContractError(f"location construct ref hash mismatch: {path}")
    return construct


def attach_location_construct_artifacts(
    project_dir: Path | str,
    *,
    location_id: str,
    artifacts: Mapping[str, Path | str],
    graph: Any = None,
    save_graph: bool = True,
) -> Optional[LocationConstructRef]:
    """Attach content-addressed Phase-4 images without changing geometry hash."""
    from PIL import Image

    project_dir = Path(project_dir)
    node = None
    if graph is not None:
        node = (getattr(graph, "sublocations", None) or {}).get(location_id)
        node = node or (getattr(graph, "locations", None) or {}).get(location_id)
    ref = getattr(node, "spatial_construct", None) if node is not None else None
    construct = load_location_construct(project_dir, location_id=location_id, ref=ref)
    if construct is None:
        return None
    for kind, raw_path in artifacts.items():
        path = Path(raw_path)
        if not path.is_absolute():
            path = project_dir / path
        if not path.is_file():
            continue
        width = height = 0
        media_type = "application/json" if path.suffix.lower() == ".json" else "image/png"
        if media_type.startswith("image/"):
            try:
                with Image.open(path) as image:
                    width, height = image.size
            except Exception:  # noqa: BLE001
                pass
        construct.artifacts[str(kind)] = {
            "kind": str(kind),
            "path": str(path.relative_to(project_dir)).replace("\\", "/"),
            "sha256": file_hash(path),
            "media_type": media_type,
            "width": int(width),
            "height": int(height),
        }
    updated = persist_location_construct(project_dir, construct)
    if node is not None and hasattr(node, "spatial_construct"):
        node.spatial_construct = updated
    state = getattr(graph, "spatial_world", None) if graph is not None else None
    ref_map = getattr(state, "construct_ref_map", None) if state is not None else None
    if isinstance(ref_map, dict):
        ref_map[location_id] = updated
    if graph is not None and save_graph:
        from pipeline.graph.store import GraphStore

        GraphStore(project_dir).save(graph)
    return updated


def build_project_location_constructs(
    project_dir: Path | str,
    graph: Any,
    *,
    registry: Optional[Mapping[str, Any]] = None,
    save_graph: bool = True,
) -> dict[str, Any]:
    """Compile/persist every root and sub-location, then stamp graph pointers."""
    project_dir = Path(project_dir)
    refs: dict[str, LocationConstructRef] = {}
    errors: list[str] = []
    locations = getattr(graph, "locations", None) or {}
    sublocations = getattr(graph, "sublocations", None) or {}

    if isinstance(locations, Mapping):
        for location_id, location in locations.items():
            try:
                construct = compile_location_construct(location, registry=registry)
                ref = persist_location_construct(project_dir, construct)
                refs[str(location_id)] = ref
                if hasattr(location, "spatial_construct"):
                    location.spatial_construct = ref
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{location_id}: {type(exc).__name__}: {exc}")

    if isinstance(sublocations, Mapping):
        for location_id, location in sublocations.items():
            parent_id = str(getattr(location, "parent_location_id", "") or "")
            owner = location
            if getattr(location, "floorplan", None) is None and parent_id:
                owner = locations.get(parent_id) if isinstance(locations, Mapping) else None
            try:
                construct = compile_location_construct(
                    location,
                    floorplan_owner=owner,
                    registry=registry,
                )
                ref = persist_location_construct(project_dir, construct)
                refs[str(location_id)] = ref
                if hasattr(location, "spatial_construct"):
                    location.spatial_construct = ref
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{location_id}: {type(exc).__name__}: {exc}")

    all_ids = set()
    if isinstance(locations, Mapping):
        all_ids.update(str(key) for key in locations)
    if isinstance(sublocations, Mapping):
        all_ids.update(str(key) for key in sublocations)
    unmapped = sorted(all_ids - set(refs))
    hash_index = {key: refs[key].construct_hash for key in sorted(refs)}
    world_hash = content_hash(hash_index)
    state = SpatialWorldState(
        world_version=f"native3d:{world_hash[:16]}",
        world_hash=world_hash,
        world_pin_path="spatial/world_pin.json",
        construct_ref_map=refs,
        unmapped_location_ids=unmapped,
        status="built" if refs and not unmapped else "incomplete",
    )
    if hasattr(graph, "spatial_world"):
        graph.spatial_world = state
    if save_graph:
        from pipeline.graph.store import GraphStore

        GraphStore(project_dir).save(graph)
    return {
        "ok": bool(refs) and not unmapped,
        "provider": "native3d",
        "world_version": state.world_version,
        "world_hash": world_hash,
        "construct_ref_map": {key: value.model_dump(mode="json") for key, value in refs.items()},
        "unmapped_location_ids": unmapped,
        "errors": errors,
        "written": len(refs),
    }


__all__ = [
    "CANONICAL_COORDINATE_SYSTEM",
    "ENGINE_COORDINATE_SYSTEM",
    "LOCATION_CONSTRUCT_SCHEMA",
    "LocationConstruct",
    "SpatialContractError",
    "build_project_location_constructs",
    "attach_location_construct_artifacts",
    "canonical_json_bytes",
    "compile_location_construct",
    "content_hash",
    "file_hash",
    "load_location_construct",
    "location_construct_dir",
    "location_construct_path",
    "persist_location_construct",
]
