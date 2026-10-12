"""Deterministic reference prompts from the story graph.

This is the generate-references skill's prompt program. It follows the
construction in Morpheus at the PR 596 merge (`d7b5fd6b`): the media-style
sentence leads, the matching section of an R-template is the preset, and the
rest is labeled fields taken from the graph. Nothing here invents a body,
a wardrobe, or a place.
"""
from __future__ import annotations

from typing import Any

from pipeline.ensemble.edit_presets import age_change_prompt, outfit_change_prompt
from pipeline.ensemble.prompt_stack import read_prompt_module

REF_CAST = "shared/R_templates/ref_cast.md"
REF_LOC = "shared/R_templates/ref_loc.md"
REF_PROP = "shared/R_templates/ref_prop.md"

CAST_BASE_FALLBACK = (
    "White gray gradient background fullbody image of this character "
    "in minimal neutral clothing, neutral pose"
)
IDENTITY_PASS = (
    "Identity pass only: no authored wardrobe state, costume variant, injury, dirt, "
    "wetness, blood, carried prop, held object, or scene action. "
    "Full-body shot, head to toe, both feet in frame, front three-quarter view, even lighting. "
    "Not a grid, not a contact sheet, not a location. Must read clearly at small sizes."
)
FULL_BODY_SHOT = (
    "Full-body shot: the whole person from the top of the head to both feet, standing, in frame"
)
# Live-action people plates. The cast agent writes ordinary human proportions;
# the image model still caricatures unless the prompt says so.
LIVE_PERSON = (
    "A real adult photographed on set: natural human proportions, realistic skin, "
    "a believable face; never a caricature, sculpture, puppet, figurine or doll."
)


def _fields_line(fields: dict[str, Any]) -> str:
    def render(value: Any) -> str:
        if isinstance(value, dict):
            return ", ".join(f"{key}={render(item)}" for key, item in value.items() if item not in (None, "", {}, []))
        if isinstance(value, (list, tuple)):
            return ", ".join(render(item) for item in value if item not in (None, "", {}, []))
        return "" if value is None else str(value).strip()

    parts = []
    for key, value in fields.items():
        text = render(value)
        if text:
            parts.append(f"{key}={text}")
    return "; ".join(parts)


def _labeled(title: str, fields: dict[str, Any]) -> str:
    body = _fields_line(fields)
    return f"{title}: {body}." if body else ""


def template_section(relative: str, heading: str) -> str:
    """Body under one ``##`` heading in an R-template. Empty if it is missing."""
    try:
        text = read_prompt_module(relative)
    except OSError:
        return ""
    for chunk in text.split("## "):
        first, _, rest = chunk.partition("\n")
        if heading.lower() in first.lower():
            return rest.strip()
    return ""


def preset_line(relative: str, heading: str, fallback: str, style: str) -> str:
    """First sentence of a template section, with the style token filled and not repeated."""
    body = template_section(relative, heading)
    line = ""
    for raw in body.splitlines():
        token = raw.strip()
        if token and not token.startswith("#"):
            line = token
            break
    line = (line or fallback).replace("{style_token_qualities}", style).strip()
    if line.lower().startswith("style:"):
        line = line.split(":", 1)[1].strip()
    if ". Style:" in line:
        line = line.split(". Style:", 1)[0].strip()
    return line.rstrip(".")


def preset_body(relative: str, heading: str, fallback: str) -> str:
    """Return a Morpheus-owned preset body, or its explicit safe fallback."""
    body = template_section(relative, heading)
    return body.strip() if body else fallback


def _hair_form(age_hair: str, color_hair: str) -> str:
    """Age hair is cut and texture. A 'belongs to cast_' pointer is not a colour."""
    text = str(age_hair or "").strip()
    if "belongs to" in text.lower():
        text = text.split("Colour belongs")[0].split("Color belongs")[0].strip().rstrip(".")
    return text


