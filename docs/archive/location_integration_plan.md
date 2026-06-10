# Location Integration Plan — Per-Frame Camera/Cast Authoring + `background_visual` Revival

> Status: PROPOSAL / workflow plan. No code in this document — it is the build map an implementer follows.
> Scope: Stage 2 (Phase 2) frame authoring and its handoff to the directional engine, plus the controlled
> reintroduction of a per-frame `background_visual` field. Companion to the diagnosis/analysis already done.
> Repo baseline: `morpheuse-wire` @ `d767057e`.

---

## 1. Purpose

Close the gap between the intended per-frame design and what the code does today, and re-establish a clean
separation between **the static location** and **the dynamic happenings inside it**.

Two coupled goals:

- **A — Agentic per-frame camera/cast authoring.** Frame agents should place cast and camera *by coordinate*
  on the location floorplan, refine over synchronous rounds with visual grounding, and let the directional
  engine solve from those coordinates — not have the engine override a single cardinal guess.
- **B — Revive `background_visual`, constrained.** Bring back the retired per-frame background description,
  but scope it strictly to *happenings* (crowds, time of day, weather, aesthetic/atmosphere) so it complements
  the location reference image instead of competing with it.

---

## 2. Problem recap (why this plan exists)

- The **location** pipeline already matches intent: one Set-Designer agent settles the floorplan over **3
  additive rounds** (`MORPHEUSWIRE_SETDESIGN_ROUNDS=3`) — scale+walls → openings+landmark → objects+logic.
- The **per-frame** pipeline does not. The SceneStager emits only a **cardinal** `cam_direction`
  (N/S/E/W/above/low); a deterministic step (`cold_place_items`) sets the camera to a **fixed global default**
  `{x:0, z:0.7}`; the FrameContractWriter runs **once** and is told to **defer to the engine solve**. There is
  no per-frame coordinate authoring, no multi-turn refinement, and no visual grounding (text only).
- Consequence (ties to the original symptom): because the camera never translates and is chosen as one of four
  cardinals, the per-frame **background** is whichever cardinal cell that token resolves to, with no curated
  camera path keeping it continuous — so the background can read as jumping wall-to-wall.
- Separately, the per-frame free-text background description was **retired** (commit `06c046bf`, with a
  validation purge in `2118aece`). The schema comment on `LocationNode` now says the location reference image
  is "the single source of truth for the background." That over-corrected: it removed the only place to record
  *transient* scene life (a crowd, rain, dusk light) that the static reference image legitimately should not own.

---

## 3. Design principles

1. **One owner per concern.** The static room (geometry, walls, fixtures, set dressing) is owned by the
   **floorplan + location reference image**. The transient life of a shot is owned by **`background_visual`**.
   Neither describes the other.
2. **Coordinates first, cardinals derived.** Agents author camera/cast `(x,z)` + facing + posture on the
   grid; the engine *solves* screen blocking and the cardinal cell from those coordinates. The cardinal becomes
   an output, not the authored input.
3. **Synchronous REP rounds.** All frames in a scene advance together so each agent reasons against neighbors'
   current state, not stale state. This matches the existing Ripple Effect Protocol round model.
4. **Visual grounding, living artifacts.** Each turn sees its own floorplan + camera view in detail and the
   whole scene as a storyboard grid; both re-render every round.
5. **Additive, fail-safe, reuse templates.** Mirror the proven `_settle_set_designer_floorplan` round loop and
   the `location_grid.py` stitcher rather than inventing new machinery.

---

## 4. Part A — Per-frame synchronous camera/cast authoring

### 4.1 Context payload delivered to each frame agent per turn

| Layer | Content | Purpose | Availability |
|---|---|---|---|
| **Main focus** | The agent's own frame: floorplan render (top-down) + its own camera-view render | The shot it is actively authoring | Floorplan from round 1; camera view from round 2 onward |
| **Coherence layer** | 3×3 scene storyboard grid — beat/scene frames, row-major, labeled cells | Cross-frame continuity; makes camera-to-camera deltas visible | Re-rendered each round |
| **Signal layer** | Regular Stage 2 sensitivities (text) from neighbor frames | What would change a neighbor's output; tight constraints | Each round |

Notes:
- **Round 1 grounding is the location floorplan** (already exists from the Set-Designer). No chicken-and-egg:
  the agent places cast + camera onto the known room before any camera view exists.
- **Own camera view** appears from round 2 because it is an *output* of round 1's placement that becomes round
  2's input (self-correction).

### 4.2 The storyboard grid

- **Group = the scene.** For scenes of ≤9 frames the board is one shared scene portrait; for longer scenes it
  becomes a **per-frame sliding window** over the scene (see scene-length handling below). Either way the
  grouping unit is the scene.
