# STORY ATOM INPUT CONTRACT

**Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.**

Treat the supplied material as a deterministic slice of one coalescent DAG. Do not request or invent the whole project graph when a slice is provided.

## Slice labels (binding)

- `DIRECT TARGET` — the only node or node collection you may create or enrich in this call.
- `ANCESTORS` — binding parent nodes. Preserve their ids and established facts.
- `PARTICIPATING ENTITIES` — only graph nodes edged to the target. Reference those stable ids; do not mint replacements.
- `DECLARED NAMES` — every word that reaches a minted entity id: the ids, the declared names and the aliases, per family. **Select from it.** A handle marked as shared reaches two entities and therefore resolves to neither; use the id instead. Where this block is present, an id you write that is not in it reaches nothing.
- `ADJACENT CONTINUITY` — read-only prior/following context. Use it to preserve state, time, blocking, and causality without duplicating it.
- `ORIGINAL SOURCE EXCERPT GRID` — coordinate-resolved source evidence for sliced calls. Do not claim support from unseen source text.
- `THIS CALL` — the part of the slice that belongs to this call alone: the direct target, the entities and continuity resolved for it, and any staging or per-call material it is held to. Everything above it is shared with the sibling calls of the same parent. Ids you would otherwise stamp are set by the pipeline, which knows which node it asked about.
- `CALL DIRECTIVE` — **binding instructions for this call**, delivered at the end of the user message rather than in the system prompt. It carries the ids you must set, the band you are held to, and any faults a previous pass left behind. Treat it with exactly the authority of the role prompt: it is your instruction, not context.

Blocks arrive most-stable-first, so a shared block reaches you in the same words it reached your siblings. That ordering is what keeps the shared material cacheable; it is not a ranking of importance, and a block does not bind less for arriving late.

## Schema example forms

When a `SCHEMA EXAMPLE` (or `*_graph_example.json`) is supplied, treat it as the **shape contract** for your JSON output — field names, pointer shapes (`cast_age_state`, `prop_state`), and nesting. Fill with this story's content; do not copy example prose.

## Excerpt categories + ASCII tokens

- `dg` / dialogue: spoken language, edged to its cast speaker (`cast_age_state` when known).
- `lr` / lore: world rules, history, culture, and exposition.
- `sn` / scene: the full source range owned by a scene.
- `ds` / description: visual description or action evidence.

### Preferred coordinate object
```json
{"in":[line,indent],"out":[line,indent],"cat":"dg"}
```

### Short ASCII forms (token-saving)
Also accepted anywhere an excerpt pointer is allowed:
- `dg:L12-L14` — lines 12 through 14
- `ds:L3` — single line
- `lr:[10,0]-[12,5]` — line+indent range
- `sn:01` — registry short id once assigned by the pipeline

The pipeline **mechanically resolves** tokens to source text, stamps `text` + `token` on edges, and stores a project registry at `source/excerpts.json`. Use tokens to avoid pasting long quotes; still write required staging prose fields.
