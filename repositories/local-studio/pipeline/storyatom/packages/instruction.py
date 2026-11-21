"""Mechanical serialization of package instruction fields.

Never consults raw Story Atom graph nodes. Never summarizes or rewrites an
already-authored prompt string.
"""

from __future__ import annotations

import hashlib
from typing import Any, Iterable, Mapping, Sequence

from pipeline.ensemble.edit_presets import age_change_prompt, outfit_change_prompt
from pipeline.media_style import compose_generation_prompt

# Cast state plates may only describe wardrobe/props. Age and permanent
# appearance live on cast_base / age-branch packages, never on state prompts.
_CAST_STATE_INSTRUCTION_KEYS = frozenset({"wardrobe", "carried"})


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


def _age_variant_id_list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value or "").strip()
    return [text] if text else []


def cast_age_should_alter(
    package: Mapping[str, Any],
    *,
    primary_age_id: str = "",
    age_variant_ids: Sequence[str] | Iterable[str] | None = None,
) -> bool:
    """True only for non-primary age branches when the cast has multiple ages.

    Single-age casts treat cast_base as truth: the age plate must not edit age
    or appearance. Multi-age casts may alter only branches that are not the
    primary age; those edits stem from the primary age base image.
    """
    if str(package.get("package_kind") or "").strip() != "cast_variant":
        return False
    if str(package.get("variant_kind") or "").strip() != "age":
        return False
    ages = _age_variant_id_list(age_variant_ids)
    if len(ages) <= 1:
        return False
    target = str(package.get("target_age_id") or "").strip()
    primary = str(primary_age_id or package.get("primary_age_id") or "").strip()
    if not target or not primary:
        return False
    return target != primary


def cast_base_age_lineage(
    package: Mapping[str, Any],
    packages_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[str, list[str]]:
    """Resolve ``(primary_age_id, age_variant_ids)`` for a cast age/state package."""
    packages_by_id = packages_by_id or {}
    if str(package.get("package_kind") or "") == "cast_base":
        return (
            str(package.get("primary_age_id") or "").strip(),
            _age_variant_id_list(package.get("age_variant_ids")),
        )
    parent_id = str(package.get("parent_package_id") or "").strip()
    seen: set[str] = set()
    while parent_id and parent_id not in seen:
        seen.add(parent_id)
        parent = packages_by_id.get(parent_id)
        if not isinstance(parent, Mapping):
            break
        if str(parent.get("package_kind") or "") == "cast_base":
            return (
                str(parent.get("primary_age_id") or "").strip(),
                _age_variant_id_list(parent.get("age_variant_ids")),
            )
        parent_id = str(parent.get("parent_package_id") or "").strip()
    return (
        str(package.get("primary_age_id") or "").strip(),
        _age_variant_id_list(package.get("age_variant_ids")),
    )


def _cast_state_instruction(package: Mapping[str, Any]) -> str:
    delta = package.get("delta") if isinstance(package.get("delta"), dict) else {}
    filtered = {
        key: value
        for key, value in delta.items()
        if key in _CAST_STATE_INSTRUCTION_KEYS and value not in (None, "", [], {})
    }
    if filtered:
        return _dict_lines(filtered)
    # Prefer an empty instruction over a freeform description that can smuggle
    # age/appearance into a state edit. Wardrobe must be authored in delta.
    return ""


def package_instruction(
    package: dict[str, Any],
    *,
    primary_age_id: str = "",
    age_variant_ids: Sequence[str] | Iterable[str] | None = None,
) -> str:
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
    if kind == "cast_variant":
        variant_kind = str(package.get("variant_kind") or "").strip()
        if variant_kind == "state":
            return _cast_state_instruction(package)
        if variant_kind == "age":
            if not cast_age_should_alter(
                package,
                primary_age_id=primary_age_id,
                age_variant_ids=age_variant_ids,
            ):
                # Single age / primary age: base image is truth. No age prose.
                return ""
            if isinstance(package.get("description"), str) and package["description"].strip():
                return str(package["description"])
            return _dict_lines(package.get("delta") if isinstance(package.get("delta"), dict) else {})
        if isinstance(package.get("description"), str):
            return str(package["description"])
        return _dict_lines(package.get("delta") if isinstance(package.get("delta"), dict) else {})
    if kind in {"prop_variant", "location_variant"}:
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


def reference_provider_preset(
    package: dict[str, Any],
    *,
    primary_age_id: str = "",
    age_variant_ids: Sequence[str] | Iterable[str] | None = None,
) -> str:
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
            "in minimal neutral clothing, neutral pose."
        )
    if kind == "prop_base":
        return (
            "One clear object identity reference, square composition, no people, "
            "plain background."
        )
    if kind == "location_base":
        return (
            "One empty wide establishing identity reference, landscape 16:9, "
            "no people. Neutral overcast daylight with no strong time-of-day cue, "
            "so the place can be relit for any scene."
        )
    if kind == "cast_variant":
        if str(package.get("variant_kind") or "").strip() == "age":
            if not cast_age_should_alter(
                package,
                primary_age_id=primary_age_id,
                age_variant_ids=age_variant_ids,
            ):
                return ""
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
                "Use the supplied cast image as absolute authority for age and "
                "permanent appearance. Change only the exact authored wardrobe, "
                "carried objects, headware/hair styling that is clothing-level, and "
                "temporary surface condition (wet cloth, dirt, damp hems). Do not "
                "change age, face shape, facial features, skin, body proportions, "
                "species, permanent anatomy, marks, or canonical coloring. Ignore "
                "any wording that would age, youth, or redesign the person - keep "
                "the input person exactly. One full-body wardrobe/state reference, "
                "same person and age as the input image, neutral pose, plain "
                "background, head to toe with both feet inside the frame. Draw the "
                "authored footware exactly as written below; the input image's bare "
                "feet are not wardrobe and must not survive unless the wardrobe says "
                "bare feet.",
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
            "order. Preserve spatial identity and grid boundaries. No people. Keep the "
            "identity reference's neutral overcast light in every cell; scenes relight "
            "the place from their own prompt."
        )
    return ""


def reference_provider_preset_hash(
    package: dict[str, Any],
    *,
    primary_age_id: str = "",
    age_variant_ids: Sequence[str] | Iterable[str] | None = None,
) -> str:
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
    preset = reference_provider_preset(
        package,
        primary_age_id=primary_age_id,
        age_variant_ids=age_variant_ids,
    )
    material = preset or "supplied_reference_provider_bypass"
    if kind == "cast_variant" and str(package.get("variant_kind") or "").strip() == "age":
        # Distinguish single-age passthrough from multi-age branch edits.
        alters = cast_age_should_alter(
            package,
            primary_age_id=primary_age_id,
            age_variant_ids=age_variant_ids,
        )
        material = f"{material}|cast_age_alter={int(alters)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def enveloped_instruction(
    package: dict[str, Any],
    *,
    style: str = "",
    preset: str = "",
    primary_age_id: str = "",
    age_variant_ids: Sequence[str] | Iterable[str] | None = None,
) -> str:
    """Apply Morpheus product envelope (style/preset) without rewriting SA prose."""
    return compose_generation_prompt(
        style,
        preset,
        package_instruction(
            package,
            primary_age_id=primary_age_id,
            age_variant_ids=age_variant_ids,
        ),
    )
