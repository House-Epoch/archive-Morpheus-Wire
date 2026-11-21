---
name: graph-enrichment
description: After the build, asks Story Atom to enrich the graph with each cast member's look, outfits, condition changes, how places look scene by scene and how people move; runs in the background, reruns or reads status on request.
type: skill
status: active
tags: [studio, graph-enrichment, story-atom, background]
relatedTo: [pre-graph, graph-note]
---

# graph-enrichment

## What it does
The Studio side of graph enrichment. Story Atom owns the engine (windows over the source, model calls, consolidation, graph writes; tool `story_atom_enrich_start`). This skill only starts that run, follows it with `story_atom_run` every 5 seconds until it ends, drops the story cache, and tells the chat when it started and when it finished (with the counts written). Nothing it writes is checked or corrected here. Items the source does not state are tagged `inferred` by the engine; the chat marks them "(inferred)".

## When to use it
- It starts by itself when the build finishes with status done (env `GRAPH_ENRICH_AUTOSTART=0` turns that off). Cloud builds included.
- When the person asks to redo the look, outfit, condition or movement pass (run with force), or asks where it stands (status).

## Inputs
`{ project_id, action: 'start' | 'status', force? }`. Chat: the open project; `force` only to run again after one finished.

## Outputs
start: `{ project, status: 'running', run, started }` or the live run with `already_running: true`. status: `{ status: 'none' | 'running' | 'done' | 'failed' | 'blocked', run, enrichment: { windows, calls, counts_before, counts_after, written } }`.

## How to run it
Entry `graphEnrichment({ ctx, action, force })`, `startEnrichment(...)` and `enrichmentStatus(...)` in `index.mjs`. Server: `POST /studio-api/enrich { project, force? }`, `GET /studio-api/enrich?project=`. One live run per project (a second start returns the first).

## Conversation-driven operation
For the chat agent. The person never sees runs, windows or graph words.
- It runs by itself after the build. When a notice says it started, say in a few plain words that the looks, outfits and movement are being filled in and nothing needs deciding.
- When a notice says it finished, say what was added only from the notice's counts, and that anything marked inferred came from reading between the lines, not the text, so the person can correct it.
- Redo only when the person asks: skill run graph-enrichment, action start, force true. Ask where it stands: action status. Never say it is finished unless status says done.

## Errors and what they mean
- `pregraph_not_allowed` (403): the person is not on the allowlist. `not_found` (404): the run belongs to someone else.
- failed / blocked: Story Atom ended the run without finishing; the chat is told and the cache is refreshed anyway.
