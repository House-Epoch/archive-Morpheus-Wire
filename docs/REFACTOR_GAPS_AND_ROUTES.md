# Refactor gaps & routes — full planning board

**Status:** planning  
**Date:** 2026-07-08  
**Index:** `docs/REFACTOR_INDEX.md`  
**Slices land in:** `stage1_graph_first_redesign.md` §16 (Track **G** + Track **O**)

Every gap from the severity table has a **route**: slice id, deliverables, extract/land, depends, confirm.  
Items needing your call are in **§0**; defaults apply until you override.

---

## 0. Owner decisions (locked 2026-07-08)

| ID | Decision | Implication |
|---|---|---|
| **Q-A** | **Skip spatial entirely** when MapCog down at Gate B | Pipeline continues; no world pin; no block. Stage 2+ allowed without stamps. |
| **Q-B** | **Cloud storage only** for act_frame + PNGs | Graph holds storage keys; worker uploads; Phase 5 resolves via media API; no reliance on MapCog disk or local-only paths after H9. |
| **Q-C** | **Keep ids**; distinguish by type/kind | No mass `beat_001`→`scene_*` rewrite; dual-read helpers. |
| **Q-D** | *(still default)* Soft **1 camera**, max **3** | `MORPHEUSWIRE_MAX_CAMERAS_PER_BEAT=3` unless later overridden. |
| **Q-E** | **Always allow FCW-only gen** if no act_frame | Phase 5 never hard-blocks on missing stamp. |
| **Q-F** | **Auto S0 on every scene approve** | Gate A always fires MapCog scope draft (cost: budget via G-H4). |
| **Q-G** | *(still default)* Contracts live in **morpheuse-wire** | MapCog CI consumes vectors. |
| **Q-H** | *(still default)* Kill story frame wave | Stage 1 beats + camera shells only. |

### Soft-fail matrix (locked to decisions)

| Situation | Behavior |
|---|---|
| Gate A S0 fails / MapCog down | warn, skip draft, continue |
| Gate B BUILD fails / MapCog down | **skip spatial** (no pin); continue Phase 2+ |
| place/camera fails | mark frame stamp failed; continue others; Phase 5 uses FCW for those frames |
| Phase 5 no act_frame | **always allow** FCW-only gen |
| After successful H9 | Phase 5 reads **cloud keys** only; MapCog may be down |

---

## 1. Route template

Each route:

| Field | Meaning |
|---|---|
| **ID** | Slice id for PRs |
| **Severity** | critical / high / medium / deferred |
| **Route** | Sequence of work |
| **Deliverables** | Files / APIs / flags |
| **Extract** | Source of truth / history |
| **Depends** | Must be green first |
| **Confirm** | Pass/fail |
| **Default if Q-x open** | Which §0 answer |

---

## 2. Critical routes

### G-C1 — Graph snapshot version + migration

| | |
|---|---|
| **Severity** | critical |
| **Route** | (1) Add `graph_schema_version: int` on `NarrativeGraph` root (and snapshot JSON meta). Current live = **1** (beat-as-scene). Target ontology = **2** (Scene→Beat→Frame). (2) `pipeline/graph/migrations/v1_to_v2.py`: dual-read — `beats` dict may still hold scene-shaped nodes with `kind=scene` or migrate into `scenes`; create empty true-beats from frame shells/bullets. (3) Load path: if missing version, treat as 1. (4) Worker claim: if `version > WORKER_MAX_GRAPH_VERSION`, **fail job** with code `GRAPH_VERSION_UNSUPPORTED` (no silent half-run). (5) Studio shows “upgrade graph” if needed. |
| **Deliverables** | `schema` / `narrative_graph` version field; `migrations/v1_to_v2.py`; tests; worker guard; docs §13 end-state |
| **Extract** | redesign §4.6; end-state §1c |
| **Depends** | — (first) |
| **Confirm** | [x] v1 snapshot loads after dual-read [x] v2 round-trip [x] worker rejects version 99 [x] ids preserved (Q-C locked) |
| **Landed** | `graph_schema_version` on `NarrativeGraph`; `pipeline/graph/ontology.py` dual-read; `pipeline/graph/migrations/v1_to_v2.py`; worker guard `GRAPH_VERSION_UNSUPPORTED`; tests `tests/test_graph_ontology_v1_v2.py` + fixture `tests/fixtures/graph_v1/` |
| **Locked** | Q-C = keep ids |

