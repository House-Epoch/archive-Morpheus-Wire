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

import re
from typing import Any, Mapping

from pipeline.ensemble.edit_presets import age_change_prompt, outfit_change_prompt
from pipeline.media_style import compose_generation_prompt

def plate_style(media_style: str) -> str:
    """The chosen media style's sentence (the Sep 1 enum in ``pipeline.media_style``)."""
    from pipeline.media_style import resolve_media_style_prefix

    return resolve_media_style_prefix(None, media_style).strip()


# Lead instructions per role, verbatim from the Sep 1 program.
CAST_BASE_LEAD = (
    "White gray gradient background fullbody image of this character "
    "in safe undergarments, neutral pose."
)
CAST_AGE_LEAD = "One full-body age identity reference, head to toe, same person, plain background. Age difference must be clear."
CAST_STATE_LEAD = "One full-body wardrobe/state identity reference, same person and age, plain background."
# A condition (wet, muddy, wounded) is laid over the outfit it cites, never in place of it.
CAST_CONDITION_LEAD = ("Edit image: keep the same person, outfit, pose, framing and background; "
                       "apply only this condition to them.")
PROP_LEAD = "One clear object identity reference, square composition, no people, plain background."
PROP_MODE_LEAD = "One clear object-state identity reference, square composition, no people, plain background."
LOCATION_LEAD = "One empty wide establishing identity reference, landscape 16:9, no people."
# Detail keys, verbatim from the Sep 1 program.
GENERATED_DETAIL_KEYS = (
    "name", "label", "description", "appearance", "physical_description", "wardrobe",
    "condition", "color", "build", "face", "hair", "marks",
)
PLACE_DETAIL_KEYS = ("name", "label", "description")
STATE_DETAIL_KEYS = ("name", "label", "wardrobe", "condition")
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
            lines.append(f"{key.replace('_', ' ')}: {str(value).strip().rstrip('.')}")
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
        look = unsourced((prop or {}).get("description") or (prop or {}).get("appearance"))
        parts.append(f"{label}: {look}".strip(": "))
    return "; ".join(parts)


def _with_note(parts: list[str], note: str) -> str:
    if _text(note):
        parts.append(f"Director note: {_text(note)}")
    return ". ".join(part for part in parts if part)


# ---------------------------------------------------------------------------
# Cast plates: the August program (Morpheus Wire main, Aug 31 2026 ``91defb1e``,
# ``pipeline/storyatom/packages/instruction.py``). The base plate's body is Story Atom's packaged
# identity fields, one ``key: value`` line each, species included, so a cat is drawn as a cat.
# Age and state plates are edits of the base under the August presets below.

# Story Atom writes notes about its own sourcing into descriptive fields ("these specifics are
# authored continuity choices rather than details established by the source"); a renderer reads
# them as content, so those sentences are dropped. Nothing else in a field is touched.
_SOURCING = re.compile(r"\b(source|authored)\b", re.I)
# The base plate is the bare body; what the character wears, holds or does belongs to its states.
CAST_BASE_GUARD = "Hands empty and relaxed at the sides; no props, outerwear, uniform or work gear."
CAST_AGE_LOCK = ("Edit only age-authorized physical characteristics. Preserve recognizable facial identity, "
                 "species, permanent anatomy, marks, and canonical coloring. One full-body age identity "
                 "reference, head to toe, neutral pose, plain background.")
CAST_STATE_LOCK = ("Use the supplied cast image as absolute authority for age and permanent appearance. Change "
                   "only the exact authored wardrobe, carried objects, headware/hair styling that is "
                   "clothing-level, and temporary surface condition (wet cloth, dirt, damp hems). Do not change "
                   "age, face shape, facial features, skin, body proportions, species, permanent anatomy, marks, "
                   "or canonical coloring. Ignore any wording that would age, youth, or redesign the person - "
                   "keep the input person exactly. One full-body wardrobe/state reference, same person and age "
                   "as the input image, neutral pose, plain background.")