def cast_base_prompt(
    style: str,
    cast: dict[str, Any],
    age: dict[str, Any] | None = None,
    *,
    note: str = "",
    live: bool = False,
) -> str:
    """Identity plate. Body facts come from the cast node and its primary ``age_``."""
    age = age or {}
    name = str(cast.get("name") or cast.get("cid") or "").strip()
    authored_genotype = cast.get("genotype") if isinstance(cast.get("genotype"), dict) else {}
    genotype = _fields_line({
        "branch": cast.get("branch") or "",
        "gender": cast.get("gender") or "",
        "genotype": authored_genotype,
        "species": cast.get("species") or "",
        "station": cast.get("station") or cast.get("role") or "",
    })
    phenotype = _fields_line({
        "eyes": cast.get("eyes") or "",
        "hair": cast.get("hair") or "",
        "skin": cast.get("skin") or "",
    })
    subject = f"{name} — {genotype}; {phenotype}".strip(" —;")
    plate_style = style
    if live:
        plate_style = style.replace(
            "never a studio portrait or a product photograph",
            "natural skin and light on a plain identity plate",
        )
    preset = preset_line(REF_CAST, "base_cast_build", CAST_BASE_FALLBACK, plate_style)
    # Media style, then the plate prefix, then the graph description.
    # The body text names torso and face; without a full-body shot in the
    # prefix the image model crops to a bare chest.
    lines = [
        plate_style.strip(),
        f"{FULL_BODY_SHOT}, in minimal neutral clothing. {preset}.",
        f"Subject: {subject}.",
    ]
    body = _labeled("Body", {
        "band": age.get("band") or "",
        "build": age.get("build") or "",
        "height": age.get("height") or "",
        "face": age.get("face") or "",
        "hair": _hair_form(str(age.get("hair") or ""), str(cast.get("hair") or "")),
        "marks": age.get("marks") or "",
    })
    if body:
        lines.append(body)
    description = str(cast.get("description") or "").strip()
    if description:
        lines.append(f"Description: {description}.")
    if live:
        lines.append(LIVE_PERSON)
    if note.strip():
        lines.append(f"Director note: {note.strip()}.")
    lines.append(IDENTITY_PASS)
    return "\n".join(lines)


def cast_age_prompt(style: str, name: str, age: dict[str, Any], *, note: str = "") -> str:
    """Life-period edit. Physiology for that age only; identity stays in the base image."""
    label = str(age.get("band") or age.get("name") or "this age of life")
    lines = [style, age_change_prompt(label), _labeled("Body", {
        "build": age.get("build") or "",
        "height": age.get("height") or "",
        "face": age.get("face") or "",
        "hair": _hair_form(str(age.get("hair") or ""), ""),
        "marks": age.get("marks") or "",
    })]
    if note.strip():
        lines.append(f"Director note: {note.strip()}.")
    lines.append("Even lighting. One full-body age identity reference, head to toe, neutral pose, plain background.")
    return "\n".join(part for part in lines if part)


def cast_state_prompt(style: str, name: str, state: dict[str, Any], *, note: str = "") -> str:
    """Wardrobe edit. Clothes and condition only; the base image owns the body."""
    label = str(state.get("name") or state.get("cid") or "").strip()
    wardrobe = state.get("wardrobe") if isinstance(state.get("wardrobe"), dict) else {}
    if not wardrobe and state.get("wardrobe"):
        wardrobe = {"wardrobe": state.get("wardrobe")}
    garments = _fields_line({
        key: wardrobe.get(key)
        for key in ("headware", "top", "bottoms", "footware", "wardrobe")
        if str(wardrobe.get(key) or "").strip()
    }) if isinstance(wardrobe, dict) else ""
    lines = [style, outfit_change_prompt(), f"Subject: {name}."]
    if garments:
        lines.append(f'Wardrobe state "{label}": {garments}.')
    condition = str(state.get("condition") or state.get("appearance") or "").strip()
    if condition:
        lines.append(f"Surface / condition only: {condition}.")
    if note.strip():
        lines.append(f"Director note: {note.strip()}.")
    lines.append(
        "Preserve identity and age from the reference image. Change clothes and surface condition only. "
        "Even lighting. Not a grid, not a contact sheet, not a location."
    )
    return "\n".join(part for part in lines if part)


