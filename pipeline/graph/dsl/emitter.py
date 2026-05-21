"""DSL emitter — serialises structured data back into Morpheus DSL text.

Complements the parser: given a list of entity dicts (same shape as parser
output) or Pydantic models from ``dsl.schema``, produces valid DSL text
following the four-prefix format from §3.2.
"""

from __future__ import annotations

from typing import Any


def emit_field(name: str, value: str) -> str:
    """Emit a single ``/:`` leaf line."""
    return f"/:{name}_{value}" if value else f"/:{name}_none"


def emit_entity(tag: str, fields: dict[str, str], children: list[dict[str, Any]] | None = None) -> str:
    """Emit a ``///`` top-level entity with optional ``//:`` and ``/::`` children."""
    lines: list[str] = [f"///{tag}"]
    for fname, fval in fields.items():
        if isinstance(fval, list):
            for item in fval:
                lines.append(f"  {emit_field(fname, str(item))}")
        else:
            lines.append(f"  {emit_field(fname, str(fval))}")
    for child in children or []:
        lines.append(f"  //:{child['_tag']}")
        for cfname, cfval in child.get("_fields", {}).items():
            if isinstance(cfval, list):
                for item in cfval:
                    lines.append(f"    {emit_field(cfname, str(item))}")
            else:
                lines.append(f"    {emit_field(cfname, str(cfval))}")
        for grandchild in child.get("_children", []):
            lines.append(f"    /::{grandchild['_tag']}")
            for gfname, gfval in grandchild.get("_fields", {}).items():
                if isinstance(gfval, list):
                    for item in gfval:
                        lines.append(f"      {emit_field(gfname, str(item))}")
                else:
                    lines.append(f"      {emit_field(gfname, str(gfval))}")
    return "\n".join(lines)


def emit_dsl_block(entities: list[dict[str, Any]]) -> str:
    """Emit a complete DSL block from a list of entity dicts."""
    blocks: list[str] = []
    for ent in entities:
        blocks.append(
            emit_entity(
                ent["_tag"],
                ent.get("_fields", {}),
                ent.get("_children"),
            )
        )
    return "\n\n".join(blocks) + "\n///\n"
