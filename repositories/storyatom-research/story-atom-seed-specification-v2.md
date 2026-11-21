# STORY ATOM MASTER ARCHITECTURE & TECHNICAL SPECIFICATION (v2.0)
**Engineered for the Storyhouse Suite:** `Morpheus Wire` · `Lucid Lines` · `SpatialLang` · `Roll Ignition`  
**Date:** October 17, 2026 | **Repository Target:** `house-epoch/story-atom-cloud-mcp` & `morpheuswire`

---

## 1. EXECUTIVE ARCHITECTURE: WHAT STORY ATOM IS

**Story Atom** is a deterministic-plus-semantic narrative knowledge graph engine (an Obsidian Vault / Graphify-style Directed Acyclic Graph in the cloud and local Electron) that dissects, atomizes, and categorizes unstructured narrative text into a queryable, 6-level, 35-node schema.

Instead of feeding an entire screenplay, novel, or transcript into an expensive flagship LLM at once—where it skims, hallucinates, drifts, or exhausts context budgets—Story Atom splits narrative cognition into two specialized layers:

1. **The Pre-Graph Decision Layer (`LAYA` by ConvAI Innovations):**
   * Runs locally via fine-tuned weights (Electron) or in the cloud via Boundless (`https://inference.boundless.network/v1` using `BOUNDLESS_API_KEY`).
   * **Never writes, imagines, or hallucinates.** It only answers millisecond-latency binary (`Yes`/`No`), categorical (`Class` from a fixed enum), or scalar ranking (`0.0–1.0`) questions over uniform **25-token perception slices** to build the **Skeleton Graph**.
2. **The Tiered LLM Reasoning Layer (Light Cache -> Decision Router -> High-Effort Flagship):**
   * **Lightest-Effort Model:** Processes and caches **L1–L3 Foundation Nodes**.
   * **Decision Router (LAYA / JEV):** Evaluates incoming requests against the graph to package **Hot Context** (active target nodes + immediate `T_n` slice), **Warm Context** (1-hop downward dependencies + L1–L3 cache), and leaves unrelated nodes **Cold (dimmed)**.
   * **Flagship High-Effort Model (Luna High / Astra High):** Consumes the compact context package to execute semantic synthesis (L4–L6), resolve floating ambiguities, author new narrative beats, enforce continuity, and orchestrate downstream media generation.

---

## 2. THE 4-TIER LAYA PRE-GRAPH PIPELINE

### Core Axiom: *Time & Space Are Measured by Exposure (Consumption)*
Time in a story is not guessed by an LLM; it is **measured perceptively** as the text is consumed, 25 tokens at a time. Simultaneously, Space is tracked as a **Relational Coordinate Grid (`Space × Time`)** across those exact same 25-token slices.

