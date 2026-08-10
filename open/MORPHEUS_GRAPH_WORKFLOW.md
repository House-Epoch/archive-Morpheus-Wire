# Morpheus graph-level media workflow

Machine document: `graph/narrative_graph.v5.json`  
Loop: **edit (inject) → dirty cascade → run_dirty_media**

## Tools (Morpheus chat / project tools)

| Tool | Purpose |
|------|---------|
| `update_graph_node` | Inject field edits over authored nodes (survives SA re-author) |
| `list_graph_dirty` | Read `graph.dirty` ledger |
| `preview_dirty_cascade` | Plan cascade for one node **without** writing or spending |
| `run_dirty_media` | Render dirty media in order: entity → frame → clip → page |
| `regenerate_*` | Single-target re-render (also marks dirty via `render_target`) |

## SDK

```python
from pipeline.agent.graph_sdk import GraphSDK
from pipeline.agent.render_v5 import list_dirty, run_dirty_media

sdk = GraphSDK(project_dir)
receipt = sdk.edit("entity", "cast_mei", {"phenotype": {"hair": "auburn"}}, reason="user")
# receipt.dirty → planned cascade (also saved on graph.dirty)
list_dirty(project_dir)
run_dirty_media(project_dir)  # spends only when providers + grant allow
```

## Guarantees

1. Injects never overwrite authored SA nodes; they layer on top.
2. Every successful inject auto-merges `plan_dirty` into the same file save.
3. `run_dirty_media` always passes `dirty_only=True` + explicit `only` targets.
4. Empty dirty ledger → no pipeline load / no spend.
