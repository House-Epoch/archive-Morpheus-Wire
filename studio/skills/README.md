# Studio skills

| Skill | Entry | Route | Doc |
|---|---|---|---|
| pre-graph | `preGraph()` in `pre-graph/index.mjs` | `POST /studio-api/pregraph`, `GET /studio-api/pregraph/:id`, `POST /:id/approve`, `DELETE /:id` | [pre-graph/SKILL.md](pre-graph/SKILL.md) |
| graph-note | `graphNote(loop, {...})` in `graph-note/index.mjs` | `POST /studio-api/graph-note/:project/start`, `GET /studio-api/graph-note/:project`, `POST /studio-api/graph-note/:project/inbox`, `GET /studio-api/graph-note/:project/receipt/:id` | [graph-note/SKILL.md](graph-note/SKILL.md) |

Both are thin wrappers over the existing pipeline (`studio/pregraph.mjs`, `studio/skill/graph-note.mjs`). pre-graph's HTTP route starts a run at once; the chat path starts it unapproved and spends only after the person's Approve press. pre-graph runs Graph Binding (MVG) by default on both the route and chat; see pre-graph/SKILL.md for the known `mvg`-after-guarded-failure caveat.