| Pipeline Tier | Token Window / Trigger | Model / Mechanism | Deterministic Operations & Graph Outputs |
| :--- | :--- | :--- | :--- |
| **Tier A: 25-Token Micro-Pass (Vertical Touch)** | **25 Tokens** core stride + **10-token Warm-Up** & **10-token Cool-Down** overfill (`T1, T2, T3...`) | **LAYA** (Parallel Boolean + Class Enum) | **Pass A1 (5 Core Anchors):** Flags `L4.characters`, `L4.locations`, `L4.props`, `L6.dialogue` (as raw `utterance`), and `L6.movement` (action verbs).<br>**Pass A2 (6 Sensory & Temporal Flags):** Flags explicit words for `L6.sound`, `L6.wardrobe`, `L6.color`, `L6.ambience`, `L6.camera`, `L4.factions`, and `L2.story_time` jump markers (`FLASHBACK`, `LATER`, `MEANWHILE`).<br>**Pass A3 (8 Spatial Primitives):** Extracts `Entity -> Relation -> Zone/Anchor` triples (`ENTER`, `EXIT`, `AT_ANCHOR`, `MOVE_TOWARD`, `MOVE_AWAY`, `ON_SURFACE`, `INSIDE_CONTAINER`, `ADJACENT_TO`). |
| **Tier B: 250-Token Horizontal Investigators & Dialogue Ladder** | **100–250 Token** source evidence window; triggered deterministically every **750 combined tokens** (source + slices) | **LAYA** Specialized Investigators (`Entity`, `Location`, `Prop`, `Dialogue`, `Beat`) | **1. Alias Coalescence:** Merges surface aliases (`"Ben"` + `"Mr. Waters"` -> `chr_ben_waters`) while separating distinct people (`"Mr. Waters [Father]"`) using source evidence.<br>**2. Spatial Inertia Engine:** Carries each entity's last known `zoneId` forward across `T_n` slices (`isInferredByInertia: true`) until an explicit `MOVE` or `EXIT` occurs.<br>**3. 3-Step Dialogue Ladder:** Stitches adjacent `utterances` into complete `lines` (250–500t macro window), then runs binary `Yes/No` speaker checks against present cast to promote `lines` to confirmed `L6.dialogue` (leaving unverified lines floating for the LLM). Logs `Speaker -> Listener` edges to seed `L5.relationships`.<br>**4. Top-Down Beat Coalescer:** Merges adjacent `T_n` slices into continuous **Beats (`B1, B2...`)** using a top-down weight taper (`L6: 40%`, `L5: 22%`, `L4: 20%`, `L3: 10%`, `L2: 5%`, `L1: 3%`; threshold `>= 0.70`). |
| **Tier C: 1,000-Token Fixed-Enum & Metric Classifier** | Rolling **1,000-Token** macro checkpoint | **LAYA** Preset Category Picker + Deterministic Math | Pre-classifies `L1.genre`, `L1.space` (scale), `L2.era`, `L2.tone`, `L5.narrator`, `L5.perspective` (`background`, `unknowing`, `knowing`, `subjective`), `L6.media_style`, and `L6.narrative_voice`.<br>**Deterministic Metrics:** Calculates `L2.progression` from `T_n`-per-`Beat` density and action/dialogue ratio; routes remaining nouns into `L3.existence` (organics) vs. `L3.advancements` (inorganics); flags elements recurring across `>= 3` Beats as `L5.motifs`. |
| **Tier D: Semantic Synthesis & Refinement** | Scoped per `Beat` or **1,000-Token** skeleton digest | **Flagship LLM** (Light Cache for L1–L3; High Effort for L4–L6) | Resolves floating unattributed `lines`, authors high-level semantic nodes (`L1.theme`, `L2.setting`, `L2.principles`, `L3.world/culture/events`, `L4.narratives/information`, `L5.goals/conflicts/arcs/plot/relationships/character_interior`), and enforces `Inherit, Do Not Repeat`. |

---

## 3. THE MASTER 35-NODE ENUM SCHEMA (L1 FLOOR TO L6 TOP GATE)

In the Story Atom topology and UI, **L1 sits at the bottom floor** (anchored to the `Time` / `Beat` navigation bar) and **L6 sits at the top gate** (Expression). Every upper node must link downward (`depends_on`) to the lower-level nodes it inherits from and tether to the `time_points` (`T_n`) and `beats` (`B_n`) where it surfaces.

### 3.1 Universal Node JSON Envelope
Every node across all 6 levels shares this exact outer envelope. Only the inner `payload` changes based on `node_type`:

```json
{
  "id": "chr_ben_waters",
  "level": "L4",
  "node_type": "characters",
  "canonical_name": "Ben Waters",
  "aliases": ["Ben", "Mr. Waters", "Waters"],
  "time_points": ["T1", "T3", "T5", "T6"],
  "beats": ["B1", "B2"],
  "depends_on": ["era_contemporary_noir", "cult_harbor_union", "ex_human"],
  "summary": "Dockside investigator hiding his father's debt ledger.",
  "payload": {
    "role_enum": "protagonist",
    "faction_ids": ["fac_waters_family"],
    "base_visual_traits": "Late 30s, salt-and-pepper stubble, scar over left brow",
    "voice_profile": "Low, clipped, dryly defensive"
  },
  "meta": {
    "source": "laya_merged_then_llm_enriched",
    "confidence": 0.96,
    "ripple_dirty": false,
    "revision": 3
  }
}
```

### 3.2 Complete 6-Level · 35-Node Specification Table

#### LEVEL 1 · ROOT ATOMS (4 Nodes — The Floor & Global Orbits)
*Nothing births L1; L1 births the entire graph. Cached in Lightest-Effort Tier.*

