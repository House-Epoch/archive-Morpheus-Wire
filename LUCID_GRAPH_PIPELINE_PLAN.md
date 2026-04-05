# Lucid Graph Pipeline — Implementation Plan

## Premise

Token cost scales linearly with project size in the current ScreenWire pipeline because every agent re-reads prose and re-derives context. The Lucid Graph Pipeline replaces this with a narrative graph that accumulates structured data as Morpheus processes story chunks. Downstream agents become verifiers, not authors. Image and video prompts are assembled programmatically from graph data — no LLM crafts them.

---

## Architecture Change Summary

### Current Pipeline (ScreenWire AI)
```
CC writes prose → Decomposer reads ALL prose, extracts flat JSON →
Prod Coordinator reads 6+ files, LLM-crafts Chinese prompts per frame →
Video Agent reads frames + prose, LLM-crafts shot briefs per clip
```
Every agent is a prose reader and a prompt author. Token cost = O(N * agents).

### Lucid Graph Pipeline
```
CC writes prose → Morpheus builds graph incrementally →
Graph API assembles prompts deterministically →
Agents verify generated output, re-trigger on failure
```
Morpheus is the only prose reader. Prompt assembly is code, not LLM. Downstream agents are quality gates. Token cost = O(N) for Morpheus + O(failures) for verification.

---

## Pipeline Phases

### Phase 0 — Scaffold (unchanged)
Create project directory, `project_manifest.json`, `source_files/`, `onboarding_config.json`.

### Phase 1 — Narrative (unchanged)
Director reads source material, writes project brief. CC runs 3 sub-phases:
1. **Architect** — writes `creative_output/outline_skeleton.md`
2. **Prose** — writes scenes into `creative_output/creative_output.md`
3. **Assembly** — validates and finalizes

### Phase 2 — Morpheus (replaces Decomposer)
Morpheus starts as soon as the skeleton exists. Two stages:

**Stage A — Skeleton Pre-Seed (parallel with CC Prose):**
Morpheus reads `outline_skeleton.md` and seeds the graph with:
- `ProjectNode` — from `onboarding_config.json` (stickiness, media type, style/genre/mood, aspect ratio)
- `WorldContext` — inferred from story foundation section (era, culture, setting, conflict)
- `VisualDirection` — from onboarding config style/genre/mood tags → resolved style prefix
- `CastNode` per character — from character roster (name, role, physical traits, personality, arc, relationships)
- `LocationNode` per location — from location roster (name, sensory details, scenes used)
- `PropNode` per significant prop — from skeleton beats
- `SceneNode` per scene — from per-scene construction specs (location, time, cast present, entry/exit conditions, beats, mood, pacing)
- Relationship edges — from skeleton relationships, cast interactions across scenes
- `CastVoice` seeds — from voice notes in character descriptions

This gives Morpheus a rich graph before any prose exists. Entity identities, world context, scene structure, and relationships are all established.

**Stage B — Prose Processing (after CC completes):**
Morpheus reads `creative_output.md` chunk by chunk (scene by scene, or as it judges appropriate). Per chunk:

1. **Dispatch helper swarm** (or process inline — Morpheus decides):
   - **Segmenter** — identifies frame boundaries, assigns formula tags
   - **Identity Mapper** — discovers new/updated entity details from prose (refines skeleton seeds)
   - **State Tracker** — per-frame cast/prop/location state snapshots (absolute, copy-and-mutate)
   - **Atmosphere Agent** — lighting, particles, weather, materials per frame
   - **Dialogue Parser** — extracts lines, bracket directions, ENV tags, temporal spans

2. **Assembly Queue** — helper output goes to holding pen, not master graph

3. **Audit** — Morpheus validates:
   - Completeness: every frame has cast, location, environment, composition
   - Continuity: prop possession chains, cast presence, location consistency
   - Dialogue spans: start/end frames assigned, reaction shots identified

4. **Targeted correction** — trace provenance on conflicts, re-run specific extraction

5. **Commit** — approved data written to master graph

6. **Advance** — move to next chunk. Graph accumulates.

**Stage C — Graph Finalization:**
After all prose is processed:
- Run full continuity check across all frames (`graph_continuity --check-all`)
- Compute scene tension scores
- Resolve any remaining gaps
- Mark all `seeded_domains` as complete

**Stage D — Prompt Assembly (deterministic, no LLM):**
For every frame in `frame_order`, the prompt assembler reads the graph and builds:
- **Image composition prompt** (Chinese bilingual) from:
  - `FrameEnvironment.lighting` → 光影描述 segment
  - `FrameEnvironment.atmosphere` + `materials_present` → 环境细节 segment
  - `CastFrameState.action` + `emotion` + `spatial_position` → 人物动作与情绪 segment
  - `SceneNode.time_of_day` + `LocationNode.description` → 场景描述 segment
  - `FrameComposition.lens` + `FormulaTag` → Camera technical suffix
  - `VisualDirection.style_prefix` → media type prefix
  - Anti-CG suffix (always appended)
  - Physical imperfection anchors (selected from `materials_present`)