# A condition (wet, muddy, wounded) is laid over the outfit it cites, never in place of it.
CAST_CONDITION_LEAD = ("Edit image: keep the same person, outfit, pose, framing and background; "
                       "apply only this condition to them.")
# August state plates took ``wardrobe`` and ``carried``; ``condition`` is added so a condition state
# says what the condition is.
CAST_STATE_KEYS = ("wardrobe", "carried", "condition")
CAST_AGE_KEYS = ("build", "height", "face", "hair", "marks")


def unsourced(text: Any) -> str:
    """The text without Story Atom's sentences about where a detail came from."""
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", _text(text)):
        if _SOURCING.search(sentence):  # "165 cm barefoot; an authored measurement" keeps "165 cm barefoot"
            head = sentence.split(";", 1)[0].strip() if ";" in sentence else ""
            sentence = "" if not head or _SOURCING.search(head) else head + "."
        if sentence:
            kept.append(sentence)
    return " ".join(kept).strip()


def render_value(value: Any) -> str:
    """August ``_render_value``: a bag becomes ``k: v; k: v``, a list ``a, b``."""
    if isinstance(value, dict):
        return "; ".join(f"{key}: {render_value(item)}" for key, item in value.items() if item not in (None, "", [], {}))
    if isinstance(value, (list, tuple)):
        return ", ".join(render_value(item) for item in value if item not in (None, "", [], {}))
    return unsourced(value)


def field_lines(fields: Mapping[str, Any]) -> str:
    """August ``_dict_lines``: one ``key: value`` line per authored field, in order."""
    lines = [f"{key}: {render_value(value)}" for key, value in fields.items() if value not in (None, "", [], {})]
    return "\n".join(line for line in lines if not line.endswith(": "))


