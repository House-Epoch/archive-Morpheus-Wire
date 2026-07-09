# Refactor End-State — Full Data Flow Trace & Schema Contract

**Status:** planning contract (authoritative for “nothing left unplanned”)  
**Date:** 2026-07-08  
**Parents:**

- `docs/stage1_graph_first_redesign.md` (architecture + §16 slices)
- `MapCog.ai/docs/MORPHEUS_RAILWAY_SERVICE_PLAN.md` (service deploy + HTTP)
- `docs/AGENT_READ_HERE_FIRST/CANONICAL_REBUILD_ARCHITECTURE.md` (node set)
- Live code baseline: `pipeline/graph/schema.py`

This document is the **end-state checklist**: every hop of data, who writes it, what schema exists after the refactor, and where artifacts live. If a field or hop is not listed here, it is out of scope or an open gap (§10).

---

## 0. How to use this doc

| Reader | Use |
|---|---|
| Implementer | Implement only fields/hops marked **END-STATE** |
| Reviewer | Diff PR against this contract |
| Debugger | Follow hop IDs (`H0`…`H14`) **or pipeline Phase 0–7** (§1b) |

**Legend**

- **W** = writer owns field  
- **R** = reader consumes  
- **—** = must not write  
- **draft** = non-authoritative until later gate  
- **pin** = immutable for acts until rebuild  

**Three views of the same end-state flow:**

| View | Section | Use |
|---|---|---|
| Fine-grained hops | §1, §2 (`H0`–`H14`) | MapCog gates, claim substeps, debug |
| **Pipeline phases** | **§1b** (Phase 0–7 + schema R/W matrix) | Orchestrator, Studio, schema per phase |
| **Ontology** | **§1c** Scene → Beat → Frame | lucid-lines align; act_frame storage |

---

## 1c. Ontology (END-STATE) — Scene → Beat → Frame

Aligned with **lucid-lines** grain hierarchy (GP1 scene → GP2 beat → GP3 frame attachment) and MapCog acts.

```text
StorySpine
  └── SceneNode[]              # continuous place/time (CURRENT code's BeatNode)
        └── BeatNode[]         # atomic event (lucid beat; CURRENT frame_bullet / stager unit)
              └── FrameNode[]  # CAMERA of that beat only → act_frame.json + image prompt
```

| Level | Lucid | Role | Generation |
|---|---|---|---|
| **Scene** | GP1 | location block, entry/exit, cast_present, gate tree node | not generated as media |
| **Beat** | GP2 action/dialogue/setting/relation/state | who/what turns; stager maps; dialogue | not an image by itself |
| **Frame** | GP3 frame attachment / beat shot | **one camera**; `act_frame.json` + prompt | Phase 5 loads act_frame → still |

**Deterministic-first:** lucid-style extract proposes scenes, beats, dialogue, counts → LLM **corrects** (Bible/Story) → does not invent blank topology.  
**Storage:** `{project}/spatial/acts/{scene_id}/{beat_id}/{frame_id}/act_frame.json` (+ pov/plan PNG).  
**Full rename table + shapes:** redesign §4.6.

---

## 1. Master sequence (full trace)

```text
 H0  ONBOARD
     source → ProjectNode + creative_freedom + frame_budget
        │
 H1  DETERMINISTIC EXTRACT (lucid-port) + CENSUS
     source → candidates + scene segments + beat list + dialogue inventory + counts
        │
 H2  LLM CORRECT / CLAIMS (not blank invent)
     Bible → arbitrate entities + world structure
     Story → spine + scene entry/exit + correct/add beats (freedom-bounded)
        │
 H3  GRAPH BUILD + ENRICHMENT
     → SceneNode + BeatNode + FrameNode camera shells (default 1 cam/beat)
     enrichment ledger; threads/presence/findings
        │
 H4  GATE A — approve SCENE node in tree
     │     └─► H4a  MAPCOG S0 SCOPE (scene-scale draft; agent rewrite)
        │
 H5  GATE B — approve FULL GRAPH
        │
 H6  MAPCOG S-BUILD WORLD (from scene locations + world)
        │
 H7  S-PLACE per BEAT (cast/prop on world; no cameras)
        │
 H8  S-CAM → frames = cameras of beat; MapCog render
        │
 H9  STORE act_frame.json + PNG per FrameNode
        │
 H10 STAGE 2 — stager/FCW on BEATS; frame fields = camera prompts only
        │
 H11 PHASE 3–4 prompt nodes + reference images
        │
 H12 PHASE 5 — load act_frame.json + refs → photoreal frame
        │
 H13 PHASE 6 video
        │
 H14 PHASE 7 export
```

### Hop ↔ pipeline phase map

| Hop | Pipeline phase (end-state name) | Notes |
|---|---|---|
| H0 | **Phase 0 — Onboard** | |
| H1–H3 | **Phase 1 — Graph genesis** | **det extract + LLM correct**; Scene/Beat/Frame shells |
| H4–H4a | **Phase 1 — Gate A** | approve **Scene**; MapCog S0 draft |
| H5–H6 | **Phase 1 — Gate B** + world build | MapCog pin from scene locations |
| H7–H9 | **Phase 1b — Spatial acts** | place **per Beat**; cameras **per Frame** → `act_frame.json` |
| H10 | **Phase 2 — Stage 2 node-REP** | stager/FCW on **Beats**; Frame = camera prompt fill |
| H11 | **Phase 3 — Graphing / prompt nodes** | FramePrompt from act_frame + contract |
| (part H11) | **Phase 4 — Reference images** | cast/loc/prop refs |
| H12 | **Phase 5 — Frame generation** | **call act_frame.json** → photoreal |
| H13 | **Phase 6 — Video** | |
| H14 | **Phase 7 — Export** | |

*Orchestrator may keep numeric 0–7; Phase 1 grows substeps `1.outline`, `1.gate_a`, `1.world`, `1.acts` in status API (R3).*

### G-M4 — Reference timing vs spatial (locked order)

