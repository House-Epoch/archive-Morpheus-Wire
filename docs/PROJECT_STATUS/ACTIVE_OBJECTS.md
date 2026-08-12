# Active Project Objects

This page is the compact status index for contributors. Detailed product and
runtime authority remains in the active architecture documents.

## Active

- Product contract: `docs/morpheus_wire_v0.2.1.md`
- Authored project graph: the vendored Story Atom package under
  `story_atom/<sandbox>/graph/project_graph*.json`
- Morpheus production state: `graph/production_state.json`, keyed by authored
  Story Atom CIDs and durably mirrored through Postgres/Object Storage
- Native Story Atom media/runtime entrypoints: `pipeline/storyatom/` and
  `pipeline/media/`
- Native spatial runtime: `pipeline/spatial/`
- Hosted queue worker: `workers/supabase_pipeline_worker.py`
- Gateway and sidecar: `web/gateway_app.py`, `web/sidecar_app.py`
- Workflow integrity: `pipeline/kernel/`, `observability/`, and
  `docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md`

## Compatibility

The Stage 0-7 renderer, narrative-graph v3/v4/v5 readers, manifest language,
and phase-2 node-REP path remain only for projects that do not contain a Story
Atom graph package. Active Story Atom projects do not author, hydrate, snapshot,
restyle, generate references from, or project Studio media through
`graph/narrative_graph.v5.json`.

## 2026-08-12 production-readiness checkpoint

- Comic artifact reconciliation reports the existing three pages plus ZIP/PDF
  export as complete, independent of its historical failed queue row.
- Film reconciliation reports partial video generation rather than timeline or
  final review: two canonical MP4 files exist, one of which is flagged
  `dialogue_incomplete` by its Whisper audit, against 34 authored clip units.
- Story Atom Wave 9 now authors a distinct prompt plan per frame/shot: a local
  0–10 second primary clip, timestamped action/dialogue beats, ordered tail-frame
  extension prompts, and exact per-clip durations when dialogue/action overflows.
  The agent receives the full container, every ordered frame and edge, all media
  leaves, and movement/action performance/phases. Morpheus consumes that plan
  directly and applies the same dialogue floor to older packages.
- Whisper extension outcomes are transcript-gated. No-progress, unavailable,
  and failed verification no longer stamp a canonical clip complete. Each retry
  uses the matching Story Atom continuation preprompt while Whisper supplies only
  the words still missing; a verified replacement preserves the original take.
- Studio bootstrap has bounded recovery UI, stable local-development auth, and
  stable chat-focus synchronization across workspace polling. Durable clips and
  comic pages/outputs are available on desktop, tablet, and mobile surfaces.
- No provider/media generation was run for this checkpoint. Completing the film
  or replacing the cut-off second clip remains separately authorized paid work.

## Known follow-up

- Keep billing and economy policy changes separate from infrastructure cleanup.
- Replace intentional fail-open operational paths with explicit maintenance
  mode before enabling production billing.
- Run credentialed live smoke and provider checks in a deployment canary.
