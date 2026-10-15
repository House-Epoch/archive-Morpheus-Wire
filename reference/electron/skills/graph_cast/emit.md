# Live Story & Cast Graphing: shapes

## Action Block (`morpheus-actions`)

Single node upsert:
```json
{
  "type": "graph_node",
  "cid": "cast_elena",
  "node_type": "cast",
  "fields": {
    "name": "Elena Vance",
    "role": "Protagonist",
    "archetype": "Chrono-Navigator",
    "appearance": "Late 20s, hazel eyes, silver-streaked crop",
    "wardrobe": "Weathered navy oilskin trench coat",
    "voice": "Measured contralto",
    "motivations": "Recover the resonance cylinder"
  },
  "body": "Optional extended prose profile.",
  "edges": [
    { "to_cid": "loc_harbour_lock", "type": "located_at" },
    { "to_cid": "prop_resonance_cylinder", "type": "carries" }
  ],
  "reason": "Creator described protagonist Elena"
}
```

Batch node upsert:
```json
{
  "type": "graph_node",
  "nodes": [
    { "cid": "cast_elena", "node_type": "cast", "fields": { "name": "Elena Vance", "role": "Protagonist" } },
    { "cid": "loc_harbour_lock", "node_type": "location", "fields": { "name": "The Harbour Lock", "atmosphere": "Rain-slick basalt and sodium fog" } }
  ]
}
```

## CLI Output (`python -m cli.morpheus_cli graph-node`)

```json
{
  "ok": true,
  "path": ".../story_atom/proj_id/graph/project_graph.json",
  "backup": ".../story_atom/proj_id/graph/backups/project_graph_prev_20261013T220000Z.json",
  "reason": "CLI graph-node",
  "actor": "morpheus",
  "changedCids": ["cast_elena"]
}
```