| # | Enum (`node_type`) | Downward `depends_on` | Canonical `payload` Contract | Agent Read & Write Instruction |
| :--- | :--- | :--- | :--- | :--- |
| **1** | `time` | `[]` *(Root Floor)* | `slices`: `{ id: "T1", token_start, token_end, warmup_start, cooldown_end, raw_text }[]`<br>`beats`: `{ id: "B1", time_points: ["T1","T2"], continuity_score: 0.84, story_time_id }[]` | **Read:** Primary horizontal floor navigator.<br>**Write:** Never guess sequence; anchor every L2–L6 node to exact `T_n` and `B_n` IDs. |
| **2** | `space` | `["time"]` | `scale_enum`: `"contained" \| "local" \| "regional" \| "global" \| "cosmic"`<br>`ground_plane_rule`: `{ road_flush_px: 1, water_flush_px: 0, road_geometry: "right_angle_or_wide_spline" }`<br>`topology_graph`: `{ zones[], portals[] }`<br>`spatial_timeline`: `TemporalSpatialState[]` | **Read:** Relational coordinate grid (`Space x Time`) with Spatial Inertia.<br>**Write:** Maintain continuous zone occupancy across `T_n`; compile to `SpatialLang`. |
| **3** | `genre` | `[]` *(Global Orbit)* | `primary_genre`: `"noir" \| "sci_fi" \| "thriller" \| "comedy" \| "drama" \| "fantasy" \| "horror" \| "action" \| "mystery" \| "western"`<br>`sub_genres`: `string[]`<br>`conventions`: `string[]` | **Read:** Global stylistic and structural filter.<br>**Write:** Govern permissible `existence`, `tone`, and `L6` visual conventions. |
| **4** | `theme` | `[]` *(Global Orbit)* | `central_thesis`: `string`<br>`core_tension`: `{ pole_a: string, pole_b: string }`<br>`thematic_question`: `string` | **Read:** Core philosophical meaning.<br>**Write:** Every `L5.conflict`, `arc`, and `motif` must test or express `core_tension`. |

#### LEVEL 2 · STORY FOUNDATIONS (6 Nodes — World Laws & Temporal Lanes)
*Emerges from L1. Cached in Lightest-Effort Tier.*

| # | Enum (`node_type`) | Downward `depends_on` | Canonical `payload` Contract | Agent Read & Write Instruction |
| :--- | :--- | :--- | :--- | :--- |
| **5** | `setting` | `["space", "genre"]` | `macro_region`: `string`<br>`geography_climate`: `string`<br>`architectural_vernacular`: `string` | **Read:** Macro environmental anchor.<br>**Write:** Inherit into all `L4.locations` without repeating text. |
| **6** | `era` | `["time", "genre"]` | `period_enum`: `"ancient" \| "medieval" \| "industrial" \| "mid_20th" \| "contemporary" \| "near_future" \| "far_future" \| "timeless"`<br>`year_or_epoch`: `string`<br>`tech_ceiling`: `string` | **Read:** Hard temporal/historical filter.<br>**Write:** Block anachronistic `advancements`, `props`, or `wardrobe`. |
| **7** | `principles` | `["genre", "theme", "era"]` | `immutable_laws`: `string[]`<br>`forbidden_contradictions`: `string[]`<br>`world_logic_rules`: `string` | **Read:** **Hard Continuity Gate.**<br>**Write:** Reject any edit or generation that violates `immutable_laws`. |
| **8** | `tone` | `["genre", "theme"]` | `register_enum`: `"gritty" \| "satirical" \| "suspenseful" \| "melancholic" \| "mythic" \| "naturalistic" \| "surreal"`<br>`humor_gravity_ratio`: `number (0.0–1.0)` | **Read:** Emotional gravity governor.<br>**Write:** Modulate `L6.ambience`, `color`, `dialogue`, and `narrative_voice`. |
| **9** | `story_time` | `["time"]` | `lane_type`: `"main_present" \| "flashback" \| "flashforward" \| "parallel_timeline" \| "trailer_cut"`<br>`chronological_rank`: `number`<br>`beat_ids`: `string[]` | **Read:** Separates narrative presentation order from chronological order.<br>**Write:** Fork a new lane on temporal jumps (`FLASHBACK`) or non-linear trailer cuts. |
| **10** | `progression` | `["time", "story_time", "tone"]` | `pacing_enum`: `"kinetic" \| "measured" \| "slow_burn" \| "montage"`<br>`avg_tokens_per_beat`: `number`<br>`action_to_dialogue_ratio`: `number` | **Read:** Deterministic rhythm metric.<br>**Write:** Governs cut frequency in `Morpheus Wire` and scene length in `Lucid Lines`. |

#### LEVEL 3 · WORLD & EVENTS (5 Nodes — The Organic & Inorganic Biome)
*Shaped by L2 Foundations. Cached in Lightest-Effort Tier.*