def prop_prompt(
    style: str,
    name: str,
    description: str,
    *,
    note: str = "",
    appearance: str = "",
    function: str = "",
) -> str:
    heading = "prop_mode" if appearance else "prop_build"
    preset = preset_body(
        REF_PROP,
        heading,
        "Isolated single-object reference, centered in three-quarter view, even light, plain neutral background, no people or text.",
    )
    lines = [style.strip(), preset, f"Subject: {name}."]
    if description.strip():
        lines.append(f"Description: {description.strip()}.")
    if function.strip():
        lines.append(f"Authored function: {function.strip()}.")
    if appearance and appearance != description:
        lines.append(f"Authored mode appearance: {appearance}.")
    if note.strip():
        lines.append(f"Director note: {note.strip()}.")
    return "\n".join(lines)


# The still is an identity plate. ref_loc.md is the later tour grid, which
# assumes a previz input this plate does not have.
LOCATION_BASE_PREFIX = (
    "One empty wide establishing identity reference, landscape 16:9, "
    "no people. Neutral overcast daylight with no strong time-of-day cue, "
    "so the place can be relit for any scene."
)
LOCATION_AREA_PREFIX = (
    "The reference image is this place. Show only the area described below. "
    "One empty wide establishing view, landscape 16:9, no people."
)
LOCATION_TOUR_FALLBACK = (
    "One 3 by 3 sheet of nine equal views of this same location: rows are wide, medium, close; "
    "columns are high, eye-level, low-angle. Preserve identical architecture, materials and authored geometry. "
    "Empty of people; no labels or text."
)


def location_tour_prompt(style: str, name: str) -> str:
    preset = preset_body(REF_LOC, "location_tour", LOCATION_TOUR_FALLBACK)
    return "\n".join((style.strip(), preset, f"Subject: {name.strip()}.")).strip()


def location_prompt(
    style: str,
    place: dict[str, Any],
    *,
    note: str = "",
    landmark: str = "",
    parent: str = "",
) -> str:
    """Place plate. Media style, then the establishing prefix, then the graph."""
    name = str(place.get("name") or place.get("cid") or "").strip()
    description = str(place.get("description") or "").strip()
    heading = "sublocation_build" if parent else "location_base_build"
    fallback = LOCATION_AREA_PREFIX if parent else LOCATION_BASE_PREFIX
    preset = preset_body(REF_LOC, heading, fallback)
    lines = [style.strip(), preset, f"Subject: {name}."]
    if parent:
        lines.append(f"Inside: {parent}.")
    if description:
        lines.append(f"Description: {description}.")
    place_fields = _labeled("Place", {
        "facing": place.get("facing") or "",
        "lighting": place.get("lighting") or "",
        "exterior": place.get("has_exterior") if place.get("has_exterior") is not None else "",
        "interior": place.get("has_interior") if place.get("has_interior") is not None else "",
        "entrance": place.get("entrance") or "",
        "scale": place.get("scale") or "",
    })
    if place_fields:
        lines.append(place_fields)
    orbital = place.get("orbital") if isinstance(place.get("orbital"), dict) else {}
    bearings = _labeled("Orbital", {f"bearing_{key}": value for key, value in orbital.items()})
    if bearings:
        lines.append(bearings)
    if landmark:
        lines.append(
            f"Where {landmark} is in view it is exactly the {landmark} in the reference image: "
            "same design, materials and colours."
        )
    if note.strip():
        lines.append(f"Director note: {note.strip()}.")
    lines.append("Empty of people. No text, labels, or captions. Preserve the authored geometry.")
    return "\n".join(part for part in lines if part)