- **Video motion prompt** from:
  - `FrameEnvironment.atmosphere.ambient_motion` → environmental motion layer
  - `CastFrameState.action` → character performance direction
  - `CastFrameState.emotion` → emotional beat
  - `DialogueNode.raw_line` (if dialogue frame) → spoken text for lip sync
  - `FrameComposition.movement` → camera motion instruction
  - `VisualDirection.style_prefix` → style lock
  - Diegetic audio layer from `DialogueNode.env_*` tags

- **Reference image list** from:
  - `CastNode.composite_path` for each cast member in frame
  - `LocationNode.primary_image_path` for frame location
  - Previous composed frame path if `continuity_chain == True`

Prompts are written to `frames/prompts/{frame_id}_image.json` and `video/prompts/{frame_id}_video.json`.

**Stage E — Manifest Materialization:**
Morpheus exports the graph into the flat file format downstream agents expect:
- `cast/{cast_id}.json` — from `CastNode`
- `locations/{location_id}.json` — from `LocationNode`
- `props/{prop_id}.json` — from `PropNode`
- `dialogue.json` — from `DialogueNode` registry
- `project_manifest.json` updates — frames[], cast[], locations[], props[] arrays
- `logs/scene_coordinator/visual_analysis.json` — from `VisualDirection`

This bridge means all existing skills (sw_generate_image, sw_generate_frame, sw_generate_video, etc.) work without modification.

### Phase 3 — Asset Generation (agents become verifiers)

**Scene Coordinator → Image Verifier:**
- Does NOT craft prompts (graph already built them)
- Reads `visual_analysis.json` (materialized from graph)
- Generates mood boards, cast composites, location refs, prop images using existing skills
- Prompts come from graph data (CastNode.identity → composite prompt, LocationNode.description → location prompt)
- Verifies generated images: correct character count, no text leaks, color accuracy
- Re-triggers generation on failure with rephrased prompt
- Updates manifest with image paths

**Voice Director → Voice Verifier:**
- Reads `CastNode.voice` from graph (materialized to cast profiles)
- Writes voice profile JSONs (same format)
- Updates manifest with voice paths
- No change in behavior — voice profiling is already structured

### Phase 4 — Frame Composition (agent becomes verifier)

**Production Coordinator → Composition Verifier:**
- Does NOT craft Chinese bilingual prompts (graph prompt assembler already built them)
- Reads pre-built prompts from `frames/prompts/{frame_id}_image.json`
- Reads pre-built reference image lists from prompt files
- Calls `sw_generate_frame` with the pre-assembled prompt and ref images
- Verifies generated frames: color accuracy, text leaks, character errors, composition match
- Re-triggers with correction prompt on failure (max 2 passes)
- Updates manifest with composed image paths
- Builds timeline from dialogue audio durations

### Phase 5 — Video Generation (agent becomes verifier)

**Video Agent → Video Verifier:**
- Does NOT craft shot briefs (graph prompt assembler already built them)
- Reads pre-built prompts from `video/prompts/{frame_id}_video.json`
- Reads composed frame images as first-frame input
- Routes to correct API (p-video for dialogue with audio, grok-video otherwise)
- Verifies generated clips: motion quality, lip sync, continuity with adjacent clips
- Re-triggers on failure
- Updates manifest with video paths

### Phase 6 — Export (unchanged)
ffmpeg stitches clips, normalizes audio, outputs final video.

---

## What To Build

### Already Built
- [x] `graph/schema.py` — complete data contract (7 node types, provenance, absolute snapshots, dialogue spans, prop/location mutations)
- [x] `graph/store.py` — atomic JSON persistence
- [x] `graph/queue.py` — assembly queue (holding pen for helper output)
- [x] `graph/api.py` — Morpheus tool belt (query, upsert, edges, continuity, provenance, propagation)
- [x] `skills/graph_init` — initialize graph
- [x] `skills/graph_query` — query graph
- [x] `skills/graph_upsert` — insert/update nodes
- [x] `skills/graph_edge` — create/close edges
- [x] `skills/graph_continuity` — continuity checks, provenance tracing, pruning
- [x] `skills/graph_propagate` — copy-and-mutate state propagation

### To Build

