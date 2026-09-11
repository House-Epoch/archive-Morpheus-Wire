---
aliases: [architecture shape, three layers, target architecture]
tags: [type/concept, area/architecture, project/morpheus-wire]
updated: 2026-09-10
---
# Architecture Shape

Three layers, one durable store, no second graph.

```text
┌──────────────────────────────────────────────────────────────────────┐
│ STUDIO SHELL  (apps/morpheus-studio — design frozen)                 │
│ tabs · timeline · gates · assistant chat · signed-URL media          │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ HTTPS + WS to one origin
┌───────────────────────────────▼──────────────────────────────────────┐
│ GATEWAY  (web/gateway_app — stateless, N replicas)                    │
│ auth · tenancy · project list/workspace reads · enqueue · sign URLs   │
│ assistant chat as a bounded request · no child processes              │
└──────────────┬──────────────────────────────────┬────────────────────┘
               │ Postgres + Storage                │ jobs table
┌──────────────▼──────────────┐     ┌──────────────▼────────────────────┐
│ SUPABASE (only durable      │     │ WORKER  (workers/… — N replicas)  │
│ state): projects · jobs ·   │◀────│ claim → hydrate → Story Atom stage │
│ assets index · approvals ·  │     │ → spend-gated render → stamp →    │
│ authorizations · wallets ·  │     │ upload → complete                  │
│ buckets                     │     └──────────────┬────────────────────┘
└─────────────────────────────┘                    │ subprocess
                                     ┌─────────────▼─────────────────────┐
                                     │ STORY ATOM (vendors/story_atom)    │
                                     │ authors graph + media leaves       │
                                     └───────────────────────────────────┘
```

## Ownership

| Concern | Owner |
|---|---|
| Story: world, cast, scenes, beats, `chr_`, `frame_` / `panel_` / `page_` grouping, dialogue, movement | Story Atom |
| Film prompting and clip direction; comic panel prompting and page architecture | Morpheus Directors ([[ADR-009 Director agents steer prompts on the Morpheus side]], [[ADR-012 Comic panel and page direction]]) |
| Gates, scheduling, retries, spend, billing, storage, delivery, editing UI, assistant | Morpheus Wire |
| Rendering providers | Morpheus handlers; comic Page Composer places accepted panels and lettering |
| Durable state | Supabase (Postgres rows, Storage objects) |
| Anything on a pod's disk | a cache, rebuildable from Supabase |

## The five rules the shape enforces

1. Story Atom is the only story model ([[ADR-001 Story Atom is the only story model]]).
2. Supabase is the only durable state ([[ADR-002 Supabase is the only durable state]]).
3. Gateway reads, worker writes, no per-project process ([[ADR-003 Gateway reads, worker writes, no sidecar]]).
4. Verifiers are advisory ([[ADR-004 Verifiers are advisory]]).
5. The Studio's design is frozen; only behaviour changes ([[ADR-005 Studio design is frozen]]).

Refinements ratified after the redesign: [[ADR-008 Timeline player is an editor transport]],
[[ADR-009 Director agents steer prompts on the Morpheus side]] (Story Atom authors,
Morpheus directs, handlers render), [[ADR-011 One runtime architecture]],
[[ADR-012 Comic panel and page direction]] (panel then page; composer letters).

Detail per layer: [[Gateway]] · [[Worker and Job Lifecycle]] · [[Story Atom Runner]] ·
[[Media Layer]] · [[Data Model]] · [[Storage and CDN]] · [[Studio Frontend]].
What changes from the as-built system: [[Redesign Shape]].
