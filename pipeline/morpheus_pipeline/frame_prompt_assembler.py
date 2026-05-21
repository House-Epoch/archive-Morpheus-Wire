"""Frame Prompt Assembler — §4.7 of morpheuswire_plan.md.

Deterministic, no LLM.  Produces the lean per-frame text prompt handed to the
downstream image/video model.  The assembler concatenates six sections:

  1. Hidden context: ///WORLD wrapper
  2. /:shot_description
  3. //:SUB_LOCATION with /:visible_description_interaction
  4. //:CAST_VISIBLE blocks with blocking fields
  5. /:spatial_relation_N_ lines
  6. //:STYLE block

The existing ``pipeline.graph.prompt_assembler`` is NOT modified.  This module
provides a *new* assembler that the new pipeline stages call.  The existing
prompt assembler continues to function for legacy paths.
"""

from __future__ import annotations

from typing import Any


def assemble_frame_prompt(
    *,
    world_context: dict[str, Any],
    shot_description: str,
    sub_location_tag: str,
    visible_description_interaction: str,
    cast_visible: list[dict[str, Any]],
    spatial_relations: list[str],
    style_config: dict[str, str] | None = None,
) -> str:
    """Assemble the final frame prompt from structured inputs.

    Parameters
    ----------
    world_context : dict with ``era``, ``advancement``, ``capabilities``,
        and a ``principles`` list of dicts with ``tag`` and ``description``.
    shot_description : one-paragraph composition description from
        shot_description_agent.
    sub_location_tag : active sub-location tag.
    visible_description_interaction : how cast interact with the chosen view.
    cast_visible : list of per-cast blocking dicts, each with
        ``cast_tag``, ``state_tag``, ``frame_position``, ``distance``,
        ``action``, ``facing``, ``pose``, ``general``.
    spatial_relations : list of prose relation strings from location_tracker.
    style_config : optional operator-set aesthetic config with fields
        ``film_stock``, ``palette``, ``aspect_ratio``, ``genre_register``,
        ``lighting_style``, ``additional_hints``.

    Returns
    -------
    The final frame prompt string ready for the downstream model.
    """
    lines: list[str] = []

    # 1. Hidden WORLD context
    era = world_context.get("era", "")
    advancement = world_context.get("advancement", "")
    capabilities = world_context.get("capabilities", "")
    principles_parts: list[str] = []
    for p in world_context.get("principles", []):
        ptag = p.get("tag", "")
        pdesc = p.get("description", "")
        if ptag and pdesc:
            principles_parts.append(f"//:PRINCIPLE_{ptag} /:description_{pdesc}")
    principles_str = " ".join(principles_parts)
    lines.append(
        f"{{hidden_context ///WORLD /:era_{era} /:advancement_{advancement} "
        f"/:capabilities_{capabilities} {principles_str}}}"
    )
    lines.append("")

    # 2. Shot description
    lines.append(f"/:shot_description_{shot_description}")
    lines.append("")

    # 3. Sub-location with visible_description_interaction
    lines.append(f"//:SUB_LOCATION_{sub_location_tag}")
    lines.append(f"  /:visible_description_interaction_{visible_description_interaction}")
    lines.append("")

    # 4. Cast visible blocks
    for cv in cast_visible:
        ctag = cv.get("cast_tag", "")
        stag = cv.get("state_tag", "")
        lines.append(f"//:CAST_VISIBLE_{ctag}")
        lines.append(f"  /::CAST_STATE_{stag}")
        for field_name in ("frame_position", "distance", "action", "facing", "pose", "general"):
            val = cv.get(field_name, "")
            lines.append(f"    /:{field_name}_{val}")
    lines.append("")

    # 5. Spatial relations
    for i, rel in enumerate(spatial_relations, start=1):
        lines.append(f"/:spatial_relation_{i}_{rel}")
    lines.append("")

    # 6. Style block
    if style_config:
        lines.append("//:STYLE")
        for sfield in ("film_stock", "palette", "aspect_ratio", "genre_register",
                        "lighting_style", "additional_hints"):
            sval = style_config.get(sfield, "")
            lines.append(f"  /:{sfield}_{sval}")

    return "\n".join(lines)