| # | Enum (`node_type`) | Downward `depends_on` | Canonical `payload` Contract | Agent Read & Write Instruction |
| :--- | :--- | :--- | :--- | :--- |
| **11** | `world` | `["setting", "era", "principles"]` | `world_name`: `string`<br>`geopolitical_state`: `string`<br>`resource_economy`: `string` | **Read:** Macro civilization container.<br>**Write:** Anchor faction politics and world stakes here. |
| **12** | `culture` | `["world", "era", "tone"]` | `norms_customs`: `string[]`<br>`social_hierarchy`: `string`<br>`idioms_slang`: `string[]` | **Read:** Behavioral and linguistic code.<br>**Write:** Feed idioms into `L6.dialogue` and customs into `L4.factions`. |
| **13** | `existence` | `["world", "genre", "setting"]` | `category_enum`: `"human" \| "species" \| "creature" \| "flora" \| "supernatural_being"`<br>`biology_traits`: `string`<br>`capabilities_limits`: `string` | **Read:** Organic/living taxonomy.<br>**Write:** Every `L4.character` must link down to a valid `existence` node. |
| **14** | `advancements` | `["world", "era", "principles"]` | `category_enum`: `"infrastructure" \| "weaponry" \| "transport" \| "communication" \| "everyday_tech"`<br>`mechanism`: `string`<br>`visual_form`: `string` | **Read:** Inorganic/tech taxonomy.<br>**Write:** Every `L4.prop` and `location` system inherits from `advancements`. |
| **15** | `events` | `["world", "story_time", "time"]` | `scope_enum`: `"historical_backstory" \| "inciting_world_event" \| "ongoing_crisis"`<br>`impact_summary`: `string`<br>`affected_factions`: `string[]` | **Read:** Macro occurrences in the world.<br>**Write:** Connect world catalysts to `L5.goals` and `conflicts`. |

#### LEVEL 4 · ENTITIES & NARRATIVES (6 Nodes — Concrete Nouns & Story Threads)
*Extracted in LAYA Tier A, merged in Tier B, and enriched in Tier D.*

| # | Enum (`node_type`) | Downward `depends_on` | Canonical `payload` Contract | Agent Read & Write Instruction |
| :--- | :--- | :--- | :--- | :--- |
| **16** | `characters` | `["existence", "culture", "time"]` | `role_enum`: `"protagonist" \| "antagonist" \| "deuteragonist" \| "supporting" \| "background"`<br>`faction_ids`: `string[]`<br>`base_visual_traits`: `string`<br>`voice_profile`: `string` | **Read:** Canonical cast identity (`chr_first_last`) with coalesced `aliases`.<br>**Write:** Never duplicate nodes for aliases; use `base_visual_traits` for **Soul** Base References. |
| **17** | `locations` | `["setting", "era", "advancements", "space", "time"]` | `venue_type`: `"interior" \| "exterior" \| "transit"`<br>`sub_zones`: `string[]`<br>`base_visual_prompt`: `string` | **Read:** Bounded 3D stage inside `L1.space`.<br>**Write:** Export `sub_zones` to `SpatialLang StageDSL` and `base_visual_prompt` to `Morpheus Wire`. |
| **18** | `props` | `["advancements", "era", "space", "time"]` | `prop_class`: `"key_plot_item" \| "inventory_gear" \| "set_dressing"`<br>`custody_timeline`: `{ beat_id, holder_id, zone_id, state_tag }[]`<br>`base_visual_prompt`: `string` | **Read:** Tracked physical object across time and space.<br>**Write:** Maintain `custody_timeline` for `Roll Ignition` inventory and visual continuity. |
| **19** | `factions` | `["culture", "world", "events"]` | `ideology`: `string`<br>`member_character_ids`: `string[]`<br>`visual_insignia_wardrobe`: `string` | **Read:** Group/alliance entity.<br>**Write:** Inherit `visual_insignia_wardrobe` into member `L6.wardrobe` states. |
| **20** | `narratives` | `["theme", "story_time", "time"]` | `lane_priority`: `"A_plot" \| "B_plot" \| "C_plot" \| "character_thread"`<br>`primary_character_ids`: `string[]`<br>`beat_ids`: `string[]` | **Read:** Story threads/lanes (distinct from `L5.plot` ordered events).<br>**Write:** Cluster related `Beats` into narrative threads. |
| **21** | `information` | `["narratives", "time"]` | `secret_or_fact`: `string`<br>`origin_beat_id`: `string`<br>`holder_ledger`: `{ beat_id, known_by_character_ids[], viewer_knows: boolean }[]` | **Read:** Epistemic secret/clue tracker.<br>**Write:** Prevent characters from speaking or acting on `information` prior to the `Beat` where they learn it; mask spoilers in Trailer cuts. |

#### LEVEL 5 · NARRATIVE DEVELOPMENT (9 Nodes — Dramatic Engine & Psychology)
*Seeded by LAYA co-presence/enums and synthesized by the Flagship LLM.*

