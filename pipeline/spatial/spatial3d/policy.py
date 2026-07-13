"""Spatial3D product policy — geometry-first, not full scene presets.

MapCog v2 product target: LLM/callers place **geometry** (``+`` meshes,
parametric room shell) rather than shorthand mega-presets (``@t`` teahouse,
``@c`` city plate, ``@k`` kitchen kit, …).

Full catalog presets remain in ``worldform_catalog.SCENES`` for legacy WorldForm
tools, but the Spatial3D surface rejects them unless explicitly re-enabled.
"""

from __future__ import annotations

import os
import re
from typing import Any, Optional

# Only blank room shell is allowed as @ root under geometry-first mode.
# Dimensional forms: @r:room(8,6,3) / @r:studio(8,6,3) still resolve to room.blank@1.
GEOMETRY_ROOT_PRESETS: frozenset[str] = frozenset({"room.blank@1"})

# Common mega-preset aliases operators used to type (for docs/errors only).
PRESET_SCENE_ALIASES_DOC = (
    "@t/@tea teahouse kit, @c/@city city plate, @k kitchen, @o office, "
    "@f farmstead, @v valley, @a apartment, @q lantern quarter, …"
)


def geometry_first_enabled() -> bool:
    """Default ON. Set MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS=1 to re-open kits."""
    raw = (os.getenv("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS") or "").strip().lower()
    if raw in {"1", "true", "yes", "on", "allow", "presets"}:
        return False
    return True


def root_preset_id(command: str) -> Optional[str]:
    """Parse command and return scene root preset_id, or None if unparseable."""
    text = " ".join(str(command or "").split())
    if not text:
        return None
    try:
        from pipeline.spatial.worldform.worldform import parse

        plan = parse(text)
        return str(getattr(plan.root, "preset_id", "") or "") or None
    except Exception:  # noqa: BLE001
        return None


def is_geometry_first_root(preset_id: str | None) -> bool:
    return str(preset_id or "") in GEOMETRY_ROOT_PRESETS


def assert_geometry_first_command(command: str) -> dict[str, Any] | None:
    """Return a fail envelope dict if command uses a forbidden scene preset.

    ``None`` means OK (geometry-first compliant or policy disabled).
    """
    if not geometry_first_enabled():
        return None
    text = " ".join(str(command or "").split())
    if not text:
        return {
            "ok": False,
            "code": "EMPTY_COMMAND",
            "message": "command is empty",
        }
    try:
        from pipeline.spatial.worldform.worldform import parse

        plan = parse(text)
    except Exception as exc:  # noqa: BLE001
        # Let compile_form surface the real parse/compile error.
        return None

    preset = str(getattr(plan.root, "preset_id", "") or "")
    if is_geometry_first_root(preset):
        return None

    # Helpful: show which alias likely triggered the kit.
    alias_hint = ""
    m = re.search(r"@([a-zA-Z0-9_]+)", text)
    if m:
        alias_hint = f" (saw @{m.group(1)})"

    return {
        "ok": False,
        "code": "SCENE_PRESET_DISABLED",
        "message": (
            f"Spatial3D geometry-first mode rejects full scene presets "
            f"(root={preset or 'unknown'}{alias_hint}). "
            f"Target geometry instead: "
            f"`!mc1 @r:room(8,6,3) +table@0,0 +chair@-1.2,0 +lamp@2,-2` "
            f"using +mesh aliases (table, desk, chair, shelf, box primitives…). "
            f"Disabled shorthand includes {PRESET_SCENE_ALIASES_DOC}. "
            f"Set MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS=1 only for legacy kits."
        ),
        "preset_id": preset,
    }


def geometry_first_primer_block() -> str:
    return """
SPATIAL3D GEOMETRY-FIRST (required)
-----------------------------------
Do NOT emit full scene preset shorthand (@t teahouse, @c city, @k kitchen, @o office,
@f farm, @v valley, @a apartment, @q quarter, …). Those expand fixed furniture kits
and hide geometry authorship.

Required form:
  !mc1 @r:room(W,D,H) +mesh@x,z [+mesh@…] [&cast@…] [^camera…]

- @r / @room / @r:studio(W,D,H) → blank shell only (walls + footprint).
- + aliases place unique meshes: table, desk, chair, shelf, counter, stool, bed,
  cabinet, sofa, crate, lamp, plant, mat, stall, sign, tree, door, stairs, car, …
- Parameters for freeform solids when needed: size/position on + tokens.
- Camera ^ and cast & optional after geometry is stated.

Examples:
  !mc1 @r:room(8,6,3) +table@0,0 +chair@-1.5,0 +chair@1.5,0 +lamp@2.5,-2
  !mc1 @r:studio(10,8,3.2) +desk@0,-1 +chair@0,0.5 +shelf@3.5,0 +crate@-3,2
""".strip()


__all__ = [
    "GEOMETRY_ROOT_PRESETS",
    "PRESET_SCENE_ALIASES_DOC",
    "assert_geometry_first_command",
    "geometry_first_enabled",
    "geometry_first_primer_block",
    "is_geometry_first_root",
    "root_preset_id",
]