def cast_identity_fields(cast: Mapping[str, Any], age: Mapping[str, Any] | None = None,
                         species: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Story Atom's packaged cast-base fields (engine ``storyatom/package/contracts.py``), for a
    graph without packages: the cast's own lines, the primary age's body, genotype, gender, species."""
    age, spc = age or {}, species or {}
    ordered = [("name", cast.get("name")), ("label", cast.get("label")), ("description", cast.get("description")),
               ("appearance", cast.get("appearance")), ("physical_description", cast.get("physical_description")),
               ("color", cast.get("color")) if cast.get("color") not in (None, "", [], {})
               else ("phenotype", cast.get("phenotype"))]
    ordered += [(key, age.get(key) or cast.get(key)) for key in ("build", "face", "hair", "marks")]
    ordered.append(("genotype", cast.get("genotype")) if cast.get("genotype") not in (None, "", [], {})
                   else ("species", cast.get("species")))
    ordered += [("gender", cast.get("gender")), ("spc_name", spc.get("name")), ("spc_general", spc.get("general"))]
    return {key: value for key, value in ordered if value not in (None, "", [], {})}


def _note(note: str) -> str:
    return f"Director note: {_text(note)}" if _text(note) else ""


def cast_base_prompt(style: str, fields: Mapping[str, Any], *, note: str = "") -> str:
    """The identity base plate: the August lead, then the packaged identity fields, species included."""
    body = "\n".join(part for part in (field_lines(fields), CAST_BASE_GUARD, _note(note)) if part)
    return compose_generation_prompt(style, CAST_BASE_LEAD, body)


def cast_age_prompt(style: str, age: Mapping[str, Any], *, note: str = "") -> str:
    """Another age of life, edited from the base: the August age preset, then the age's authored body."""
    preset = "\n".join((age_change_prompt("the exact age of life authored below"), CAST_AGE_LOCK))
    body = field_lines({key: age.get(key) for key in CAST_AGE_KEYS})
    return compose_generation_prompt(style, preset, "\n".join(p for p in (body, _note(note)) if p))


def cast_state_prompt(style: str, state: Mapping[str, Any], *, note: str = "",
                      nodes: Mapping[str, Mapping[str, Any]] | None = None, condition: bool = False) -> str:
    """A wardrobe state under the August outfit preset, or a condition laid over the outfit it cites."""
    fields: dict[str, Any] = {key: state.get(key) for key in CAST_STATE_KEYS}
    if isinstance(fields["wardrobe"], dict):
        fields["wardrobe"] = {k: v for k, v in fields["wardrobe"].items() if k not in WARDROBE_LABEL_KEYS}
    fields["carried"] = carried_line(state, nodes)  # the prop's name and look, not its id
    preset = CAST_CONDITION_LEAD if condition else "\n".join((outfit_change_prompt(), CAST_STATE_LOCK))
    return compose_generation_prompt(style, preset, "\n".join(p for p in (field_lines(fields), _note(note)) if p))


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


# Story Atom authors a place as six 60° views: radial (camera in the middle looking out) or orbital
# (camera outside looking in). Those six are the tour, in 2x3 row-major order (the Sep 1 tour).
DEGREE_BEARINGS = ("000", "060", "120", "180", "240", "300")
DEGREE_CELL_SLOTS = ("top left", "top middle", "top right", "bottom left", "bottom center", "bottom right")


def _bearing(value: Any) -> str:
    token = _text(value)
    if token.startswith(("rad_", "orb_")):
        token = token.split("_", 1)[1]
    return f"{int(token):03d}" if token.isdigit() else token


def _bag(raw: Any) -> dict[str, str]:
    return {_bearing(k): _text(v) for k, v in raw.items() if _text(v) and _bearing(k)} if isinstance(raw, dict) else {}


def tour_family(place: Mapping[str, Any]) -> str:
    """Which wrap the tour is drawn for: interior (radial) wins unless the place is exterior-only."""
    radial, orbital = _bag(place.get("radial")), _bag(place.get("orbital"))
    if radial and orbital:
        return "orbital" if place.get("has_exterior") and not place.get("has_interior") else "radial"
    if radial or orbital:
        return "radial" if radial else "orbital"
    return "orbital" if "orbital" in _text(place.get("wrap")).lower() else "radial"


def tour_cells(place: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The six ``(view_id, prose)`` cells in 2x3 order; bearings without authored prose keep an empty prose."""
    family = tour_family(place)
    prefix = "rad" if family == "radial" else "orb"
    bag = _bag(place.get(family))
    return [(f"{prefix}_{bearing}", bag.get(bearing, "")) for bearing in DEGREE_BEARINGS]


def degree_cell_clause(cells: list[tuple[str, str]]) -> str:
    parts = []
    for index, (view_id, prose) in enumerate(cells[:6]):
        family = "radial" if view_id.startswith("rad_") else "orbital"
        sense = "from the centre looking out" if family == "radial" else "from outside looking in"
        parts.append(f"[{DEGREE_CELL_SLOTS[index]} cell: {family} {_bearing(view_id)}° ({sense})"
                     + (f" — {prose}]" if prose else "]"))
    return ", ".join(parts)


def location_tour_prompt(style: str, place: Mapping[str, Any], *, parent: str = "", parent_description: str = "") -> str:
    """The tour sheet: the place's details, then its six degree views on one 21:9 2x3 grid."""
    details = detail_lines(place, PLACE_DETAIL_KEYS)
    if parent:
        details.insert(0, f"Main location: {parent}" + (f" — {parent_description}" if parent_description else ""))
    wrap = ("orbital (from outside looking in)" if tour_family(place) == "orbital"
            else "radial (from the centre looking out)")
    details.append(f"Tour this place as the authored Story Atom {wrap} degree views on a 21:9 2x3 grid. "
                   "Segment and label each cell. " + degree_cell_clause(tour_cells(place))
                   + ". Preserve layout identity across the cells. No people")
    return compose_generation_prompt(style, "", ". ".join(details))
