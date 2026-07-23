"""Vendored SpatialLang v3.8 and Morpheus Wire's in-process bindings."""

from pipeline.spatial.spatiallang.compiler import (
    CompiledSpatialDocument,
    SpatialDiagnostic,
    SpatialLangCompileError,
    compile_acts,
    compile_build,
)
from pipeline.spatial.spatiallang.constructs import (
    compile_location_construct,
    persist_compiled_location,
    persist_world_serialization,
    world_hash,
)
from pipeline.spatial.spatiallang.registry import load_registry, registry_hash

__all__ = [
    "CompiledSpatialDocument",
    "SpatialDiagnostic",
    "SpatialLangCompileError",
    "compile_acts",
    "compile_build",
    "compile_location_construct",
    "load_registry",
    "persist_compiled_location",
    "persist_world_serialization",
    "registry_hash",
    "world_hash",
]
