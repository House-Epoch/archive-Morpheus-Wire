# Studio skills

| Skill | Entry | Route | Doc |
|---|---|---|---|
| pre-graph | `preGraph()` in `pre-graph/index.mjs` | `POST /studio-api/pregraph`, `GET /studio-api/pregraph/:id`, `POST /:id/approve`, `DELETE /:id` | [pre-graph/SKILL.md](pre-graph/SKILL.md) |
| graph-note | `graphNote(loop, {...})` in `graph-note/index.mjs` | `POST /studio-api/graph-note/:project/start`, `GET /studio-api/graph-note/:project`, `POST /studio-api/graph-note/:project/inbox` | [graph-note/SKILL.md](graph-note/SKILL.md) |

Both are thin wrappers over the existing pipeline (`studio/pregraph.mjs`, `studio/skill/graph-note.mjs`). pre-graph spends only after the person's Approve press.