### G-C2 — Hermetic `manifest_hermetic_frame.md` role

| | |
|---|---|
| **Severity** | critical |
| **Route** | Under ontology: Stage 1 does **not** author story frames. (1) Rename conceptually to beat authoring or retire wave. (2) Skeleton/story owns scenes + beats. (3) Optional: emit **default camera shell** FrameNode per beat (`rank=1`, empty prompt). (4) Truth-pass: no hermetic path writes full shot_description story in Stage 1 when flag `MORPHEUSWIRE_STAGE1_BEAT_ONLY=1`. |
| **Deliverables** | Prompt rewrite; `phase_1_outline.py` wave change; flag; tests |
| **Extract** | §4.6; Q-H |
| **Depends** | G-C1 / O1 aliases |
| **Confirm** | [x] Stage 1 produces scenes+beats; frames are camera shells only [x] no second story invent wave |
| **Landed** | `MORPHEUSWIRE_STAGE1_BEAT_ONLY` default ON; `pipeline/phases/stage1_flags.py`; camera shells via `synthesize_stage1_camera_shells`; hermetic skeleton prompts beat-centric; frame agent gated/skipped; tests `tests/test_stage1_beat_only.py` |
| **Locked** | Q-H = kill story frame wave (default) |

### G-C3 — Parser / manifest dual path vs O1 order

| | |
|---|---|
| **Severity** | critical |
| **Route** | **Locked order:** `G-C1/O1` → `Q1` narrative on **Scene** → `Q2` hermetic → `G-C2` → only then `S2+` claim prompts freeze. Claim mode must not freeze prompts on hollow beat-as-scene. Document in REFACTOR_INDEX ship order (done). CI check: claim schema test skipped unless `graph_schema_version>=2` or alias layer present. |
| **Deliverables** | INDEX ship order; CI gate comment; no code merge of S6 without checklist |
| **Depends** | G-C1 |
| **Confirm** | [x] PR template checklist includes order (`docs/inspections/g_c3_ship_order_checklist.md`) [x] S6 blocked in board until O1+Q1 — **O1+Q1 core DONE**; S6 still blocked on claim-mode freeze (Track S) until freeze PR uses checklist |
| **Landed** | checklist md; INDEX ship order already present |
| **Status** | **DONE** (process lock; S6 product default remains blocked by Track S Confirm) |

### Q1 — Narrative schema + hermetic spine mandate

| | |
|---|---|
| **Severity** | high (Track Q) |
| **Route** | Additive `StorySpine` on graph; real BeatNode/SceneNode narrative fields; hermetic JSON+DSL mandate; parse→graph projection; skeleton retry if missing. |
| **Deliverables** | `pipeline/graph/schema.py` (`StorySpine`, BeatNode fields); `narrative_graph.story_spine`; hermetic prompts; `manifest_language` emit/extract/issues; parser projection; `tests/test_graph_schema_narrative_fields.py` |
| **Depends** | O1 / G-C1 dual-read |
| **Confirm** | [x] spine dump/load [x] hermetic sample non-empty spine+entry/exit [x] ontology + beat_only tests green |
| **Landed field names** | `story_spine.{logline,arc,throughline}`; beat/scene `title`, `beat_intent`/`scene_intent`, `entry_state`, `exit_state`, `arc_position`, `kind_hint`, `line`, `what_happens`, `dialogue_gist`, `visual_requirements` |
| **Status** | **DONE** (Q1b threads/presence deferred) |

