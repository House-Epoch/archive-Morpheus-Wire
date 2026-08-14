# Graph-v5 Named-Agent Compatibility Pipeline

This is the implementation guide for the retained `ensemble_v0_2_1`
compatibility engine. Active projects with a Story Atom graph package do not
enter this runtime and do not translate to or depend on
`graph/narrative_graph.v5.json`; they use `pipeline/storyatom/` plus CID-keyed
Morpheus production state. The controlling product document is
`docs/morpheus_wire_v0.2.1.md`.
The retired `ensemble_v3_1` marker remains accepted as a migration alias.
Historical maps and prior architecture drafts are context only; where they
conflict with this guide or v0.2.1, the current product contract wins.

## Runtime entrypoints

- `python -m pipeline.ensemble.cli --project-dir <path> --through-phase <0..5>`
- `python -m pipeline.testbed --project-dir <path> --through-phase <0..5>` wraps
  that runner with terminal-only staged evidence and an automatic PDF. Its
  SQLite local envelope mirrors job/event/gate/writer-fence mechanics while
  stripping all hosted persistence credentials. Live providers are required;
  there is no offline/smoke fixture lane.
- `scripts/create_project.py` writes `pipelineEngine: ensemble_v0_2_1` by default.
- `pipeline/ensemble/runner.py` writes `graph/narrative_graph.v5.json` directly.
  It never invokes the legacy stage2 node-REP orchestrator and never builds v5
  through a v3/v4 adapter.
- A failed run resumes at a validated checkpoint with `--from-phase <n>`.
  Resume re-hashes the frozen source set before loading the graph.
- Studio and hosted-worker jobs for marked projects enter through
  `pipeline/ensemble/worker_bridge.py`. Each explicit Studio gate advances its
  corresponding graph-v5 phase first. During pre-release, the retained
  orchestrator then supplies the existing Studio media/reference/export
  surfaces. Reports disclose this as `studio_pre_release_bridge` with
  `retained_legacy_renderer`; this is a compatibility adapter, not a claim that
  native-v5 paid media adapters have shipped.

Existing projects without the new engine marker keep their historical runtime
during migration. The v3/v4 models and adapters are compatibility readers only;
new ensemble writes must not depend on them.

## Phase ownership

| Phase | Authored operations | Mechanical boundaries | Gate |
|---|---|---|---|
| 0 | none | normalize/freeze multi-document sources; pin registry and prompt hashes | — |
| 1 | **Default:** Story Atom stages world/story/enrich/scenes → graph-v5 translate. **Opt-in ensemble:** World + Story parallel; then Cast, Prop, Scene waves | JSON/evidence/reference validation; bounded repair | Outline |
| 2 | Spatial per location | compile BUILD, persist LocationConstruct/SpatialWorld, plan nine location views | Entity, References |
| 3 | **Default:** Story Atom beats/frames → graph-v5 translate (acts start degraded; Spatial Act repair when native path available). **Opt-in ensemble:** one Beat call per scene + A statements | state forward-fill/flicker check; compile ACTS with at most three Beat repairs | Script |
| 4 | none | six collision-aware camera roles, annotations, ActFrame hashes, ordered beat slots | Timeline |
| 5 | trailer/comic/film/short-story scope plan | seven-reference priority and per-frame R2V fallback | Video after render |

Story Atom is selected by onboarding `storyEngine` (default `storyatom`) or
`MORPHEUSWIRE_STORY_ENGINE`. The adapter lives in `pipeline/storyatom/` and never
imports `vendors/`. Successful Story Atom stage 3 harvests
`reports/<project-slug>_wiki.pdf`.

Onboarding scope `short_story` maps to Story Atom `short-film`; it retains the
normal video render/export lane while using Story Atom's concentrated
short-form authoring contract. `film` continues to map to `feature-length`.

Under the ensemble author, Story is the sole author of `evt_*` nodes. Scenes
reference those IDs. Beat is the timeline atom and maps 1:1 to a compiled act.
There is no required second neighbor/coherence LLM pass; continuity is a
deterministic state-binding check.

## Canonical directing graph and continuation contracts

`pipeline/ensemble/spec.py` is the executable directing graph shared by the
runner, Studio progression, approval routes, reports, and Morpheus
`phase_state`. It adopts the Story Atom directing shape while retaining the
Morpheus graph-v5 and native-spatial build:

`source_freeze -> story_foundation (World || Story) -> entity_enrichment
(Cast -> Prop) -> scene_outline (Scene) -> spatial_build (Spatial) ->
reference_render -> scene_beats (Beat x scene + bounded Spatial Act repair) ->
camera_frames (mechanical six-camera solve) -> scope_media`.

Every human stop is a `GateContinueContract`. The contract names the graph node
that must be complete, the evidence that makes the stop reviewable, all prior
approvals required, the one next worker operation, and the exact graph-v5 phase
used when that operation resumes authoring. An entity approval continues into
the render-only reference operation, so its `resume_phase` is intentionally
null. Morpheus receives the active contract from `phase_state` and can direct a
user without reconstructing the ladder from prompt memory.

The canonical **human** ladder (northstar Stages 1–6) is:

`outline -> entity -> references -> script -> timeline -> video`.

Stage 2 runs `preproduction_build` (spatial), then parks at the `entity`
gate (`entity_review` — the reference-upload window). The user can drop
their own cast/prop/location reference images onto entity cards or their
state thumbnails there; the upload lands on that state's canonical
variant path and is stamped on the graph, so the renderer's exists/stamped
skip guards honor it. Approving the entity gate spawns `reference_build`,
which auto-generates only the references still missing. Do not add local
copies of this order or of the Studio approval-key mapping. Extend the
directing graph and its contract tests instead.

