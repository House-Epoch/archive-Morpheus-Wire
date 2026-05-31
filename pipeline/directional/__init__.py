"""Deterministic directional engine package.

Anchors camera facing, cast/prop placement, and per-cardinal location views to
one shared top-down scene model. Geometry + rendering live in Node
(``pipeline/directional/js``); :mod:`pipeline.directional.engine` is the
pipeline-facing Python client.
"""

from pipeline.directional.engine import (
    DirectionalEngineError,
    DirectionalProvider,
    DirectionalSidecar,
    get_provider,
    to_frame_cast_fields,
)

__all__ = [
    "DirectionalEngineError",
    "DirectionalProvider",
    "DirectionalSidecar",
    "get_provider",
    "to_frame_cast_fields",
]