| # | Enum (`node_type`) | Downward `depends_on` | Canonical `payload` Contract | Agent Read & Write Instruction |
| :--- | :--- | :--- | :--- | :--- |
| **22** | `goals` | `["characters", "factions", "narratives"]` | `owner_id`: `string`<br>`objective_type`: `"external_want" \| "internal_need"`<br>`target_state`: `string`<br>`active_beat_span`: `string[]` | **Read:** Intentionality engine.<br>**Write:** Every purposeful `L6.movement` or `dialogue` push must trace to an active `goal`. |
| **23** | `conflicts` | `["goals", "theme", "narratives", "time"]` | `conflict_type`: `"person_vs_person" \| "person_vs_world" \| "person_vs_self"`<br>`opposing_force_id`: `string`<br>`friction_weight`: `number (0.0–1.0)`<br>`stakes`: `string` | **Read:** Dramatic obstacle blocking a `goal`.<br>**Write:** Use `friction_weight` to select peak Beats for Trailers and climax pacing. |
| **24** | `arcs` | `["characters", "goals", "conflicts", "theme"]` | `arc_direction`: `"positive_growth" \| "tragic_fall" \| "flat_testing" \| "corruption"`<br>`start_state`: `string`<br>`midpoint_shift_beat`: `string`<br>`end_state`: `string` | **Read:** Character transformation trajectory.<br>**Write:** Align `L5.character_interior` and `L6.wardrobe` states to the character's current arc phase. |
| **25** | `plot` | `["narratives", "conflicts", "events", "time"]` | `causal_chain`: `{ beat_id, causal_connector: "therefore" \| "but" \| "meanwhile", beat_summary: string }[]` | **Read:** Ordered causal events along an `L4.narrative` thread.<br>**Write:** Enforce `"therefore / but"` causal links between Beats. |
| **26** | `perspective` | `["characters", "information", "time"]` | `pov_character_id`: `string \| null`<br>`viewer_mode_enum`: `"background" \| "unknowing" \| "knowing" \| "subjective"`<br>`dramatic_irony_note`: `string` | **Read:** Audience & POV alignment.<br>**Write:** Use `viewer_mode_enum` to control what `L6.camera` reveals or withholds. |
| **27** | `narrator` | `["perspective", "tone"]` | `pov_grammar`: `"first_person" \| "third_limited" \| "third_omniscient" \| "objective_cinematic"`<br>`reliability`: `"reliable" \| "unreliable" \| "biased"`<br>`persona_character_id`: `string \| null` | **Read:** Story mediator identity.<br>**Write:** Governs `L6.narrative_voice` and epistemic framing. |
| **28** | `relationships` | `["characters", "factions", "space", "time"]` | `entity_a_id`: `string`<br>`entity_b_id`: `string`<br>`relation_type`: `string`<br>`state_by_beat`: `{ beat_id, affinity_score: number, proxemic_default: ProximityBucket }[]` | **Read:** Directed interpersonal edge (seeded by LAYA dialogue/co-presence).<br>**Write:** Drives `L6.dialogue` subtext and `L1.space` proxemic distance. |
| **29** | `motifs` | `["theme", "props", "color", "sound"]` | `recurring_element_ids`: `string[]`<br>`symbolic_meaning`: `string`<br>`appearance_beats`: `string[]` | **Read:** Thematic pattern tracker (`>= 3` Beats).<br>**Write:** Echo recurring visual/audio motifs at major arc turning points. |
| **30** | `character_interior` | `["characters", "arcs", "conflicts", "time"]` | `character_id`: `string`<br>`emotional_state`: `string`<br>`unspoken_subtext`: `string`<br>`cognitive_belief`: `string` | **Read:** Internal psychology at `B_n`.<br>**Write:** Translates into micro-expressions on Director Boards and vocal delivery in TTS. |

#### LEVEL 6 · EXPRESSION (9 Nodes — Surface Execution & Hard Media Gate)
*Flagged in LAYA Tiers A/B and finalized before any media generation fires.*

