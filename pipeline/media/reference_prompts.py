"""Deterministic reference prompts from the story graph: the generate-references program.

Ported from Morpheus Wire at the Sep 1 2026 merge of PR #607 (``b1140986``,
``pipeline/media/reference_workflow.py::_node_prompt``), the release that ran with
the Story Atom engine in ``skills/story_atom/engine`` (``bdecc4c``). Every prompt is
three slots, joined by ``compose_generation_prompt``:

1. the project's media-style sentence,
2. the lane's lead instruction (the base-plate or edit preset for that role),
3. the authored details: labeled lines taken straight from the graph node.

Nothing here invents a body, a wardrobe or a place. A director note for a plate
(``references/notes.json``) is appended as the last detail.
"""
from __future__ import annotations

from typing import Any, Mapping

from pipeline.ensemble.edit_presets import age_change_prompt, outfit_change_prompt
from pipeline.media_style import compose_generation_prompt

# The media-style sentence that leads a plate, per style, from the same Sep 1 release; these were
# written for identity plates on a plain background. The 3D sentence carries the power words
# "unreal video game asset render" in place of Sep 1's "unreal-style game-play render".
PLATE_STYLE = {
    "new_digital_anime":  "anime modern, a high-fidelity, polished 2D digital anime illustration aesthetic with clean, defined linework, smooth gradient shading, and advanced photorealistic material rendering. ",
    "live_retro_grain":   "live action, refined fine-grain vintage analog film emulation. ",
    "chiaroscuro_live":   "live action, high-contrast cinematic film aesthetic with crushed black levels and a subtle 35mm film grain. ",
    "chiaroscuro_3d":     "3D computer generated graphic art, unreal video game asset render, high-contrast aesthetic with crushed black levels. ",
    "chiaroscuro_anime":  "anime modern, high-fidelity polished 2D digital anime illustration aesthetic, high-contrast rendering. ",
    "black_ink_anime":    "anime, gritty 2D cel-shaded animation aesthetic with thick, variable-weight black ink outlines, set against a stylized retro broadcast film grain. ",
    "live_soft_light":    "live action, 35mm cinematic film aesthetic with shallow depth of field, gentle film grain, and a vintage studio grade. ",
    "live_clear":         "live action, modern digital photography aesthetic captured with ultra-sharp clinical resolution and pristine clarity. ",
    "claymation":         "claymation, handcrafted stop-motion clay animation aesthetic with sculpted plasticine surfaces, subtle thumbprint texture, and miniature practical-set depth. ",
    "2d_animation":       "2D animation, clean flat-color cel animation aesthetic with confident uniform linework, simple graphic shapes, and smooth painted backgrounds. ",
    "western_comic":      "western comic, inked comic-book illustration aesthetic with bold variable-weight outlines, expressive hatching, and flat halftone-accented color fills. ",
}


def plate_style(media_style: str) -> str:
    """The plate's style sentence; a style outside the table falls back to the studio's sentence."""
    from pipeline.media_style import resolve_media_style_prefix

    return (PLATE_STYLE.get(str(media_style or "").strip()) or resolve_media_style_prefix(None, media_style)).strip()


# Lead instructions per role, verbatim from the Sep 1 program.
CAST_BASE_LEAD = (
    "White gray gradient background fullbody image of this character "
    "in safe undergarments, neutral pose."
)
CAST_AGE_LEAD = "One full-body age identity reference, head to toe, same person, plain background. Age difference must be clear."
CAST_STATE_LEAD = "One full-body wardrobe/state identity reference, same person and age, plain background."
PROP_LEAD = "One clear object identity reference, square composition, no people, plain background."
PROP_MODE_LEAD = "One clear object-state identity reference, square composition, no people, plain background."
LOCATION_LEAD = "One empty wide establishing identity reference, landscape 16:9, no people."
# The 3x3 shot-spectrum sheet is the current tour; Sep 1 toured places on a 2x3 degree-view grid.
LOCATION_TOUR_LEAD = (
    "One 3 by 3 sheet of nine equal views of this same location: rows are wide, medium, close; "
    "columns are high, eye-level, low-angle. Preserve identical architecture, materials and authored geometry. "
    "Empty of people; no labels or text."
)

