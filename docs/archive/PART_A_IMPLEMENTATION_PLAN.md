# Part A Implementation Plan — Per-frame synchronous camera/cast authoring

> Working doc for `location_integration_plan.md` Part A. Branch `feat/per-frame-camera-cast-authoring`
> (carries Part B `background_visual` already applied + green). Baseline dev `d767057e`.
> Decisions: **in-place dispatch rewrite** (synchronous barrier replaces parallel t2), **full live UI verification**.

## Verified anchors (from the recon pass, re-read against source)

- **Agent-output schema** `_frame_contract_schema()` `phase2_node_rep.py:2982`; cast bundle `_frame_contract_cast_bundle_schema()` `:3201`. Today: `cast_bundles[].fields` has `screen_position`(enum), `facing_direction`(enum FACING_VOCAB), `eye_direction`, `looking_at`, `posture`(enum POSTURE_VOCAB) — **NO x/z**. No top-level `camera_intent`.
- **Tier-2 worker** `_run_frame_contract_writer()` `:3290`; calls `llm.generate_json(...)` (no images) `:3404`; cache_key `frame_contract:{frame_id}`. **Defer string** `:3386-3387` (control-flip site #1).
- **t2 dispatch** builds `frame_spawn` `:6213`, `t2_jobs` `:6232`, runs `_run_checkpointed_jobs` `:6268` (parallel waves), stub fallback `:6280`. **This whole block becomes the synchronous round loop.**
- **Wave primitive** `_run_checkpointed_jobs()` `:890` — resumable parallel waves, per-job `(key,label,factory,validator)`, checkpoints each valid result. Reused per-round (barrier = await between rounds).
- **Protocol** `Phase2RepLLM` `:792` (text-only `generate_json`). **Checkpoint namespace** `_spawn_checkpoint_namespace` `:820` `version:6` → bump to **7**.
- **Round-loop template** `_settle_set_designer_floorplan()` `:2709`, `_run_set_designer_agent()` `:2624`, `_set_design_rounds()` `:4000` (env `MORPHEUSWIRE_SETDESIGN_ROUNDS`, clamp 1..4), `_SET_DESIGN_ROUND_FOCUS` `:4017`, `_floorplan_round_valid()` `:2700`.
- **Placement consumer** `cold_place_items()` `scene_construction.py:342` already reads `skeleton_frame["cast_placements"]` (per-cast `x,z,facing,looking_at,posture,surface`, top priority `:392`) and `skeleton_frame["camera_intent"]` (`mode,x,z,facing,on,angle,dist` `:471-521`). Returns `{"placements":[...],"camera":{...}}`. **Deterministic fallback stays** (migration safety).
- **Engine bridge** `directional_bridge.build_engine_inputs()` `:240`, `solve_frame_geometry()` `:307`, `apply_frame_geometry()` `:526`. (`from_scene_intent` does NOT exist — recon hallucination.)
- **Vision** `xai_client.generate_json_with_images(image_paths=[...], schema, prompt, system_prompt, model, ...)` `:793` — grok-latest is multimodal. `_image_to_data_url` `:498`.
- **Stitch template** `location_grid.py` `_cell_box`/`_GRID_*` `:73` (2×2, **shared with `extract_directional_location_variants` reader — do NOT touch**); renderers `render_rough_floorplan_grid` `:354`, `_render_cardinal_panels` `:433`, `DirectionalProvider.render_capture/render_svg`.
- **Prompts** `agent_prompts/stage2/phase2/frame_contract_writer.md` defer block `:52-68`; `scene_stager.md` single-cardinal `:101-118`.

## Data-flow contract (authored coords → engine)

FrameContractWriter authors `camera_intent{x,z,facing,mode,on,angle,dist}` + per-cast `x,z` (facing/posture/looking_at already exist) → the round loop converts each frame's contract into a `skeleton_frame` (`cast_placements` + `camera_intent`) → `cold_place_items` (top-priority read) → `solve_frame_geometry` → render. After the final round the cold-placed `scene_intent` is persisted onto the frame (downstream unchanged). Empty authored coords → deterministic spread (unchanged).

## Units (file-disjoint where possible)

- **A1 (mine, `phase2_node_rep.py` + `scene_construction.py`):** schema fields (`camera_intent`, per-cast `x,z`) — added **optional** (not in `required`) so old checkpoints/stubs validate; stub + `_normalize_frame_writer_bundles` carry them; `_contract_to_skeleton(contract, marker)` helper producing `cast_placements`+`camera_intent`; namespace bump 6→7. Tests.
- **A2 (mine, `phase2_node_rep.py`):** `_frame_authoring_rounds()` (env `MORPHEUSWIRE_FRAME_AUTHORING_ROUNDS`, default 3, clamp 1..4); `_FRAME_ROUND_FOCUS` tuple; rewrite t2 block into a per-scene synchronous loop calling `_run_checkpointed_jobs` per round (`tier=t2_frame_contract_r{R}`), barrier between rounds, per-frame last-good retention, prior-round contract fed in. Tests (mocked LLM).
- **A3 (AGENT, new `pipeline/graph/frame_storyboard.py` + test):** interface below. Independent.
- **A4 (mine, `phase2_node_rep.py` + `xai_client` Protocol):** thread `image_paths` through Protocol + worker (route to `generate_json_with_images`); per-round context assembly (own floorplan + own camera-view as main focus; 3×3 board + neighbor sensitivities as context); wire A3 renders into A2.
- **A5 (AGENT, markdown):** control flip in `frame_contract_writer.md` + `scene_stager.md` + the code string `:3386` (mine, in A1/A2). Coordinate-authoring + visual-grounding guidance.

### A3 interface (frame_storyboard.py)
```
def render_frame_grounding(location, frame_intent: dict, *, out_dir, frame_id, provider=None) -> dict
    # -> {"floorplan": Path|None, "camera_view": Path|None}; fail-safe placeholder on engine/Chromium absence
def select_storyboard_window(frame_ids: list[str], center_frame_id: str|None) -> list[str|None]
    # 9-cell 3x3 window: <=9 -> partial fill (None blanks); >9 -> sliding window centered+clamped
def build_scene_storyboard(cells: list[tuple[str|None, Path|None]], *, out_path) -> Path|None
    # row-major 3x3 labeled stitch; NEW geometry constants, never reuse location_grid 2x2 _cell_box
```

## Acceptance (plan §8)
Coherent moving camera across the board; per-frame context has own floorplan+camera-view+labeled 3×3 board, synchronous rounds; `camera_intent.{x,z}`+per-cast placement agent-populated; background_visual happenings-only (DONE); pre-migration projects still complete via deterministic fallback.

## Verification
Offline: unit tests per unit + a mocked-LLM synchronous-loop integration test. Live: gateway :3000 + Vite :5173 (memory `local-dev-stack`), drive Studio in chrome-devtools, run a real project through Stage 2, confirm §8.
