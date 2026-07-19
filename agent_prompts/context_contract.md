# STORY ATOM INPUT CONTRACT

Treat the supplied material as a deterministic slice of one coalescent DAG.

- `DIRECT TARGET` is the only node or node collection you may create or enrich in this call.
- `ANCESTORS` are binding parent nodes. Preserve their ids and established facts.
- `PARTICIPATING ENTITIES` contains only graph nodes edged to the target. Reference those stable ids; do not mint replacements.
- `ADJACENT CONTINUITY` is read-only prior/following context. Use it to preserve state, time, blocking, and causality without duplicating it.
- `ORIGINAL SOURCE EXCERPT GRID` contains the coordinate-resolved source evidence for sliced calls. Do not claim support from unseen source text.
- Broad partitioning calls may instead receive the complete `SOURCE GRID` because their role is to discover or segment the whole input.

Excerpt edges use these categories:

- `dg` / dialogue: spoken language, edged to its cast speaker.
- `lr` / lore: world rules, history, culture, and exposition.
- `sn` / scene: the full source range owned by a scene.
- `ds` / description: visual description or action evidence.

Every excerpt value is a coordinate object shaped as `{"in":[line,indent],"out":[line,indent]}`. Keep local summaries and staging prose self-contained; coordinates are evidence pointers, not substitutes for required descriptions.