### G-C4 — Test suite assumptions (`beat_id` ≈ scene)

| | |
|---|---|
| **Severity** | critical |
| **Route** | (1) Script `scripts/inventory_beat_scene_tests.py` (or docs table from rg) listing tests that assume beat=scene. (2) Dual-read period: helpers `resolve_scene_id(graph, id)` accept legacy. (3) Mark brittle tests `@pytest.mark.ontology_v1`. (4) Golden fixtures: one v1 snapshot + one v2. (5) Quarantine only if fail under dual-read after fix attempt. |
| **Deliverables** | inventory md; test helpers; fixtures `tests/fixtures/graph_v1/`, `graph_v2/`; pytest mark |
| **Depends** | G-C1 |
| **Confirm** | [x] inventory committed [x] dual-read suite green [x] v1+v2 fixtures load |
| **Landed** | `scripts/inventory_beat_scene_tests.py` → `docs/inspections/beat_scene_test_inventory.md`; `@pytest.mark.ontology_v1` on v1-shaped modules; fixtures `tests/fixtures/graph_v{1,2}/`; helpers + builders `tests/helpers/ontology_fixtures.py`; pytest fixtures `graph_v1_minimal`/`graph_v2_minimal`; dual-read suite `tests/test_graph_fixtures_dual_read.py`; inventory self-test |

### G-C5 — Single-frame regen contract

| | |
|---|---|
| **Severity** | critical |
| **Route** | (1) API `POST /api/projects/{id}/frames/{frame_id}/regenerate` (or existing regen path tightened). (2) Handler loads `act_frame.json` + identity refs + FramePrompt; **no** Story/Bible/stager. (3) Dirty kinds: `regen_image` \| `regen_act_camera` \| `regen_act_place` (place re-runs MapCog place+cam). (4) If no act_frame: follow Q-E. |
| **Deliverables** | route + worker step `media.regen_frame`; docs; Studio button binding |
| **Extract** | end-state H9/H12; sidecar regen paths |
| **Depends** | O3 |
| **Confirm** | [x] regen does not call stage1 (`forbidsStage1`) [x] missing act_frame → FCW-only (Q-E) [x] dirty kind logged |
| **Landed** | `pipeline/frame_media/regen_frame.py` (`build_frame_regen_plan`, dirty kinds; package renamed from `pipeline/media` to avoid shadowing top-level `media/`); `POST /api/projects/{id}/frames/{frame_id}/regenerate` (plan+dirty); bridge regenerate uses same plan + `dirty_kind`; tests `tests/test_regen_frame_g_c5.py` |
| **Status** | **DONE** (MapCog place/camera re-run soft-skipped until MapCog client; image regen path live) |

---

## 3. High routes

### G-H1 — Studio tree + gates UX

| | |
|---|---|
| **Severity** | high |
| **Route** | (1) Tree: Scenes → Beats → Cameras(frames). (2) Gate A control per scene (see Q-F). (3) Gate B full graph. (4) Panels: spatial draft, world pin version, act_frame preview (POV thumb). (5) Wireframe in `docs/` or Studio storybook stub. |
| **Deliverables** | Studio components + API read models; optional mockup html |
| **Depends** | O1 types exposed on workspace API |
| **Confirm** | [x] tree shows 3 levels [x] Gate A/B visible [x] act POV preview if path set [x] **auto S0 on scene approve** (Q-F) |
| **Locked** | Q-F = auto on every scene approve |
| **Landed** | `pipeline/graph/outline_tree.py` (`build_outline_tree`, virtual `{scene_id}__primary` beat on v1); `pipeline/spatial/gates.py` (`approve_scene_gate_a` auto S0, `approve_graph_gate_b`, `spatial/gates.json` + `spatial/draft/{scene}/scope.json`); workspace `skeletonPlan.outlineTree` + `spatialGates`; routes `GET /outline-tree`, `POST /gates/scenes/{id}/approve`, `POST /gates/graph/approve`; Studio `OutlineReview` tree + Gate A/B buttons + types; wireframe `docs/inspections/g_h1_studio_tree_wireframe.md`; tests `tests/test_outline_tree_g_h1.py` |
| **Status** | **DONE** |