# Detail keys, verbatim from the Sep 1 program.
GENERATED_DETAIL_KEYS = (
    "name", "label", "description", "appearance", "physical_description", "wardrobe",
    "condition", "color", "build", "face", "hair", "marks",
)
PLACE_DETAIL_KEYS = ("name", "label", "description")
STATE_DETAIL_KEYS = ("name", "label", "wardrobe", "condition", "kind")
PROP_DETAIL_KEYS = ("name", "label", "description", "function", "appearance")
WARDROBE_GARMENT_KEYS = ("headware", "headwear", "top", "bottoms", "footware", "footwear", "accessory", "accessories")
WARDROBE_LABEL_KEYS = frozenset({"culture_id", "register", "faction_id", "dress_source"})


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _wardrobe_line(value: Any) -> str:
    if isinstance(value, dict):
        worn = ", ".join(f"{key}: {value[key]}" for key in WARDROBE_GARMENT_KEYS
                         if _text(value.get(key)) and key not in WARDROBE_LABEL_KEYS)
        extras = ", ".join(f"{key}: {item}" for key, item in value.items()
                           if str(key).strip().lower() not in WARDROBE_GARMENT_KEYS
                           and str(key).strip().lower() not in WARDROBE_LABEL_KEYS
                           and not isinstance(item, (dict, list)) and _text(item))
        return ", ".join(part for part in (worn, extras) if part)
    return _text(value)


def _flatten_bag(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{key}: {item}" for key, item in value.items()
                         if not isinstance(item, (dict, list)) and _text(item))
    if isinstance(value, list):
        return ", ".join(_text(item) for item in value if _text(item))
    return _text(value)


def detail_lines(row: Mapping[str, Any], keys: tuple[str, ...]) -> list[str]:
    """``key: value`` lines for the authored fields, in key order; wardrobe is flattened."""
    lines: list[str] = []
    for key in keys:
        value = row.get(key)
        if key == "wardrobe":
            worn = _wardrobe_line(value)
            if worn:
                lines.append(f"wardrobe: {worn}")
            continue
        if isinstance(value, (dict, list)):
            continue
        if value not in (None, "", [], {}):
            lines.append(f"{key.replace('_', ' ')}: {value}")
    return lines


def _normalize_gender(value: Any) -> str:
    token = _text(value).lower().replace("-", " ").replace("_", " ")
    if token in {"male", "man", "m", "masculine"}:
        return "male"
    if token in {"female", "woman", "f", "feminine"}:
        return "female"
    return token