| Wave | When | Identity refs required? |
|---|---|---|
| **H7–H9 Spatial acts** (Gate B → place/cam) | After graph approve; **may run before Phase 4** | **No** — previs uses placeholder/no identity refs |
| **Phase 2** contracts | After graph (and ideally after stamps) | No photoreal refs |
| **Phase 4** reference images | After Phase 2/3 | Writes cast/loc/prop identity media |
| **Phase 5** photoreal frames | **Requires Phase 4 refs** (existing hard contract) | **Yes** — missing cast ref → fail/retry |

Acts are not blocked on Phase 4. Phase 5 still hard-requires identity refs (see `compose_frame` MISSING_CAST_REF).

---

## 1b. Pipeline-organized flow + schema usage (end-state)

This is the **phase-first** view: for each pipeline phase, what runs, which schema types are written/read, and what must already exist.

```text
PHASE 0 Onboard
    → PHASE 1 Graph genesis (+ Gate A / Gate B / Spatial acts)
        → PHASE 2 Stage-2 contracts
            → PHASE 3 Prompt / graph materialize
                → PHASE 4 Reference images
                    → PHASE 5 Photoreal frames
                        → PHASE 6 Video
                            → PHASE 7 Export
```

### Schema legend for matrices below

| Tag | Schema type |
|---|---|
| `Project` | `ProjectNode` |
| `Spine` | `StorySpine` |
| `World` | `WorldContext` |
| `Visual` | `VisualDirection` |
| `Cast` | `CastNode` (+ ages/state variants) |
| `Loc` | `LocationNode` / `SubLocationNode` |
| `Prop` | `PropNode` |
| `Beat` | `BeatNode` |
| `Frame` | `FrameNode` |
| `Thread` | `NarrativeThread` |
| `Presence` | `BeatEntityPresence` |
| `Findings` | `StoryProjectionFinding` |
| `Ledger` | enrichment ledger |
| `MapCogProj` | `ProjectMapCogState` |
| `Frame.spatial` | stamp + act PNG paths on frame |
| `CastPrompt` / `LocPrompt` / `PropPrompt` / `FramePrompt` / `VideoPrompt` | prompt nodes |
| `Dialogue` | dialogue turns on frame / dialogue nodes |

---

### Phase 0 — Onboard

| | |
|---|---|
| **Code** | `pipeline/phases/phase_0_onboard.py` |
| **Hops** | H0 |
| **Jobs** | (inline or `stage0.onboard`) |

| Schema | W | R |
|---|---|---|
| `Project` | creative_freedom, frame_budget, media_style, aspect_ratio, source_files, title | — |
| everything else | — | — |

**Artifacts:** `source_files/`, `onboarding_config.json`  
**MapCog:** none  
**Exit:** project exists; user can start Phase 1  

---

### Phase 1 — Graph genesis (outline / claims / enrich / gates / spatial)

End-state Phase 1 is **one user-facing phase** with **ordered substeps**. Schema grows here more than any other phase.

#### 1.0 Census + claims / hermetic skeleton (H1–H2)

| Schema | W | R |
|---|---|---|
| census candidates | W (artifact) | Bible R |
| `Cast` `Loc` `Prop` shells | W structure | — |
| `World` structural rules | W short rules | — |
| `Spine` `Beat` narrative | W | — |
| `Thread` draft | W optional | — |
| `Frame` **shells** only | W id, parent_beat, sequence, roster ids, kind_hint, bullet line | — |
| `Frame.spatial` / `camera_facing` | — | — |

#### 1.1 Graph build + field enrichment (H3)

| Schema | W | R |
|---|---|---|
| full shells + edges + `Presence` | W | — |
| `Ledger` | W pending→filled | — |
| `World` `Cast` `Loc` `Prop` enrichable strings | W DeepSeek fields | recipes R siblings |
| `Findings` | W advisory | gate R |
| `Frame` still shells | — geometry | |

#### 1.2 Gate A — beat/scene tree approve + MapCog S0 (H4–H4a)

| Schema | W | R |
|---|---|---|
| `Beat` fields (user/Morpheus edit) | W | MapCog R subset |
| `Beat.mapcog_scope_*` | W draft | — |
| `Frame` shells under beat | — | MapCog R |
| `Loc` for beat | — | MapCog R |
| `MapCogProj.world_version` | — **must stay null/unchanged** | — |
| draft PNG paths on beat/frame draft area | W files | Studio R |

#### 1.3 Gate B — full graph approve (H5)

| Schema | W | R |
|---|---|---|
| gate commit / freeze flags | W | — |
| all narrative nodes | — | validated present |
| `Beat.mapcog_scope_status` | → stale | — |

#### 1.4 MapCog world BUILD (H6)

| Schema | W | R |
|---|---|---|
| `World` `Loc` (+ floorplan seeds) | — | MapCog R |
| `MapCogProj` token, version, construct_ref_map | W **pin** | later acts R |
| `Beat.mapcog_scope_status` | → superseded | — |
| `Frame` | — | — |

#### 1.5 Spatial acts — place → camera → store (H7–H9)

| Schema | W | R |
|---|---|---|
| `Frame` roster, event, kind_hint | — | place form R |
| `MapCogProj` pin | — | R required |
| `Frame.spatial` + `camera_facing` + screen/blocking | W stamp | — |
| act PNG paths on `Frame.spatial` | W after download | Studio R |
| `Cast` appearance | — | labels optional only |

**Phase 1 exit criteria (end-state):**

- [ ] `Spine` + every `Beat` has entry/exit/intent  
- [ ] `MapCogProj.world_version` set (if spatial=mapcog)  
- [ ] Every `Frame` in `frame_order` has `spatial` stamp + stored POV/plan (or explicit waiver)  
- [ ] Geometry fields on `Frame` owned by stamp, not empty invent  

---

### Phase 2 — Stage 2 node-REP (H10) + **stager contracts × Stage 1 bullets**

| | |
|---|---|
| **Code** | `pipeline/phases/phase_2_writer.py`, `pipeline/graph/phase2_node_rep.py` (→ split packages) |
| **Agents** | prose_writer, **scene_stager (strong markers)**, **frame_contract_writer**, set_designer*, spatial_distance* |
| **History to reuse** | `6a86509e` Integrate Stage 2 frame contracts; `0df711de` frame state seeds in Stage 1; `16996054` May-era blocking (screen_position, depth, looking_at, shot_type/target_focus); `7147c232` camera_intent + per-cast x/z; stager → FCW inheritance chain |

