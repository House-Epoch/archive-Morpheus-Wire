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
        look = physical((prop or {}).get("description") or (prop or {}).get("appearance"))
        parts.append(f"{label}: {look}".strip(": "))
    return "; ".join(parts)


def _with_note(parts: list[str], note: str) -> str:
    if _text(note):
        parts.append(f"Director note: {_text(note)}")
    return ". ".join(part for part in parts if part)


# Sentences Story Atom writes about its own reasoning ("an authored continuity choice, not a source
# measurement"); an image model reads them as content, so the base plate drops them.
_META = re.compile(r"\b(source|authored|established|continuity|interpretation|implied|evidence)\b", re.I)
HUMAN_SPECIES = frozenset({"person", "people", "human", "humans", "human being", "homo sapiens"})
# The base plate is the bare body: what the person wears, holds or does belongs to their states.
CAST_BASE_GUARD = "Hands empty and relaxed at the sides; no props, outerwear, uniform or work gear"
# Body fields in plate order; the age node owns the body, the cast node adds what it alone authors.
CAST_BODY_KEYS = ("description", "build", "height", "face", "eyes", "hair", "skin", "marks")


def physical(text: Any) -> str:
    """The text without the sentences that talk about sources and authorship."""
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", _text(text)):
        if _META.search(sentence):  # "165 cm barefoot; an authored measurement" keeps "165 cm barefoot"
            sentence = sentence.split(";", 1)[0].strip() + "." if ";" in sentence else ""
            sentence = "" if _META.search(sentence) else sentence
        if sentence:
            kept.append(sentence)
    return " ".join(kept).strip()


def _is_human(cast: Mapping[str, Any], nodes: Mapping[str, Mapping[str, Any]]) -> bool:
    raw = cast.get("genotype") or cast.get("species")
    cid = _text(raw.get("species") or raw.get("id") if isinstance(raw, dict) else raw).split(",", 1)[0].strip()
    name = _text((nodes.get(cid) or {}).get("name")) or cid.removeprefix("spc_").replace("_", " ")
    return not name or name.lower() in HUMAN_SPECIES


def cast_base_prompt(style: str, cast: Mapping[str, Any], age: Mapping[str, Any] | None = None, *,
                     note: str = "", live: bool = False, nodes: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    """The identity base plate: the bare body from the cast and its age, then coloring.

    No name (a role name such as "The courier" draws the job's gear) and, for people, no species
    line: a human species node is story prose (what they carry and wear), not anatomy.
    """
    nodes, age = nodes or {}, age or {}
    who = " ".join(p for p in (_text(age.get("band") or age.get("label")), _text(cast.get("gender"))) if p)
    lines = [f"person: {who}"] if who else []
    # The age node holds the full body; the cast's summary would only describe the same face twice.
    keys = [k for k in CAST_BODY_KEYS if k != "description" or not (age.get("build") or age.get("face"))]
    for key in keys:
        parts = [physical(src.get(key)) for src in (cast, age) if not isinstance(src.get(key), (dict, list))]
        text = " ".join(dict.fromkeys(p.rstrip(".") + "." for p in parts if p)).rstrip(".")
        if text:
            lines.append(f"{key}: {text}")
    if not _is_human(cast, nodes):
        lines.append(physical(species_line(cast, nodes)))
    lines += [color_line(cast), CAST_BASE_GUARD]
    body = _with_note(lines, note) or _text(cast.get("cid"))
    return compose_generation_prompt(style, CAST_BASE_LEAD, body)


def cast_age_prompt(style: str, name: str, age: Mapping[str, Any], *, note: str = "") -> str:
    """Another age of life: the age-change preset with the age label; the base image is the person."""
    label = _text(age.get("band") or age.get("label") or age.get("name") or age.get("stage")) or "this age of life"
    return compose_generation_prompt(style, age_change_prompt(label), _with_note([], note))


def cast_state_prompt(style: str, name: str, state: Mapping[str, Any], *, note: str = "",
                      nodes: Mapping[str, Mapping[str, Any]] | None = None, condition: bool = False) -> str:
    """A wardrobe state (the outfit-change preset, then its garments), or a condition laid over one."""
    details = [physical(line) for line in detail_lines(state, STATE_DETAIL_KEYS)]
    carried = carried_line(state, nodes)
    if carried:
        details.append(f"carried: {carried}")
    body = _with_note(details, note) or _text(state.get("cid"))
    return compose_generation_prompt(style, CAST_CONDITION_LEAD if condition else outfit_change_prompt(), body)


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