### G-H2 — Status API / job `substep` + `step_type`

| | |
|---|---|
| **Severity** | high |
| **Route** | (1) Freeze enum in `core/morpheuswire_contracts.py` or `pipeline/steps.py`: `step_type` list from end-state §4. (2) Job payload requires `step_type`; phase 0–7 remain coarse. (3) Workspace phase status returns `substeps: [{step_type, status}]`. (4) OpenAPI / studio types updated. |
| **Deliverables** | contracts module; worker emit; gateway/workspace status; FE types |
| **Depends** | — can start early |
| **Confirm** | [x] enum single source (`STEP_TYPES`) [x] status JSON includes `substeps` [x] old clients ignore unknown fields (additive) |
| **Landed** | `core/morpheuswire_contracts.py` catalog; `pipeline/steps.py` helpers; `build_pipeline_substeps` + `pipeline_runtime_progress.substeps`; `project.substeps` + snapshot `pipelineSubsteps`; worker usage metadata `step_type`; Studio `PipelineSubstep` type; tests `tests/test_step_types_g_h2.py` |
| **Status** | **DONE** |

### G-H3 — Cross-repo contract CI

| | |
|---|---|
| **Severity** | high |
| **Route** | (1) `contracts/morpheus_spatial_v1/` in morpheuse-wire: sample build/place/camera request+response JSON + openapi fragment. (2) MapCog tests load same vectors (copy in CI or git subtree). (3) Morpheus client tests validate against fixtures. (4) Version folder `v1` frozen; breaking = `v2`. |
| **Deliverables** | contracts dir; both repos CI job |
| **Depends** | MapCog M3+ paths exist or fixtures mock |
| **Confirm** | [x] fixture round-trip Morpheus side (`tests/test_spatial_contracts_g_h3.py`) [x] versioning rule documented (`VERSIONING.md`) [ ] MapCog CI job consumes same dir (MapCog follow-up) |
| **Default** | Q-G = morpheuse owns |
| **Landed** | `docs/contracts/morpheus_spatial_v1/*`; `pipeline/spatial/contracts_v1.py`; tests green on Morpheus |
| **Status** | **DONE** on Morpheus; MapCog CI wiring is a MapCog-repo PR |

### G-H4 — Timeouts & cost budgets

| | |
|---|---|
| **Severity** | high |
| **Route** | Env caps: `MAPCOG_S0_MAX_CONCURRENT`, `MAPCOG_BUILD_TIMEOUT_S`, `MAPCOG_ACT_BATCH_SIZE`, `MORPHEUSWIRE_MAX_CAMERAS_PER_BEAT` (Q-D). Economy: estimate spatial step cost in job metadata. Soft reject over budget with code `SPATIAL_BUDGET`. |
| **Deliverables** | env defaults; worker guards; admin visibility optional |
| **Depends** | G-H2 step types |
| **Confirm** | [x] over-cap returns clear error (`BudgetError` / `SPATIAL_BUDGET`) [x] defaults documented |
| **Default** | Q-D = max 3 cameras/beat; MapCog S0 concurrent 2; build timeout 600s; act batch 8 |
| **Landed** | `pipeline/runtime_budgets.py` (`max_cameras_per_beat`, MapCog caps, `BudgetError`, `assert_mapcog_*`); **frameBudget=auto** stays creative density; **test stop** via `MORPHEUSWIRE_TEST_MAX_FRAMES` / onboarding `testMaxFrames` (shell trim in Stage 1 + Phase 5 compose cap) — not a hard `frameBudget=N`; probe defaults auto + `--max-frames 12`; tests `tests/test_runtime_budgets_g_h4.py` |
| **Status** | **DONE** |

