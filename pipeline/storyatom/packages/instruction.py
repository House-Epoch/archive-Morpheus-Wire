"""Mechanical serialization of package instruction fields.

Never consults raw Story Atom graph nodes. Never summarizes or rewrites an
already-authored prompt string.
"""

from __future__ import annotations

import hashlib
from typing import Any

from pipeline.ensemble.edit_presets import age_change_prompt, outfit_change_prompt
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
        contract = package.get("reference_contract")
        generated = (
            contract.get("gen_reference")
            if isinstance(contract, dict)
            else None
        )
        generation = (
            generated.get("generation")
            if isinstance(generated, dict)
            else None
        )
        fields = generation.get("fields") if isinstance(generation, dict) else None
        if isinstance(fields, dict):
            return _dict_lines(fields)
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


def reference_provider_preset(package: dict[str, Any]) -> str:
    """Mechanical provider operation placed before Story Atom-authored truth."""
    kind = str(package.get("package_kind") or "").strip()
    if kind.endswith("_base") and str(package.get("source_mode") or "") == "supplied":
        return ""
    if kind == "cast_base":
        if str(package.get("reference_role") or "").strip() == "crowd":
            return (
                "One group identity reference, many bodies as a single visual mass, "
                "no named faces, no location."
            )
        return (
            "White gray gradient background fullbody image of this character "
            "in safe undergarments, neutral pose."
        )
    if kind == "prop_base":
        return (
            "One clear object identity reference, square composition, no people, "
            "plain background."
        )
    if kind == "location_base":
        return (
            "One empty wide establishing identity reference, landscape 16:9, "
            "no people."
        )
    if kind == "cast_variant":
        if str(package.get("variant_kind") or "").strip() == "age":
            return "\n".join(
                (
                    age_change_prompt("the exact age of life authored below"),
                    "Edit only age-authorized physical characteristics. Preserve "
                    "recognizable facial identity, species, permanent anatomy, marks, "
                    "and canonical coloring. One full-body age identity reference, "
                    "head to toe, neutral pose, plain background.",
                )
            )
        return "\n".join(
            (
                outfit_change_prompt(),
                "Use the supplied age identity as authority. Change only the exact "
                "authored wardrobe, carried objects, surface condition, or temporary "
                "appearance below. Preserve identity, age, face, species, permanent "
                "anatomy, marks, and canonical coloring unless the authored state "
                "explicitly changes it. One full-body wardrobe/state identity "
                "reference, same person and age, neutral pose, plain background.",
            )
        )
    if kind == "prop_variant":
        return (
            "Use the supplied canonical prop identity as authority. Render one "
            "square composite grid containing every exact authored mode supplied "
            "below, one cell per mode in package order. Preserve object identity, "
            "scale, material, and manufacture across cells. No people."
        )
    if kind == "location_variant":
        return (
            "Use the supplied canonical location identity and segmented blank grid "
            "guide as authority. Render one 21:9 2x3 composite containing the six "
            "exact authored views supplied below, one view per fixed cell in package "
            "order. Preserve spatial identity and grid boundaries. No people."
        )
    return ""


def reference_provider_preset_hash(package: dict[str, Any]) -> str:
    """Fingerprint Morpheus mechanics without altering the Story Atom hash."""
    kind = str(package.get("package_kind") or "").strip()
    if kind not in {
        "cast_base",
        "cast_variant",
        "prop_base",
        "prop_variant",
        "location_base",
        "location_variant",
    }:
        return ""
    preset = reference_provider_preset(package)
    material = preset or "supplied_reference_provider_bypass"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def enveloped_instruction(
    package: dict[str, Any],
    *,
    style: str = "",
    preset: str = "",
) -> str:
    """Apply Morpheus product envelope (style/preset) without rewriting SA prose."""
    return compose_generation_prompt(style, preset, package_instruction(package))
