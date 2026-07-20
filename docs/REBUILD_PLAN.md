# Creation Pipeline Rebuild Plan

Executable mapping from the `Morpheuswire.io.md` northstar to this tree,
grounded in a five-surface audit (onboarding, media providers, stage
ladder/gates, outputs, story-atom integration) run 2026-07-18 on branch
`creation_pipeline_rebuild`. Vendor foundation (`vendors/` submodules on
`morpheus` branches, pin validation, `docs/VENDORS.md`) is already landed.

## Headline finding

The graph-v5 ensemble engine already implements the northstar's **shape**:
the 9-node `AGENT_PIPELINE` plus the human gate ladder
(`outline → references → script → timeline → video`,
`pipeline/ensemble/spec.py`) is the northstar's Onboard + Stages 1–6.
**Stage 2 is a single wait** after spatial + reference renders (legacy
`entity_review` is no longer a blocking park; soft `preAssetsApprovedAt`
may still be auto-stamped). The rebuild is *deltas against a working spine*,
not a rewrite. Align to `Morpheuswire.io.md` first; older rows below may lag.

**Active northstar (2026-07-19 refresh + story_atom `60d1d1b`):**

| Northstar | Today | Delta |
| --- | --- | --- |
| Onboard: project_name, idea uploads, pitch, labeled reference images | Complete (`scripts/create_project.py`, `web/routes/concept.py`, `core/visual_references.py`, 14-image multimodal seed) | none |
| Onboard: scope[] multi-select (Film/Comic/Trailer) | Single string; comic returns HTTP 400 "coming soon" in both web entry points; runner branch is exclusive if/elif | **Tranche 2** — `projectScopes[]` schema + per-scope phase-5 fan-out |
| Onboard: media_style prefix maps (Anime, Live Action, Claymation, 3d Render, 2d Animation, Western Comic) | Prefix-map machinery is solid (`MEDIA_STYLE_PREFIX`, `prompt_assembler/core.py:86`) but an 8-slug taxonomy without Claymation / 2d Animation / Western Comic | **Tranche 2** — extend the map + UI list + `KINETIC_STYLE_HINT` |
| Stage 1: call story-atom phases 1–4 → Outline tab + empty entity cards | **Done:** default `storyEngine=storyatom` via subprocess adapter + graph-v5 translate; ensemble retained as opt-in | landed |
| Stage 2: cast/prop base (replicate-zimage), states from base image (nano banana) | Base = `prunaai/p-image` with **identity-only undergarments preset** (`media_runtime._cast_prompt(kind=base)` + most-used age state); states = **nano-banana img2img** via `CastImageInput.base_image` + `cast_state_img2img` route | **Tranche 3 mostly landed** — zimage slug still pending (Decision 4); prop/location/frame_handler “edged” refs still open |
| Stage 2: locations — optional spatial; default **off** bypass (base p-image → nano grid) | `MORPHEUSWIRE_PREFERRED_SPATIAL=0` + `LOCATION_PREVIS=off` by default; active path uses Media3D rough as `image_input`; inactive uses base still + tour prompt, then split/tag | **Landed defaults** — dual interior/exterior grids + `grid_guide.png` still open |
| Stage 3: story-atom phases 5–6 → Script tab, dialogue blocked by speaker | **Done:** default storyatom stage 3 (beats/frames) + wiki harvest; Script tab + dialogue-by-speaker remain | landed |
| Stage 4: frames with ordered refs (previs, location, cast_state, props, prompt_sheet.png) | Exists — collection order matches; `reference_pack.py` re-orders at send time to previs→cast→prop→location and single-slots location | **Tranche 4** — align pack emission order to northstar; keep provenance |
| Stage 5: grok r2v with cast/prop refs + prompt + frame node | Wired (`xai/grok-imagine-r2v` via Replicate, 7-ref limit, dialogue-first prompt) but the ensemble path never passes `prompt_sheet_video_text` (legacy phase6 CLI does) | **Tranche 5** — populate the reserved slot in `media_runtime.render_clips` |
| Stage 6: video (render+zip), comic (pages zip+pdf), images (zip) | Video render ×2 impls; zips are web-routes only (no CLI parity); comic PageNodes are authored but **zero** page rendering/zip/PDF; `ExportNode.scope` literal excludes comic | **Tranche 5** — `render_pages` + export widening + `pipeline/export_archives.py` shared zips |
| Local CLI envelope: byo api env, no login, local storage, auto `<name>_wiki.pdf` | Testbed envelope is live-only; storyatom stage-3 harvests `reports/<slug>_wiki.pdf` | landed |
| Morpheus edit tree: entity edit → graph dirty → media re-render trickle-down w/ presets | Three disconnected invalidation systems (graph-v5 `DirtyRecords`, workspace `pipelineInvalidations`, spatial `dirty.json`); nothing consumes `graph.dirty`; agent's `update_entity_reference_and_propagate` sweep parallels it; no preset library | **Tranche 6** — converge on graph-v5 dirty, make `media_runtime` dirty-scoped, add edit/replace presets |
| Timeline tools: reframe / regenerate / trim+extend | trim, extend, regenerate, transitions exist; **reframe missing** | **Tranche 6** — camera re-solve or crop/outpaint skill beside `transform_media.py` |

## Decisions

1. **Story-atom integrates as a subprocess adapter, never an import.** This
   preserves the vendor boundary codified in `core/vendor_pins.py` (and its
   tests) while fulfilling the northstar's "call story atom". The adapter
   spawns `python -m storyatom` with `cwd=vendors/story_atom`,
   `STORYATOM_SANDBOX_ROOT=<project_dir>/story_atom` (absolute — the vendor
   default would write inside the submodule), and forwarded
   `XAI_API_KEY`/`DEEPSEEK_API`. Engine selection is explicit via
   onboarding `storyEngine` / `MORPHEUSWIRE_STORY_ENGINE`. **Default is
   `storyatom`** (Morpheuswire.io stages 1 and 3). Opt into the retained
   in-process ensemble with `storyEngine=ensemble` (unit FakeClient tests pin
   this; the CLI testbed is live-only and uses Story Atom by default).
2. **Translation is a pure module** (`pipeline/storyatom/translate.py`):
   story-atom sandbox (`graph/{world,story,entities,scenes,beats,frames}.json`)
   → strict `NarrativeGraphV5`. Story-atom beats carry no SpatialLang acts, so
   translated beats take the documented degraded path
   (`act.status='failed'` + `spatial_world.status='failed'` + degraded report)
   unless/until the wire's act compiler is run over them — otherwise the
   Script gate deadlocks (`direct_script_status` requires compiled acts).
3. **Live CLI never uses offline fixtures.** The adapter is an interface with a
   subprocess engine (live) and a fixture engine used only by unit tests
   (`FixtureStoryAtomEngine` / deterministic sandbox JSON).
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