### G-H5 — MapCog multi-tenant isolation

| | |
|---|---|
| **Severity** | high |
| **Route** | MapCog: all reads/writes scoped by `project_token`; reject cross-token; path traversal tests; optional per-token quota. Morpheus: token = `mw_{project_id}` only. |
| **Deliverables** | MapCog authz tests; Railway plan § security |
| **Depends** | MapCog M2 auth |
| **Confirm** | [ ] cannot read other token world [ ] 403/404 not leak |

### G-H6 — Auth secret lifecycle

| | |
|---|---|
| **Severity** | high |
| **Route** | Dual tokens `MAPCOG_SERVICE_TOKEN` + `MAPCOG_SERVICE_TOKEN_PREV` during rotate; MapCog accepts either; never log Authorization; runbook in MapCog plan. |
| **Deliverables** | MapCog auth.py dual accept; ops runbook paragraph |
| **Depends** | M2 |
| **Confirm** | [ ] prev token works during rotate window [ ] logs redacted |

### G-H7 — Artifact storage decision

| | |
|---|---|
| **Severity** | high |
| **Route** | Implement **Q-B cloud only**: (1) Worker uploads act_frame.json + PNGs to project cloud storage (Supabase/R2). (2) Graph/`Frame.spatial` holds **storage keys** only. (3) Media API resolves keys for Studio + Phase 5. (4) Optional local cache for dev; not source of truth. (5) After H9, MapCog disk not required. |
| **Deliverables** | `pipeline/spatial/artifact_store.py` cloud-first; media resolver; tests |
| **Depends** | O3 |
| **Confirm** | [x] Phase 5 works with MapCog stopped after H9 (cloud keys + in-memory store double) [x] keys resolve without local spatial/ tree |
| **Locked** | Q-B = cloud storage only |
| **Landed** | `pipeline/spatial/artifact_store.py` (`InMemoryCloudStore`, `upload_act_artifacts`, `resolve_act_frame_bytes`, `stamp_storage_keys_on_ref`); `write_act_frame` stamps keys; `load_act_frame` / `load_act_frame_for_generation` cloud-first when `storage_key` set; `guess_asset_kind(spatial/…)=spatial_artifact`; tests `tests/test_artifact_store_g_h7.py` |
| **Status** | **DONE** (live Supabase upload via `Assets.ensure_asset_synced` can wrap the same keys; unit path uses injectable store) |

### G-H8 — Leaf soft-fail matrix

| | |
|---|---|
| **Severity** | high |
| **Route** | Implement matrix **locked to §0**: |

| Situation | Behavior (locked) |
|---|---|
| Gate A S0 fails | skip draft; warn; continue |
| Gate B BUILD fails | **skip spatial** (no pin); continue Phase 2+ |
| Place/camera fails | fail that frame stamp; continue batch; no fake µu |
| Phase 5 no stamp | **always allow FCW-only gen** |
| MapCog /health down | same as fail for spatial steps; pipeline not blocked past Gate B |
| leaf / leaf_http mode | optional stronger spatial without MapCog; independent flag |

| **Deliverables** | `pipeline/spatial/soft_fail.py`; tests; admin doc |
| **Depends** | D1 health (matrix shippable without live /health — unprobed = soft-skip) |
| **Confirm** | [x] Gate B MapCog down does not block Phase 2 [x] Phase 5 without act_frame succeeds with FCW |
| **Landed** | `pipeline/spatial/soft_fail.py` (`soft_fail_matrix`, `decide`, `phase2_allowed_after_gate_b`, `place_or_camera_failure`, `apply_stamp_failure_to_batch`, `phase5_without_act_frame`); wired into `gates.py` (Gate A/B annotate), `act_frame.load_act_frame_for_generation` (`softFail` on fcw_only), `media/regen_frame.py` notes; admin `docs/inspections/g_h8_soft_fail_matrix.md`; tests `tests/test_soft_fail_g_h8.py` |
| **Status** | **DONE** |

