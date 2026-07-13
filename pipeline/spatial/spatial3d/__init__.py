"""Spatial3D — native MapCog v2 interface inside Morpheus Wire.

Process (geometry-first)::

    natural language / structure
            │
            ▼
    emit ``!mc1 @r:room(W,D,H) +mesh@x,z …``   # NOT full scene kits (@t/@c/…)
            │
            ▼
    mechanical compile → geometry + meshes
            │
            ▼
    orbit / spectrum previs + env bridge for location grid

Doctrine
--------
* Target **geometry** (+ unique meshes, parametric shell), not preset scenes.
* Full scene shorthand (@t teahouse, @c city, …) is **disabled** on this surface
  unless ``MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS=1``.
* LLM emits **registry symbols only** (cheap output tokens).
* Machine expands symbols to geometry and meshes in-process
  (``worldform`` + ``native3d``) — no remote MapCog HTTP service.
* Public results are **cut envelopes** (hashes + indices).
"""

from __future__ import annotations

from .interface import (
    Spatial3DResult,
    build_from_command,
    build_from_prose,
    compile_form,
    emit_form,
    health,
    primer,
    to_location_env,
)
from .policy import geometry_first_enabled

__all__ = [
    "Spatial3DResult",
    "build_from_command",
    "build_from_prose",
    "compile_form",
    "emit_form",
    "geometry_first_enabled",
    "health",
    "primer",
    "to_location_env",
]
