"""Bind accepted SpatialLang BUILD source to Morpheus Wire constructs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable

from pipeline.graph.v5.models import SpatialConstructRef as GraphConstructRef
from pipeline.spatial.constructs import (
    CANONICAL_COORDINATE_SYSTEM,
    ENGINE_COORDINATE_SYSTEM,
    LOCATION_CONSTRUCT_SCHEMA,
    LocationConstruct,
    _construct_content_hash,
    persist_location_construct,
)
from pipeline.spatial.spatiallang.compiler import CompiledSpatialDocument
from pipeline.spatial.spatiallang.native_env import compile_native_engine_env


def compile_location_construct(
    location_id: str,
    document: CompiledSpatialDocument,
    *,
    revision: int = 1,
    parent_location_id: str = "",
) -> LocationConstruct:
    if document.profile != "BUILD":
        raise ValueError("LocationConstruct requires a compiled BUILD document")
    engine_env = compile_native_engine_env(location_id, document)
    base = {
        "schema_version": LOCATION_CONSTRUCT_SCHEMA,
        "construct_id": f"construct:{location_id}:r{revision}",
        "location_id": location_id,
        "parent_location_id": parent_location_id,
        "source_location_id": location_id,
        "revision": revision,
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
        "view_anchor": {},
        "authored_floorplan": {},
        "canonical_geometry": {
            "provider": "spatiallang-3.8",
            "registry_hash": document.registry_hash,
            "canonical_source": document.canonical_source,
            "scene_ir": document.scene_ir,
        },
        "engine_env": engine_env,
        "location_views": __import__(
            "pipeline.spatial.native3d.engine", fromlist=["build_location"]
        ).build_location(engine_env),
        "source_hash": document.source_hash,
        "artifacts": {},
        "provenance": {
            "compiler": "pipeline.spatial.spatiallang",
            "provider": "spatiallang-v3.8",
            "registry_hash": document.registry_hash,
            "world_hash": document.world_hash,
        },
    }
    base["construct_hash"] = _construct_content_hash(base)
    return LocationConstruct.model_validate(base)


def persist_compiled_location(
    project_dir: Path,
    location_id: str,
    document: CompiledSpatialDocument,
    *,
    revision: int = 1,
    parent_location_id: str = "",
) -> GraphConstructRef:
    construct = compile_location_construct(
        location_id,
        document,
        revision=revision,
        parent_location_id=parent_location_id,
    )
    ref = persist_location_construct(project_dir, construct)
    return GraphConstructRef(
        construct_id=ref.construct_id,
        construct_hash=ref.construct_hash,
        revision=ref.revision,
        canonical_path=ref.construct_path,
        status=ref.status,
    )


def persist_world_serialization(
    project_dir: Path,
    documents: Iterable[tuple[str, CompiledSpatialDocument]],
) -> tuple[str, str]:
    """Persist a diffable project world serialization and return path/hash."""
    ordered = sorted(documents, key=lambda item: item[0])
    payload = "".join(
        f"# location={location_id}\n{document.canonical_source}"
        for location_id, document in ordered
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    target = Path(project_dir) / "spatial" / "worlds" / f"world_{digest[:16]}.mcg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload, encoding="utf-8", newline="\n")
    return target.relative_to(project_dir).as_posix(), digest


def world_hash(construct_hashes: dict[str, str], registry_hash: str) -> str:
    encoded = json.dumps(
        {"constructs": dict(sorted(construct_hashes.items())), "registry": registry_hash},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


__all__ = [
    "compile_location_construct",
    "persist_compiled_location",
    "persist_world_serialization",
    "world_hash",
]