#### Core
- [ ] `graph/prompt_assembler.py` — deterministic image + video prompt assembly from graph data
  - `assemble_image_prompt(graph, frame_id) → ImagePrompt`
  - `assemble_video_prompt(graph, frame_id) → VideoPrompt`
  - `assemble_composite_prompt(graph, cast_id) → str`
  - `assemble_location_prompt(graph, location_id) → str`
  - `resolve_ref_images(graph, frame_id) → list[str]`
  - Chinese bilingual template with all 6 segments
  - Formula tag → lens mapping
  - Anti-CG suffix + physical imperfection selection
  - Video prompt: style prefix + environmental motion + camera + character performance + audio layers

- [ ] `graph/materializer.py` — export graph to flat files for existing skills
  - `materialize_cast_profiles(graph, output_dir)`
  - `materialize_location_profiles(graph, output_dir)`
  - `materialize_prop_profiles(graph, output_dir)`
  - `materialize_dialogue(graph, output_path)`
  - `materialize_manifest_updates(graph) → dict`
  - `materialize_visual_analysis(graph, output_path)`

- [ ] `skills/graph_assemble_prompts` — CLI wrapper for prompt assembler
- [ ] `skills/graph_materialize` — CLI wrapper for materializer

#### Agent Prompts
- [ ] `agent_prompts/morpheus.md` — Morpheus system prompt
  - Role: graph orchestrator, replaces Decomposer
  - Skills: all graph_* skills + sw_read_manifest + sw_queue_update + sw_update_state
  - Behavior: read skeleton → pre-seed → read prose → process chunks → audit → commit → assemble prompts → materialize
  - Quality standards: what "complete" means per frame
  - Helper swarm dispatch guidelines
  - Continuity validation requirements
  - Error correction protocol

- [ ] `agent_prompts/image_verifier.md` — replaces Scene Coordinator creative work
  - Role: generate images from pre-built prompts, verify output quality
  - Skills: sw_generate_image, sw_fresh_generation, sw_edit_image, sw_verify_cast, graph_query
  - Behavior: read prompts from graph output, generate, verify, re-trigger on failure

- [ ] `agent_prompts/composition_verifier.md` — replaces Production Coordinator prompt crafting
  - Role: generate composed frames from pre-built prompts, verify output quality
  - Skills: sw_generate_frame, sw_generate_frame_flux, skill_verify_media, graph_query
  - Behavior: read pre-assembled prompts, call generation, verify, re-trigger, build timeline

- [ ] `agent_prompts/video_verifier.md` — replaces Video Agent prompt crafting
  - Role: generate video clips from pre-built prompts, verify output quality
  - Skills: sw_generate_video, skill_extract_last_frame, skill_slice_audio, skill_verify_media, graph_query
  - Behavior: read pre-assembled prompts, route API, generate, verify, re-trigger

#### Pipeline Runner
- [ ] `run_pipeline.py` modifications:
  - Update paths from old APP_DIR to lucid_graph_pipeline directory
  - Phase 2: spawn Morpheus instead of Decomposer
  - Morpheus starts after skeleton exists (parallel with CC prose, or after CC completes for MVP simplicity)
  - Phase 3: spawn Image Verifier + Voice Director (Voice Director unchanged)
  - Phase 4: spawn Composition Verifier
  - Phase 5: spawn Video Verifier
  - Add graph initialization in Phase 0 scaffold

#### Test Project
- [ ] `test_project/` — project directory for the Mei/Lin test
  - `source_files/pitch.md` — the Mei/Lin story pitch
  - `source_files/onboarding_config.json` — stickiness 3, live_action, short (3 scenes)
  - `.env` in pipeline root with API keys

---

## Prompt Assembly Spec

### Image Prompt Template (Chinese Bilingual)

```
{style_prefix}{scene_description}。{character_action_emotion}。{environmental_details}。{lighting_shadow}。{camera_technical_suffix}。非数码渲染，非CG，非插画。画面内无任何文字。
```

**Source mapping from graph:**

| Segment | Graph Source | Assembly Logic |
|---|---|---|
| style_prefix | `ProjectNode.visual.style_prefix` | Direct lookup from media_type |
| scene_description | `SceneNode.time_of_day` + `LocationNode.description` + `FrameEnvironment.atmosphere.weather` | Template: `{time_chinese}，{location_desc_chinese}` |
| character_action_emotion | `CastFrameState.action` + `.emotion` + `.spatial_position` + `CastNode.name` | Template: `{name}{action_chinese}，{emotion_expression}` |
| environmental_details | `FrameEnvironment.foreground_objects` + `.midground_detail` + `.background_depth` + `.atmosphere.particles` | Enumerate as Chinese descriptors |
| lighting_shadow | `FrameLighting.direction` + `.quality` + `.color_temp` + `.motivated_source` + `.shadow_behavior` | Template: `{source}的{quality}{color}光从{direction}照射` |
| camera_technical_suffix | `FrameComposition.lens` + `FormulaTag` → shot type | `Camera: ARRI Alexa, Cooke S4 {lens}. {shot_desc}.` |
| anti_cg | Static | `非数码渲染，非CG，非插画。画面内无任何文字。` |
| imperfection | `FrameEnvironment.materials_present` | Pick 1-2 material-appropriate anchors (wood→木纹裂缝, metal→金属氧化痕迹, skin→皮肤毛孔与细纹) |