| Northstar stage | Job / op | Human gate |
|---|---|---|
| 1 | `atom_outline` (SA 1–4) | `outline` / `skeleton_review` |
| 2 | `preproduction_build` | `entity` / `entity_review` (reference upload) |
| 2 | `reference_build` (renders whatever was not uploaded) | `references` / `reference_review` |
| 3 | `script_generation` (SA 5–6) | `script` |
| 4 | `frame_generation` | `timeline` |
| 5–6 | `video_generation` + export | `video` |

## SpatialLang boundary

SpatialLang 3.8 is vendored at `pipeline/spatial/spatiallang/` with its published
registry, specification, reference implementation, and generated prompts. The
pin and upstream commit are recorded in `VENDOR.md`. The upstream repository is
also present as the git submodule `vendors/spatial_lang` (branch `morpheus`),
which is the update channel for that pin: `core/vendor_pins.py` verifies the
submodule commit and pinned artifact hashes against `VENDOR.md`, and
`scripts/sync_spatial_vendor.py` refreshes them after a deliberate submodule
bump (workflow in `docs/VENDORS.md`). Runtime execution never touches
`vendors/`.

- BUILD accepts one W plus R/P/L/M and required C/X construction statements.
- ACTS consumes the canonical world and Beat emits only A statements in Morpheus Wire.
- Generic SpatialLang advice that emits W or K during ACTS is superseded by the
  Morpheus Wire wrapper. Cameras are always Phase-4 mechanical output.
- Compiled sources, registry hash, construct hashes, world hash, and ActFrame
  hashes are persisted and independently reproducible.

### Spatial graph slices

`pipeline/ensemble/spatial_slices.py` owns the typed input and handoff schemas
between graph-v5 and Spatial3D. These are projections of canonical nodes, not a
second graph:

- `spatial_world_build`: world/story plus per-location scene, cast, and prop
  requirements consumed by the Spatial BUILD agent.
- `spatial_scene_acts`: one Scene Agent result with its events, dialogue,
  entities, spawn map, canonical BUILD sources, and world hashes for Beat.
- `spatial_beat_acts`: one beat, scene, spawn map, existing act, and exact
  location serialization consumed by the Spatial Act agent.
- `spatial_frame_acts`: the compiled Beat ACTS plus one mechanical camera
  intent, visible entities, state bindings, and world/construct/act lineage.

Every slice is strict, versioned, and content-hashed. Phase 4 validates the
frame slice before native solving. Native Spatial3D applies the compiled A-line
tableau (pose, facing, and supported `sit/lay/kne/on/adj/sep/dep` relations) to
entity placement, then solves the six cameras mechanically. The persisted
ActFrame contains the slice and its hash so a rendered camera can be traced to
the exact world, beat, bindings, and ACTS input.

### Description-backed spatial degradation

A Spatial Agent, BUILD compiler, construct, ACTS, or native solve failure does
not discard approved narrative work. Phase 2 commits `spatial_world.status =
failed`, writes a content-free diagnostic at `reports/spatial_degraded.json`,
and creates nine stable semantic view slots per Location from its approved name,
description, scene usage, and critical props. Empty construct hashes explicitly
distinguish those slots from solved Spatial3D views.

The reference renderer then generates the location grid from Location node
details, World era/advancement, relevant Scene summaries, and Prop appearance.
Beat continues from the approved scene slice without asserting geometry. Phase
4 retains six editorial camera intents and produces detailed frame prompts from
location, initial/resolving action, performance, scale, elevation, and azimuth.
The media grid accepts this lane only when `spatial_world.status == failed` and
approved location/entity references exist; ordinary runs still reject missing
native previs. Degraded frames carry empty ActFrame lineage and never claim a
native solve.

## Cost and media boundary

Text-agent execution and mechanical planning do not authorize image/video/TTS
spend. Reference renders and Phase-5 media generation require an explicit cost
confirmation. Multi-frame R2V-as-cuts remains unverified; the default plan is
per-frame subclips until the M4.5 spike proves the provider contract.

## Prompt, artifact, and usage ledger

All human-authored v0.2.1 prompt prose is loaded from `agent_prompts/`. Every
agent-call envelope records the loaded module paths and SHA-256 hashes, schema
acceptance, exact-evidence validation, output hash and byte size, token buckets,
response ID, model, and cost provenance. `reports/ensemble_run.json` rolls up
calls and usage; `reports/ensemble_artifacts.json` measures and hashes every
graph, report, SpatialLang, and LLM-output artifact.

An exact provider charge is authoritative when xAI supplies one. Otherwise the
ledger marks the amount as a rate-card estimate; unavailable pricing is shown
as unpriced rather than zero-cost. Raw prompt/input/output content is retained
for staff tuning only when the database-validated `Share project data` opt-in is
active. Without that consent, agent-call artifacts retain content-free hashes,
sizes, key inventories, validation status, and usage/cost metadata only.

## Validation evidence

`tests/test_ensemble_pipeline_v31.py` exercises the full pipeline with strict
fake responses, source-span resolution, BUILD/ACTS compilation, six cameras,
nine location views, gates, and the Phase-5 spend blocker. A live Grok 4.3 run
must additionally verify the provider model catalog, graph content hash, every
SourceSpan, A-only Beat acts, six unique roles per beat, and backend request logs.
Operational logs go to Central Docs and never include secret values.
