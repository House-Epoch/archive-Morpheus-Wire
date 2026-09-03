---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-03
supersedes: Creation Engine vault "Decision — Story model is Story Atom only" (2026-08-12) and its "sealed v5 snapshot" compromise
---
# ADR-001 Story Atom is the only story model

## Decision

Morpheus Wire keeps no story graph of its own. Story is the vendored Story
Atom package, read directly through `pipeline/storyatom/graph_handle.py`.
There is no translation into a second model, no in-process authoring engine,
and — as of today — **no read fallback** for projects authored by the retired
engines. The product owner's words: "the narrative v5 graph is entirely
retired and I vote to remove it entirely, no legacy fallback for it."

## Context

Two story models meant two writers for every socket and a copy that could be
empty while Story Atom had authored a complete project; the 2026-08-11 comic
died reading the copy. On 2026-09-03 the import graph showed the v5 engine
alive only through two one-dataclass imports, and 84 v5-only projects (71
owned by the product owner's own account) had not been touched since July.

## Consequences

- Deleted: `pipeline/graph/v5`, `GraphStore` and the v3 schema, `translate`,
  `import_v5`, `legacy_v5`, the ensemble engine, the Stage 0–7 orchestrator,
  the v5 workspace projections, the agent's v5 render bridge.
- v5-only projects are flagged `archived_v5` by migration
  `20260903090000_archive_v5_projects.sql`, hidden from the list, 410 on open.
- Every reader of story facts uses `StoryAtomGraph`; every writer of story is
  Story Atom or `pipeline/storyatom/graph_edit.py` (user edits with backups).
- Any future "compatibility" reader for `narrative_graph*.json` is a defect.

Related: [[Story Atom Runner]] · [[Deletion Ledger]] · [[ADR-006 Retire v5 authoring and the prompt library]]