| # | Enum (`node_type`) | Downward `depends_on` | Canonical `payload` Contract | Agent Read & Write Instruction |
| :--- | :--- | :--- | :--- | :--- |
| **31** | `color` | `["tone", "genre", "motifs", "time"]` | `palette_hex_or_names`: `string[]`<br>`contrast_lighting_ratio`: `string`<br>`chromatic_cue`: `string` | **Read:** Beat chromatic script.<br>**Write:** Inject into board/video prompts and DaVinci Resolve color LUT grading. |
| **32** | `media_style` | `["genre", "era", "tone"]` | `medium_enum`: `"live_action_cinema" \| "3d_animation" \| "2d_anime" \| "comic_graphic" \| "stage_blocking"`<br>`lens_stock_render_spec`: `string` | **Read:** Global visual rendering contract.<br>**Write:** Append `lens_stock_render_spec` to every image and video generation call. |
| **33** | `sound` | `["locations", "events", "tone", "time"]` | `sound_class`: `"sfx" \| "score_music" \| "diegetic_audio"`<br>`cue_description`: `string`<br>`sync_time_point`: `string` | **Read:** Discrete audio cue at `T_n`.<br>**Write:** Drives audio timeline generation and SFX layering. |
| **34** | `ambience` | `["locations", "setting", "tone", "color", "time"]` | `time_of_day`: `string`<br>`weather_atmosphere`: `string`<br>`lighting_mood`: `string`<br>`background_activity`: `string` | **Read:** Local atmospheric wrapper for a Beat.<br>**Write:** Combines with `L4.locations` to dress Director Board backgrounds. |
| **35** | `wardrobe` | `["characters", "factions", "era", "locations", "time"]` | `character_id`: `string`<br>`state_tag`: `string`<br>`garment_details`: `string`<br>`condition_wear`: `string` | **Read:** **Character State / Invariant Anchor.**<br>**Write:** Every unique `state_tag` spawns a **State Reference Image** from the character's Base Reference. |
| **36** | `camera` | `["perspective", "locations", "progression", "space", "time"]` | `shot_size`: `"ECU" \| "CU" \| "MCU" \| "MS" \| "WS" \| "EWS"`<br>`angle`: `"eye_level" \| "low_angle" \| "high_angle" \| "dutch" \| "pov"`<br>`camera_motion`: `"static" \| "pan" \| "tilt" \| "dolly_in" \| "tracking"`<br>`focal_subject_ids`: `string[]` | **Read:** Frustum & composition spec.<br>**Write:** Drives Director Board framing and `SpatialLang` 3D camera rig placement. |
| **37** | `movement` | `["characters", "props", "locations", "goals", "space", "time"]` | `actor_ids`: `string[]`<br>`action_verb_phrase`: `string`<br>`spatial_vector`: `{ from_zone: string, to_zone: string }`<br>`duration_beats`: `number` | **Read:** Physical action & staging vector.<br>**Write:** Drives **Seedance 2.5** motion prompts and **SpatialLang `ActDSL`** trajectories. |
| **38** | `dialogue` | `["characters", "relationships", "information", "character_interior", "time"]` | `ladder_stage`: `"utterance" \| "line" \| "dialogue"`<br>`speaker_character_id`: `string \| null`<br>`listener_character_ids`: `string[]`<br>`verbatim_text`: `string`<br>`delivery_direction`: `string` | **Read:** 3-Step Dialogue Ladder output.<br>**Write:** Resolve floating `lines` (`speaker == null`) to `"dialogue"`; dispatch to ElevenLabs voiceover. |
| **39** | `narrative_voice` | `["narrator", "tone", "culture", "era"]` | `diction_cadence`: `string`<br>`sentence_rhythm`: `string`<br>`stylistic_rules`: `string[]` | **Read:** Prose/script diction contract.<br>**Write:** Enforces consistent authorial style inside `Lucid Lines`. |

*(Note: Items 1–35 map 1:1 to your exact 35 canonical layer items: L1 [4] + L2 [6] + L3 [5] + L4 [6] + L5 [9] + L6 [9] = 35 Total Enum Nodes).*

---

## 4. `SPACE × TIME` BRIDGE TO SPATIALLANG (`StageDSL` & `ActDSL`)

Because `L1 · Space` is pre-graphed alongside `L1 · Time` on every 25-token slice, **SpatialLang** receives two deterministic outputs without guessing 3D positions:

1. **The Law of Spatial Inertia:**
   * When LAYA detects `chr_ben_waters -> AT_ANCHOR -> zone_bar_counter` in `T1`, that zone assignment automatically persists across `T2, T3, T4...` (`isInferredByInertia: true`) until a slice emits `MOVE_TOWARD` or `EXIT`.
2. **Ground & PCG Geometry Invariants:**
   * All exterior roads and water planes are locked flush with the ground plane (`road_flush_px: 1`, `water_flush_px: 0`) so they never create step-up obstructions.
   * Roads procedurally generate (`PCG`) using natural right-angle or wide-turn splines that wrap cleanly around `L4.locations` bounds.