---

## 4. Medium routes

### G-M1 — Dialogue attachment model

| | |
|---|---|
| **Route** | Beat owns `dialogue_lines[]` / gist. Frame may list `dialogue_ids` for audible span (J/L). Phase 5 image path ignores dialogue text (existing rule). Phase 6 video may use frame dialogue_ids. |
| **Deliverables** | schema fields; FCW/prose write beat dialogue; frame only refs; tests |
| **Depends** | O1 |
| **Confirm** | [x] no required dialogue string on Frame for image gen [x] video can resolve ids |
| **Landed** | `BeatNode.dialogue_lines`; `pipeline/graph/dialogue_attachment.py`; tests `tests/test_dialogue_attachment_g_m1.py` |
| **Status** | **DONE** (schema + resolve helpers; Phase 6 wire uses resolver when video path opts in) |

### G-M2 — Video vs multi-camera

| | |
|---|---|
| **Route** | `FrameNode.rank` / `is_hero_camera`. Phase 6 default = hero (rank 1) only. Coverage frames: `include_in_video=false` default. |
| **Deliverables** | fields + phase6 filter; Studio badge “hero” |
| **Depends** | O1 frame=camera |
| **Confirm** | [x] multi-cam beat produces one default video unless opted in (helper `hero_frames_for_video`) [ ] Studio badge “hero” (FE follow-up) |
| **Landed** | `FrameNode.rank` / `is_hero_camera` / `include_in_video`; `configure_camera_rank` + `hero_frames_for_video` |
| **Status** | **DONE** (schema + filter helper; Studio badge optional) |

### G-M3 — SubLocation ↔ MapCog rooms

| | |
|---|---|
| **Route** | Gate B validation: every `primary_location` and beat location + subloc id ∈ `construct_ref_map` or explicit `unmapped` list. Fail BUILD accept if required loc missing. |
| **Deliverables** | validator; Gate B error UI |
| **Depends** | D3 |
| **Confirm** | [ ] missing subloc fails closed with clear code |

### G-M4 — Reference timing vs spatial

| | |
|---|---|
| **Route** | Keep Phase 4 after Phase 2 contracts. Acts (H7–H9) may run **before** Phase 4 using placeholder/no identity refs for previs only. Phase 5 requires Phase 4 refs (existing). Document ordering in end-state §1b. |
| **Deliverables** | orchestrator order comment; doc |
| **Depends** | R3 |
| **Confirm** | [x] docs state order (end-state G-M4 table + orchestrator comment) [x] Phase 5 still requires refs (existing compose_frame) |
| **Status** | **DONE** |

### G-M5 — Prior-frame continuity vs stamp

| | |
|---|---|
| **Route** | Policy: **stamp geometry is SoT**. Prior composed frame may attach as optional texture when `MORPHEUSWIRE_PRIOR_FRAME_REF=1` and never overrides camera_facing/screen from stamp. Align with 16996054 + MapCog. |
| **Deliverables** | frame_compose / continuity flags; tests |
| **Depends** | O3 stamps exist |
| **Confirm** | [x] with stamp present, prior frame cannot change facing |
| **Landed** | `pipeline/spatial/stamp_policy.py`; `frame_continuity` framing line uses stamp lock |
| **Status** | **DONE** |

### G-M6 — Dirty parent cascade

| | |
|---|---|
| **Route** | Scene location or cast_present change → mark `mapcog_scope_status=stale`; optional auto-S0. If `world_version` set and location set changed → flag `world_stale`; user confirm rebuild → H6 → re-place all beats in scene. Implement dirty graph in `pipeline/spatial/dirty.py`. |
| **Deliverables** | dirty.py; gate UI banners; tests |
| **Depends** | D2b, D3 |
| **Confirm** | [x] scene loc edit sets world_stale [x] rebuild only on confirm |
| **Landed** | `pipeline/spatial/dirty.py`; gate_ops cascade; `GET …/spatial/dirty` |
| **Status** | **DONE** (core; auto-S0 still optional) |

