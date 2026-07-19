# Creation Pipeline Rebuild Plan

Executable mapping from the `Morpheuswire.io.md` northstar to this tree,
grounded in a five-surface audit (onboarding, media providers, stage
ladder/gates, outputs, story-atom integration) run 2026-07-18 on branch
`creation_pipeline_rebuild`. Vendor foundation (`vendors/` submodules on
`morpheus` branches, pin validation, `docs/VENDORS.md`) is already landed.

## Headline finding

The graph-v5 ensemble engine already implements the northstar's **shape**:
the 9-node `AGENT_PIPELINE` plus the 6-rung gate ladder
(`outline → entity → references → script → timeline → video`,
`pipeline/ensemble/spec.py`) is the northstar's Onboard + Stages 1–6. The
rebuild is therefore *deltas against a working spine*, not a rewrite:

| Northstar | Today | Delta |
| --- | --- | --- |
| Onboard: project_name, idea uploads, pitch, labeled reference images | Complete (`scripts/create_project.py`, `web/routes/concept.py`, `core/visual_references.py`, 14-image multimodal seed) | none |
| Onboard: scope[] multi-select (Film/Comic/Trailer) | Single string; comic returns HTTP 400 "coming soon" in both web entry points; runner branch is exclusive if/elif | **Tranche 2** — `projectScopes[]` schema + per-scope phase-5 fan-out |
| Onboard: media_style prefix maps (Anime, Live Action, Claymation, 3d Render, 2d Animation, Western Comic) | Prefix-map machinery is solid (`MEDIA_STYLE_PREFIX`, `prompt_assembler/core.py:86`) but an 8-slug taxonomy without Claymation / 2d Animation / Western Comic | **Tranche 2** — extend the map + UI list + `KINETIC_STYLE_HINT` |
| Stage 1: call story-atom phases 1–4 → Outline tab + empty entity cards | Ensemble natively re-authors story-atom's shape inline (`runner.py:phase1_outline`); `vendors/story_atom` never invoked | **Tranche 1** — subprocess adapter + graph translation (below) |
| Stage 2: cast/prop base (replicate-zimage), states from base image (nano banana) | Base = `prunaai/p-image`; states are **text-to-image re-prompts with no base-image conditioning** (`CastImageInput` has no image field) | **Tranche 3** — img2img state route (medium); zimage swap blocked on a verifiable Replicate slug (see Decisions) |
| Stage 2: locations — SpatialLang previs → 3x3 grid (nano banana) → split + tag | Grid + split + TAGGER machinery exists and is model-agnostic, runs `openai/gpt-image-2` ("NO fallback" by spec); spatial previs conditioning exists | **Tranche 3** — `MODEL_ROUTES['location_grid']` swap decision only |
| Stage 3: story-atom phases 5–6 → Script tab, dialogue blocked by speaker | Script tab + dialogue-by-speaker exists (`ShotListView.tsx`, `render_script_markdown`); beats authored natively | **Tranche 1** — same adapter, beats/frames plan |
| Stage 4: frames with ordered refs (previs, location, cast_state, props, prompt_sheet.png) | Exists — collection order matches; `reference_pack.py` re-orders at send time to previs→cast→prop→location and single-slots location | **Tranche 4** — align pack emission order to northstar; keep provenance |
| Stage 5: grok r2v with cast/prop refs + prompt + frame node | Wired (`xai/grok-imagine-r2v` via Replicate, 7-ref limit, dialogue-first prompt) but the ensemble path never passes `prompt_sheet_video_text` (legacy phase6 CLI does) | **Tranche 5** — populate the reserved slot in `media_runtime.render_clips` |
| Stage 6: video (render+zip), comic (pages zip+pdf), images (zip) | Video render ×2 impls; zips are web-routes only (no CLI parity); comic PageNodes are authored but **zero** page rendering/zip/PDF; `ExportNode.scope` literal excludes comic | **Tranche 5** — `render_pages` + export widening + `pipeline/export_archives.py` shared zips |
| Local CLI envelope: byo api env, no login, local storage, auto `<name>_wiki.pdf` | Testbed envelope covers byo-env/no-login/local storage; only evidence PDF, no project wiki | **Tranche 1** — story-atom `package` phase emits `wiki/project_wiki.pdf`; harvest into `reports/` |
| Morpheus edit tree: entity edit → graph dirty → media re-render trickle-down w/ presets | Three disconnected invalidation systems (graph-v5 `DirtyRecords`, workspace `pipelineInvalidations`, spatial `dirty.json`); nothing consumes `graph.dirty`; agent's `update_entity_reference_and_propagate` sweep parallels it; no preset library | **Tranche 6** — converge on graph-v5 dirty, make `media_runtime` dirty-scoped, add edit/replace presets |
| Timeline tools: reframe / regenerate / trim+extend | trim, extend, regenerate, transitions exist; **reframe missing** | **Tranche 6** — camera re-solve or crop/outpaint skill beside `transform_media.py` |