def species_line(row: Mapping[str, Any], nodes: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    """Genotype resolved to its ``spc_`` node: the shared body, plus the field for this person's sex only."""
    nodes = nodes or {}
    raw = row.get("genotype") if row.get("genotype") not in (None, "", {}, []) else row.get("species")
    extra, cid = "", ""
    if isinstance(raw, dict):
        cid = _text(raw.get("species") or raw.get("species_id") or raw.get("spc") or raw.get("id"))
        extra = _flatten_bag({k: v for k, v in raw.items() if k not in {"species", "species_id", "spc", "id", "cid"}})
    else:
        cid = _text(raw)
        if "," in cid:
            cid, remainder = cid.split(",", 1)
            extra, cid = remainder.strip(" ,"), cid.strip()
    spc = nodes.get(cid) if cid.startswith("spc_") else None
    if spc is None and cid:
        spc = next((n for k, n in nodes.items() if k.startswith("spc_") and _text(n.get("name")).lower() == cid.lower()), None)
    if spc is None and not extra:
        return ""
    name = _text((spc or {}).get("name")) or (_text(raw.get("species") or raw.get("id")) if isinstance(raw, dict) else _text(raw))
    parts = [f"Species: {name}"] if name else []
    shared = _text((spc or {}).get("general") or (spc or {}).get("baseline_form"))
    if shared:
        parts.append(shared)
    sex = _normalize_gender(row.get("gender"))
    sexed = _text((spc or {}).get(sex)) if sex in ("male", "female") else ""
    if sexed:
        parts.append(sexed)
    if extra:
        parts.append(extra)
    return ". ".join(parts)


def color_line(row: Mapping[str, Any]) -> str:
    bag = row.get("color") if row.get("color") not in (None, "", {}, []) else row.get("phenotype")
    flat = _flatten_bag(bag)
    return f"Coloring: {flat}" if flat else ""


def carried_line(row: Mapping[str, Any], nodes: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    nodes = nodes or {}
    raw = row.get("carried") or []
    items = [raw] if isinstance(raw, str) else list(raw or [])
    parts = []
    for item in items:
        cid = _text(item.get("cid") or item.get("id") if isinstance(item, dict) else item)
        if not cid:
            continue
        prop = nodes.get(cid) if cid.startswith("prop_") else None
        label = _text((prop or {}).get("name") or cid)
        look = _text((prop or {}).get("description") or (prop or {}).get("appearance"))
        parts.append(f"{label}: {look}".strip(": "))
    return "; ".join(parts)


def _with_note(parts: list[str], note: str) -> str:
    if _text(note):
        parts.append(f"Director note: {_text(note)}")
    return ". ".join(part for part in parts if part)


def cast_base_prompt(style: str, cast: Mapping[str, Any], age: Mapping[str, Any] | None = None, *,
                     note: str = "", live: bool = False, nodes: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    """The identity base plate: the cast node's authored details, its species and its coloring."""
    details = detail_lines(cast, GENERATED_DETAIL_KEYS)
    body = _with_note([*details, species_line(cast, nodes), color_line(cast)], note) or _text(cast.get("cid"))
    return compose_generation_prompt(style, CAST_BASE_LEAD, body)


def cast_age_prompt(style: str, name: str, age: Mapping[str, Any], *, note: str = "") -> str:
    """Another age of life: the age-change preset with the age label; the base image is the person."""
    label = _text(age.get("band") or age.get("label") or age.get("name") or age.get("stage")) or "this age of life"
    return compose_generation_prompt(style, age_change_prompt(label), _with_note([], note))


def cast_state_prompt(style: str, name: str, state: Mapping[str, Any], *, note: str = "",
                      nodes: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    """A wardrobe or condition state: the outfit-change preset, then the state's authored garments."""
    details = detail_lines(state, STATE_DETAIL_KEYS)
    carried = carried_line(state, nodes)
    if carried:
        details.append(f"carried: {carried}")
    body = _with_note(details, note) or _text(state.get("cid"))
    return compose_generation_prompt(style, outfit_change_prompt(), body)


def prop_prompt(style: str, name: str, description: str, *, note: str = "", appearance: str = "",
                function: str = "", modes: str = "") -> str:
    """A prop's base plate, or (with ``appearance``) one of its modes edited from the base."""
    if appearance:
        return compose_generation_prompt(style, PROP_MODE_LEAD, _with_note([appearance], note))
    row = {"name": name, "description": description, "function": function}
    details = detail_lines(row, PROP_DETAIL_KEYS)
    if modes:
        details.append(f"modes: {modes}")
    return compose_generation_prompt(style, PROP_LEAD, _with_note(details, note) or name)


def location_prompt(style: str, place: Mapping[str, Any], *, note: str = "", landmark: str = "",
                    parent: str = "", parent_description: str = "") -> str:
    """A place's establishing plate; a sublocation leads with its main location."""
    details = detail_lines(place, PLACE_DETAIL_KEYS)
    if parent:
        lead = f"Main location: {parent}" + (f" — {parent_description}" if parent_description else "")
        details.insert(0, lead)
    if landmark:
        details.append(f"Where {landmark} is in view it is exactly the {landmark} in the reference image: "
                       "same design, materials and colours")
    body = _with_note(details, note) or _text(place.get("cid"))
    return compose_generation_prompt(style, LOCATION_LEAD, body)


def location_tour_prompt(style: str, name: str) -> str:
    return compose_generation_prompt(style, LOCATION_TOUR_LEAD, f"name: {name}")
