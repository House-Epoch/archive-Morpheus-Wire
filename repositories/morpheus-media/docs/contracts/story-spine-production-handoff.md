---
permalink: luna-portal/repos/morpheus-media/docs/contracts/story-spine-production-handoff
title: story-spine-production-handoff
type: note
---

# Story spine to production handoff

Status: implementation contract, 2026-10-16. Owner: `morpheus-cloud-mcp`; Electron and Chat Write are read-only design references.

## Purpose
At any canonical Time point, return the people present, their exact speech, their physical actions, and the relevant appearance/reference lineage for downstream Director Boards and video. The six Story Atom levels are discovery context; only canonical, typed facts and explicitly declared relationships govern downstream execution.

## Producers and consumers
- Producer: host-led Story Atom authoring through revision-checked MCP writes.
- Authority: cloud story-node and edge tables, not SDK presentation, exports, or media outputs.
- Reader: `vault_at_time`, scoped context tools and the director/media planners.
- Consumer: media style, reference-plate, Director Board and video jobs, using immutable approved inputs.

## Required at-time projection
For each Time point, construct without guessing:
- `time`: canonical point ID and world-order position, with source/reveal orders separate.
- `cast[]`: canonical Character IDs present at the point.
- `dialogue[]`: stable IDs, speaker ID, exact source text (or explicitly indirect speech), point ID and evidence.
- `movement[]`: stable IDs, actor ID, physical action, point ID, involved cast/props/locations when explicitly linked.
- `references[]`: approved base identity, age stage, wardrobe/state and asset lineage resolved from existing associations only.
- `issues[]`: missing actors, invalid time links, unresolved provenance, ambiguous age/outfit, or missing reference plates.

The currently implemented read projection returns `spine.cast`, `spine.dialogue`, and `spine.movement`. Reference resolution and complete issue reporting are remaining implementation work; downstream code must not assume these fields already exist.

## Determinism and failure semantics
1. World-time ordering takes precedence over source-order and delivery-order when sorting the canonical timeline. Explicit story-order metadata is preferred; legacy point IDs are fallback only.
2. Dialogue and Movement are individually addressable, and their actor/speaker and Time references are mandatory for complete spine records.
3. Reverse lookups and period queries reuse the same canonical references; a read never creates identities or dependencies.
4. Notes (goals, conflicts, arcs, world descriptions) are optional context. They must not prevent a complete core Time read.
5. Evidence is preserved from the source; unresolved or indirect speech is not silently promoted to exact quotation.
6. Every mutation is versioned and idempotent. Changed identities or appearance states mark dependent production assets stale, but do not silently regenerate paid media.
7. Reference plates derive from one canonical Character plus a resolved age stage, Wardrobe and approved parent media.
8. Director Boards may choose framing/blocking, never change what the event, dialogue or movement canon says.

## Release tests
- Persist and reload a Time point with multiple cast members, dialogue lines, movement records and evidence; verify the same associations after restart.
- Query the Time point, a containing period, and each Cast member in reverse.
- Verify chronology when source order, world order and delivery order disagree.
- Refuse wrong-type/missing speaker, actor or Time references atomically; stale write is rejected.
- Verify age-stage/wardrobe/reference selection and absence/unknown handling.
- Produce a Director Board plan whose required inputs refer to canonical spine IDs and approved reference assets.
- Exercise recovery after partial writes and provider failure without losing story canon or double spending.

These are required acceptance criteria, **not** claims of already passing tests or live deployment.