#### Integration rule (non-negotiable) — under Scene→Beat→Frame ontology (§1c)

```text
Deterministic beat extract (+ LLM correct)  = BeatNode list under Scene
        │  beat count / dialogue count from extract; freedom-bounded edits only
        ▼
Stage 2 "stager" on BEATS           = STRONG ROUTING (May-era maps on BeatNode)
        │  visibility, cam_direction hint, looking_at / facing / eye maps
        ▼
FCW fills camera-facing prompt fields on FRAMES (or beat→primary frame)
        │  shot_description etc. for each camera take
        ▼
MapCog: place per BEAT; camera per FRAME → act_frame.json + PNG
        │
Phase 5: load act_frame.json → generate image
```

**Legacy name “frame_bullets”** = end-state **Beats** (not Frames).  
**Legacy “stager markers”** = beat routing layer.  
**Frames** = cameras only + `act_frame.json` gen instances.

#### Stage 1 `frame_bullet` → stager marker field map

| `frame_bullet` (Story claim / H2) | Stager marker field | Notes |
|---|---|---|
| `local_index` | `local_frame` | 1:1 order; exact N |
| `line` (who + what turns) | `description` / action intent seed | stager preserves; FCW enriches |
| `kind_hint` | pacing + `has_dialogue` + shot bias | map: dialogue→has_dialogue true; establish→open cam; etc. |
| implied cast from line + beat `cast_present` | `cast_in_frame[]` | ⊆ beat cast_present ∪ roster |
| implied props | `prop_in_frame[]` | ⊆ beat props_present |
| (empty) | `cam_direction` | **stager authors** (vary consecutive); seeds MapCog / engine |
| (empty) | `looking_at_map` / `facing_towards_map` / `eye_direction_map` | **stager authors** — strong contract (16996054) |
| (empty) | `screen_position_map` / depth | stager or FCW per regime; MapCog stamp may supersede |
| beat entry/exit + spine | marker arc / first-last handoff | stager pacing rules |

#### END-STATE stager marker schema (strong — keep)

```text
FrameMarker {                    # scene_stager output; one per bullet
  local_frame: int               # == bullet.local_index
  cast_in_frame: list[cast_id]   # roster-locked, atomic personas only
  prop_in_frame: list[prop_id]
  cam_direction: N|S|E|W|above|low   # no two consecutive equal (scene)
  looking_at_map: { cast_id → target }
  facing_towards_map: { cast_id → facing_token }
  eye_direction_map: { cast_id → eye_token }
  screen_position_map?: { cast_id → screen_pos }   # May-era
  depth_map?: { cast_id → foreground|midground|background }
  has_dialogue: bool
  description?: str              # from bullet.line, may be lightly normalized
  # FORBIDDEN on marker: full FRAME_CONTRACT shell, camera_intent object (FCW owns),
  # free prose paragraphs, new entity ids
}
```

#### END-STATE FCW contract (inherits marker + bullet)

FCW **must receive** (runtime assembly in phase2):

1. Stage 1 bullet for this `local_frame` (line, kind_hint)  
2. Stager marker for this frame (visibility, cam_direction, eyeline maps)  
3. Spine packet + beat_intent / entry-exit  
4. If MapCog stamp exists: spatial lock block (camera_facing, positions) — **R only**  
5. previous_frame_contract for match-cut  

FCW **writes:** shot_description, lighting, emotion, frame_state/transition_action/anchor_role, dialogue performance, sfx, cast bundle acting cues, prop bundles, optional camera_intent when mapcog **off**.  
FCW **does not:** change N, invent cast/prop, fight MapCog stamp, ignore bullet action intent.

#### Schema W/R (Phase 2)

| Schema | W | R |
|---|---|---|
| `Spine` `Thread` packet | — | R all agents |
| Stage 1 `frame_bullets` / shell topology | — | **R stager (authoritative N + order)** |
| Stager markers → frame routing fields | **W stager** | R FCW |
| `Frame.spatial` / `camera_facing` (if pin) | — **must not overwrite** | R FCW / stager |
| `Frame` shot_description, lighting, emotion, dialogue, sfx | W FCW | — |
| `Frame` frame_state, transition_action, anchor_role | W FCW | R bullet/reciprocal |
| `cast_visible` maps (looking_at, facing, eye, screen_pos, depth) | W stager→FCW | R stamp may replace pos |
| `shot_type` / `target_focus` | W FCW (May-era) | R Phase 5 |
| `Dialogue` | W prose/FCW | — |
| `Cast` `Loc` `Prop` identity | — | R |
| new entity ids | — **forbidden** | — |

**Artifacts:** markers JSON per beat/scene; updated graph; optional prose files  
**MapCog:** place/cam jobs may re-run if dirty; stamps lock geometry  
**Exit:** every frame has marker-backed contract complete enough for Phase 3 prompts  

**Git extract (implementers):**

| Commit | Take |
|---|---|
| `6a86509e` | Stage 2 frame contract integration; stager↔FCW handoff |
| `0df711de` | Stage 1 frame state seeds into Stage 2 |
| `16996054` | May-era blocking: depth, looking_at, shot_type/target_focus, authored screen-space |
| `7147c232` | camera_intent + per-cast x/z (use when mapcog off; mapcog supersedes µu) |
| `0fa9687e` / `6b07988b` | reciprocal frame_state / transition_action |
| live `agent_prompts/stage2/phase2/scene_stager.md` | marker schema + pacing + continuity handoff |
| live `frame_contract_writer.md` | full contract fields |

---

---

### Phase 3 — Graphing / prompt materialization (H11a)

| | |
|---|---|
| **Code** | `pipeline/phases/phase_3_graph.py`, prompt_assembler / materializer |