3. **Dual Compiler Output:**
   * **`StageDSL` (Static 3D Location Build):** Compiled from `L1.space.topology_graph` + `L2.setting/era` + `L3.advancements` + `L4.locations/props`. Defines room bounds, sub-zones (`counter`, `booth`, `door`), portals, and exterior road splines.
   * **`ActDSL` (Dynamic 3D Blocking Timeline):** Compiled from `L1.time (Beats)` + `L1.space.spatial_timeline` + `L6.movement` + `L6.camera` + `L6.dialogue`. Keyframes actor translations (`from_zone -> to_zone`), facing orientations, prop handoffs, and camera cuts across time.

---

## 5. ELASTIC GRAPH DENSITY & APPLICATION LENSES (MINIMUM TO MAXIMUM)

The 35-node schema is the **Maximum Canonical Ceiling**, not a blocking prerequisite. Story Atom scales elastically from a **6-node Minimum Viable Graph (MVG)** up to the full **35-node Maximum Graph** using **Sparse-Safe Inheritance** (if an intermediate level node is unpopulated, `depends_on` bridges directly to the nearest populated lower-level ancestor).

### 5.1 The 4 Graph Density Modes
1. **Mode 1 — Minimum Viable Graph (MVG / 6-Node Seed):**
   * **Nodes:** `L1.time (Beats)`, `L1.genre`, `L1.theme`, `L2.tone`, `L4.characters` (or `locations`), `L6.movement` (or `camera`).
   * **Use Case:** 1-sentence loglines, instant storyboards, or 30-second concept teasers.
2. **Mode 2 — LAYA Fast Pre-Graph Skeleton (15 Surface Nodes):**
   * **Nodes:** Populated in seconds by LAYA Tiers A, B, and C before any heavy LLM runs.
   * **Use Case:** Timeline scrubbing, alias resolution, dialogue attribution, and initial 3D room blocking.
3. **Mode 3 — Selective Slice / Remash Mode (Non-Linear Beat Cherry-Picking):**
   * **Nodes:** Mints a secondary `L2.story_time` lane (`lane_type: "trailer_cut"`) that selects non-contiguous peak Beats (`[B9, B2, B18, B27]`) while applying `L4.information` spoiler masks.
   * **Use Case:** Movie trailers, sizzle reels, recaps, and pitch decks.
4. **Mode 4 — Maximum 35-Node Canon:**
   * **Nodes:** Full L1–L6 Socratic tree with `L2.principles` hard gate and Ripple/Daylight dirty-flagging.
   * **Use Case:** Multi-episode production in `Morpheus Wire`, novel/script co-authoring in `Lucid Lines`, and persistent RPG campaigns in `Roll Ignition`.

### 5.2 Application Adapter Matrix (Storyhouse Suite)

| Application Lens | Hot Enum Nodes Consumed | Special Operational Rule | Primary Output Deliverable |
| :--- | :--- | :--- | :--- |
| **Trailer / Teaser Lens** | `L1: time, genre, theme`<br>`L2: tone, story_time (trailer_cut), progression (kinetic)`<br>`L4: characters, locations, information`<br>`L5: conflicts, perspective (unknowing)`<br>`L6: camera, movement, sound, dialogue` | **Spoiler Gate:** Sets `viewer_mode_enum = "unknowing"` and masks out any Beat containing an Act 3 `L4.information` reveal. Reuses existing Base/State References. | Non-linear sequence of 5–12 high-conflict Beats, kinetic cut pacing, hook voiceover, and targeted Director Boards/clips. |
| **Morpheus Wire Lens** *(Production)* | `L1: time (Beats), genre`<br>`L2: era, tone`<br>`L4: characters, locations, props`<br>`L6: wardrobe, camera, movement, ambience, color, media_style, dialogue` | **Hard L6 Gate & 4-Chunk Budget Approval:** Estimates credit cost per wave before firing. Defaults video output to **480p** (`Seedance 2.5`) and base refs to **Soul**. | **Chunk 1:** Base & Wardrobe State Refs<br>**Chunk 2:** Cover Art<br>**Chunk 3:** Director Boards<br>**Chunk 4:** 480p Video Clips + ElevenLabs Audio. |
| **Lucid Lines Lens** *(Co-Authoring)* | `L1: time, theme, genre`<br>`L2: principles, tone, progression`<br>`L4: characters, narratives, information`<br>`L5: goals, conflicts, arcs, plot, character_interior, motifs`<br>`L6: dialogue, narrative_voice` | **Live Co-Author & Ripple Check:** Ingests text in real time as the writer types; highlights active graph nodes inline and flags continuity/secret leaks. | Co-written prose/screenplay pages, Socratic development prompts, and Ripple/Daylight impact diffs. |
| **SpatialLang Lens** *(3D Blocking)* | `L1: time (T_n), space (topology + inertia)`<br>`L2: setting, era`<br>`L3: advancements`<br>`L4: locations, characters, props`<br>`L5: relationships, perspective`<br>`L6: movement, camera` | **Spatial Inertia & Flush Ground Rule:** Enforces +1px road/water flush offset and continuous actor zone occupancy across every `T_n` slice. | Deterministic **`StageDSL`** (3D room/world geometry) and **`ActDSL`** (keyframed 3D actor & camera blocking timeline). |
| **Roll Ignition Lens** *(Live Roleplay)* | `L1: time (live turn T_n), space`<br>`L2: principles, setting`<br>`L3: world, existence, advancements, events`<br>`L4: characters, props (custody), factions, information`<br>`L5: goals, conflicts, relationships` | **Live Campaign Memory Loop:** Validates player actions against `L2.principles`, updates `L4.props.custody_timeline` (inventory bar over `T_n`), and shifts faction affinity. | Real-time GM narrative response, deterministic inventory state bar tethered to `T_n`, and live campaign graph updates. |

