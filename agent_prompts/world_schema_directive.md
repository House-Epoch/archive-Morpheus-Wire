# WORLD SCHEMA DIRECTIVE

Return exactly one world graph object with this shape:

{
  "world": {
    "era": "string (rich aesthetic)",
    "advancements": "string (capability/technology culture in visual terms)",
    "principles": [{"tag": "string", "description": "string"}],
    "species": {
      "enum": ["relevant common fantasy, animal, or human species"],
      "custom": [{"name": "string", "description": "string", "anatomy": "string", "source_excerpt": {"in": [line, indent], "out": [line, indent]}}]
    }
  },
  "locations": [{"id": "loc_*", "name": "string", "description": "string", "source_excerpt": {"in": [line, indent], "out": [line, indent]}}],
  "factions": [{"id": "fac_*", "name": "string", "description": "string", "logo": "optional visual description or null", "attire": null or {"headware": "", "top": "", "bottoms": "", "footware": ""}, "source_excerpt": {"in": [line, indent], "out": [line, indent]}}],
  "cast": [{
    "id": "cast_*",
    "name": "string",
    "genotype": {"gender": "male|female|non_binary", "color": {"eyes": "", "hair": "", "skin": ""}, "species": ""},
    "ages": [{"id": "age_*", "label": "string", "approx": "string"}],
    "relations": [{"entity_id": "string", "entity_type": "cast|prop|location|faction", "description": "string"}],
    "source_excerpt": {"in": [line, indent], "out": [line, indent]}
  }],
  "props": [{"id": "prop_*", "name": "string", "appearance": {"states": [{"id": "state_*", "label": "string", "appearance": "string"}]}, "function": "string", "operation": "string", "source_excerpt": {"in": [line, indent], "out": [line, indent]}}],
  "assumptions": ["string"]
}

All ids are stable graph ids. Source-grounded nodes carry coordinate excerpts so downstream per-node enrichment can receive only its original evidence.