- **Layout = fixed 3×3, row-major** (top-left → bottom-right), reading order = frame order, so the camera path
  reads as a left-to-right time sequence.
- **Cells are labeled** (frame id / `local_frame`); labels alone let an agent locate itself — no highlight
  needed.
- **Scene length handling:**
  - `< 9` frames → partial fill, blank unused cells.
  - `= 9` → one frame per cell.
  - `> 9` → **sliding 3×3 window centered on the agent's own frame.** Each agent sees its own frame in the
    center cell plus its nearest neighbors (the frames immediately before and after it in scene order), so it
    always has local before/after context regardless of scene length. Window clamps at scene edges (the first
    and last frames sit off-center rather than padding past the scene). Labels still identify each cell.
- **Reuse:** the `location_grid.py` fixed-cell stitch geometry is the template for building the board and for
  capping/downsampling cells so the image stays legible and token-image cost stays bounded.

### 4.3 The synchronous round loop (per scene)

```
ROUND 1
  for every frame in scene (parallel):
    agent places cast (x,z, facing, posture) + camera (x,z, facing) onto the floorplan
  → engine solves each frame; render own camera view + refresh storyboard board

ROUND 2
  for every frame in scene (parallel):
    agent sees: own floorplan + own camera view + refreshed 3×3 board + neighbor sensitivities
    agent adjusts placement for coherence (camera movement across the scene)
  → re-solve, re-render, re-refresh board

ROUND 3
  repeat; final round's solved camera/blocking is committed
```

- **Synchronous** is mandatory: all frames finish round N before any starts round N+1, otherwise boards are
  half-stale and cross-frame coherence is lost.
- **Round count** configurable (mirror the Set-Designer pattern, e.g. an env knob defaulting to 3, clamped).
- **Fail-safe per round:** a failed/invalid frame keeps its last good placement and continues (same policy as
  `_settle_set_designer_floorplan`).
- **Only mandatory inter-frame change = the camera.** The loop's job is to curate a moving camera across the
  scene; cast/posture change only as the beat requires.

### 4.4 Schema/authoring changes required (described, not coded)

- Promote camera + cast placement to **authored** fields on the frame/skeleton so an agent fills them:
  - `camera_intent.{x, z, facing}` (facing may stay a cardinal; x,z are new authored coordinates).
  - per-cast `placement.{x, z, facing, posture}` (posture vocab already exists: standing/sitting/lying/…).
- These already exist as *consumed* fields — `cold_place_items` reads `camera_intent` / `cast_placements` at
  top priority but today they arrive empty. The work is to **author** them, not to invent the plumbing.
- **Vision-capable model** on the Stage 2 authoring path (current path is a Grok text model). Accept the added
  per-frame cost/latency — confirmed acceptable.

### 4.5 Control direction (resolve the inversion)

- Today the FrameContractWriter is instructed its blocking "must DEFER TO / be reconciled with the engine
  solve." Under this plan, for **camera and cast placement** the engine becomes a **solver of the agent's
  coordinates**, not an overrider of them. Relax that instruction for placement fields specifically; keep the
  engine authoritative only for derived screen geometry the agent does not author.

---

## 5. Part B — Revive `background_visual` (constrained to happenings)

### 5.1 History

- Existed as a per-frame field fed from `Background_Visual_Description` manifest entries.
- **Retired:** `06c046bf` "Remove per-frame background_visual_description from pipeline schema"; follow-up
  `2118aece` purged it from `graph_validate_video_direction`.
- **Still partially plumbed:** `pipeline/graph/parser/core.py` continues to read `Background_Visual_Description`
  into a local `background_visual` and fold it into prose/atmosphere/blocking. So revival is largely re-adding
  the schema field and re-pointing the existing parser plumbing — not a rebuild.

### 5.2 The new, narrowed contract — THIS IS THE CORE RULE

`background_visual` **does NOT describe the location.** The location (walls, geometry, fixtures, architecture,
set dressing, which wall/vista is seen) is owned exclusively by the **floorplan + location reference image /
directional cell.** `background_visual` describes only the **happenings and atmosphere inside that fixed room**:

| Owns it | Examples |
|---|---|
| **Location reference image / floorplan** (NOT `background_visual`) | walls, windows, doors, architecture style, furniture/fixtures, room scale, which cardinal wall/vista the camera faces |
| **`background_visual`** (the revived field) | crowds and background extras, time of day / light quality, weather, season, transient aesthetic/atmosphere (haze, dust, festival banners, steam, falling leaves), ambient motion/life |

One-line test for authors and validators: **if it would still be true of the empty room, it belongs to the
location, not `background_visual`.**