## Decisions

1. **Story-atom integrates as a subprocess adapter, never an import.** This
   preserves the vendor boundary codified in `core/vendor_pins.py` (and its
   tests) while fulfilling the northstar's "call story atom". The adapter
   spawns `python -m storyatom` with `cwd=vendors/story_atom`,
   `STORYATOM_SANDBOX_ROOT=<project_dir>/story_atom` (absolute — the vendor
   default would write inside the submodule), and forwarded
   `XAI_API_KEY`/`DEEPSEEK_API`. Engine selection is explicit
   (`onboarding_config.pipelineEngine` / env switch), defaulting to the
   existing ensemble so nothing regresses.
2. **Translation is a pure module** (`pipeline/storyatom/translate.py`):
   story-atom sandbox (`graph/{world,story,entities,scenes,beats,frames}.json`)
   → strict `NarrativeGraphV5`. Story-atom beats carry no SpatialLang acts, so
   translated beats take the documented degraded path
   (`act.status='failed'` + `spatial_world.status='failed'` + degraded report)
   unless/until the wire's act compiler is run over them — otherwise the
   Script gate deadlocks (`direct_script_status` requires compiled acts).
3. **The smoke lane never spawns the vendor.** The in-process socket guard
   cannot contain a subprocess, so the adapter is an interface with a
   subprocess engine (live) and a fixture engine (deterministic sandbox JSON),
   selected the same way `SmokeStructuredClient` is.
4. **`replicate-zimage` has no verifiable Replicate slug anywhere in the
   tree.** Model-route swaps are one-line in
   `pipeline/handlers/models.py:MODEL_ROUTES`, but pricing rows
   (`core/usage_tracking.py`, `supabase/migrations/*model_pricing*`) must move
   in lockstep. Until the operator pins the exact slug, cast/prop base stays
   on `prunaai/p-image`; the northstar's intent (base-image-conditioned nano
   banana states) is delivered by Tranche 3's img2img route regardless.
5. **Reference-order authority**: the northstar ordering
   (previs → location → cast_state → props → prompt_sheet) is applied at the
   *send* layer (`reference_pack.py:build_reference_pack`), the single point
   that currently re-orders; provenance entries already record send order for
   verification.

## Tranches

- **Tranche 1 (in flight): story-atom execution spine.**
  `pipeline/storyatom/` — engine protocol, subprocess adapter, sandbox→graph-v5
  translation, wiki-PDF harvest, fixture engine + tests, testbed/doctor
  awareness (`DEEPSEEK_API` presence). Then the runner switch: an
  engine-selected delegation inside `EnsemblePipeline.phase1_outline` /
  `phase3_beats_and_acts` (stage 1 = world/story/enrich/scenes; stage 3 =
  beats/frames), gate ladder and evidence recorder unchanged.
- **Tranche 2: onboarding contract.** `projectScopes[]` end-to-end
  (onboarding_config, `ProjectNode.scopes`, both web validators, wizard
  multi-select, per-scope phase-5 fan-out replacing the exclusive if/elif,
  un-block comic), media_style taxonomy extension.
- **Tranche 3: reference image lane.** Cast/prop state img2img conditioning
  on the approved base composite; location grid model decision;
  zimage swap when slugged; pricing rows in lockstep.
- **Tranche 4: frame reference contract.** Send-order alignment +
  multi-location slots in `reference_pack.py`; keep E9243 aspect + payload
  constraints.
- **Tranche 5: video + outputs.** `prompt_sheet_video_text` in ensemble
  `render_clips`; `render_pages` (comic) + `ExportNode.scope` widening +
  pages zip + comic PDF; `pipeline/export_archives.py` shared zip assembly
  called from both web routes and the testbed (CLI parity); Output tab.
- **Tranche 6: edit tree + timeline.** Converge the three invalidation
  systems on graph-v5 `DirtyRecords`; dirty-scoped `render_*` operations;
  edit/replace prompt presets; reframe tool.

## Standing risks (carry into every tranche)

- Dual lineage: direct-ensemble vs legacy manifest projects — features on one
  path don't reach the other; check `next_pipeline_target` branching.
- Three approval-state stores (graph gates, workspace state, Supabase
  checkpoint) must stay reconciled through `sync_ui_approvals`.
- Ensemble vs legacy phase6/sidecar are parallel video implementations —
  apply fixes to both or converge them.
- Frozen/strict pydantic graph models are content-hash-stamped; schema
  changes are migrations, not edits.
- Spend gating + usage pricing must track any provider swap or renders
  block/misbill.
