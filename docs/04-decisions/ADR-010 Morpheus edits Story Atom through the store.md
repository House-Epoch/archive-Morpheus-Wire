---
aliases: [ADR-010, story edits through the store, patch sets]
tags: [type/decision, area/agent, area/story-atom, project/morpheus-wire, status/accepted]
updated: 2026-09-03
---
# ADR-010 Morpheus edits Story Atom through the store

## Status

Accepted 2026-09-03. Implemented by [[WP-11 Morpheus Assistant]] step S2.

## Context

Morpheus's graph tools (`update_graph_node`, `plan_commit`) write to
`graph/project_graph.json` through `pipeline/storyatom/graph_edit.py`. That
file is Story Atom's *projection*: the runner authors from `store.db`
(`pipeline/storyatom/adapter.py:1426` refuses to resume a wave from the JSON),
and every stage re-exports the JSON from the store afterwards
(`adapter.py:1430`, vendor `storyatom/package/render.py:98`). A story edit
made in chat before the next stage is therefore overwritten by that stage.
The module docstring in `graph_edit.py` assumes the opposite, which is how
the gap went unnoticed.

Story Atom already has the right write: `AssistantSDK.edit / propose / apply`
(`vendors/story_atom/storyatom/assistant/sdk.py:542`, `:598`, `:648`) writes a
patch row per field, **locks** the field so a re-run of the owning wave keeps
it, and marks dependents stale without cascading.

## Decision

1. A Morpheus story edit is a **patch set** in the vendor's shape: one field
   per patch, `before` and `after`, blast radius, written to
   `story_atom/<sandbox>/asks/ask_NNNN.json` so the vendor CLI can read it.
2. The gateway **proposes** and, on approval, patches the projection for
   immediate display with a `pending_store_apply` marker. It never opens
   `store.db` for writing.
3. The **worker applies** the patch set to `store.db` with
   `AssistantSDK.apply` (lock + stale), re-exports the projection and
   packages, and syncs.
4. **Every stage job drains pending patch sets before running a wave.** An
   edit made before Script is in the store when Script runs.

## Consequences

- Edits survive downstream waves and re-runs; the audit trail is the
  store's patch rows, not a backup file.
- `graph_edit.py` remains for projection display and for production-state
  concerns, not as the story write path.
- Two writers to the projection (gateway patch, worker re-export) are
  reconciled by the marker: a re-export clears it when the store carries the
  value.
- Gateway reads, worker writes ([[ADR-003 Gateway reads, worker writes, no sidecar]]) holds for story edits too.

Related: [[ADR-001 Story Atom is the only story model]] · [[WP-11 Morpheus Assistant]]