### 5.3 Where it plugs in

- Re-add `background_visual` (happenings-only) as a per-frame field in the frame contract schema.
- Re-point the existing parser plumbing in `parser/core.py` to populate it from the constrained source.
- Feed it to the frame/video prompt **as an atmosphere/overlay layer on top of** the locked location view —
  never as the background geometry itself.
- It composes with the existing `_build_background_lines` (time_of_day, sfx, atmosphere, lighting), which is
  already happenings-flavored; `background_visual` becomes the richer free-text sibling of those lines.

### 5.4 Guardrails against re-contamination (why the original symptom doesn't return)

- **Authoring guardrail:** the agent prompt states the narrowed contract explicitly and gives the empty-room
  test; the field's description forbids naming walls/fixtures/architecture.
- **Validation guardrail:** add a check that flags location-geometry vocabulary appearing in `background_visual`
  (walls, windows, doors, room, architecture, named fixtures) so static description can't leak back in.
- **Prompt-assembly guardrail:** the location directional cell remains the single source of truth for the
  static background; `background_visual` is concatenated as an explicitly-labeled overlay, after the locked
  view block, never replacing it.

---

## 6. Workflow phases (ordered, no code)

1. **Schema groundwork.** Add authored `camera_intent.{x,z}` + per-cast `placement.{x,z,facing,posture}` and
   the constrained `background_visual` field to the frame contract schema definitions. Decide round-count and
   model-selection env knobs (mirroring the Set-Designer knobs).
2. **Round-loop scaffold.** Generalize the `_settle_set_designer_floorplan` additive-round pattern into a
   per-scene **synchronous** frame loop (all frames advance per round). Wire fail-safe last-good retention.
3. **Render + stitch grounding.** Produce per-frame floorplan + camera-view renders at authoring time (not just
   Phase 5), and build the 3×3 labeled storyboard board per scene via the `location_grid.py` stitch template.
   Make both re-render at each round.
4. **Context assembly.** Compose the per-turn payload (own floorplan + own camera view as main focus; storyboard
   board + neighbor sensitivities as context). Swap the Stage 2 authoring path to a vision-capable model.
5. **Control flip.** Adjust the authoring instruction so the engine solves the agent's authored coordinates for
   camera/cast placement instead of overriding them.
6. **`background_visual` revival.** Re-add the field, re-point the parser plumbing, add the atmosphere-overlay
   assembly, and add the location-vocabulary validation guardrail.
7. **Validation + acceptance.** Run the criteria in §8 on a known project before rollout.

Sequencing note: Part B (steps 6) is independent of Part A and can ship first as a quick win; Part A (steps
1–5) is the larger change. They converge at prompt assembly.

---

## 7. Open decisions / risks

- **Scenes > 9 frames:** resolved — **sliding 3×3 window centered on each frame** (clamped at scene edges).
  Implication: for long scenes the storyboard board is rendered **per frame instance** (each agent's window is
  unique), not one shared scene board, so the round refresh regenerates a window per frame rather than a single
  board. Caching unchanged neighbor cells between rounds matters more here for cost.
- **Cost/latency:** vision model + multi-round + per-round renders multiply per-frame cost. Bound it via round
  cap, cell downsampling, and caching unchanged renders between rounds.
- **Round count vs. convergence:** 3 is the starting default; watch for frames that oscillate between rounds
  (add a "no-change → freeze" early-out if needed).
- **Migration safety:** older graph snapshots lack the new authored fields — keep the deterministic
  `cold_place_items` fallback so pre-migration projects still resolve (additive, never hard-fail).
- **`background_visual` scope creep:** the single biggest risk is authors drifting back to describing the room.
  The validation guardrail (§5.4) is not optional — it is what prevents the original contamination from
  returning.

---

## 8. Acceptance criteria

- A scene's frames show a **coherent, moving camera** across the storyboard board (camera position/ facing
  changes intentionally frame-to-frame), not independent cardinal picks.
- Each frame agent's context demonstrably includes its own floorplan + camera view and the labeled 3×3 board;
  rounds run synchronously (all frames at round N before any at N+1).
- `camera_intent.{x,z}` and per-cast `placement` are **populated by the agent** (not empty/defaulted) on new
  runs.
- `background_visual` is present and contains **only happenings/atmosphere**; the location-vocabulary validator
  passes (no walls/fixtures/architecture terms), and the static background still comes from the location cell.
- Pre-migration projects still complete via the deterministic fallback (no hard failures).

---

*Authored as a build map. Git references (`06c046bf`, `2118aece`) and code anchors (`_settle_set_designer_floorplan`,
`cold_place_items`, `parser/core.py`, `location_grid.py`) are current as of `d767057e`.*
