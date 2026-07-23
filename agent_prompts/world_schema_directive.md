# WORLD SCHEMA DIRECTIVE (Phase 1 output)

Return exactly one world graph object with this shape.  
Note: the top-level **Schema Graph** in the northstar is the **final coalesced graph** (after enrich). Phase 1 locations scaffold sub_locations as **name + id only** — views are filled in Phase 3.

## CRITICAL PLACEMENT (entities are siblings of `world`, not children)

`cast`, `locations`, `props`, and `factions` MUST be **top-level arrays** next to `"world"`.  
**Do NOT nest them inside `"world"`.** If you nest them, enrich + wiki will drop every entity (dashboard Cast/Props/Locations = 0).

Correct:
```json
{ "world": { "era": "...", "advancements": "...", "principles": [], "species": {} }, "cast": [...], "locations": [...], "props": [...], "factions": [...] }
```

Wrong (entities will be lost):
```json
{ "world": { "era": "...", "cast": [...], "locations": [...] } }
```

{
  "world": {
    "era": "string (rich aesthetic of the time period)",
    "advancements": "string (capability/technology culture in visual terms)",
    "principles": [{"tag": "string", "description": "string"}],
    "species": {
      "enum": ["relevant common single-word species from SPECIES ENUM"],
      "custom": [{
        "name": "string",
        "description": "string (lore; may use excerpt coordinates)",
        "anatomy": "string (physical traits / physiology)",
        "source_excerpt": {"in": [line, indent], "out": [line, indent]}
      }]
    }
  },
  "locations": [{
    "id": "loc_*",
    "name": "string",
    "description": "string (grounding overview of the main location — highest-level identity/feel)",
    "scale": {
      "enum": "world|galaxy|country|building|home|city|region|null",
      "custom": null | {"name": "string", "description": "string (scope description)"}
    },
    "interior": null | {
      "sub_locations": [{
        "id": "subloc_*",
        "name": "string (e.g. kitchen, hallway, shop floor)"
      }]
    },
    "exterior": null | {
      "sub_locations": [{
        "id": "subloc_*",
        "name": "string (e.g. front yard, alley, pier face)"
      }]
    },
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "factions": [{
    "id": "fac_*",
    "name": "string",
    "description": "string (organizations: work, teams, armies, labels, etc.)",
    "logo": "optional visual description or null",
    "attire": null | {"headware": "", "top": "", "bottoms": "", "footware": ""},
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "cast": [{
    "id": "cast_*",
    "name": "string",
    "genotype": {
      "gender": "male|female|non_binary",
      "color": {"eyes": "", "hair": "", "skin": ""},
      "species": ""
    },
    "ages": [{"id": "age_*", "label": "string", "years": 0, "approx": "string"}],
    "relations": [{
      "entity_id": "string",
      "entity_type": "cast|prop|location|faction",
      "description": "how this cast relates/edges to the other entity"
    }],
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "props": [{
    "id": "prop_*",
    "name": "string",
    "appearance": {
      "states": [{"id": "state_*", "label": "string", "appearance": "string"}]
    },
    "function": "string",
    "operation": "string",
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "assumptions": ["string"]
}

## Location rules (Phase 1 binding)
- Each entry is a **main_location** (stable `loc_*` id + name + description + scale).
- Interior/exterior are **boolean-applicable**:
  - yes → `{ "sub_locations": [ { "id", "name" }, ... ] }` only
  - no → JSON `null`
- **Forbidden in Phase 1:** six directional views on sub_locations — `northwest_view`, `north_view`, `northeast_view`, `southeast_view`, `south_view`, `southwest_view` (and legacy `west_view`/`east_view`). Phase 3 Location Agent fills these **per sub_location**.
- Decompose main locations into story-contacted or common sub_locations with stable ids.
- Outdoor-only: `"interior": null`. Indoor-only: `"exterior": null`. Mixed: both with at least one sub_location each.
- When `scale.enum` is set and sufficient, `"custom": null`.
- Main `description` is neutral base-state overview only (no cast, temporary props, story events).

## Cast ages (binding)
- Never omit characters presented or implied by source; name or assign stable names.
- Declare ages here with node field **`id`** (`ages[].id`, `label`, optional `years`/`approx`) — permanent timeline anchors (cast_age nodes).
- Do **not** emit wardrobe/state dossiers on ages; Phase 3 Cast Agent expands each declared age into story-implied **states** under that age.
- **ID contract:** world ages use **`id`**; enrich + pointers use **`age_id`** with the **same value**. States use **`id`** on the state node and **`state_id`** on pointers (`cast_age_state`).

## Species
- Prefer common single-word enum values from the SPECIES ENUM directive.
- Use `custom[]` only when no enum word fits.

All ids are stable graph ids. Source-grounded nodes carry coordinate excerpts (or short tokens `dg:L12-L14`) so downstream enrichment can receive only its original evidence.