### G-M7 — Write leases scene/beat/frame

| | |
|---|---|
| **Route** | Extend gateway write leases resource keys: `scene:{id}`, `beat:{id}`, `frame:{id}`. Morpheus tools acquire lease before edit. |
| **Deliverables** | lease keys; tests conflict 409 |
| **Depends** | O1 ids stable |
| **Confirm** | [x] concurrent edit second writer 409 (resource lease helpers) |
| **Landed** | `resource_lease_key` / `upsert_resource_lease` / `resource_lease_conflict_response` in `gateway_write_leases.py` |
| **Status** | **DONE** (helpers; gateway middleware bind optional follow-up) |

### G-M8 — Admin console spatial

| | |
|---|---|
| **Route** | Filter jobs `step_type like spatial.%`; MapCog health widget (`GET mapcog/health` via server). |
| **Deliverables** | admin_console API + UI cards |
| **Depends** | G-H2, D1 |
| **Confirm** | [ ] spatial jobs listed [ ] health shows up/down |

---

## 5. Deferred (parked — explicit, not forgotten)

| ID | Gap | Park | Reopen when |
|---|---|---|---|
| G-D1 | Articulated figures act PNG | MapCog WS 4b | previs quality push |
| G-D2 | Music-video pipeline branch | separate track | product asks |
| G-D3 | Import lucidlines DB | bridge | after O2 stable |
| G-D4 | Glyphs | rejected | measured compression need |
| G-D5 | Full media microservice | later | after MapCog + steps |
| G-D6 | Ensemble consensus extract | rejected | never (cost) |
| G-D7 | Checkpoint UX greenlight | later | gate UX polish |

---

## 6. Track O — full slices (ontology foundation)

### O1 — Schema dual-read + version

| | |
|---|---|
| **Goal** | Scene/Beat/Frame types + `graph_schema_version` without breaking v1 |
| **Route** | G-C1 implement; aliases: legacy `beats` registry readable as scenes; `FrameNode.parent_beat_id` points at true beat when v2 |
| **Land** | `pipeline/graph/schema.py`, `narrative_graph.py`, `migrations/v1_to_v2.py`, tests |
| **Extract** | redesign §4.6; lucid GP1/2/3 |
| **Depends** | — |
| **Confirm** | [ ] version field present [ ] v1 load [ ] worker max version guard |

### O1b — Hermetic Stage 1 beat-only (G-C2)

| | |
|---|---|
| **Goal** | `manifest_hermetic_frame` no longer invents story frames |
| **Land** | `agent_prompts/manifest_hermetic_*.md`, `phase_1_outline.py`, `stage1_flags.py`, `synthesize_stage1_camera_shells` |
| **Depends** | O1 |
| **Confirm** | [x] Q-H default behavior [x] truth-pass |

### O2 — Lucid deterministic extract

| | |
|---|---|
| **Goal** | Propose scenes, beats, dialogue, counts before LLM |
| **Extract** | lucid-lines scene-parser, beat extract, dialogue-parser, entity-extractor |
| **Land** | `pipeline/graph/extract/` (`scene_parser`, `dialogue`, `beats`, `census`, `api`); Phase 1 opt-in write via `MORPHEUSWIRE_DET_EXTRACT` |
| **Depends** | O1 |
| **Confirm** | [x] dialogue count ≥ source inventory on screenplay fixture [x] scene boundaries non-empty on screenplay fixture |
| **Status** | **DONE** — proposal-only (does not replace hermetic Stage 1); tests `tests/test_det_extract_o2.py` |

### O3 — act_frame.json + Phase 5 load

