"""Mechanical serialization of package instruction fields.

Never consults raw Story Atom graph nodes. Never summarizes or rewrites an
already-authored prompt string.
"""

from __future__ import annotations

from typing import Any

from pipeline.media_style import compose_generation_prompt


def _render_value(value: Any) -> str:
    if isinstance(value, dict):
        parts = [f"{key}: {_render_value(item)}" for key, item in value.items() if item not in (None, "", [], {})]
        return "; ".join(parts)
    if isinstance(value, (list, tuple)):
        return ", ".join(_render_value(item) for item in value if item not in (None, "", [], {}))
    return str(value).strip()


def _dict_lines(payload: dict[str, Any] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    lines = []
    for key, value in payload.items():
        if value in (None, "", [], {}):
            continue
        lines.append(f"{key}: {_render_value(value)}")
    return "\n".join(lines)


def package_instruction(package: dict[str, Any]) -> str:
    """The provider-facing instruction already owned by the package."""
    kind = str(package.get("package_kind") or "")
    if kind == "frame":
        return str(package.get("prompt") or "")
    if kind == "clip":
        return str(package.get("prompt") or package.get("authored_prompt") or "")
    if kind in {"cast_base", "prop_base", "location_base"}:
        if str(package.get("source_mode") or "") == "supplied":
            return ""
        description = str(package.get("description") or "")
        if description:
            return description
        # Unversioned package compatibility only. Current package validation
        # requires ``description`` before this serializer is called.
        return _dict_lines(package.get("construction") if isinstance(package.get("construction"), dict) else {})
    if kind in {"cast_variant", "prop_variant", "location_variant"}:
        if isinstance(package.get("description"), str):
            return str(package["description"])
        return _dict_lines(package.get("delta") if isinstance(package.get("delta"), dict) else {})
    if kind == "comic_page":
        panels = package.get("panels") if isinstance(package.get("panels"), list) else []
        blocks: list[str] = []
        if package.get("tiling"):
            blocks.append(f"tiling: {package['tiling']}")
        for panel in panels:
            if not isinstance(panel, dict):
                continue
            prompt = str(panel.get("visual_prompt") or "").strip()
            if prompt:
                blocks.append(prompt)
            for line in panel.get("dialogue") or []:
                if not isinstance(line, dict):
                    continue
                speaker = str(line.get("speaker") or "")
                text = str(line.get("text") or "")
                if text:
                    blocks.append(f"{speaker}: {text}".strip(": "))
        return "\n\n".join(blocks)
    return ""


def enveloped_instruction(
    package: dict[str, Any],
    *,
    style: str = "",
    preset: str = "",
) -> str:
    """Apply Morpheus product envelope (style/preset) without rewriting SA prose."""
    return compose_generation_prompt(style, preset, package_instruction(package))
