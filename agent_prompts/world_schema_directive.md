# WORLD SCHEMA DIRECTIVE

Return exactly one world graph object with this shape:

{
  "world": {
    "era": "string (rich aesthetic of the time period)",
    "advancements": "string (capability/technology culture in visual terms)",
    "principles": [{"tag": "string", "description": "string"}],
    "species": {
      "enum": ["relevant common fantasy, animal, or human species"],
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
    "description": "string (grounding overview of the main location)",
    "interior": null | {
      "sub_locations": [{
        "id": "subloc_*",
        "name": "string (e.g. kitchen, hallway, shop floor)",
        "north_view": "string (what is seen / what is there looking north)",
        "west_view": "string",
        "east_view": "string",
        "south_view": "string"
      }]
    },
    "exterior": null | {
      "sub_locations": [{
        "id": "subloc_*",
        "name": "string (e.g. front yard, alley, pier face)",
        "north_view": "string",
        "west_view": "string",
        "east_view": "string",
        "south_view": "string"
      }]
    },
    "scale": {
      "enum": "world|galaxy|country|building|home|city|region|null",
      "custom": null | {"name": "string", "description": "string (scope description)"}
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

## Location rules (binding)
- Each entry is a **main_location** (stable `loc_*` id + name + description).
- Interior and exterior hold **sub_locations**, each with four relational views (N/W/E/S).
- Default orientation: interior enter=north / exit=south; exterior front=north / back=south.
- Outdoor-only: `"interior": null`. Indoor-only: `"exterior": null`. Mixed: both objects with at least one sub_location each.
- When `scale.enum` is set and sufficient, `"custom": null`. Never emit empty custom name/description strings.
- View strings must be visual and concrete (materials, light, objects, spatial cues) — not stubs.
- **Neutral base state:** no cast, no temporary props, no story events, no temporary environmental conditions in location descriptions or views. Base architecture and lasting geography only.

All ids are stable graph ids. Source-grounded nodes carry coordinate excerpts so downstream per-node enrichment can receive only its original evidence.