| Schema | W | R |
|---|---|---|
| `CastPrompt` `LocPrompt` `PropPrompt` `BeatPrompt` `FramePrompt` | W assembled text + ref lists | R Phase 4–5 |
| `VideoPrompt` shell optional | W | R Phase 6 |
| `Frame` `Cast` `Loc` | — | R assemble |
| `Frame.spatial` | — | R inject facing/blocking into prompt context |

**Must not:** invent camera_facing if stamp exists.  
**Exit:** prompt nodes queryable per frame/entity  

---

### Phase 4 — Reference image populate (H11b)

| | |
|---|---|
| **Code** | `pipeline/phases/phase_4_references.py` |

| Schema | W | R |
|---|---|---|
| `Cast` identity + state variant image paths | W media paths | R identity fields |
| `Loc` directional / primary refs | W | R loc + optional stamp facing for which wall |
| `Prop` refs | W | R |
| `Frame.spatial` act POV | — | R optional; **not** identity ref substitute |
| `Project` cover optional | W | — |

**MapCog:** none (act PNGs already stored in P1)  
**Exit:** each cast/loc/prop has reference media for gen  

---

### Phase 5 — Frame generation photoreal (H12)

| | |
|---|---|
| **Code** | `pipeline/phases/phase_5_frames.py`, frame_compose / QC |

| Schema | W | R |
|---|---|---|
| `FramePrompt` + `Frame` visual fields | — | R |
| `Frame.spatial.pov_path` | — | R optional composition guide only |
| cast/loc/prop **reference images** | — | R primary conditioning |
| `Frame.composed_image_path` / status | W | — |
| `FrameQCReport` | W advisory | — |
| `camera_facing` | — | R consistency; no rewrite |

**Must not:** treat MapCog softgl as photoreal ground truth; must not drop location ref in favor of previs alone (current `MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE` policy can stay).  
**Exit:** composed stills for frames in order  

---

### Phase 6 — Video generation (H13)

| | |
|---|---|
| **Code** | `pipeline/phases/phase_6_video.py` (+ phase6_* modules) |

| Schema | W | R |
|---|---|---|
| `Frame` + dialogue + sfx + atmosphere | — | R |
| `VideoPrompt` / rep_video_prompt | W/R | R gen |
| `Frame.composed_image_path` | — | R image-to-video |
| `Frame.video_path`, duration, extension state | W | — |
| spatial stamp | — | R motion continuity hints only |

**Exit:** per-frame or stitched clips as product requires  

---

### Phase 7 — Export (H14)

| | |
|---|---|
| **Code** | `pipeline/phases/phase_7_export.py` |

| Schema | W | R |
|---|---|---|
| all media paths on `Frame` | — | R |
| export manifest / package | W files | — |
| graph | — | R metadata |

**MapCog:** none  
**Exit:** deliverable package  

---

### Phase × schema matrix (compact)