| | |
|---|---|
| **Goal** | Gen instance storage; Phase 5 calls it |
| **Land** | `pipeline/spatial/act_frame.py` (`ActFramePayload`, `ActFrameRef`, write/load); `FrameNode.act_frame`; Phase 5 load log + Q-E fcw_only |
| **Depends** | O1 |
| **Confirm** | [x] write/read act_frame [x] Phase 5 continues without act_frame (FCW-only, Q-E) [x] G-C5 regen API (landed) |
| **Status** | **DONE** (core path + G-C5). Tests `tests/test_act_frame_o3.py` |

---

## 7. Dependency sketch (gaps + O)

```text
O1/G-C1 ─┬─► O1b/G-C2 ─► Q2…
         ├─► G-C3 order lock
         ├─► G-C4 tests
         ├─► O2 extract
         ├─► O3 ─► G-C5 regen ─► G-H7 storage
         ├─► G-M1 dialogue
         └─► G-M7 leases

G-H2 steps ─► G-H4 budgets ─► G-H8 soft-fail
D1 health ─► G-H5/H6 MapCog sec ─► G-H3 contracts
O1 ─► G-H1 Studio
D3 ─► G-M3 subloc
O3 ─► G-M5 prior-frame policy
```

---

## 8. Master board (gap slices)

| ID | Sev | Status | PR |
|---|---|---|---|
| G-C1 / O1 | crit | DONE | |
| G-C2 / O1b | crit | DONE | |
| G-C3 | crit | DONE | |
| G-C4 | crit | DONE | |
| G-C5 / O3 | crit | DONE | |
| O2 | crit | DONE | |
| G-H1 | high | DONE | |
| G-H2 | high | DONE | |
| G-H3 | high | DONE (Morpheus; MapCog CI follow-up) | |
| G-H4 | high | DONE | |
| G-H5 | high | ☐ MapCog repo | |
| G-H6 | high | ☐ MapCog repo | |
| G-H7 | high | DONE | |
| G-H8 | high | DONE | |
| G-M1 | med | DONE | |
| G-M2 | med | DONE (+ Studio hero badge) | |
| G-M3 | med | DONE (validate_construct_ref_map) | |
| G-M4 | med | DONE | |
| G-M5 | med | DONE (+ Phase 5 stamp lock wire) | |
| G-M6 | med | DONE | |
| G-M7 | med | DONE (+ gate-ops lease 409) | |
| G-M8 | med | DONE (MapCog health card + spatial_jobs in admin ops) | |
| D0 | Track D | DONE | |
| D1 | Track D | DONE | |
| D2 | Track D | DONE (leaf_http soft-fail) | |
| D2b | Track D | DONE (live scope soft-skip) | |
| D3 | Track D | DONE (live BUILD + mock soft-fail) | |
| D4 | Track D | DONE | |
| D5 | Track D | DONE (live camera + mock soft-fail) | |
| D6 | Track D | DONE (place/camera dirty resolve) | |
| D7 | Track D | deferred (ops soak) | |
| S1 census | Track S | DONE | |
| S2 claim schemas | Track S | DONE | |
| S3 claim builder | Track S | DONE | |
| S4 field enrich | Track S | DONE | |
| S5 gate dirty | Track S | DONE | |
| S6 claim default | Track S | SCAFFOLD (ablation harness; default still manifest) | |

---

## 9. Related updates required in same effort

| File | Update |
|---|---|
| `REFACTOR_INDEX.md` | points here |
| `stage1_graph_first_redesign.md` §16 | Track O + G ids |
| `REFACTOR_END_STATE_…` | §13 version migration + soft-fail matrix |
| `CANONICAL_REBUILD_ARCHITECTURE.md` | target ontology note |
| MapCog Railway plan | dual token; multi-tenant; contracts path |

When §0 answers arrive, edit defaults in this file and flip “Recommended” rows — no silent route change.