**Continuity prefix:** If `FrameNode.continuity_chain == True`, prepend `同一场景，保持环境光线一致。`

### Video Prompt Template

```
{style_prefix} {environmental_motion} {background_events} {camera_motion} {character_performance} {emotional_beat} {audio_section}
```

| Segment | Graph Source |
|---|---|
| style_prefix | `ProjectNode.visual.style_prefix` (locked across all frames) |
| environmental_motion | `FrameEnvironment.atmosphere.ambient_motion` + `.particles` + `.weather` |
| background_events | `FrameEnvironment.background_depth` + scene context |
| camera_motion | `FrameComposition.movement` (ONE instruction max) |
| character_performance | `CastFrameState.action` + `.emotion` + `.posture` + `.facing_direction` |
| emotional_beat | `FrameNode.emotional_arc` + `visual_flow_element` → one-sentence purpose |
| audio (grok only) | `DialogueNode.env_*` tags → 3-layer soundscape |
| dialogue text | `DialogueNode.raw_line` → `Speaking: "{line}"` for all dialogue frames |

### Reference Image Resolution

Per frame, build comma-separated ref image list:
1. If `continuity_chain == True`: previous frame's composed image FIRST
2. All `CastNode.composite_path` for cast in frame (max 4-5)
3. `LocationNode.primary_image_path` for frame's location

### Cast Composite Prompt

```
{style_prefix}Full body character portrait, head to toe visible. {age} {ethnicity} {gender}, {build}. {hair_desc}. Wearing {wardrobe}. {neutral_background}, {lighting}, three-quarter view, standing pose.
```

Source: `CastNode.identity.*` fields directly.

### Location Prompt

```
{style_prefix}Cinematic wide establishing shot. {time_of_day_lighting}. {atmosphere}. {name}: {description}. {mood_for_scene}. No characters, environmental focus.
```

Source: `LocationNode.*` fields + `SceneNode.mood_keywords`.

---

## Test Project Configuration

**Story:** Mei/Lin courtesan pitch (provided by user)
**Pipeline:** pitch_idea
**Stickiness:** 3 ("Follow the original direction; you may add transitional scenes, flesh out environments, and apply full literary craft.")
**Output size:** short (3 scenes)
**Media type:** live_action
**Aspect ratio:** 16:9
**Style:** cinematic, period drama
**Genre:** romance, drama
**Mood:** intimate, bittersweet, hopeful

**Expected output:**
- ~3 scenes (the auction/salon, the Go game, the reunion at the flower shop)
- ~14-20 frames per scene at stickiness 3
- ~42-60 total frames
- Cast: Mei, Lin, Min Zhu, Madame Chou, Zhao (minor), servant girl (minor)
- Locations: Lu Xian brothel interior, Mei's bedroom/patio, flower shop exterior, flower shop interior, street/road
- Props: Go board, tea set, letter/note, coin pouch, flowers/orchids, hair ribbon, lantern

---

## Execution Order

```
1. Set up .env with API keys
2. Create test project scaffold (source_files, onboarding_config, manifest)
3. Initialize graph (graph_init)
4. Run Phase 1 (Director + CC — unchanged)
5. Run Phase 2 (Morpheus — skeleton pre-seed → prose processing → prompt assembly → materialize)
6. Run Phase 3 (Image Verifier + Voice Director — generate from pre-built prompts, verify)
7. Run Phase 4 (Composition Verifier — generate frames from pre-built prompts, verify)
8. Run Phase 5 (Video Verifier — generate clips from pre-built prompts, verify)
9. Run Phase 6 (Export — ffmpeg stitch)
```

---

## Key Metrics to Measure

- **Token usage per phase** — compare Morpheus (graph) vs Decomposer + Prod Coordinator (prose re-reading)
- **Prompt quality** — are deterministic graph-assembled prompts as good as LLM-crafted ones?
- **Frame completeness** — does every frame have all required graph data for prompt assembly?
- **Continuity errors** — how many conflicts does the graph detect vs how many slip through?
- **End-to-end time** — is the parallel skeleton pre-seed actually faster?
- **Failure rate** — do verifier agents catch and fix more issues than the current creative agents?
