# WORLD SCHEMA DIRECTIVE (Phase 1 output)

Return exactly one world graph object with this shape.  
Note: the top-level **Schema Graph** in the northstar is the **final coalesced graph** (after enrich). Phase 1 locations scaffold sub_locations as **name + id only** — views are filled in Phase 3.

## CRITICAL PLACEMENT (entities are siblings of `world`, not children)

`cast`, `locations`, `props`, `factions`, and `cultures` MUST be **top-level arrays** next to `"world"`.  
**Do NOT nest them inside `"world"`.** If you nest them, enrich + wiki will drop every entity (dashboard Cast/Props/Locations = 0).

Correct:
```json
{ "world": { "era": "...", "advancements": "...", "principles": [], "species": {} }, "cast": [...], "locations": [...], "props": [...], "factions": [...], "cultures": [...] }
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
    "aliases": ["every other spelling the source uses for this place"],
    "prop_id": "prop_* when this location is the inside of an object the story enters, else null",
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
    "aliases": ["every other spelling the source uses — 'the Watch' for Harbour Watch"],
    "description": "string (organizations: work, teams, armies, labels, etc.)",
    "logo": "optional visual description or null",
    "attire": null | {"headware": "", "top": "", "bottoms": "", "footware": ""},
    "culture_ids": ["cul_* whose hands cut this mandate"],
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "cultures": [{
    "id": "cul_*",
    "name": "string",
    "aliases": ["what this people call themselves, and what others call them"],
    "description": "string (who these people are and what they value, in terms that show)",
    "aesthetic": {
      "silhouette": "", "palette": "", "materials": "", "motifs": "",
      "ornament": "", "craft": "", "grooming": "", "architecture": ""
    },
    "dress": {
      "everyday":   {"headware": "", "top": "", "bottoms": "", "footware": ""},
      "labor":      {"headware": "", "top": "", "bottoms": "", "footware": ""},
      "formal":     {"headware": "", "top": "", "bottoms": "", "footware": ""},
      "ceremonial": {"headware": "", "top": "", "bottoms": "", "footware": ""}
    },
    "codes": [{"marker": "what is worn", "meaning": "what it says"}],
    "customs": ["string"],
    "taboos": ["what is never worn, uncovered or shown"],
    "members": ["cast_*"],
    "locations": ["loc_*"],
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "cast": [{
    "id": "cast_*",
    "name": "string",
    "aliases": ["SPEAKER CUE", "short name", "nickname", "the full name if the id does not carry it"],
    "genotype": {
      "gender": "male|female|non_binary",
      "color": {"eyes": "", "hair": "", "skin": ""},
      "species": ""
    },
    "ages": [{"id": "age_*", "label": "string", "years": 0, "approx": "string"}],
    "culture_ids": ["cul_* this person is of — their wardrobe is cut in this idiom at Phase 3"],
    "relations": [{
      "entity_id": "string",
      "entity_type": "cast|prop|location|faction|culture",
      "description": "how this cast relates/edges to the other entity"
    }],
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "props": [{
    "id": "prop_*",
    "name": "string",
    "aliases": ["every other spelling the source uses for this object"],
    "location_id": "loc_* when the story goes inside this object, else null",
    "appearance": {
      "states": [{"id": "state_*", "label": "string", "appearance": "string"}]
    },
    "function": "string",
    "operation": "string",
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "assumptions": ["string"]
}

## Objects the story goes inside (binding)

A shuttle, ship, carriage, train car, lift, tent or mech that the story puts a character **inside**
is **two nodes**: a `prop_*` for the object seen from outside (its appearance, states, function,
operation) and a `loc_*` for the interior (sub_locations and, at Phase 3, six views). Link them with
`prop.location_id` and `location.prop_id`.

The test: **does a scene happen inside it?** If yes, both nodes. If it is only ever seen from
outside — a cart on a road, a ship on the horizon — the prop alone is correct.

Declaring only the prop is the most common way a setting goes missing, and it cannot be repaired
downstream: the phases after you still have to place those shots, and with no interior to point at
they anchor them to the nearest location that does exist.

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

## Names and aliases (binding — you are the only phase that can declare them)

Every id in this document is one you mint, and CANONICAL NAMING in the output mandate governs how.
Two things are specific to this phase:

- **`aliases` is required wherever the source uses more than one spelling** — on cast, locations,
  props, factions and cultures alike. The speaker cue, the short name, the nickname, the full name
  when the id does not carry it. It is the only channel that makes downstream resolution
  deterministic rather than inferred, and no later phase can add one: enrich, scenes, beats and
  frames all *point at* what you declare here.
- **Walk your own lists before you close the JSON.** Two entities that answer to the same word
  resolve to neither, and you are the only phase that can see both at once. Where `Lyra Alsire` and
  `Commander Lyron Alsire` share `Alsire`, give each a separating alias and list the shared surname
  on neither.

## Cast ages (binding)
- Never omit characters presented or implied by source; name or assign stable names.
- Declare ages here with node field **`id`** (`ages[].id`, `label`, optional `years`/`approx`) — permanent timeline anchors (cast_age nodes).
- Do **not** emit wardrobe/state dossiers on ages; Phase 3 Cast Agent expands each declared age into story-implied **states** under that age.
- **ID contract:** world ages use **`id`**; enrich + pointers use **`age_id`** with the **same value**. States use **`id`** on the state node and **`state_id`** on pointers (`cast_age_state`).

## Species
- Prefer common single-word enum values from the SPECIES ENUM directive.
- Use `custom[]` only when no enum word fits.

## Cultures (binding)
- Declare one per people whose look the piece shows; a world with a single culture still declares it.
- `dress` is the field the channel exists for — a culture without it reaches no shot. Fill only the registers the story visits, and write each as a rule rather than one person's outfit.
- Edge membership: `cast.culture_ids[]` or `cultures[].members[]` (either direction is accepted).
- Ids are `cul_*` and stable; Phase 3 wardrobe points at them via `wardrobe.culture_id`.

All ids are stable graph ids. Source-grounded nodes carry coordinate excerpts (or short tokens `dg:L12-L14`) so downstream enrichment can receive only its original evidence.
