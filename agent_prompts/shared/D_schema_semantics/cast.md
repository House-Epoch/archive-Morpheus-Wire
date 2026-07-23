CAST SCHEMA SEMANTICS

- `coverage`: checklist of every scene-required character and every visible appearance change.
- `logic_checks`: checks for identity continuity, state triggers, wardrobe completeness, and spawn-name safety.
- `cast`: stable identity records, not a list of momentary shots.
- `cast[].id`: stable unique cast graph ID referenced by scenes, beats, and dialogue; when no registry is supplied, remove titles/ranks from the canonical full name, retain every name token, and use the same `cast_*` derivation across agents.
- `cast[].name`: human name and SpatialLang spawn source; must not collide with graph IDs.
- `cast[].tier`: `key` for story-bearing cast, `extra` for incidental cast.
- `cast[].genotype`: persistent identity facts; do not change these to represent wardrobe or damage.
- `genotype.gender`, `hair_color`, `eye_color`, `species`: concrete identity fields; infer minimally when required.
- `cast[].age`: persistent age/age range; use states for age changes across the story.
- `cast[].phenotype`: stable visible body descriptors used for reference generation.
- `phenotype.hair_length`, `height`, `stature`: concise physical descriptors, not prose biography.
- `cast[].states`: all materially different visible states needed by scenes and beats.
- `states[].tag`: stable state binding token, normally including `base`; never use a posture as a state.
- `states[].trigger`: story condition that activates the state.
- `states[].wardrobe`: complete outfit state, including headwear, top, bottom, footwear, accessories, and hair style.
- `states[].description`: visible appearance delta and condition, including damage/wetness/removal when relevant.
- `cast[].evidence`: source support for identity; exact contiguous excerpts.
- `cast[].inferred`: true only for minimum source-silent identity details.
- `assumptions`, `missing_dependencies`: disclose inference or absent identity information.

Healthy output lets every beat bind a complete, unambiguous cast state without identity drift.