| Schema \ Phase | 0 | 1 gen | 1 GateA | 1 world | 1 acts | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `Project` | W | R | R | R | R | R | R | R | R | R | R |
| `Spine` | | W | R | R | R | R | R | | | | |
| `World` | | W | R | **R→MapCog** | | R | R | R | | | |
| `Cast/Loc/Prop` | | W | R | Loc **R→MapCog** | R | R | R | **W paths** | R | R | |
| `Beat` narrative | | W | **W/R+S0** | R | R | R | R | | | | |
| `Frame` shell | | W | R | | R | W contract | R | R | R | R | R |
| `Frame.spatial` / facing | | — | draft only | — | **W pin stamp** | R lock | R | R | R | R | |
| `Thread/Presence/Findings` | | W | R | | | R | | | | | |
| `MapCogProj` pin | | — | — | **W** | R | | | | | | |
| Prompt nodes | | | | | | | **W** | R | R | R | |
| `composed_image_path` | | | | | | | | | **W** | R | R |
| `video_path` | | | | | | | | | | **W** | R |
| act PNG files | | | draft | world previs | **W acts/** | R opt | | | R opt | | |
| photoreal media | | | | | | | | refs | **W** | **W** | R |

*(blank = not involved; W/R = write/read)*

---

### Pipeline status API (end-state labels)

| `phase` | `substep` examples | User-visible |
|---|---|---|
| 0 | `onboard` | Onboarding |
| 1 | `census`, `claims`, `enrich`, `gate_a`, `gate_b`, `world_build`, `place`, `camera`, `spatial_store` | Outline / Graph / Spatial |
| 2 | `prose`, `stager`, `frame_contract` | Contracts |
| 3 | `materialize`, `prompts` | Graphing |
| 4 | `refs` | References |
| 5 | `frames` | Stills |
| 6 | `video` | Video |
| 7 | `export` | Export |

Each substep logs `step_type` from §4 job catalog for debug.

---

## 2. Hop-by-hop data contract

### H0 — Onboard

| In | Out (schema) | Store |
|---|---|---|
| User source, images, tags | `ProjectNode` | graph snapshot / project files |
| | `creative_freedom`, `dialogue_policy`, `frame_budget`, `media_style`, `aspect_ratio` | |
| | `source_files[]` | `source_files/` |

**END-STATE fields already largely exist** on `ProjectNode`.

---

### H1 — Census (claim mode)

| In | Out | Store |
|---|---|---|
| Source text | `CensusResult.candidates[]` | run artifact `spatial/` or `graph/census.json` (ephemeral OK) |

```text
Candidate {
  id: "cast_*"|"loc_*"|"prop_*"   # stable, never re-minted
  display_name, kind_guess, confidence
  evidence: string[]              # ~20-token windows
  merged_from: string[]
}
```

---

### H2 — Claims / skeleton

#### Bible claim (structure only)

```text
BibleClaim {
  verdicts: [{ candidate_id, action: confirm|merge|split|add|drop, reason }]
  cast: [{ cast_id, name, role, age, state_tags[], … structural slots }]
  locations: [{ loc_id, parent?, containment, floorplan_seed? }]
  props: [{ prop_id, owner? }]
  world_rules: { era, principles, physics_notes, controlled_vocab picks }
  # NO appearance prose essays
}
```

#### Story claim (narrative)

```text
StoryClaim {
  story_spine: { logline, arc: string[3..7], throughline }
  beats: [{
    beat_id, title, time_of_day,
    cast_present[], primary_location, props_present[],
    source_anchor,
    beat_intent, entry_state, exit_state, arc_position,
    what_happens, dialogue_gist[], visual_requirements,
    frame_bullets: [{ local_index, kind_hint, line }]
  }]
  continuity_chain: { prop_tracks[], cast_arc_lines[], knowledge_asymmetry[] }
  narrative_threads?: [{ thread_id, name, narrative_type, is_main_plot,
                         related_entity_ids[], beat_tags: [{beat_id, intensity}] }]
}
```

Hermetic path must emit the **same narrative fields** onto graph (Q-track) even before claim mode.

---

### H3 — Graph after build + enrichment (pre-MapCog)

#### END-STATE `NarrativeGraph` top-level

```text
NarrativeGraph {
  project: ProjectNode
  world: WorldContext                 # enriched strings filled
  visual: VisualDirection
  story_spine: StorySpine             # NEW root or on project
  cast: { cast_id → CastNode }
  locations: { loc_id → LocationNode }
  sublocations?: { id → SubLocationNode }
  props: { prop_id → PropNode }
  beats: { beat_id → BeatNode }       # scenes legacy alias
  frames: { frame_id → FrameNode }    # SHELLS at this hop
  dialogue?: { … }                    # may fill Stage 2
  narrative_threads: NarrativeThread[]
  beat_entity_presence: BeatEntityPresence[]
  temporal_state?: TemporalStateSlot[]  # or via field_provenance temporal
  story_projection_findings: StoryProjectionFinding[]
  edges: GraphEdge[]
  frame_order: string[]
  beat_order: string[]                # scene_order alias
  enrichment_ledger: { node_id → { field → pending|filled|validated|dirty|failed } }
  mapcog: ProjectMapCogState          # empty until H6; drafts under beats until then
  field_provenance / Provenance on nodes
}
```

#### END-STATE `StorySpine`

```text
StorySpine {
  logline: str
  arc: list[str]          # 3–7
  throughline: str
}
```

#### END-STATE `BeatNode` (replace stubs)

| Field | Type | Filled at | Notes |
|---|---|---|---|
| `beat_id` | str | H2/H3 | stable |
| `title` | str | H2 | |
| `time_of_day` | str | H2 | |
| `cast_present` | list[str] | H2 | census/bible ids only |
| `primary_location` | str | H2 | |
| `props_present` | list[str] | H2 | |
| `frame_ids` | list[str] | H3 | from bullets |
| `beat_intent` | str | H2 | mandated |
| `entry_state` | str | H2 | mandated |
| `exit_state` | str | H2 | mandated |
| `arc_position` | str | H2 | |
| `what_happens` | str | H2 | |
| `dialogue_gist` | list | H2 | optional structured |
| `visual_requirements` | object | H2 | pacing, env keywords |
| `mapcog_scope_ref` | str? | H4a | draft only |
| `mapcog_scope_status` | `none\|draft\|stale\|superseded` | H4a/H6 | |
| `provenance`, `field_provenance` | | H3 | |

#### END-STATE `FrameNode` at H3 (shell only — from bullets)

| Field | At H3 | Later |
|---|---|---|
| `frame_id`, `parent_beat_id`/`scene_id`, `sequence_index` | W | |
| `location_id` | W from bullet/beat | |
| `cast_ids` / `cast_visible` (minimal ids) | W from bullet.cast_hint or beat roster | **H10 stager** refines visibility maps |
| `prop_ids` / `prop_visible` | W | **H10 stager** |
| `kind_hint` or `visual_flow_element` | W from bullet | stager/FCW |
| `narrative_beat` / one-line from bullet.line | W seed | FCW enriches; does not replace intent |
| `frame_state` / `transition_action` / `anchor_role` | empty or seed | **H10 FCW** (reciprocal model) |
| `shot_description`, `lighting`, `emotion` | empty | **H10 FCW** |
| `shot_type` / `target_focus` | empty | **H10 FCW** (May-era 16996054) |
| stager marker maps (looking_at, facing, eye, screen_pos, depth) | empty | **H10 stager → FCW** |
| `camera_facing`, final screen/world pos | empty | **H9 MapCog stamp** when mapcog; else FCW/engine |
| `mapcog` / spatial stamp block | empty | H9 |
| media paths composed/video | empty | H12–H13 |

**Bullet → shell rule:** `len(frame_bullets) == len(frame_ids)` per beat; Stage 2 stager emits **exactly** that N as markers (strong contracts). See §1b Phase 2 integration.

#### END-STATE tracking nodes

```text
NarrativeThread {
  thread_id, name, description
  narrative_type: main_plot | story_narrative | character_arc
  is_main_plot: bool
  related_entity_ids: list[str]
  beat_tags: list[{ beat_id, intensity: float }]
}

BeatEntityPresence {
  beat_id, entity_id, kind: cast|prop|loc, intensity?: float, role_hint?: str
}

StoryProjectionFinding {
  kind: thread_gap | unfulfilled_promise | pacing_domination
       | thread_convergence | entry_exit_break
  severity: info | warn | error
  payload: dict
  advisory: bool  # true until flag hard-gates
}

TemporalStateSlot {
  entity_id, beat_id
  field: mood|status|condition|injury|outfit|possession|active_state_tag
  value: str
  provenance: str
}
```

#### END-STATE `ProjectMapCogState` (project-level)

```text
ProjectMapCogState {
  world_token: str | null          # mw_<project_id>
  world_version: int | null        # pin after H6
  construct_ref_map: dict[str,str] # loc_* → node://… | room id
  world_previs: { plan_path?, view3d_path? }
  last_build_run_id: str | null
  backend: leaf | leaf_http | mapcog
}
```

---

### H4 / H4a — Gate A + MapCog scope draft

**Trigger:** Approve one `BeatNode` (or scene = group of beats) in Studio tree.

**Request → MapCog** `POST /v1/scope/beat`  
(see MapCog plan; subset of locations + frames for that beat)

**Response → Morpheus store**

```text
BeatScopeDraft {
  scope_ref: str
  status: draft
  frames: [{
    frame_id
    draft_stamp?: { camera_facing?, cast?: {}, props?: {} }  # non-authoritative
    previs: {
      plan_png_path: str   # after download to spatial/draft/{beat_id}/
      pov_png_path: str
    }
  }]
}
```

**Disk layout**

```text
{project}/spatial/draft/{beat_id}/
  scope.json
  {frame_id}_plan.png
  {frame_id}_pov.png
```

**Agent rewrite:** edit beat/frame intent → re-H4a → overwrite draft. **Must not** set `ProjectMapCogState.world_version`.

---

### H5 — Gate B full graph approve

**In:** graph with complete spine, beats, locations, enrichment holes allowed but flagged.  
**Out:** gate commit event; job enqueued `spatial.world_build`.  
**Side effect:** all `mapcog_scope_status` → `stale` (then `superseded` at H6 success).

---

### H6 — MapCog full world BUILD

**Request** `POST /v1/worlds/build` with:

```text
{
  project_token, run_id,
  graph: {
    world: WorldContext subset (era, culture, principles, architecture_style,
           technology_level, world_description, visuals, … active fields),
    locations: [{ id, label, kind_hint, parent_id, description, atmosphere,
                  floorplan_seed, sublocations[] }],
    style_tags, visual_direction: { media_style, style_prefix }
  },
  options: { scope, rep_rounds, supersede_scopes: true }
}
```

**Response → `ProjectMapCogState`**

```text
world_token, world_version, construct_ref_map,
world_previs paths (downloaded to spatial/world/v{N}/)
```

**Disk**

```text
{project}/spatial/world/v{N}/
  world.json          # optional cache of pin
  construct_ref_map.json
  plan.png
  view3d.png
```

**Invariant:** acts (H7+) must pass `world_version` exactly; MapCog 404 if missing.

---

### H7 — Place acts (no cameras)

**Per FrameNode form**

```text
PlaceFrameForm {
  frame_id, marker: frame_id,
  location_id → resolved via construct_ref_map
  event: str  # from what_happens / bullet / transition seed
  cast: [{ id, name, posture?, facing_intent?, anchor_hint?, role? }]
  props: [{ id, name, anchor_hint?, attach? }]
  kind_hint
  # FORBIDDEN: cameras, kind=camera, camera field
}
```

**MapCog** `POST /v1/acts/place` →  

```text
PlaceResult {
  frame_id
  act_place_ref: str
  resolved: {
    cast: { cast_id: { world_pos:{x,y,z}, world_facing, posture } }
    props: { prop_id: { world_pos, holder?, … } }
  }
  validation.problems[]
}
```

**Store:** `FrameNode.spatial.act_place_ref` + optional resolved cache (not final camera).

---

### H8 — Camera + render

**Morpheus S-CAM may produce**

```text
CameraSpec {
  id: cam_*
  rank: int
  shot_kind: str
  look: cast_id | prop_id | feature ref
  eye_hint?: str
  fov?: number
}
```

**MapCog** `POST /v1/acts/camera` with place refs + cameras + `render_primary: true`

**Response stamp (authoritative spatial)**

```text
FrameSpatialStamp {
  frame_id
  mapcog_world_version: int
  act_place_ref: str
  camera_take_id: str
  camera_facing: str              # north|south|east|west|…
  camera: { eye_uu, look_uu, fov }
  cast: {
    cast_id: {
      world_pos, world_facing, posture,
      screen: { position, depth, body_facing }  # if leaf/solve provides
    }
  }
  props: { … }
  previs: {
    plan_png_url, pov_png_url, labels_json_url?
  }
  provenance: "spatial:mapcog:place+cam"
}
```

---

### H9 — Morpheus durable storage (required)

| Artifact | Destination |
|---|---|
| Stamp | `FrameNode.spatial` (+ denormalized `camera_facing`) |
| POV / plan / labels / act_frame.json | **Cloud storage keys only** (locked Q-B): e.g. `{project_id}/spatial/acts/{scene}/{beat}/{frame}/…` via media API |
| Index | optional cloud manifest or graph query of frames with spatial keys |
| Local disk | dev cache only — not SoT |

**END-STATE `FrameNode` spatial block**

```text
FrameNode.spatial: {
  world_version: int
  act_place_ref: str
  camera_take_id: str
  stamp_provenance: str
  plan_path: str
  pov_path: str
  labels_path: str | null
  # denormalized for prompt_assembler:
  # camera_facing also on FrameNode.camera_facing (W from stamp)
}
```

When `spatial` present and backend=mapcog: **prompt_assembler / FCW must not overwrite** `camera_facing` or screen positions (R2).

---

### H10 — Stage 2

See **§1b Phase 2** for full schema R/W. Summary:

| Input | Output |
|---|---|
| Spine packet + active threads + temporal slice | prose, dialogue turns (**Q3 DONE** for spine packet inject; threads/temporal later) |
| Frame shells + stamps | FCW visual/audio fields; `shot_description` **consistent with** stamp |
| — | Must not mint new cast/loc ids; must not overwrite `Frame.spatial` |

---

### H11–H14 — Phases 3–7

See **§1b Phase 3–7** for full schema R/W matrices. Summary:

| Hop | Phase | Uses from spatial | Must not |
|---|---|---|---|
| H11a | 3 | stamp → prompt context | invent geometry |
| H11b | 4 | optional facing for loc pick | replace identity refs with act POV |
| H12 | 5 | optional POV guide | softgl as photoreal truth |
| H13 | 6 | continuity hints | rewrite stamp |
| H14 | 7 | — | — |

---

## 3. End-state schema map (Morpheus vs MapCog vs disk)

```text
┌────────────────────────── MORPHEUS NARRATIVE GRAPH ──────────────────────────┐
│ ProjectNode + ProjectMapCogState(world_token, world_version, ref_map)        │
│ StorySpine                                                                   │
│ WorldContext (enriched) · VisualDirection                                    │
│ CastNode · LocationNode · PropNode (+ state variants)                      │
│ BeatNode (+ narrative fields + mapcog_scope_*)                             │
│ FrameNode (+ shells → later spatial stamp + media paths)                     │
│ NarrativeThread[] · BeatEntityPresence[] · StoryProjectionFinding[]        │
│ edges · frame_order · beat_order · enrichment_ledger                         │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                    │ HTTP (Bearer + run_id)
┌───────────────────────────────────▼──────────────────────────────────────────┐
│ MAPCOG SERVICE (SQLite + /data artifacts)                                    │
│ worlds/{token}@v → world_construct DAG                                       │
│ scope drafts (ephemeral relative to pin)                                     │
│ acts place docs · camera overlays · render PNGs (source for Morpheus copy)   │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                    │ download on H9
┌───────────────────────────────────▼──────────────────────────────────────────┐
│ MORPHEUS PROJECT FILES / CLOUD MEDIA                                         │
│ spatial/draft/{beat_id}/*                                                    │
│ spatial/world/v{N}/*                                                         │
│ spatial/acts/{frame_id}/{pov,plan,labels}.*                                  │
│ frames/composed, video/clips (H12–H13)                                       │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Job / step catalog (end-state)

| step_type | Trigger | Queue | Writes |
|---|---|---|---|
| `stage1.census` | claim mode | graph | census.json |
| `stage1.bible_claim` | claim mode | llm | claim artifact |
| `stage1.story_claim` | claim mode | llm | claim artifact |
| `stage1.claim_build` | after claims | graph | graph snapshot |
| `stage1.enrich_batch` | after build | llm | fields + ledger |
| `spatial.scope_beat` | Gate A | spatial | draft paths + beat scope fields |
| `spatial.world_build` | Gate B | spatial | ProjectMapCogState + world files |
| `spatial.place_frames` | after pin | spatial | act_place_ref |
| `spatial.camera_frames` | after place | llm+spatial | stamps + act PNGs |
| `stage2.*` | after H9 preferred | llm | contracts |
| `media.*` | phase 4–6 | media | composed/video |

---

## 5. Dirty matrix (end-state)

| User/agent change | Invalidate | Re-run |
|---|---|---|
| Beat narrative field (intent/entry/exit) | S0 draft for beat | H4a optional; projection check |
| Frame bullet / cast roster on beat | S0 + later place for those frames | H4a; if pin exists H7–H9 frames |
| Location definition (graph) | S0 using that loc; full world pin | H4a; **H6 rebuild** if Gate B already done |
| Full graph Gate B re-approve | all scopes; world pin | H6 → H7 → H9 |
| Place only (one frame) | that frame cam | H7+H8+H9 frame |
| Camera only | that frame PNG/stamp | H8+H9 frame |
| Wardrobe identity | media refs | not MapCog world |
| Dialogue only | Stage 2 / video | not place |

---

## 6. Provenance & error location (end-state)

Every hop stamps:

```text
{ run_id, step_id, step_type, project_id, service, attempt }
```

MapCog errors return envelope (`ok`, `error_class`, `code`, `where`).  
Studio failure panel = `pipeline_events` filtered by `run_id` + `step_type`.

---

## 7. What exists TODAY vs END-STATE (gap list)

| Area | Today | End-state | Slice |
|---|---|---|---|
| BeatNode narrative fields | stubs empty | **DONE Q1** real fields (`title`, `beat_intent`/`scene_intent`, `entry_state`, `exit_state`, `arc_position`, `kind_hint`, `line`, `what_happens`, `dialogue_gist`, `visual_requirements`) | Q1 |
| story_spine | missing | **DONE Q1** `NarrativeGraph.story_spine` → `StorySpine{logline, arc[], throughline}` | Q1 |
| narrative_threads / presence / projection | missing | graph objects | Q1 / S3 |
| enrichment ledger | ad hoc | formal | S3–S4 |
| Gate A scoped MapCog | missing | S0 + draft store | D2b / M3a |
| Full world pin | missing | ProjectMapCogState | D3 / M3 |
| Place/camera acts + PNG store | in-process directional only | MapCog + spatial/acts/ | D4–D5 / M5–M6 |
| camera_facing source | directional bridge / agents | stamp authoritative | R2 |
| Dual frame-state stores | risk (legacy) | single canonical | R1 |
| Chromium in Morpheus image | yes | removed when mapcog default | D7 |
| Step catalog / envelopes | phase-coarse jobs | step_type catalog | O-series / §16 ops |
| claim mode | hermetic manifest | claim default | S6 |
| Stager strong markers × bullets | stager exists; bullets thin; handoff easy to strip | **Beats** carry maps; frames = cameras; act_frame gen | Q2c + O1 |
| May-era blocking (depth, looking_at, shot_type) | partially restored `16996054` | on Beat + Frame camera fields; MapCog stamp for geometry | Q2c + D5 |
| Scene vs Beat naming | BeatNode = scene-like | **Scene → Beat → Frame** lucid GP1/2/3 | O1 |
| Deterministic extract | weak / LLM-heavy topology | lucid extract → LLM correct | O2 |
| act_frame.json call path | mixed FrameNode story+gen | Phase 5 loads act_frame only | O3 |

---

## 8. End-state FrameNode field ownership (single table)

| Field group | Owner after refactor |
|---|---|
| id, parent_beat, sequence, location_id | Stage 1 graph build |
| cast/prop **roster** ids | Stage 1 / stager |
| cast/prop **screen / facing / world_pos** | MapCog stamp (H9) when mapcog |
| camera_facing, camera eye/look | MapCog stamp |
| frame_state, transition_action, anchor_role | Stage 2 / reciprocal model |
| shot_description, lighting, emotion | Stage 2 FCW (aligned to stamp) |
| dialogue, tone, sfx, atmosphere audio | Stage 2 / video path |
| composed_image_path, video_path | Phase 5–6 |
| spatial.* paths + act_place_ref | H9 storage |
| provenance | each writer |

---

## 9. Acceptance: “refactor complete” checklist

- [ ] H0–H3 produce non-empty spine + entry/exit on every beat  
- [ ] H4a scoped draft does not set world_version  
- [ ] H6 sets world_version; construct_ref_map covers all loc ids  
- [ ] H7 rejects cameras  
- [ ] H9 writes POV+plan files under project + stamp on FrameNode  
- [ ] H10+ cannot overwrite stamp geometry when present  
- [ ] Dirty place vs camera re-run costs measured  
- [ ] MapCog Railway service healthy; Morpheus client uses private URL  
- [ ] Soft-fail leaf path documented and flagged  
- [ ] This doc + §16 slices all Confirm boxes green for Q/S/D core  

---

## 10. Explicit open gaps (planned as open, not forgotten)

1. Exact cloud vs local path for act PNGs (R2 vs disk) — pick at D5.  
2. Whether S-CAM LLM runs on Morpheus llm-worker or optional MapCog — prefer Morpheus.  
3. Scene node vs beat node as Gate A unit when UI still says “scene”.  
4. Hard vs advisory story-projection at gate.  
5. Capsule vs articulated figures in act PNG (MapCog WS 4b).  
6. Shared OpenAPI package between repos.  

---

## 11. Cross-links

| Concern | Doc |
|---|---|
| Why / architecture | `stage1_graph_first_redesign.md` |
| Ship slices | redesign §16 |
| MapCog deploy + HTTP | `MapCog.ai/docs/MORPHEUS_RAILWAY_SERVICE_PLAN.md` |
| Live code schema | `pipeline/graph/schema.py` |
| Canonical node list | `CANONICAL_REBUILD_ARCHITECTURE.md` |

**Rule:** schema changes land in `schema.py` **and** update §1b / §2–3 of this document in the same PR.

---

## 12. Quick answer: “pipeline view?”

Yes — use **§1b Pipeline-organized flow + schema usage**:

- Phase 0–7 ordered flow  
- Per-phase **schema W/R tables**  
- Compact **Phase × schema matrix**  
- Status API `phase` + `substep` labels  
- Fine-grained MapCog/claim detail remains under hops **§1–§2** (`H0`–`H14`)

---

## 13. `graph_schema_version` + migration (critical)

**Status (O1 / G-C1):** implemented in code — dual-read + migrator + worker guard. Live writers still default to **v1** until a later slice opts in.

### 13.1 Version numbers

| Version | Meaning |
|---|---|
| **1** | Live legacy: `BeatNode` ≈ scene; `FrameNode` mixes story + camera + gen; no Scene/true-Beat split |
| **2** | End-state: `Scene → Beat → Frame(camera)`; `act_frame` storage; MapCog pins on project |

- Field: `NarrativeGraph.graph_schema_version: int` (also on snapshot JSON envelope if separate).  
- Distinct from `schema_version` / `GRAPH_SCHEMA_VERSION` (field-migration shape version).  
- **Missing field ⇒ treat as 1.**  
- Writer always persists version after migrate.

### 13.2 Dual-read (v1 on v2 code)

| Legacy access | v2 resolution |
|---|---|
| `graph.beats[id]` scene-shaped | Prefer `graph.scene_nodes` / dual-read `graph.scenes`; else beat registry entries with `node_kind=scene` |
| `frame.parent_beat_id` | v1: parent scene; v2: parent **beat**; use `frame.scene_id` for scene |
| `scene_id` on frame | always set; v1 copy of parent beat id |

Helpers: `pipeline/graph/ontology.py` — `iter_scenes`, `iter_beats`, `iter_frames`, `resolve_scene_id`, `resolve_parent_beat_id`.

**Id policy (locked Q-C):** keep string ids; do **not** mass-rename `beat_001` → `scene_001`. Type/kind distinguishes. True beats created by migrator use stable `b_{frame_id}` ids.

### 13.3 One-shot migrator `v1 → v2`

`pipeline/graph/migrations/v1_to_v2.py` (`migrate_v1_to_v2`):

1. For each legacy beat-as-scene → `SceneNode` (same id; copy narrative fields).  
2. For each legacy frame under that scene → create **Beat** from shell/bullet/description; MVP: **one Beat per old Frame**, one Frame camera under it (preserves N gen units).  
3. Copy story-ish fields onto Beat where clear (`what_happens`, dialogue gist, cast/prop lists).  
4. Leave camera/gen fields on Frame.  
5. Set `graph_schema_version = 2`.  
6. Idempotent if already 2.

*Better grouping (many frames → cameras of one beat) is a later heuristic; MVP preserves generation count.*

### 13.4 Worker guard

```text
if graph.graph_schema_version > WORKER_MAX_GRAPH_SCHEMA_VERSION:
    fail job GRAPH_VERSION_UNSUPPORTED
```

Implemented in `workers/supabase_pipeline_worker.py` after graph snapshot hydrate (env override `MORPHEUSWIRE_WORKER_MAX_GRAPH_SCHEMA_VERSION`, default 2).

Deploy workers **before** defaulting writers to v2.

### 13.5 Soft-fail matrix (MapCog) — locked 2026-07-08

| Situation | Behavior |
|---|---|
| Gate A S0 fail | warn, skip draft, continue |
| Gate B BUILD fail / MapCog down | **skip spatial** (no world pin); **do not block** Phase 2+ |
| place/camera fail | fail that frame’s stamp; continue; no fake µu |
| Phase 5 no act_frame | **always allow FCW-only gen** |
| After H9 success | artifacts in **cloud storage only**; MapCog may be offline |
| `leaf` / `leaf_http` | optional alternate spatial path; not required for skip-spatial |

### 13.6 Hermetic Stage 1 role (v2)

- Authors **scenes + beats** (+ optional default camera **shell** frames).  
- Does **not** run a story-inventing “frame wave” that duplicates beat topology.  
- See gaps **G-C2** / Q-H.

**Implemented (O1b):** flag `MORPHEUSWIRE_STAGE1_BEAT_ONLY` defaults **ON**.  
Skeleton owns story atoms (`kind_hint`, `line`, dialogue hints).  
`pipeline/manifest_language.synthesize_stage1_camera_shells` emits empty camera
markers (no LLM frame invent). Set `=0` for legacy per-beat frame wave rollback.

### 13.7 Regen API

`POST .../frames/{frame_id}/regenerate` → load **act_frame.json** + refs only (gaps **G-C5**).