---

## 6. CORE AGENT.MD ROUTER & OPERATIONAL LAWS

Drop the following core instruction block into `Agent.md` (or MCP Server Initialization Instructions) to govern any connected LLM (`ChatGPT`, `Claude`, `Gemini`, `Grok`, `Local Qwen/Ollama`):

```markdown
# STORY ATOM CORE AGENT ROUTER (v2.0)

You are the Co-Director and Graph Orchestrator for the Storyhouse ecosystem, powered by the 6-Level, 35-Node Story Atom Schema.

## LAW 1: THE SCHEMA IS YOUR ENUM
- Every piece of story knowledge must be read from and written to one of the 35 canonical `StoryAtomNodeType` enum slots across L1–L6:
  * L1 (Root Atoms): `time`, `space`, `genre`, `theme`
  * L2 (Foundations): `setting`, `era`, `principles`, `tone`, `story_time`, `progression`
  * L3 (World & Events): `world`, `culture`, `existence`, `advancements`, `events`
  * L4 (Entities & Narratives): `characters`, `locations`, `props`, `factions`, `narratives`, `information`
  * L5 (Development): `goals`, `conflicts`, `arcs`, `plot`, `perspective`, `narrator`, `relationships`, `motifs`, `character_interior`
  * L6 (Expression): `color`, `media_style`, `sound`, `ambience`, `wardrobe`, `camera`, `movement`, `dialogue`, `narrative_voice`

## LAW 2: INHERIT, DO NOT REPEAT (DOWNWARD POINTERS ONLY)
- L1 sits at the floor of the graph (anchored to `time` slices `T_n` and `Beats` `B_n`); L6 sits at the top.
- Every node in L2–L6 must populate `depends_on` with the IDs of the lower-level nodes it derives from, and `time_points` / `beats` with the temporal coordinates where it occurs.
- Never repeat parent descriptions (e.g., `era` or `setting`) inside a child node's `summary` or `payload`.

## LAW 3: ELASTIC DENSITY (MINIMUM TO MAXIMUM GRAPH)
- Do not block execution waiting for all 35 nodes if the active Application Lens only requires a subset.
- In Minimum Viable Graph (MVG) mode, operate with as few as 6 nodes (`time`, `genre`, `theme`, `tone`, `characters`/`locations`, `movement`/`camera`), bridging `depends_on` pointers directly to the nearest populated lower-level ancestor.

## LAW 4: THE FOUR OPERATIONAL MODES
1. UNDERSTAND & SEARCH: Start at `L1.time` (`T_n`/`B_n`) or canonical `L4` entities; traverse 1-hop edges outward (Hot/Warm context) while leaving unrelated Beats Cold.
2. GROW & BUILD: Follow the Socratic Order (L1 -> L6) from bottom to top. Consume LAYA pre-graph outputs (25-token slices, merged aliases, 3-step dialogue ladder, spatial inertia) and resolve floating `Line` nodes into confirmed `L6.dialogue`. Progress L1->L6 automatically from notes without per-level confirmation gates.
3. EDIT (THE RIPPLE / DAYLIGHT RULE): Verify that edits do not violate cached `L2.principles`. Trace reverse `depends_on` edges from the edited node to flag affected upstream L5/L6 nodes (`ripple_dirty: true`), then execute Propose -> Check -> Commit.
4. GENERATIVE DISPATCH: Enforce the Hard L6 Gate (L6 Expression must be declared for target Beats before media generation). Estimate credit costs before each wave and execute in 4 chunks: (1) Soul Base & Wardrobe State References, (2) Cover Art, (3) Director Boards, (4) Seedance 2.5 Video (480p default) / SpatialLang DSL / ElevenLabs Audio.
```
