"""Native, in-process spatial geometry and previs kernel.

The low-level modules in this package are a factored copy of the deterministic
MapCog directional core.  Morpheuse owns the integration contracts around the
kernel; no service process or network call is required.
"""

from .act_instance import resolve as resolve_act
from .world_construct import build as build_world

__all__ = ["build_world", "resolve_act"]
