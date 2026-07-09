# Stage 1 Graph-First Redesign — Census, Parallel Claims, Field-Contract Enrichment, Beat Gate

Date: 2026-07-08 · Revised: 2026-07-08  
Companions:

- **`docs/REFACTOR_INDEX.md`** — **start here** (philosophy, doc authority, ship order)
- **`docs/REFACTOR_GAPS_AND_ROUTES.md`** — **all critical/high/medium gaps with routes + owner questions**
- **`docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md`** — full hop/phase schema contract + §13 migration
- `docs/stage1_stage2_prompt_pipeline_review.md` — drift diagnosis + narrative spine (required reading)
- `docs/AGENT_READ_HERE_FIRST/CANONICAL_REBUILD_ARCHITECTURE.md` — node set + phase boundaries
- `docs/AGENT_READ_HERE_FIRST/REP_COORDINATION_PROTOCOL.md` — sensitivities / coordination model
- Stage-2 chunk plan (`docs/rep_deepseek_execution_plan.md`) and Gate-1 locks (`docs/rep_stage1_design_lock.md`) — **referenced by this design; files may not exist yet on disk** — treat as planned companions, not assumed present

Pattern sources:

| Source | Path | What we take |
|---|---|---|
| lucid-lines | `C:\Users\Nikoles\Documents\0.Blackbox\lucidlines\lucid-lines` | census, field registry, context packets, wave enrichment, **and** narrative tracking (threads, temporal state, story projection, entity arcs — see §4.3) |
| **lucid-graph-screenwire** | `C:\Users\Nikoles\Documents\0.Blackbox\lucid-graph-screenwire` | **early Morpheus∩Lucid∩ScreenWire marriage**: `NarrativeGraph` + FrameNode absolute snapshots + edges + formula tags + swarm build waves — see §4.4 |
| project-greenlight | `C:\Users\Nikoles\Documents\0.Blackbox\greenlight\project-greenlight` | per-field prompt anatomy, world-first waves, word-count clamps |
| screenwire-backend | `C:\Users\Nikoles\Documents\0.Blackbox\screenwire-backend` | story Architect skeleton, writing guide, continuity chain, frame density |
| morpheuse git (Apr–mid-May) | this repo history | craft library, reciprocal keyframe, REP Wave 1 story guidance, charter |
| **MapCog.ai** | `C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\MapCog.ai` | **spatial microservice**: multi-scale `world_construct`, timeline-stamped `act_instance`, full-scene previs export (replaces in-process directional engine long-term). **Railway deploy + Morpheus wire plan:** `MapCog.ai/docs/MORPHEUS_RAILWAY_SERVICE_PLAN.md` |

---

## How to read this doc

This redesign has **three** jobs that must stay distinct:

1. **Structure / cost** — how the narrative graph is *born* without a fragile all-in-one manifest (census → claims → shells → cheap enrichment → editable gate).
2. **Story quality** — how narrative intent survives hermetic, scoped calls (spine + entry/exit + craft packets), so Stage 2 does not re-invent “what this moment means.”
3. **Spatial truth / previs** — how geometry, blocking, and camera are solved in a **MapCog microservice** (`world_construct` + `act_instance` on timeline stamps), not guessed by LLMs or stuck in the in-process Node/three.js leaf solver.

**Execution surface:**

- **Index:** `docs/REFACTOR_INDEX.md`
- **Gaps & routes:** `docs/REFACTOR_GAPS_AND_ROUTES.md` (Track G + O details)
- **Data/schema contract:** `docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md`
- **Shipping slices:** **§16** (Confirm boards; full G/O text in gaps doc)
- Architecture rationale: §§0–15

Earlier drafts under-specified story quality and treated the directional engine as “keep as-is.” The planned rebuild is MapCog (world from graph → per-FrameNode place → camera wave). Lucid narrative tracking and lucid-graph-screenwire FrameNode marriage are first-class (§§4.3–4.4).

The pipeline review proved that entities got a first-class ledger while story did not; `BeatNode` still stubs narrative fields. **A claim pipeline that re-encodes a hollow beat shape is a cost win with no quality win.**

**Philosophy (shared with Stage 2 + MapCog + lucid-lines):**

> **Deterministic graph first** (lucid-lines extraction: entities, scenes, beats, dialogue, counts). LLMs **correct and enrich** that graph — they do not invent topology from a blank page. Heavy model owns arbitration + spine. Light model owns plain-string field slots. MapCog owns spatial ground. **Frames are cameras of beats**, not a second story layer.

**Scope:** Stage 1 graph genesis + first user gate + Stage-1→Stage-2 handoff + MapCog wire + **ontology realign (§4.6 Scene → Beat → Frame)** + operational slice plan (§16). Does not re-specify Phase 4–7 media generation internals.

---

## 0. Problem statement

Today's Stage 1 (`manifest_hermetic_skeleton.md` + DSL variant; `manifest_hermetic_frame.md` per beat) asks one heavy path to author the entity ledger *and* the beat list *and* (per beat) frame blueprints, then regex-parses into `NarrativeGraph`. Four structural costs:

1. **One output does three jobs** — entity truth, story structure, and per-field detail ride in a single authored artifact. Format drift anywhere degrades everything; the parser healing surface exists to absorb that drift.
2. **Detail is authored at declaration time** — cast appearance, world flavor, and beat prose are written when the entity is first named, by the same expensive model. There is no cheap, targeted re-enrichment path.
3. **The outline gate arrived late** (`a2489c8c`) and is largely render-only — beats are not first-class editable nodes with mechanical dirty propagation.
4. **Narrative intent was scoped away without a replacement** (see prompt-pipeline review). After beat-scoped ledgers and scene-scoped Stage 2 context (`c55c8eeb`), each call re-derives “what this moment means” from a title + source slice. Entities got plan-level mandates (`750cf66a`); story fields never did. Live `BeatNode` returns empty for narrative stubs — the graph *cannot* carry a spine today.

Prior art on the structure fix: lucid-lines (mechanical extraction, field registry, packets, waves). Prior art on the quality fix: ScreenWire Architect + writing guide, May-era craft library + reciprocal keyframe + REP Wave 1 story blocks.

---

## 1. Target architecture

```
                    source material (brief / script / prose / refs)
                                  │
                    ┌─────────────▼─────────────┐
   1A               │  MECHANICAL CENSUS        │   pure Python, no LLM
                    │  candidate entities +     │   (port: lucid-lines)
                    │  evidence windows +       │
                    │  stable id assignment     │
                    └─────────────┬─────────────┘
                                  │  shared candidate vocabulary
                 ┌────────────────┴────────────────┐
   1B            ▼ (parallel)                      ▼ (parallel)
        ┌──────────────────┐             ┌──────────────────────┐
        │ BIBLE AGENT      │             │ STORY AGENT          │
        │ grok-latest      │             │ grok-latest          │
        │ strict json      │             │ strict json          │
        │ what EXISTS      │             │ what HAPPENS         │
        │ entities, world  │             │ story_spine, beats,  │
        │ rules, relations,│             │ narrative fields,    │
        │ age edges, state │             │ continuity_chain,    │
        │ tags (structure) │             │ frame bullets        │
        │ arbitrates census│             │ refs census ids only │
        └────────┬─────────┘             └──────────┬───────────┘
                 └────────────────┬─────────────────┘
   1C                             ▼
                    ┌───────────────────────────┐
                    │ DETERMINISTIC GRAPH BUILD │   claim JSON → NarrativeGraph
                    │ node shells + edges +     │   provenance + enrichment ledger
                    │ spine + continuity chain  │
                    └─────────────┬─────────────┘
   1D                             ▼
                    ┌───────────────────────────┐
                    │ FIELD-CONTRACT ENRICHMENT │   DeepSeek, one plain string
                    │ waves via contextRecipe   │   per field; craft modules via
                    │ toposort                  │   promptTemplate; no JSON
                    └─────────────┬─────────────┘
   GATE                           ▼
                    ┌───────────────────────────┐
                    │ BEAT OUTLINE USER GATE    │   spine + beats + bullets editable
                    │ Morpheus typed graph ops  │   dirty → targeted re-enrich
                    │ dual-approval retained    │
                    └─────────────┬─────────────┘
                                  ▼
                    STORY SPINE PACKET + graph tree
                                  │
        ★ GATE A — approve BEAT/SCENE node in tree
                    ┌─────────────▼─────────────┐
   S0               │  SCOPED MAPCOG (per node) │  small-scale draft
                    │  agent can rewrite here   │  re-run without full world
                    └─────────────┬─────────────┘
                                  │  iterate nodes…
        ★ GATE B — approve FULL GRAPH
                    ┌─────────────▼─────────────┐
   S-BUILD          │  WORLD FROM GRAPH DATA    │  locked world_construct @ v=N
                    └─────────────┬─────────────┘
                                  │
   S-ACT            place (no cam) → camera wave → MapCog render
                    ┌─────────────▼─────────────┐
                    │  STORE act PNG + stamp    │  FrameNode + project media
                    │  data on Morpheus         │
                    └─────────────┬─────────────┘
                                  ▼
                    Stage 2 / Phase 4–7 media
```

### 1.1 Cost routing (non-negotiable)

| Work | Model / mechanism | Why |
|---|---|---|
| Bible claim, Story claim, Morpheus typed ops | `grok-latest` + strict `json_schema` | shallow structure; high leverage |
| Field enrichment, Stage-2 prose / FCW strings | DeepSeek / cheap plain completion | one string per slot |
| Census, graph build, dirty propagation, presence, wardrobe tag diffs, **FrameNode→act form assembly** | pure code (morpheuse) | zero tokens where possible |
| **World BUILD from graph location/world details** | MapCog world agents + deterministic construct | scenery authority |
| **Act placement resolve** (cast/prop on construct) | MapCog geometry (deterministic) | spatial truth |
| **Camera wave** (best shot takes per frame/act) | cheap/focused agents + MapCog camera resolve | coverage + continuity of takes, not plot invent |
| Images / video (photoreal product) | media APIs only | never invent missing story mid-gen |

### 1.2 Ownership boundary (structure vs prose vs space)

| Layer | Owns | Does not own |
|---|---|---|
| Census | candidate ids + evidence | truth, prose, story, geometry |
| Bible claim | what exists: ids, kinds, edges, state *tags*, world *rules* | appearance essays; µu coordinates |
| Story claim | what happens: spine, beats, continuity, frame *bullets* | camera FOV, grid coords, softgl |
| Graph build + enrichment | narrative shells, location/world *detail fields*, frame shells | invention of µu; camera takes |
| Beat gate | human/Morpheus structural *story* edits | freehand geometry invent |
| **S-BUILD (MapCog)** | **`world_construct` from graph world + location details** | cast positions, cameras, dialogue |
| **S-PLACE** | **per-`FrameNode` act form: cast/prop/route placement on locked world** | camera takes; story text |
| **S-CAM** | **camera items + shot sequence per act/frame** | moving scenery; inventing cast not in frame |
| Stage 2 prose / FCW | performance, dialogue, visual description *given* solved space | re-deriving placement when MapCog stamped |
| Media Phase 4–7 | photoreal generation | spatial authority |

### 1.3 Three-plane system diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│ PLANE N — NARRATIVE GRAPH (morpheuse-wire)                              │
│ census → bible/story claims → graph + enrich → beat gate                │
│ world details · locations · frame shells · spine                        │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │  AFTER GRAPH (gate-approved)
                                │  world + location details first
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ PLANE S — SPATIAL (MapCog.ai) — three sequential waves                  │
│  S-BUILD  world_construct from graph-defined world + locations          │
│  S-PLACE  each FrameNode → act_instance FORM (cast/prop place; no cam)  │
│  S-CAM    agent wave: cameras per act for best sequence shot takes      │
│  DELIVER  resolve + previs; stamp FrameNode                             │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │  solved space + previs
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ PLANE M — MEDIA + Stage 2 prose/FCW                                     │
│ prefer writing against stamped geometry; photoreal Phase 4–7            │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Stage 1A — Mechanical census (candidates, not truth)

Port of lucid-lines entity-extractor semantics into Python (`pipeline/graph/census.py`, new):

- Scene/section segmentation where the source has structure; token-window fallback for freeform briefs (§2.1).
- Candidate collection: capitalized-name clustering, dialogue-speaker harvesting, possession/authority/conflict patterns, variant merging (OLDER EARL → EARL) with merges *recorded*, not silently applied.
- **Evidence windows:** ~20-token context blocks per mention — bible raw material and later enrichment packets (`rawEvidence` pattern).
- **Stable id minting:** `cast_<slug>`, `loc_<slug>`, `prop_<slug>` assigned here and **never re-minted** downstream. Both 1B agents share one id vocabulary so parallel outputs merge by construction.

### 2.1 Why the census is allowed to be wrong

lucid-lines treated extraction as truth and paid in accuracy. Here census is a *proposal*:

```json
{
  "candidates": [
    {
      "id": "cast_mei",
      "display_name": "Mei",
      "kind_guess": "cast",
      "confidence": 0.82,
      "evidence": ["..."],
      "merged_from": []
    }
  ]
}
```

Bible agent's first duty is arbitration — confirm, retype, split bad merges, add missed entities (same slug rule), drop noise. Accuracy from the LLM; *naming* stays mechanical. Recall failure → one add; precision failure → one drop. Neither breaks ids.

---

## 3. Stage 1B — Parallel claims (two focused heavy calls)

Both run concurrently on `grok-latest` with strict `json_schema` (`xai_client.py` structured path). Both receive: source + onboarding (`creative_freedom`, `frame_budget`, style/mood tags) + census candidates + evidence. **Neither receives the other's output.**

Creative freedom is **tier-invariant for structure**: every tier emits spine + narrative beat fields. What changes is *invention latitude* inside those fields (charter: `agent_prompts/shared/creative_freedom_charter.md`).

### 3.1 Bible agent — *what exists*

Prompt: `agent_prompts/stage1/bible_claim.md` (new).

- Census arbitration verdicts (confirm/merge/split/add/drop + reasons — auditable).
- Per-entity structural claim to **existing** `schema.py` shapes: kind, display name, role, narrative function; cast `age` + **age edges**; location containment (root/sublocation); prop ownership; initial **state tags** under cast→age→state hierarchy (tags only, not full wardrobe prose).
- World rules block: era, physics/grounding constraints, controlled-vocab selections — structural selections and short rule statements only.
- **No prose.** Appearance, personality, atmosphere are *named as fields to enrich*, never written here.

### 3.2 Story agent — *what happens* (quality-critical)

Prompt: `agent_prompts/stage1/story_claim.md` (new).  
This is the **Architect skeleton** role from ScreenWire, re-expressed as strict JSON — not a second freeform prose pipeline.

#### 3.2.1 Claim schema (authoritative shape)

```json
{
  "story_spine": {
    "logline": "",
    "arc": ["", "", ""],
    "throughline": ""
  },
  "beats": [
    {
      "beat_id": "beat_001",
      "title": "",
      "time_of_day": "",
      "cast_present": ["cast_…"],
      "primary_location": "loc_…",
      "props_present": ["prop_…"],
      "source_anchor": "",
      "beat_intent": "",
      "entry_state": "",
      "exit_state": "",
      "arc_position": "",
      "what_happens": "",
      "dialogue_gist": [
        {"cast_id": "cast_…", "tone": "", "gist": ""}
      ],
      "visual_requirements": {
        "environment_keywords": [],
        "pacing": "measured|tense|frenetic|slow-burn|…",
        "key_visual_moments": []
      },
      "frame_bullets": [
        {
          "local_index": 1,
          "kind_hint": "establish|character|dialogue|action|reaction|weight|transition",
          "line": "who + what turns (one line)"
        }
      ]
    }
  ],
  "continuity_chain": {
    "prop_tracks": [
      {"prop_id": "prop_…", "introduced_beat": "", "held_by": "", "resolved_beat": ""}
    ],
    "cast_arc_lines": [
      {"cast_id": "cast_…", "per_beat": ["beat_001: …", "beat_002: …"]}
    ],
    "knowledge_asymmetry": [
      {"beat_boundary": "beat_001→beat_002", "note": ""}
    ]
  },
  "narrative_threads": [
    {
      "thread_id": "thread_main",
      "name": "",
      "description": "",
      "narrative_type": "main_plot",
      "is_main_plot": true,
      "related_entity_ids": ["cast_…"],
      "beat_tags": [{"beat_id": "beat_001", "intensity": 0.8}]
    }
  ]
}
```

`narrative_threads` may be sparse in the claim; **1C graph build** is allowed to synthesize/fill via the lucid thread-synthesis pattern (§4.3) so tracking is never optional at the graph layer.

#### 3.2.2 Field semantics (do not dilute)

| Field | Contract | Source lineage |
|---|---|---|
| `story_spine.logline` | one sentence, whole piece | review-doc §4.1 |
| `story_spine.arc[]` | 3–7 movements, one sentence each | review-doc §4.1 |
| `story_spine.throughline` | dramatic question / emotional engine | review-doc §4.1 |
| `beat_intent` | what this beat **does** to the story (1 sentence) | review-doc; REP Wave 1 dramatic purpose |
| `entry_state` / `exit_state` | required open / guaranteed close state (1 sentence each) | ScreenWire entry/exit; reciprocal keyframe lifted to beats (`0fa9687e`) |
| `arc_position` | which `arc[]` movement this beat serves | review-doc |
| `what_happens` | 2–3 sentences, story-rich, freedom-bounded | ScreenWire beats; REP Wave 1 story summary |
| `dialogue_gist` | key exchanges as gist + tone, not full prose | ScreenWire skeleton |
| `visual_requirements` | env keywords + pacing + key moments | ScreenWire visual requirements |
| `frame_bullets` | one line per intended frame; who + what turns + `kind_hint` | **seeds Stage 2 Scene Stager markers** (strong contracts) — see §4.5 |
| `continuity_chain` | props, cast arcs, knowledge across beat boundaries | ScreenWire continuity chain |
| `narrative_threads[]` | plot lanes + beat intensities; may be sparse (1C synthesizes) | lucid-lines threads / chronograph |

**Reciprocity rule:** beat N+1 `entry_state` must be satisfiable from beat N `exit_state`. Deterministic check at gate (heuristic first; LLM QC optional later — same advisory→hard path as scene-plan QC `72b0ca2e`).

#### 3.2.3 Frame bullets — density and quality (not arithmetic)

- Frame budget from onboarding is **soft guidance**. Story agent expresses density the story needs.
- Mechanical layer clamps only pathological outliers (e.g. >2× implied budget per beat); **never** redistributes to hit an exact global count. Quality over arithmetic (decision 2026-07-08).
- Bullets should **alternate visual vs event** when the source supports it (ScreenWire Decomposer rhythm): description → action/dialogue → reaction. Prefer setup/payoff pairs around dialogue.
- `kind_hint` maps loosely to visual-flow elements in `writing_craft.md` (establishment / motion / dialogue / reaction / action / weight) — guidance for Stage 2 stager, not a formula-tag hard enum.
- Compression principles when budget is tight (ScreenWire): cover full chronology first; protect dialogue under `strict`/`balanced`; merge adjacent silent beats rather than truncate the ending.

#### 3.2.4 Creative freedom inside Story claim

| Tier | Promise | Story agent may |
|---|---|---|
| `strict` | My script, unchanged — only make it shootable | Structure/correct only; preserve source dialogue inventory; no new plot or speech |
| `balanced` | My story and dialogue, your craft and visuals | Craft enrich (body language, micro-reactions, atmosphere); exact dialogue; no new plot topology |
| `creative` | My core story; you may thicken and support it | Supporting connective/expansion beats and short reaction dialogue per charter |
| `unbounded` | My seed; you write the film | Full invention within declared arc/ending; still emit sensitivities for invented material |

Always emit **invention sensitivities** when inventing (REP Wave 1 pattern): what source fact would force revision. These ride as claim metadata, not as graph pollution.

#### 3.2.5 Prompt craft for `story_claim.md`

Include / enforce:

- `#include` or build-time inject of `shared/creative_freedom_charter.md` + distilled density rules from `shared/writing_craft.md` (six elements, act-while-talk, environment-first).
- ScreenWire Architect discipline: skeleton must be rich enough that downstream workers need no other worker's prose — **here** that means spine + per-beat narrative fields + continuity_chain + bullets, not full scene drafts.
- Mandate + retry-correction wording for spine and the four narrative fields (same pattern as entity mandates `750cf66a` / `13dec2fe`).
- Explicit ban: no camera coordinates, no screen_position, no full `FRAME_CONTRACT`, no anatomy essays (Bible / enrichment / Stage 2 own those).

### 3.3 Merge rule (deterministic)

Story-agent id references must resolve against bible-agent verdicts.

- Unresolvable reference → auto-add as `provisional` bible entry (flagged at gate), never drop, never fuzzy-match.
- Semantic tension (story implies a trait bible contradicts) → `claim_tension` note on the entity; **not** merge-blocking; surface at gate for human/Morpheus.

---

## 4. Stage 1C — Deterministic graph build

`pipeline/graph/claim_builder.py` (new), consuming both claim JSONs:

### 4.1 Schema work required (not optional)

Current `BeatNode` in `pipeline/graph/schema.py` is structurally hollow for narrative (stubs return `""` / `None` for title, entry/exit, pacing, etc.). **Claim mode must not ship until these are real fields:**

| Add / promote on graph | Type | Notes |
|---|---|---|
| `ProjectNode.story_spine` (or first-class `StorySpine` object on graph root) | object | logline, arc[], throughline |
| `BeatNode.title` | str | gate + Morpheus |
| `BeatNode.beat_intent` | str | mandated |
| `BeatNode.entry_state` | str | mandated; replace stub `entry_conditions` |
| `BeatNode.exit_state` | str | mandated; replace stub `exit_conditions` |
| `BeatNode.arc_position` | str | mandated |
| `BeatNode.what_happens` | str | 2–3 sentences |
| `BeatNode.dialogue_gist` | list | optional structured |
| `BeatNode.visual_requirements` | object | optional structured |
| `BeatNode` frame shell links | existing `frame_ids` | from bullets |
| `continuity_chain` | graph-level or project artifact | persisted with snapshot |
| **`narrative_threads[]`** | list of thread nodes | lucid-lines threads — see §4.3 |
| **`beat_entity_presence`** | join: beat × entity | presence + intensity (lucid `scene_entity_presence`) |
| **temporal state fields** | beat-anchored on cast/prop | mood/status/condition/outfit/possession — `mergeStrategy: temporal` |
| **`cast.arc_start` / `arc_end` / arc trajectory** | on CastNode | claim seed + optional arc-inference pass |
| enrichment ledger | per node/field | `pending \| filled \| validated \| dirty \| failed` |

Cast/Location/Prop shells already carry anatomy slots — **no schema invention for entity anatomy**, only shell creation with claim structure filled and enrichable fields `None`. **Narrative tracking objects below are required graph structure**, not optional analytics.

### 4.2 Build steps

1. Instantiate node shells from bible claim against `schema.py`.
2. Wire age edges, ownership, containment; optional **behavior edges** from census (possession / co-presence — lucid `behavior-graph.ts`).
3. Attach `story_spine` + beats from story claim; resolve ids; mark provisional entities.
4. Materialize **narrative threads** + beat↔thread tags + **beat_entity_presence** (§4.3).
5. Create frame shells from `frame_bullets` with join-key discipline `{beat_id}__f{local:03d}` (preserve existing frame_id determinism).
6. Initialize **temporal state slots** (beat-id-anchored) for cast/prop condition fields; claim may seed, enrichment may fill.
7. Set `field_provenance` = `claim:<agent>` for claim-written values; open enrichment ledger for all enrichable slots.
8. Run **deterministic story-projection checks** (advisory) on the new graph (§4.3.3).
9. Persist standard graph snapshot. No LLM-authored manifest; `parser/core.py` healing bypassed on claim path (legacy manifest mode remains behind flag, §10).

### 4.3 Lucid-lines narrative tracking — first-class in graph build

Earlier drafts of this redesign treated lucid-lines mainly as **census + field contracts + packets**. That under-used its real strength: **tracking story lines, presence, temporal state, and arc/pacing health across the timeline**. Graph genesis must absorb that layer — not leave it as a post-hoc Studio feature.

#### 4.3.1 What lucid-lines already does well (source map)

| Capability | Lucid-lines source | Role |
|---|---|---|
| **Narrative threads** | `db/schema.ts` `narrative_threads`, `scene_tags`; `thread-synthesis.ts` | Named plot lines (`main_plot` / `story_narrative` / `character_arc`) tagged onto scenes with intensity |
| **Thread synthesis** | `services/thread-synthesis.ts` | Deterministic entity/relationship bundles → refined thread set (compact, high-signal) |
| **Story projection (no LLM)** | `services/story-projection.ts` | `thread_gap`, `unfulfilled_promise`, `pacing_domination`, `thread_convergence` |
| **Entity arc inference** | `services/entity-arc-inference.ts` | Per cast: arcLabel, phases[], trajectory, tensionPeak (entities with 3+ appearances) |
| **Temporal field model** | `lib/narrative-model.ts` beat-scoped fields | mood / status / condition / injury / outfit / possession with `mergeStrategy: temporal` |
| **Presence tracking** | `scene_entity_presence` (+ beat attachments) | Who appears where; feeds arcs and threads |
| **Behavior graph** | `context_engine/extraction/behavior-graph.ts` | Deterministic edges: possession, contains, action co-occurrence |
| **Context chain / packets** | `modules/context-chain`, `services/context-packets.ts` | Ancestor walk + proximity scoping for hermetic calls |
| **Outline drift** | `services/drift-detection.ts` | Outline vs prose staleness (maps to gate dirty / narrative gate) |
| **Vision continuity** | `services/continuity-manager.ts` | **Later** (Phase 5 media) — not Stage 1 graph build |

#### 4.3.2 Graph objects to add (morpheuse shapes)

```text
StorySpine                    # already planned (logline, arc[], throughline)
NarrativeThread[]             # NEW — lucid threads
  thread_id, name, description
  narrative_type: main_plot | story_narrative | character_arc
  is_main_plot: bool
  related_entity_ids[]        # cast_*/prop_* only
  beat_tags[]: { beat_id, intensity 0..1 }

BeatEntityPresence[]          # NEW — who is "on" this beat for tracking
  beat_id, entity_id, role_hint?, intensity?

TemporalStateSlot             # NEW — field contract category, not free prose dump
  entity_id, beat_id, field in {mood,status,condition,injury,outfit,possession,active_state_tag}
  value, provenance           # mergeStrategy=temporal (survives beat insert/reorder)

EntityArcTrajectory           # NEW — optional after claim or cheap post-pass
  cast_id, arc_label, phases[], current_trajectory, tension_peak_beat_id?

StoryProjectionFinding[]      # NEW — advisory gate list (deterministic)
  kind: thread_gap | unfulfilled_promise | pacing_domination | thread_convergence | entry_exit_break
  payload, severity
```

**Relationship to existing Story claim fields:**

| Already in Story claim | Lucid complement |
|---|---|
| `story_spine` | Threads are *lanes* under/through the spine — not a replacement |
| `continuity_chain` | Presence + temporal slots make chain **machine-checkable** |
| `cast_arc_lines` (one-liners) | Seed for `EntityArcTrajectory`; inference refines when ≥3 beat appearances |
| `arc_position` on beat | Must resolve to a spine movement **and** optionally to thread ids |
| entry/exit state | Temporal slots + presence make exit→entry checks less free-text only |

#### 4.3.3 When each piece runs

```text
1B Story claim
   └─ emits: spine, beats, continuity_chain
   └─ MAY emit: draft narrative_threads[] + beat intensities
        (or leave threads empty for synthesis)

1C Graph build (deterministic)
   ├─ materialize beats, presence from cast_present/props_present
   ├─ if threads missing/thin: run thread synthesis
   │     (port of thread-synthesis.ts — deterministic candidates first,
   │      optional lite LLM refine capped at ≤6 threads — same as lucid)
   ├─ wire beat_entity_presence
   ├─ open temporal state slots (empty or claim-seeded)
   └─ run story-projection checks → StoryProjectionFinding[] (advisory)

1D Enrichment
   └─ temporal fields fill via field contracts (beat-scoped packets)

Gate
   └─ render spine + thread lanes + projection findings
   └─ entry/exit + thread_gap + unfulfilled_promise visible before MapCog

Stage 2 / S-CAM
   └─ packets include: spine + active threads for this beat + temporal state slice
      (not full graph) — lucid context-chain discipline
```

#### 4.3.4 Story-projection checks (port as pure Python)

From `story-projection.ts` — **no LLM**, runs at end of 1C and again after gate edits:

| Check | Meaning for morpheuse |
|---|---|
| `thread_gap` | Main thread skips 2+ consecutive beats without tag — possible drop |
| `unfulfilled_promise` | Setup beat tagged without later payoff intensity (heuristic) |
| `pacing_domination` | One thread owns 3+ consecutive beats — advisory flatten |
| `thread_convergence` | Shared entities across threads at a beat — good for climax flags |
| `entry_exit_break` | morpheuse-native: exit_N not satisfiable by entry_N+1 (string/heuristic) |

Findings are **advisory first** (same de-risking path as directional tests), then optionally hard-gate under a flag.

#### 4.3.5 What we deliberately do *not* copy from lucid narrative stack

| Skip / defer | Why |
|---|---|
| Full chronograph UI + outline-block grid as Stage 1 authoring | Morpheuse beat gate + Studio is the UX; threads render as lanes, not a second IDE |
| Auto-threading as sole truth without claim | Prefer Story claim draft → synthesis fill-in; user/Morpheus can edit threads at gate |
| Vision continuity manager in Stage 1 | Phase 5 concern |
| Glyph chains | Revisit only for image-prompt compression |
| Extraction-as-truth for entities | Census remains proposal; Bible arbitrates |

#### 4.3.6 Implementation steps (fold into Q/S tracks)

| step | work | track |
|---|---|---|
| **Q1b** | schema: `NarrativeThread`, `BeatEntityPresence`, temporal field category, `StoryProjectionFinding` | Q (with BeatNode narrative fields) |
| **Q2b** | Story claim prompt may emit draft threads; mandate `related_entity_ids` closed over census/bible ids | Q/G2 |
| **G3b** | claim_builder materializes presence + threads; port story-projection pure checks | S |
| **G3c** | optional thread-synthesis when threads empty (deterministic candidates → optional lite refine) | S |
| **G4b** | field contracts for temporal beat-scoped cast/prop state | S |
| **G5b** | gate UI: thread lanes + projection findings; dirty thread edit → re-project | S |
| **Later** | entity-arc-inference pass for casts with ≥3 beat appearances | post-gate cheap |

### 4.5 Frame bullets × Scene Stager strong contracts (reuse May-era)

**Problem:** Stage 1 `frame_bullets` alone are too thin for production; current Stage 2 sometimes under-uses them. Git history has a **strong** stager→FCW chain that should be the fulfillment of bullets, not a parallel invent path.

**History to reintegrate (not reinvent):**

| Commit | What to keep |
|---|---|
| `6a86509e` Integrate Stage 2 frame contracts | stager markers → FCW owns full contract |
| `0df711de` Move frame state seeds into stage 1 | Stage 1 seeds Stage 2; topology authoritative |
| `16996054` Restore May-era frame blocking schema | screen_position, depth, looking_at, shot_type/target_focus; stager eyeline maps feed FCW |
| `7147c232` Per-frame camera/cast authoring | camera_intent + coords when MapCog off |
| `0fa9687e` / `6b07988b` | reciprocal frame_state / transition_action |

**End-state chain:**

```text
Story claim frame_bullets[]     # N seeds: local_index, kind_hint, line
        │  graph build → FrameNode shells (same N, stable ids)
        ▼
Scene Stager (per beat/scene)   # EXACTLY N markers — strong routing layer
        │  cast_in_frame, prop_in_frame, cam_direction,
        │  looking_at_map, facing_towards_map, eye_direction_map,
        │  optional screen_position_map / depth_map, has_dialogue, description←bullet.line
        ▼
Frame Contract Writer (per frame)
        │  full shell + cast/prop bundles; inherits stager maps; enriches prose fields
        ▼
MapCog place/cam (if world pin) # grounds µu / camera_facing; does not change N or roster
```

**Bullet field contract (Stage 1 — keep minimal but stager-ready):**

```json
{
  "local_index": 1,
  "kind_hint": "establish|character|dialogue|action|reaction|weight|transition",
  "line": "who + what turns (one line)",
  "cast_hint": ["cast_mei"],
  "prop_hint": ["prop_lantern"],
  "has_dialogue": false
}
```

- `cast_hint` / `prop_hint` / `has_dialogue` are **optional but preferred** (upgrade from line-only bullets). If omitted, stager infers only from `line` + beat `cast_present` / `props_present` — never invents ids outside roster.  
- Stager **must not** change `local_index` count or order.  
- FCW **must** receive bullet + marker together in the user fragment (restore 16996054 “stager maps feed FCW per call”).

**When MapCog is on:** stager still authors **relationship maps** (looking_at / facing / eye) and visibility; MapCog stamp owns **final** `camera_facing` and screen/world positions. Stager `cam_direction` becomes a **hint** to S-CAM / place, not a fight with the stamp after H9.

**Slice note:** add **Q2c / P2-stager** — prompt + runtime: bullet→marker truth-pass test; FCW input must include stager maps (fail CI if stripped). Details in `docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md` §1b Phase 2.

**Superseded by §4.6 if ontology lands first:** under Scene→Beat→Frame, **bullets become Beats**; stager marks **beats** (not frames); **frames** are camera takes only. §4.5 still applies as the *field content* of beat markers; naming shifts per §4.6.

### 4.6 Ontology realign — Scene → Beat → Frame (lucid-lines hierarchy)

**Decision (2026-07-08):** Morpheus today uses **`BeatNode` for what is narratively a scene** (location block, entry/exit, cast present, frame list). That fights lucid-lines and confuses MapCog/act language. End-state hierarchy:

```text
lucid-lines                          Morpheus END-STATE
─────────────                        ─────────────────
GP1 Scene (point, grain)      →      SceneNode
GP2 Beat (atomic event)       →      BeatNode   (was "frame bullet" / stager unit)
GP3 frame attachment          →      FrameNode  = camera take of a beat
beat_attachments dialogue     →      dialogue on beat (or attachment)
deterministic extract         →      census + beat extract; LLM corrects
```

#### 4.6.1 Definitions

| Level | Is | Owns | Does **not** own |
|---|---|---|---|
| **Scene** | Continuous place/time block; gateable tree node | location, time_of_day, cast_present, entry/exit, spine arc_position, scene intent, list of beats | per-camera prompts, act PNGs |
| **Beat** | Atomic story event (lucid beat types: action / dialogue / setting / relation / state) | who/what turns, kind/type, dialogue gist, visibility roster, stager maps (looking_at, cam_direction **hint**), `frame_ids[]` (cameras) | photoreal media paths |
| **Frame** | **One camera of a beat** — generation instance | `act_frame.json` (MapCog stamp + place/cam), image prompt fields, composed/video paths | story topology, entity minting |

**One beat → one or more frames (cameras).** Default: 1 primary camera; coverage takes = extra FrameNodes under same beat. Generation **calls** frame storage; it does not re-author the beat.

#### 4.6.2 Deterministic-first graph (lucid strength)

Port lucid-lines extractors so Stage 1 **proposes**:

| Extract (deterministic / cheap) | Graph result |
|---|---|
| Entity census + dialogue speakers | Cast/Loc/Prop candidates |
| Scene segmentation | `SceneNode[]` + boundaries |
| Beat extract (verb/noun, dialogue lines) | `BeatNode[]` under scenes + **counts** |
| Dialogue inventory | beat dialogue attachments; count locked under strict/balanced |
| Presence / co-occurrence | edges + scene_entity_presence |

Then:

1. **Bible LLM** arbitrates entities (confirm/merge/add/drop) — same as census arbiter.  
2. **Story LLM** corrects spine + scene entry/exit + beat order; may add beats only within creative_freedom.  
3. **Does not** free-author a parallel topology that ignores extract counts without an explicit gate waiver.

**Frame count** is no longer “N bullets invented in one heavy call.” It is:  
`sum over beats of cameras_per_beat` (default 1; stager/S-CAM may add coverage cameras with ledger).

#### 4.6.3 Rename / migration map (current code → end-state)

| Current (`schema.py` / UI) | End-state | Migration |
|---|---|---|
| `BeatNode` (scene-like) | **`SceneNode`** | rename type; keep ids `scene_*` or migrate `beat_*` → `scene_*` with alias |
| `frame_bullets[]` / stager markers | **`BeatNode`** | promote bullet/marker fields onto BeatNode |
| `FrameNode` (mixed story+camera+gen) | **`FrameNode` = camera only** | strip story fields up to parent Beat; keep gen + spatial + prompt |
| `parent_beat_id` on frame | `parent_beat_id` (true beat) + `scene_id` | two-level parent |
| `frame_order` | `frame_order` still global gen order | also `beat_order` per scene, `scene_order` |
| Gate A “approve beat” | **Gate A approve scene** (tree) | optional Gate A2 approve beat for S0 scope |
| MapCog place per frame | MapCog act per **beat**, cameras = frames | `act_frame.json` per FrameNode |

#### 4.6.4 End-state shapes (minimal)

```text
SceneNode {
  scene_id, title, time_of_day, primary_location
  cast_present[], props_present[]
  scene_intent, entry_state, exit_state, arc_position
  beat_ids[]
  mapcog_scope_ref?, mapcog_scope_status?   # Gate A often at scene scale
}

BeatNode {
  beat_id, scene_id, ordinal
  beat_type: action|dialogue|setting|relation|state   # lucid
  kind_hint / visual_flow_element
  line / what_happens / prose_span
  cast_in_frame[], prop_in_frame[]
  has_dialogue, dialogue_gist?
  # stager strong maps (May-era):
  cam_direction_hint?, looking_at_map?, facing_towards_map?, eye_direction_map?
  frame_ids[]   # cameras of this beat
  extract_confidence?, source: deterministic|llm_correct|user
}

FrameNode {   # CAMERA / GENERATION INSTANCE ONLY
  frame_id, beat_id, scene_id, sequence_index
  camera_take_id, rank                  # primary=1
  shot_type?, target_focus?
  # image prompt surface (filled Stage 2 / assembler):
  shot_description, lighting, emotion, background_visual_description, …
  # spatial act instance (MapCog → storage):
  act_frame: ActFrameRef {
    act_place_ref, world_version,
    stamp_path or inline FrameSpatialStamp,
    plan_path, pov_path, labels_path
  }
  # generation:
  frame_prompt_node_id?, composed_image_path?, video_path?, status
  # MUST NOT hold: story spine, scene entry/exit, invent cast roster
}
```

**`act_frame.json` (on disk / object store)** — one file per FrameNode, the call payload for gen:

```text
{project}/spatial/acts/{scene_id}/{beat_id}/{frame_id}/
  act_frame.json      # stamp + camera + resolved cast/prop + prompt refs
  pov.png
  plan.png
  labels.json?
```

Generation (Phase 5) **loads `act_frame.json` + refs** → image. It does not re-run story LLMs.

#### 4.6.5 Pipeline impact (phase schema usage)

| Phase | Scene | Beat | Frame |
|---|---|---|---|
| 0 Onboard | — | — | — |
| 1 extract/correct | W scenes | W beats (det + LLM correct) | shell cameras optional |
| 1 Gate A | approve scene → MapCog S0 | optional beat rewrite | draft cameras |
| 1 Gate B + world | R locations from scenes | — | — |
| 1 acts | — | place form from beat roster | **W act_frame.json + PNG** |
| 2 Stage 2 | R | **stager/FCW on beats** | camera prompt fields only |
| 3–4 prompts/refs | R | R | W FramePrompt; R act_frame |
| 5 stills | — | — | **R act_frame → W composed** |
| 6–7 video/export | — | — | R/W media paths |

#### 4.6.6 MapCog alignment

| Call | Unit |
|---|---|
| `POST /v1/scope/scene` (prefer) or `/scope/beat` | Gate A small-scale rewrite |
| `POST /v1/worlds/build` | full graph locations from **scenes** |
| `POST /v1/acts/place` | **per beat** (cast/prop at event) |
| `POST /v1/acts/camera` | **per frame** (camera of beat) → act_frame storage |

#### 4.6.7 Compatibility

- Dual-read period: `BeatNode` API accepts legacy scene-shaped payloads via `scene_id` alias (already partially present).  
- UI: Outline tree shows **Scenes → Beats → Cameras (frames)**.  
- Do **not** ship claim mode on hollow beat-as-scene without this rename plan — otherwise docs and MapCog diverge again.

**Slices:** **O1 ontology** (schema rename + aliases) before or with Q1; **O2 extract** port lucid beat/dialogue extractors into census/beat_extract; **O3 act_frame** storage path; update §1b matrices in end-state doc.

### 4.4 Lucid-graph-screenwire — the early Morpheus ∩ Lucid ∩ ScreenWire schema

**Path:** `C:\Users\Nikoles\Documents\0.Blackbox\lucid-graph-screenwire`  
**Core contract:** `lucid_graph_pipeline/graph/schema.py` (+ swarm pilot under `morpheus-swarm-multi-agent/`).

This repo is the **working marriage** of:

| Lineage | What it contributed |
|---|---|
| **Lucid Lines** | World field set, composition vocabulary, tension scoring, context-chain thinking, entity enrichment breadth, provenance |
| **ScreenWire** | Formula tags F01–F18, cast/location/prop profiles, dialogue spans, visual analysis, media paths, writing-guide density |
| **Morpheus** | Graph as authority; incremental build; absolute per-frame snapshots; edges; completeness maps; later swarm waves |

It is **not** obsolete relative to this redesign — it is the **frame-layer schema ancestor** of today's `pipeline/graph/schema.py`. Lucid-lines alone tracks story (threads, points, beats); **lucid-graph-screenwire is where those ideas become FrameNodes that media can consume**.

#### 4.4.1 Canonical shape (preserve as contract, not necessarily as authoring path)

Top-level `NarrativeGraph` domains (compatibility baseline from `docs/pipeline-evaluation.md`):

```text
project (WorldContext + VisualDirection)
cast / locations / props
scenes                          # ≈ today's beats
frames                          # atomic visual unit — lucid "outputs frames" lands here
dialogue                        # temporal span start_frame / end_frame
cast_frame_states / prop_frame_states / location_frame_states   # ABSOLUTE snapshots
edges + frame_order / scene_order / dialogue_order
seeded_domains / frame_completeness / build_log
```

**Design decision still correct (schema header):**

> CastFrameState / PropFrameState / LocationFrameState are **ABSOLUTE SNAPSHOTS**, not deltas. Copy previous → mutate changed fields → save full snapshot. Storage is cheap; backward walks through delta chains are not.

That is the temporal tracking model for **frame-level** state. Lucid-lines temporal fields are the **beat/field-contract** cousin; absolute snapshots are the **media-ready** cousin. Graph build must support both:

| Layer | Model | When filled |
|---|---|---|
| Beat / story tracking | threads, presence, entry/exit, temporal slots (§4.3) | Stage 1 claims + gate |
| Frame shells | FrameNode + frame_order from bullets | Stage 1 claim / stager |
| Frame absolute state | cast/prop/location snapshots | Stage 2 contracts + MapCog stamp (spatial fields) + optional swarm enrich |
| Media | composed_image_path / video_path | Phase 4–7 |

#### 4.4.2 FrameNode contract (what “lucid outputs frames” means here)

From lucid-graph `FrameNode` — fields that remain the **fulfillment target** after Stage 1 shells:

| Group | Fields | Notes |
|---|---|---|
| Identity | `frame_id`, `scene_id`/`parent_beat_id`, `sequence_index` | stable join keys |
| Prose origin | `narrative_beat`, `source_text` | env-first beat text (ScreenWire) |
| Formula / flow | `formula_tag` (F01–F18), `visual_flow_element` | density + shot kind; map from frame_bullet `kind_hint` |
| Entity wiring | cast/prop/location state refs | absolute snapshots, not invent-at-gen-time |
| Time | `time_of_day` per frame | inherit beat, override for time passage |
| Dialogue | `dialogue_ids`, span via DialogueNode | J/L cuts supported |
| Environment / composition / background | lighting, atmosphere, shot/angle/lens, `camera_facing` | composition from Lucid; **spatial truth from MapCog after S-CAM** |
| Narrative flow | `emotional_arc`, `tension_delta` | Lucid tension lineage |
| Continuity | `previous_frame_id`, `next_frame_id`, `continuity_chain` | FOLLOWS edges |
| Action | `action_summary` / today's reciprocal `frame_state`+`transition_action` | prefer reciprocal model in current morpheuse |
| Provenance | `Provenance` on every node/edge | targeted re-runs |

**Stage 1 does not fully fill FrameNode.** Stage 1 creates **shells + bullets + presence + spine/threads**. Frame absolute state is filled in fulfillment waves (Stage 2 / MapCog / optional swarm), matching lucid-graph's "Morpheus builds incrementally" + swarm pilot.

#### 4.4.3 SceneNode → BeatNode mapping

Lucid-graph `SceneNode` already had the narrative fields current morpheuse hollowed out:

| lucid-graph SceneNode | redesign BeatNode |
|---|---|
| `title`, `time_of_day`, `cast_present`, `props_present` | same |
| `entry_conditions` / `exit_conditions` | `entry_state` / `exit_state` |
| `pacing`, `emotional_arc`, `mood_keywords` | restore or project from visual_requirements |
| `continuity_notes` | continuity_chain slice |
| `tension_score` / `tension_signals` | optional; lucid tension scoring |
| `frame_ids` | same |

**Q1 must re-open these fields** — they existed in the marriage schema; they were not invented in July 2026.

#### 4.4.4 Edges (relationship + continuity graph)

Port/keep edge vocabulary where useful (from lucid-graph `EdgeType`):

- Sequence: `FOLLOWS`, `CONTINUITY_CHAIN`, `BELONGS_TO_SCENE`
- Presence: `APPEARS_IN`, `AT_LOCATION`, `USES_PROP`
- Dialogue: `DIALOGUE_SPANS`, `SPOKEN_BY`
- Entity: `POSSESSION`, `CONTAINMENT`, `CO_OCCURRENCE`, `CONFLICT`, … (aligns with lucid behavior-graph + Bible edges)

Edges are **deterministic graph build + Stage 2 wiring**, not Story-claim free text.

#### 4.4.5 Swarm build model (operating model, optional)

`morpheus-swarm-multi-agent` / `docs/pipeline-evaluation.md`:

```text
Wave 1 extract → Wave 2 review → Wave 3 enrich
Morpheus = governor / arbiter (not first-pass everything)
Deterministic systems = guardrails + conflict surfacing
Semantic merge = reviewer-led
```

Maps cleanly onto this redesign:

| Swarm idea | Redesign home |
|---|---|
| Wave 1 extract | census + Bible/Story claims (structure) |
| Wave 2 review | beat gate + claim_tension + story-projection |
| Wave 3 enrich | field contracts + Stage 2 FCW + temporal fill |
| Morpheus governor | dual-approval typed ops |
| Compatibility baseline | do not rename FrameNode media contracts mid-migration |

**Non-negotiable from that plan:** first migration is **additive** — keep frame payload shapes for `get_frame_context` / prompt assembly / media keys stable while changing *how* the graph is authored (claims vs monolith).

#### 4.4.6 Known pitfalls already documented there (do not relearn)

From `io_architecture_review_2026-04-05.md`:

1. **Dual storage of per-frame state** (embedded on FrameNode *and* flat registries) → pick **one canonical store** (prefer flat registries + derived views). Redesign should state this explicitly in schema work.
2. Graph must be sole domain truth; manifest/prompts are **projections**.
3. Frame density rules (every verb/noun transition) belong in Story/stager craft, not silent compression — aligns with ScreenWire + frame_bullets.

#### 4.4.7 How this connects lucid-lines frames → morpheuse → MapCog

```text
lucid-lines (story OS)
  threads · presence · temporal fields · projection
        │  concepts + algorithms
        ▼
lucid-graph-screenwire (marriage schema)
  NarrativeGraph · FrameNode · absolute snapshots · edges · F-tags
        │  contract ancestor
        ▼
morpheuse-wire redesign
  Stage 1: spine + threads + beat shells + frame SHELLS
  Stage 2: absolute frame state + contracts
  MapCog:  world + place + camera takes  → stamp spatial fields on FrameNode
  Phase 4–7: media from FrameNode + refs
```

Lucid-lines “outputs frames” in the product sense of **timeline visual units**. In the marriage schema those units are **FrameNodes**. In the redesign, Stage 1 only guarantees shells; full frame detail is fulfillment — but **the schema target remains the lucid-graph FrameNode family**, modernized (beats not only scenes, reciprocal action fields, MapCog spatial stamps, no dual state stores).

#### 4.4.8 Implementation pulls from this repo

| Extract | Into |
|---|---|
| `graph/schema.py` FrameNode / *FrameState / SceneNode / EdgeType / Provenance | Q1 schema reopen + field inventory audit vs current morpheuse `schema.py` |
| Absolute snapshot rule + completeness maps | 1C/Stage 2 state model |
| `get_frame_context` / prompt_assembler contracts | Stage 2 + media stability tests |
| Swarm wave partition + governor pattern | optional later; mental model for claim/gate/enrich |
| Formula tags + visual_flow_element | map from `kind_hint`; keep enums |
| Test projects `narrative_graph.json` | golden fixtures for claim_builder / stamp parity |
| PLAN density rules in archived v3 plan | Story claim + stager craft |

**Do not resurrect:** monolithic Morpheus-as-sole-extractor; dual frame-state writes; in-process Chromium directional as the long-term spatial plane.

---

## 5. Stage 1D — Field-contract enrichment

### 5.1 The field contract

Extends the graph field registry (today implicit across `schema.py` + `shared/field_definitions.md`; lucid-lines `NarrativeFieldDefinition` is the model). One entry per enrichable field:

| component | contents | precedent |
|---|---|---|
| identity | fieldName, node scope (cast/location/prop/world/beat/frame), category, valueType | lucid-lines registry |
| mergeStrategy | replace / append / temporal (temporal = beat-id-anchored; survives gate insertion) | lucid-lines |
| **contextRecipe** | ancestors, registries, already-filled siblings | generalized wave-1/2 |
| **promptTemplate** | `agent_prompts/stage1/fields/<scope>.<field>.md` — **one plain string**, nothing else | greenlight field prompts |
| craftIncludes | optional list of shared craft modules (e.g. `wardrobe_craft`, `physical_craft`, `world_grounding`) | morpheuse `shared/` |
| validation | controlled-vocab, registry refs, length band, domain lints | Stage-2 coverage lint spirit |

**Enrichment order is derived:** toposort over contextRecipe sibling-dependencies (e.g. `hair_style` depends on filled `hair_color`). Intra-node coherence comes from recipes, not multi-field JSON calls.

**Default world-first wave:** world enrichable fields complete (parallel within wave) before cast/location/prop fields that recipe-include world context (greenlight production pattern).

### 5.2 PromptTemplate house format

Every field prompt uses greenlight anatomy (near-verbatim port of `WORLD_CONTEXT_PROMPTS` / `CHARACTER_FIELD_PROMPTS`):

1. **Role** — one line who you are for this field  
2. **Focus** — bullet list of what to cover  
3. **Worked example** — short, domain-typical  
4. **Length band** — hard max words/chars  
5. **Output ONLY** — the field value; no labels, no JSON  

Seed corpus from greenlight; re-map names to `schema.py` slots. Layer morpheuse craft via `craftIncludes` rather than pasting entire craft files into every field.

### 5.3 The packet

Assembled deterministically (extend `context_packs.py` with lucid-lines hierarchy + proximity scoping):

- Ancestor chain summaries (world → beat, ≲1k chars, projected + hashed — `c55c8eeb` discipline)
- **Story spine packet** when enriching beat- or frame-scoped narrative texture fields (same projection Stage 2 will use)
- Registries per recipe
- Full profiles for focus entities; name + one-line for background (proximity)
- Census evidence windows for this entity
- Field promptTemplate text

### 5.4 Call, slot, failure ladder

- One DeepSeek plain-completion per field (`response_format` absent). Reply **is** the value: trim, slot, provenance `enrich:deepseek:<run>`, ledger → `filled`.
- No JSON in enrichment path; no 4-tier JSON repair ladder.
- Failure: validation fail → one retry naming the violation → grok repair for that field only → ledger `failed` (phase does not block; gate shows holes). Fallback rate = first-class metric.
- **Batch escape hatch (measured):** optional `batchGroup` → labeled lines (`field: value`), split mechanically. Default remains per-field until G4 cost baseline says otherwise.
- **Word-count clamp** (greenlight): truncate past band in post-processing; do not re-call solely for length.

### 5.5 What enrichment is for (and not)

| Enrich | Do not enrich at Stage 1 |
|---|---|
| Cast identity anatomy, wardrobe base descriptions | Full per-frame `FRAME_CONTRACT` |
| Location atmosphere, directional view prose seeds | Camera grid coordinates |
| Prop appearance / use | Final image prompts |
| World flavor fields (lore, palette, lighting style, …) | Video motion prompts |
| Optional beat atmosphere polish | Stage-2-owned dialogue final lines |

Frame **detail contracts** remain Stage 2 (or Stage-2 chunk plan). Stage 1 only guarantees shells + bullets + spine + entity truth.

---

## 6. Beat gate (first user gate, structural editing)

Extends outline gate (`a2489c8c`) from render-only to edit-capable.

### 6.1 Render

- Full `story_spine` (logline, arc, throughline)
- Per beat: title, beat_intent, what_happens, entry/exit, arc_position, frame bullets, cast/loc/prop chips (display names; `provisional` flagged)
- **Narrative thread lanes** (main plot + secondary) with per-beat intensity — lucid chronograph idea, simplified for the gate
- Continuity chain summary (props + cast arcs)
- **Story-projection findings** (thread_gap, entry_exit_break, pacing_domination, …) — advisory
- Enrichment holes + `claim_tension` list
- Optional collapsed frame bullets (UX open question §14)

### 6.2 Typed ops + dirty footprints

Editing via Morpheus (grok-latest, propose→confirm→execute retained):

| op | footprint |
|---|---|
| `edit_beat_field(beat, field, value)` | that field; recipe-dependent enriched fields → `dirty` |
| `edit_spine(field, value)` | spine; all beats' `arc_position` reconciliation flags if arc changed |
| `edit_thread(...)` / `retag_beat_thread(...)` | re-run story-projection; Stage 2 packets for tagged beats dirty |
| `add_beat(after, seed)` / `remove_beat(id)` | spine positions; neighbor entry/exit; presence rows; frame shells; re-project |
| `reorder_beats(order)` | entry/exit chain re-check; temporal slots stay beat-id-anchored |
| `resize_frames(beat, n)` / `edit_frame_bullet(...)` | frame shells; bullet text dirty |
| `edit_entity(id, field, value)` / `add_entity(kind, seed)` | dependent recipe fields → `dirty` |
| `raw_write(path, value)` | escape hatch: full subtree dirty + re-validate |

Temporal state is **beat-id-anchored** (lucid-lines), so insertion never ordinal-shifts downstream state.

### 6.3 Approve (two spatial gates)

**Per-node approve (Gate A — beat/scene in tree):**

1. Commit that beat’s fields.  
2. Launch **S0 scoped MapCog** for that beat/scene only (§8.3.0) — draft previs for agent rewrite at small scale.  
3. Agent/user may iterate; re-S0 without full world rebuild.

**Full graph approve (Gate B):**

1. Commit beat layer project-wide.  
2. Re-enrich only `dirty` (1D machinery).  
3. Emit **STORY SPINE PACKET**.  
4. **S-BUILD** full world from approved graph data → pin `world_version`.  
5. **S-ACT** (place → camera → MapCog returns act PNGs + stamp data) → **store on FrameNodes / project media**.  
6. Release Stage 2 prose / FCW / Phase 4–7 — preferably after stamps so blocking is not re-invented.

---

## 7. Stage-1 → Stage-2 handoff contract

Stage 1 **guarantees** after gate approve:

| Artifact | Guarantee |
|---|---|
| Graph snapshot | queryable nodes + edges; no undeclared entity ids in beats |
| `story_spine` | present and non-empty fields |
| Per-beat narrative fields | present; entry/exit chain advisory-clean or explicitly waived |
| Frame shells | one shell per approved bullet; stable ids |
| Entity enrichment | filled or explicitly `failed`/hole (visible) |
| Spine packet | ≤1k projection, cache-key hashed for Stage 2 calls |
| **MapCog inputs ready** | enriched world + location details + frame shells + cast/prop presence exportable (see §8) |

**After graph (this is the MapCog entrypoint):** do **not** wait on full Stage 2 prose/FCW. Spatial waves consume the graph; prose/FCW should preferably **read stamped spatial truth** so they stop inventing blocking.

Stage 2 (prose / FCW) **must**:

1. Inject spine packet into scene-scoped context — cross-beat awareness without full-manifest dump.
2. Prefer head+tail projection over blind `[:2200]` truncation for scene packs.
3. Add advisory **narrative continuity gate** + deterministic **wardrobe/state-tag** pass (`cast_state_tracker` label).
4. **When MapCog stamps exist:** lock cast screen placement / `camera_facing` from solve; write performance and shot description *against* that geometry.
5. **When MapCog off:** fall back to legacy leaf bridge only — never free invent µu.

Stage 2 **must not**: re-mint entity ids, invent spine, or author final camera takes when S-CAM has already placed cameras.

Presence contract, same-view anchor, no prior-frame image refs — **kept**. In-process directional engine — **compatibility leaf** until D7 (§8.7).

---

## 8. MapCog spatial plane (directional engine rebuild)

**Source of truth for this plane:**  
`C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\MapCog.ai`  
Key docs: `README.md`, `docs/ARCHITECTURE.md`, `docs/IO_REFERENCE.md`, `docs/WORLDAGENT_EXECUTION_PLAN.md`, `worldloom/README.md`.

### 8.0 Canonical spatial sequence (product intent)

MapCog is **gated with the narrative tree**, not bolted on only at the end of Stage 2. Scale matches what the user just approved so agents can rewrite **small** before the full world is locked.

```
STAGE 1 graph tree (beats / scenes + frame shells + world/location defs)
        │
        │  ★ GATE A — approve at BEAT / SCENE node (tree level)
        ▼
┌───────────────────────────────────────────────────────────────────┐
│ S0 — SCOPED MAPCOG (per approved beat/scene)                      │
│ Launch MapCog at *small scale* for that node only:                │
│   · locations used by this beat/scene                             │
│   · optional leaf/room draft construct + rough place previs       │
│ Agent may rewrite beat fields / place intent / cam hints          │
│ and re-call S0 without rebuilding the whole project world.        │
│ Stored as draft artifacts on the beat node (not final pin).       │
└───────────────────────────────┬───────────────────────────────────┘
                                │  user iterates per node as needed
        │  ★ GATE B — approve full GRAPH (all beats + world/locs)
        ▼
┌───────────────────────────────────────────────────────────────────┐
│ S-BUILD — FULL WORLD FROM APPROVED GRAPH                          │
│ POST graph world + all locations → locked world_construct @ v=N   │
│ Pin: mapcog_world_token + world_version on ProjectNode            │
└───────────────────────────────┬───────────────────────────────────┘
                                │
        │  ★ GATE C — optional spatial OK (or auto-continue)
        ▼
┌───────────────────────────────────────────────────────────────────┐
│ S-ACT — ACTS ON THE PINNED WORLD                                  │
│ For each FrameNode (or beat batch):                               │
│   1) place form (cast/props, NO cameras)                          │
│   2) camera wave (takes)                                          │
│   3) MapCog resolve + render                                      │
│ Returns: stamp JSON + act PNGs (plan/POV) + labels                │
│ Morpheus STORES pngs + data on FrameNode / project media paths    │
└───────────────────────────────┬───────────────────────────────────┘
                                ▼
                    Stage 2 prose/FCW + Phase 4–7 media
```

| Gate | What user/agent approved | MapCog scope | Rewrite cost |
|---|---|---|---|
| **A — beat/scene node** | That node in the outline tree | Scoped draft (S0): one room/locale + local acts | Cheap; agent rewrites at node scale |
| **B — full graph** | Whole spine + all locations | Full **S-BUILD** world pin | Expensive; avoid until tree stable |
| **C — acts** | World pin accepted | **S-ACT** place+cam+PNG per frame | Medium; dirty place vs camera separate |

**Why S0 before full world:** full multi-scale BUILD is costly and sticky. Approving beat-by-beat with scoped MapCog lets Morpheus agents fix staging/layout language at **tree-node scale** before committing `world_version`. S0 drafts are **invalidated** when Gate B runs (new pin); useful place/cam intent may be re-mapped via `construct_ref_map`.

**Why place vs camera still split inside S-ACT:** placement is body business; camera is coverage. Dirty **place** re-runs place+cam for affected frames; dirty **camera only** re-runs cam+render.

### 8.1 MapCog primitives (unchanged product surface)

| Primitive | Role in this sequence |
|---|---|
| **`world_construct`** | Output of **S-BUILD**. Locked scenery (rooms, streets, set dressing). Cast never lives in the construct. |
| **`act_instance` (place layer)** | Output of **S-PLACE**. People, objects, furniture, vehicles, routes — beat-folded — **without** cameras. |
| **`act_instance` (camera layer)** | Output of **S-CAM**. Camera items + per-beat `camera` selection / aim overlays on the same act. |
| **Timeline markers** | One marker per FrameNode (default) or per beat (cheap mode); pins world version at commit. |
| **Deliver** | Plan + 3D + through-camera previs after cameras exist; label sidecars; viewer. |

**Target operating mode:** MapCog = microservice. Morpheuse = client + form builders + camera-agent orchestration. Leaf room solver stays inside MapCog; morpheuse drops Chromium long-term.

### 8.2 Ownership split (do not blur)

| Concern | Owner | Notes |
|---|---|---|
| World / location *definitions* (what exists, atmosphere seeds, containment) | Morpheuse graph (Bible + enrichment) | Input to S-BUILD |
| Generating geometry / multi-scale construct | **MapCog S-BUILD** | Graph details are constraints, not optional flavor |
| Who is in the frame, what they do | Morpheuse FrameNode + story fields | Input to S-PLACE form |
| Where bodies/props sit on the construct | **S-PLACE** (form + MapCog resolve) | Prefer construct anchors over free x/z |
| Which camera take covers the frame | **S-CAM agents** | Sequence-aware across neighboring frames |
| Solved facing / screen blocking | MapCog resolve after S-CAM | Stamped to FrameNode |
| Dialogue, identity media, photoreal gen | Morpheuse Stages 2 / 4–7 | After spatial stamp when possible |

**Rules:**

1. MapCog never authors plot or dialogue.  
2. Morpheuse never authors final µu.  
3. S-PLACE never places cameras.  
4. S-CAM never adds cast/props not already on the act.  
5. Construct is immutable under acts.

### 8.3 Wave specs

#### 8.3.0 S0 — scoped MapCog at beat/scene tree approve (Gate A)

**Trigger:** User (or dual-approval Morpheus) **approves a BeatNode / scene node** in the Stage 1 outline tree — not necessarily the whole project.

**Scope input (small):**

- That `beat_id` (or scene) + its `primary_location` / sublocations only  
- `cast_present` / `props_present` + frame shells under that beat  
- Local world rules slice (era/style) for massing  
- Prior S0 draft for this node if re-running  

**MapCog call (illustrative):**

```http
POST /v1/scope/beat
{ "project_token", "beat_id", "locations": [/* only this beat's locs */],
  "frames": [/* frame shells under beat */], "mode": "draft" }
```

**Returns (draft, not final pin):**

- Scoped construct or leaf room draft id  
- Optional place/cam draft stamps for frames in beat  
- Optional plan/POV PNG URLs for **agent + human rewrite at this tree node**  

**Storage on graph:**

| Field | Meaning |
|---|---|
| `BeatNode.mapcog_scope_ref` | draft scope id / artifact folder |
| `BeatNode.mapcog_scope_status` | `draft \| stale \| superseded` |
| frame-level draft previs paths | under project media `spatial/draft/{beat_id}/` |

**Agent rewrite loop:** Morpheus tools may edit beat entry/exit, frame bullets, place intents → re-POST `/v1/scope/beat` → refresh draft PNGs. Does **not** bump project `world_version`.

**On Gate B:** all `mapcog_scope_status` → `superseded`; S-BUILD uses approved graph defs (and may ignore draft geometry).

#### 8.3.1 S-BUILD — full world from approved graph (Gate B)

**Trigger:** User **approves the full graph** (spine + all beats + world/locations) after Stage 1 enrichment / outline gate — Gate B.  
**Does not need:** Stage 2 prose, final cameras.

**Input (from graph):**

- `WorldContext` / world rules (era, principles, style constraints)
- All `LocationNode` / `SubLocationNode` with enriched descriptions, containment, floorplan seeds if any
- Style / media tags that affect architecture massing (not cast wardrobe)
- Optional: which S0 draft anchors to prefer as hints (soft)

**Process:** MapCog BUILD expands a full multi-scale `world_construct` **from those defined details** → **locked pin**.

**Output → graph (stored, authoritative):**

| Field (illustrative) | Meaning |
|---|---|
| `mapcog_world_token` | project token |
| `mapcog_world_version` | pinned version N |
| `construct_ref_map` | `loc_*` / subloc → `node://…` / room ids |
| world previs | plan/3D URLs stored on project |

#### 8.3.2 S-PLACE — each FrameNode builds an act placement form (Gate C / S-ACT)

**Trigger:** S-BUILD complete — **pinned** `world_version` exists (Gate B done).  
**Unit of work:** **one form per `FrameNode`** (not one mega-act for the whole film by default). Forms may later be *merged* into a multi-beat act_instance for fold continuity within a beat/scene, but the **authoring atom is the frame**.

**Form construction (mechanical first, agents only where needed):**

From FrameNode + parent BeatNode:

| Form field | Source |
|---|---|
| `marker` / beat id | `frame_id` (default) |
| `construct` / `in` room | `primary_location` / frame location via `construct_ref_map` |
| person items | `cast_visible` / beat `cast_present` → `kind=person`, id = `cast_*` |
| object items | visible props → `kind=object` |
| `event` | `what_happens` / frame bullet / `transition_action` (short) |
| `place[cast_*]` | posture, facing *intent*, anchor hints from staging maps / kind_hint — **not** final camera |
| routes | only if frame implies transit |

**No `kind=camera` items and no `camera` beat field in S-PLACE forms.**

Optional **place agent** (cheap, hermetic per frame or per beat): maps soft language (“at the window”, “across the table”) → construct anchors using the catalog. Prefer deterministic rules when anchor is already known.

**Output:** validated placement-only `act_instance` docs (or one multi-beat act per scene with place-only beats), stored beside the project and referenced from FrameNode (`act_place_ref`).

#### 8.3.3 S-CAM + render — camera wave then acts PNG/data storage

**Trigger:** S-PLACE complete for the frame set (after Gate B world pin).  
**Unit of work:** sequence-aware cameras, then **MapCog returns renderables for storage**.

**Job:** for each FrameNode / act beat, author **camera setup(s)** for the best shot take(s):

- primary take: eye, look target (cast/prop/feature ref), FOV, height, shot kind (CU / OTS / wide / …)
- optional alternate takes (coverage) with ranked preference
- sequence rules: avoid jump cuts, honor 180° when place layout implies a line, vary angle when `kind_hint` changes, hold same-view when continuity demands it

**Input packet (per call, scoped):**

- pinned world version + construct catalog slice for active rooms  
- this frame’s place-only act beat (resolved or pre-resolve)  
- neighbor frames’ place summaries + chosen cameras (once available)  
- narrative: `beat_intent`, `kind_hint`, `visual_flow_element`, dialogue speaker if any  
- soft budget: max takes per frame (default 1 primary + 0–2 alts)

**MapCog response (store in Morpheus — required):**

| Artifact | Storage |
|---|---|
| Stamp JSON (`camera_facing`, cast/prop world/screen, take id) | FrameNode fields + provenance `spatial:mapcog:…` |
| POV PNG (primary take) | e.g. `spatial/acts/{frame_id}/pov.png` (project media / R2) |
| Plan PNG | `spatial/acts/{frame_id}/plan.png` |
| Optional labels JSON | `spatial/acts/{frame_id}/labels.json` |
| `act_place_ref` / act document | graph or project files; never only MapCog-local |

Morpheus **owns durable storage** of act PNGs + stamp data. MapCog may keep ephemeral copies; worker downloads/persists on success.

**Agent discipline:**

- Hermetic per frame *or* small sliding window (prev/current/next) — not full-film context  
- Must not move cast/props (read-only place layer)  
- Must not invent cast ids  
- Emit short **sensitivity** (REP): what place change would force re-take

### 8.4 Wire contract (morpheuse ↔ MapCog)

#### 8.4.1 ID map (mechanical, bidirectional)

| Morpheuse | MapCog |
|---|---|
| `loc_*` / sublocation | construct `node://…` / room id |
| `cast_*` | act item `kind=person`, same id |
| `prop_*` | act item `kind=object` (or furniture) |
| `cam_*` (after S-CAM) | act item `kind=camera` |
| `frame_id` | act beat id + timeline marker |
| project id | MapCog `project` token |

No fuzzy match. Unknown id → error/provisional flag, never silent drop.

#### 8.4.2 S-BUILD request (sketch)

```json
{
  "project": "mw_<project_id>",
  "source": {
    "world_rules": { "era": "", "principles": [], "physics": "" },
    "locations": [
      {
        "id": "loc_teahouse",
        "label": "Tea House",
        "kind_hint": "building|room|exterior",
        "parent_id": null,
        "narrative_desc": "from graph enrichment",
        "atmosphere": "…",
        "floorplan_seed": null,
        "sublocations": [{ "id": "loc_teahouse_room", "label": "Tea Room", "…": "…" }]
      }
    ],
    "style_tags": []
  },
  "options": { "scope": "auto", "rep_rounds": 2 }
}
```

Response: `worlds/{token}?v=N` + construct catalog.

#### 8.4.3 S-PLACE form per FrameNode (sketch — placement only)

```json
{
  "world": "worlds/mw_<project_id>?v=3",
  "marker": "beat_003__f002",
  "frame_id": "beat_003__f002",
  "act": {
    "act_instance": {
      "construct": "node://bld_teahouse",
      "items": [
        { "id": "cast_mei", "name": "Mei", "kind": "person" },
        { "id": "prop_lantern", "name": "Lantern", "kind": "object" }
      ],
      "beats": [
        {
          "id": "beat_003__f002",
          "event": "Mei sets the lantern on the table.",
          "place": {
            "cast_mei": {
              "in": "room_tea",
              "at": "tea_table:n:0.6",
              "posture": "standing",
              "facing": "south"
            },
            "prop_lantern": {
              "in": "room_tea",
              "at": "tea_table:c",
              "attach": "tea_table"
            }
          }
        }
      ]
    }
  }
}
```

Note: **no camera** field / camera items.

#### 8.4.4 S-CAM merge (sketch — cameras added to the same act)

```json
{
  "world": "worlds/mw_<project_id>?v=3",
  "marker": "beat_003__f002",
  "act_patch": {
    "items_add": [
      { "id": "cam_a", "name": "Cam A", "kind": "camera" },
      { "id": "cam_b", "name": "Cam B coverage", "kind": "camera" }
    ],
    "beats": [
      {
        "id": "beat_003__f002",
        "place": {
          "cam_a": { "at": { "x": 2.0, "y": 1.6, "z": -1.2, "ref": "room_tea" }, "look": "cast_mei", "fov": 40 },
          "cam_b": { "at": "door:n:0.5", "look": "prop_lantern", "fov": 55 }
        },
        "camera": "cam_a",
        "takes": [
          { "id": "take_primary", "camera": "cam_a", "rank": 1, "shot_kind": "medium" },
          { "id": "take_coverage", "camera": "cam_b", "rank": 2, "shot_kind": "wide" }
        ]
      }
    ]
  }
}
```

`takes[]` is a morpheuse-side ranking envelope if MapCog act schema stays minimal; primary `camera` remains the resolve default.

#### 8.4.5 Solve payload stamped onto FrameNode

```json
{
  "frame_id": "beat_003__f002",
  "mapcog_world_version": 3,
  "act_place_ref": "…",
  "camera_take_id": "take_primary",
  "camera_facing": "south",
  "camera": { "eye_uu": {}, "look_uu": {}, "fov": 40 },
  "cast": {
    "cast_mei": {
      "world_pos": {},
      "world_facing": 180,
      "posture": "standing",
      "screen": { "position": "", "depth": "", "body_facing": "" }
    }
  },
  "props": {},
  "previs": {
    "plan_png": "…",
    "pov_png": "…",
    "labels_json": "…",
    "viewer_url": "…"
  },
  "provenance": "spatial:mapcog:place+cam"
}
```

`directional_bridge.py` → transport + field projection only (HTTP client → FrameCastVisible / camera_facing).

### 8.5 Timeline model

| Story layer | Spatial stamp | Notes |
|---|---|---|
| `beat_id` | world version pin context | entry/exit narrative still morpheuse |
| **`frame_id`** | **default act beat + marker** | one placement form per frame |
| S-CAM takes | same marker; multiple cameras | primary take drives Phase 5 default |
| Cheap mode | one act beat per story beat | fewer forms; less previs fidelity |

**Invariant:** act commit pins `worlds/{token}?v=N`. Later BUILD head can move; committed acts stay bit-identical.

### 8.6 What the graph must feed (and must not)

| Graph artifact | Wave | Use |
|---|---|---|
| World rules + enriched location/sublocation detail | S-BUILD | **required** seed — world is generated *from* these definitions |
| Floorplan seeds | S-BUILD | optional leaf hints |
| FrameNode cast/prop visibility + location | S-PLACE | roster + room |
| `kind_hint` / action / posture seeds | S-PLACE | place intent |
| `beat_intent`, neighbor frames, speaker | S-CAM | sequence shot choice |
| Full appearance / wardrobe prose | — | **not** sent (identity/media plane) |
| Final dialogue performance | — | optional label only |
| Camera authored in Stage 1 claims | — | **not** — cameras are S-CAM only |

Once S-BUILD completes, **construct catalog wins** for anchors. Graph location prose remains narrative flavor for media prompts; it does not override µu.

### 8.7 Migration from in-process directional engine

| step | work | verify |
|---|---|---|
| **D0** | baseline leaf solve on room fixtures | parity notes |
| **D1** | MapCog HTTP health + leaf `/solve` | `/ping` from workers |
| **D2** | `directional_bridge` → HTTP leaf transport | golden room tests |
| **D3** | **S-BUILD** adapter: graph world+locations → world_construct; store token/version | round-trip catalog |
| **D4** | **S-PLACE** FrameNode → placement-only act form; validate + resolve without cameras | multi-frame place e2e |
| **D5** | **S-CAM** agent wave + take ranking; merge cameras; previs primary take | sequence continuity check |
| **D6** | spatial gate in Studio (place vs camera dirty separate) | edit place ≠ full rebuild |
| **D7** | default `mapcog`; retire Node/Chromium from workers | no puppeteer in prod |
| **D8** | optional Morpheus tools: move cast / re-take camera | dual-approval |

Flag: `MORPHEUSWIRE_SPATIAL_BACKEND=leaf|mapcog` (default `leaf` until D7).  
Subflags (optional): `MORPHEUSWIRE_MAPCOG_CAM_AGENTS=on|off`, `MORPHEUSWIRE_MAPCOG_MARKER=frame|beat`.

Soft-fail: MapCog down → leaf with warning; never LLM-invent coordinates.

### 8.8 Spatial gate

After S-CAM stamp, before Phase 5:

- Studio: plan + POV previs per frame; take picker if alts exist  
- **Place dirty** → re-S-PLACE affected frames → re-S-CAM those frames  
- **Camera dirty** → re-S-CAM only  
- **World dirty** (rare) → re-S-BUILD → re-place → re-cam for dependent locations  

### 8.9 Risks

| Risk | Mitigation |
|---|---|
| Cameras authored too early | hard ban in S-PLACE schema |
| Place agent invents rooms | closed catalog from S-BUILD only |
| Cam agents move cast | read-only place layer in prompt + validator |
| Sequence jumps | sliding window + 180° / same-view rules in S-CAM |
| One form per frame cost | batch place resolve; cam windowed; cheap `marker=beat` mode |
| Dual spatial authority | single backend flag + provenance |
| BUILD ignores graph details | contract tests: required locations appear in catalog |
| ACT without BUILD | 409; no silent empty world |

### 8.10 Explicit non-goals

- Photoreal Phase 5/6 replaced by softgl  
- Worldgraph stored as the narrative graph (link by token/version only)  
- S-BUILD/S-PLACE/S-CAM inside the claim hermetic path  
- Cameras in Story claim or Bible claim  
- Vendoring MapCog into the monorepo (service boundary)

---

## 9. What this keeps, kills, and reintegrates

### 9.1 Keeps (load-bearing)

- Hermetic calls; scoped context + projection/hashing (`c55c8eeb`)
- **Spatial continuity as deterministic solve** — implemented by MapCog long-term, leaf engine short-term
- Presence contract; `frame_id` determinism; same-view anchor; no prior-frame image-ref cascade
- Dual-approval Morpheus; strict JSON for *claims* only
- Shared craft modules under `agent_prompts/shared/`
- Reciprocal frame model (`frame_state` / `transition_action` / `anchor_role`)
- Creative freedom charter as tier policy
- Canonical graph node set (rebuild architecture)
- MapCog non-negotiables: plain-dict wire, determinism, construct immutability under acts

### 9.2 Kills (claim path + spatial path)

- Manifest DSL as authoring format for graph genesis
- Parser healing for claim-path genesis
- Detail authoring at declaration time by the heavy model
- JSON in enrichment calls
- Ordinal-anchored temporal state
- Expecting Stage 2 to reconstruct narrative intent from titles alone
- **LLM-authored final screen positions when MapCog/leaf solve is available**
- **Forever embedding Chromium/three.js in the pipeline worker** (D6)

### 9.3 Reintegrate from history / ScreenWire / MapCog

| Idea | Origin | Lands as |
|---|---|---|
| Architect skeleton (entry/exit, beats, dialogue gist, continuity) | ScreenWire `creative_coordinator.md` | Story claim schema §3.2 |
| Writing guide (six elements, one-paragraph density, setup/payoff, env-first) | ScreenWire `writing_guide.md` + `shared/writing_craft.md` | Story prompt craft + Stage 2 |
| Linear visual/event alternation | ScreenWire decomposer | frame_bullet `kind_hint` + stager guidance |
| REP Wave 1 story summary + guidance block | `c969d3f2` (created, later local-reverted) | `what_happens` + visual_requirements + invention sensitivities |
| Reciprocal keyframe at beat level | `0fa9687e`, `6b07988b` | `entry_state` / `exit_state` |
| Plan-level mandate + retry correction | `750cf66a`, `13dec2fe` | spine + four narrative fields |
| Charter injection | `603ee888` | Story/Bible prompts; spine tier-invariant |
| Outline at gate | `a2489c8c` | §6 render |
| Craft library load-from-disk | `0267c2e2` | only prompt loading model |
| world_construct + act_instance + markers | MapCog | §8 spatial plane |
| Worldloom BUILD→ACT→viewer | MapCog `worldloom/` | pipeline waves §8.2 |
| Leaf room solve | MapCog `directional_engine` + morpheuse bridge | D1–D2 compatibility |

### 9.4 Explicitly not ported

- lucid-lines JSON-mode enrichment + bracket repair; extraction-as-truth; glyph chains (revisit only if image-prompt compression is measured)
- greenlight 3-way ensemble consensus (`_find_consensus`); `_extract_json` scraping repair; one-call-per-entity world building; greenlight entity models
- ScreenWire CLI agent process manager / file-as-DB triad (morpheuse already has graph + gateway)
- Full multi-agent Wave 1 pool as runtime (cast_state_inventor, etc.) — roles folded into Bible / Story / field contracts
- Stage 1 writing full scene prose (that is Stage 2 `prose_writer`)
- MapCog as narrative author of beats/dialogue

---

## 10. Migration order, flags, files

> **Shipping order of record:** §16 (confirmable slices). This section is a compact summary of flags and file inventory only.

### 10.1 Flags

| Flag | Values | Default | Meaning |
|---|---|---|---|
| `MORPHEUSWIRE_STAGE1_MODE` | `manifest` \| `claim` | `manifest` | graph genesis path |
| `MORPHEUSWIRE_STORY_SPINE` | `0`/`off` \| `1`/`on` | **ON** (Q2) | hermetic Stage 1 requires spine + per-beat narrative fields (retry gate) |
| `MORPHEUSWIRE_STORY_SPINE_PACKET` | `0`/`off` \| `1`/`on` | **ON** (Q3) | inject compact STORY SPINE PACKET into Stage 2 scene-scoped context |
| `MORPHEUSWIRE_SPATIAL_BACKEND` | `leaf` \| `mapcog` | `leaf` → `mapcog` after D6 | spatial solve + previs backend |

Rollback = flag flip. No hard reverts.

### 10.2 Three tracks — order matters

| Track | Goal | Dependency |
|---|---|---|
| **Q** Quality spine | narrative fields + packet inject on *current* hermetic path | none — ship first |
| **S** Claim structure | census → claims → enrichment → editable gate | Q1 schema before G2 freeze |
| **D** MapCog spatial | S-BUILD → S-PLACE → S-CAM; retire in-process leaf | Q/S not required for D1–D2 leaf HTTP; D3+ wants stable location/frame ids |

**Do not start S-G2 prompt freeze until Q schema is real** — otherwise claim prompts encode hollow beats.  
**Do not make MapCog the default until D2 parity on room fixtures** — otherwise spatial regressions block media.

| step | track | work | verify |
|---|---|---|---|
| **O1** | O | **Ontology:** SceneNode / BeatNode / FrameNode=camera; aliases for legacy beat-as-scene; tree UI Scenes→Beats→Cameras | round-trip old snapshots; dual-read ids |
| **O2** | O | **Lucid det extract:** scene segment + beat/dialogue extract → graph proposal; LLM correct path | beat/dialogue counts stable ± freedom; no blank invent |
| **O3** | O | **act_frame.json** path + Phase 5 load contract | gen job reads only act_frame + refs |
| **Q0** | Q | baseline: archive Stage-1 outputs on benchmark project (drift, cost, narrative-gate violation counts) | numbers to beat |
| **Q1** | Q | schema: `story_spine` + **Scene** narrative fields + **Beat** event fields + Frame camera shells + threads/presence/findings (§4.3–4.6); truth-pass | CI fails on corpus/schema drift |
| **Q2** | Q | hermetic skeleton prompts mandate narrative fields + continuity sketch + optional draft threads; charter + writing_craft density inject | non-empty spine/entry/exit; presence derived from cast_present |
| **Q2c** | Q/P2 | **Bullets × stager:** Stage 1 bullets carry cast_hint/prop_hint/has_dialogue; stager preserves N; FCW input includes stager maps (May-era `16996054`); truth-pass test bullet↔marker | marker count == bullet count; CI fails if FCW fragment drops looking_at/cam maps |
| **Q3** | Q | inject STORY SPINE PACKET **(+ active thread one-liners + temporal slice)** into frame waves + Stage 2; hash into cache keys | packet still ≤~1.2k; no full-manifest re-expansion |
| **Q4** | Q | outline gate renders spine + **thread lanes + projection findings**; advisory entry/exit + wardrobe tag pass | violations measurable; advisory only |
| **G0** | S | same baseline harness reused for claim mode | — |
| **G1** | S | `census.py` + tests (screenplay + freeform) | recall/precision vs hand labels; id stability |
| **G2** | S | Pydantic claim schemas + `bible_claim.md` / `story_claim.md` (using Q1 field names) + merge rules + unit tests | schema↔prompt truth-pass; unresolvable-ref path |
| **G3** | S | `claim_builder.py` → shells → snapshot + ledger + **presence/threads/story-projection** (§4.3) | graph inventory + advisory findings on benchmark |
| **G4** | S | field contracts + packets + DeepSeek per-field + validation ladder | fallback &lt;10%; cost vs manifest-era detail |
| **G5** | S | beat gate typed ops + dirty propagation + targeted re-enrich | scripted edit only re-runs footprint |
| **G6** | S | flip `STAGE1_MODE` default to `claim` after two clean benchmarks; keep manifest one release | ablation: drift + cost + quality |
| **D0–D8** | D | §8.7 MapCog series: leaf HTTP → S-BUILD → S-PLACE → S-CAM → default | place forms have zero cameras; cam wave sequence-safe |

Parallelism allowed: **Q ∥ D1–D2**; **S ∥ D3–D5** once location/frame ids are stable; **G6 and D7 independent**.

### 10.3 Files

**New (narrative)**

- `pipeline/graph/census.py`
- `pipeline/graph/claim_builder.py`
- `pipeline/graph/narrative_tracking.py` — threads, presence, story-projection (lucid ports)
- `pipeline/graph/thread_synthesis.py` — optional fill when claim threads sparse
- `pipeline/graph/field_contracts.py`
- `agent_prompts/stage1/bible_claim.md`
- `agent_prompts/stage1/story_claim.md`
- `agent_prompts/stage1/fields/*.md`
- (optional) `pipeline/graph/spine_packet.py` — shared projection used by Stage 1 frame waves and Stage 2

**New (spatial client)**

- `pipeline/spatial/mapcog_client.py` — HTTP client (BUILD / place-resolve / cam-merge / previs)
- `pipeline/spatial/id_map.py` — morpheuse ↔ construct/act ids
- `pipeline/spatial/world_export.py` — graph world+locations → S-BUILD payload
- `pipeline/spatial/frame_act_form.py` — **per FrameNode → placement-only act form** (no cameras)
- `pipeline/spatial/camera_wave.py` — S-CAM agent orchestration + take ranking
- `pipeline/spatial/stamp.py` — solve payload → FrameNode fields
- `agent_prompts/spatial/camera_take_agent.md` — sequence-aware camera agent
- (optional) `agent_prompts/spatial/place_anchor_agent.md` — soft place → catalog anchors
- (evolve) `pipeline/graph/directional_bridge.py` — thin transport; no embedded Chromium

**Touched**

- `pipeline/graph/schema.py` — BeatNode + story_spine (Q1); MapCog token/version + act_place_ref + camera_take_id (D3–D5)
- `pipeline/phases/phase_1_outline.py` — mode switch + spine inject
- `pipeline/manifest_language.py` — dual skeleton schemas stay in lockstep until claim default
- `pipeline/graph/context_packs.py` — recipe assembly
- `pipeline/graph/phase2_node_rep.py` — spine packet; **consume MapCog stamps**; do not re-author cameras when stamped
- `agent_prompts/shared/writing_craft.md` — density / setup-payoff / env-first from ScreenWire where missing
- Morpheus tool surface + outline-gate UI + spatial gate (place dirty vs camera dirty)
- Deploy: MapCog service URL/env; drop puppeteer from workers at D7

**External service (not in this monorepo)**

- MapCog.ai deployable unit: FastAPI (`directional_engine.server`, `worldagent.server`, mapcog HTTP surface) + optional MCP later

**Prompt loading rule:** disk markdown + `#include` craft modules only (`0267c2e2` model). No new hardcoded mega-prompts in Python beyond assembly glue.

---

## 11. Risks

| Risk | Mitigation |
|---|---|
| Census fails on freeform | Bible arbitration adds/drops; measure rates in G1; never block |
| Parallel claims semantic tension | `claim_tension` at gate; not merge-blocking |
| Per-field call volume / cost | G4 baseline first; batchGroup escape hatch; do not pre-optimize |
| Typed-op surface too narrow | `raw_write` day one; usage rate drives new ops |
| Dual-mode maintenance | time-box: delete manifest path one release after G6 |
| Claim prompts ship without Q1 schema | **hard gate:** G2 blocked until BeatNode narrative fields are real |
| Story agent over-writes full prose | prompt ban + schema max lengths; prose is Stage 2 |
| Enrichment invents entities | schema closed to claim ids; validation rejects unknown refs |
| Quality regresses under cost cuts | Q0/G0 metrics include narrative-gate violations, not only $ |
| MapCog dual spatial authority | §8.7 single flag + provenance; soft-fail to leaf |
| MapCog BUILD latency blocks pipeline | async job; S-PLACE waits on world version; micro projects use room_only scope |
| Place form invents impossible anchors | closed construct catalog; validate before resolve |
| Cam wave moves cast or skips sequence | read-only place layer; sliding window + 180°/same-view rules |

---

## 12. Ports from project-greenlight

Audited 2026-07-08 (`greenlight/core/ingestion.py`, `core/checkpoints.py`, `pipelines/world_builder.py`, `pipelines/writer.py`).

| take | from | into |
|---|---|---|
| Per-field prompt corpus | `world_builder.py` WORLD/CHARACTER prompts | §5.2 field templates, G4 |
| World-first wave | `_build_xml_world_context`, character gen order | contextRecipe defaults §5.1 |
| Word-count clamp | world_builder post-slot | §5.4 |
| Partial-name matching | `_extract_character_context` | census §2 |

**Deferred:** checkpoint/restore (`core/checkpoints.py`) — beat-gate UX later. Multiple narrative approaches in `writer.py` — out for now.

**Rejected:** ensemble consensus extraction; `_extract_json` repair; greenlight entity models.

---

## 13. Source-repo extraction map (for implementing agents)

Local roots:

- **lucid-lines** → `C:\Users\Nikoles\Documents\0.Blackbox\lucidlines\lucid-lines` (TS → Python; algorithms + shapes, not style)
- **lucid-graph-screenwire** → `C:\Users\Nikoles\Documents\0.Blackbox\lucid-graph-screenwire` (Python marriage schema + test graphs; **frame contract ancestor**)
- **project-greenlight** → `C:\Users\Nikoles\Documents\0.Blackbox\greenlight\project-greenlight` (prompts near-verbatim)
- **screenwire-backend** → `C:\Users\Nikoles\Documents\0.Blackbox\screenwire-backend` (prompt contracts + writing rules, not process manager)
- **MapCog.ai** → `C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\MapCog.ai` (spatial microservice — **do not vendor into morpheuse**; integrate via HTTP/MCP)

### Census (§2 → G1)

| source | extract |
|---|---|
| lucid-lines `entity-extractor.ts`, `patterns.ts`, `fast-extract.ts` | candidates, merge, signals |
| lucid-lines `scene-parser.ts`, `scene-normalizer.ts`, `dialogue-parser.ts` | segmentation, speakers |
| lucid-lines `pronoun-normalizer.ts`, `resolve-pipeline.ts` | evidence quality, dedup |
| lucid-lines `types.ts` | `EntityProfile`, `Mention` → Pydantic |
| greenlight `world_builder.py` partial-name helpers | variant + evidence |

### Bible arbitration (§3.1 → G2)

| source | extract |
|---|---|
| lucid-lines `grok-entity-verifier.ts` | verify/recover pattern + verdict shapes |
| lucid-lines `claude-entity-extract.ts` | recovery framing reference |
| lucid-lines `grok-entity-consensus.ts` | **do not port** — interface conventions only |

### Story claim craft (§3.2 → G2, after Q1)

| source | extract |
|---|---|
| screenwire `app/agent_prompts/creative_coordinator.md` Phase 1 Architect | skeleton structure, entry/exit, dialogue gist, continuity chain, visual requirements |
| screenwire `app/agent_prompts/writing_guide.md` | six elements, one-paragraph density, setup/payoff, narrativeBeat priority, budget tables |
| screenwire `app/agent_prompts/decomposer.md` (segmentation rules only) | visual/event alternation, no consecutive dialogue clumps, compression principles |
| this repo `agent_prompts/shared/writing_craft.md` | already-ported craft; extend where ScreenWire is richer |
| this repo `agent_prompts/shared/creative_freedom_charter.md` | tier policy |
| git `c969d3f2` `agent_prompts/stage1/rep_wave1_skeleton.md` | story summary + guidance block + invention sensitivities; **not** full agent pool runtime |
| git `0fa9687e` / `6b07988b` | reciprocal state wording for entry/exit |
| git `750cf66a` / `13dec2fe` | mandate + retry correction for narrative fields |

### Narrative tracking / graph build (§4.3 → Q1b, G3b–G5b)

| source | extract |
|---|---|
| lucid-lines `db/schema.ts` `narrative_threads`, `scene_tags`, `scene_entity_presence`, outline/projection tables | Pydantic graph shapes for threads, presence, findings |
| lucid-lines `services/thread-synthesis.ts` | deterministic candidates + optional lite refine (≤6 threads) |
| lucid-lines `services/story-projection.ts` | pure checks: thread_gap, unfulfilled_promise, pacing_domination, thread_convergence |
| lucid-lines `services/entity-arc-inference.ts` | optional post-pass arcLabel/phases/tensionPeak |
| lucid-lines `lib/narrative-model.ts` temporal beat fields | field-contract temporal category (mood/status/condition/outfit/…) |
| lucid-lines `context_engine/extraction/behavior-graph.ts` | possession/contains/action edges from census evidence |
| lucid-lines `modules/context-chain` + `services/context-packets.ts` | spine+thread+temporal slice packing for Stage 2 / S-CAM |
| lucid-lines `services/drift-detection.ts` | gate dirty / outline-vs-prose later; pattern only |
| lucid-lines `services/continuity-manager.ts` | **defer** to Phase 5 vision QC — not Stage 1 |

### Frame / marriage schema (§4.4 → Q1 inventory, Stage 2 fulfillment)

| source | extract |
|---|---|
| lucid-graph `graph/schema.py` | FrameNode, *FrameState absolute snapshots, SceneNode narrative fields, EdgeType, Provenance, FormulaTag, seeded_domains |
| lucid-graph `docs/pipeline-evaluation.md` | compatibility baseline; additive migration; Morpheus as governor |
| lucid-graph `docs/archived/io_architecture_review_2026-04-05.md` | single canonical frame-state store; graph-as-truth; projection I/O |
| lucid-graph `docs/archived/4-5-v3-lucid-graph-pipeline-plan.md` | frame density rules; state tags; continuity chain checks |
| lucid-graph test_projects `**/graph/narrative_graph.json` | golden full-graph fixtures (Mei, Molly, …) |
| lucid-graph / swarm `get_frame_context` + prompt_assembler shapes | media payload stability tests |
| swarm pilot waves | optional operating model; not required for claim path v1 |

### Field contracts + packets (§5 → G4)

| source | extract |
|---|---|
| lucid-lines `narrative-model.ts` | field definition model **including temporal beat-scoped state** |
| lucid-lines `entity-enricher.ts`, `world-synthesis.ts` | waves + synthesis flow |
| lucid-lines `context-packets.ts`, `context-packet-renderer.ts`, `context-chain` | packet assembly (include active threads + presence) |
| greenlight field prompts + clamp + world XML block | templates and packaging |
| morpheuse `shared/{physical,wardrobe,world_grounding,voice}_craft.md` | craftIncludes |

### Beat gate (§6 → G5)

| source | extract |
|---|---|
| lucid-lines temporal/beat-id merge + drift-detection | dirty propagation |
| lucid-lines story-projection findings | advisory list on gate render |
| lucid-lines narrative thread lanes | gate UI lanes / Morpheus thread ops |
| greenlight checkpoints | deferred UX |
| this repo outline gate + Morpheus dual-approval | edit surface |

### MapCog spatial plane (§8 → D1–D7)

| source | extract |
|---|---|
| MapCog `docs/ARCHITECTURE.md`, `worldgraph.py`, `world_construct` | multi-scale DAG, µu, immutability rules |
| MapCog `act_instance.py`, examples `act_*.json` | beat fold model, item kinds, place/camera schema |
| MapCog `worldloom/` (timeline, pipeline, export, viewer) | marker pinning, stop-motion schedule, viewer deliverable |
| MapCog `docs/WORLDAGENT_EXECUTION_PLAN.md` | BUILD / ACT / DELIVER HTTP contract, SSRF policy, label PNGs |
| MapCog `directional_engine/server.py` | leaf HTTP already exists for D1–D2 |
| MapCog `mapcog/tools.py` + `tool-spec` | later Morpheus spatial tools / MCP |
| this repo `pipeline/graph/directional_bridge.py` | field projection patterns to preserve when swapping transport |
| this repo `pipeline/directional/` | **compatibility only** until D6; do not extend feature surface |

### Explicitly not extracted

greenlight ensemble consensus; any `_extract_json` / `repairJSON`; lucid-lines glyphs; ScreenWire FastAPI triad / Claude CLI process manager; full Wave 1 multi-agent fan-out as separate runtime processes; MapCog source tree vendored into morpheuse (service boundary only).

---

## 14. Open questions (not blocking Q1–Q3 or G1–G3)

1. Gate render density: full frame bullets vs collapsed-by-default — decide at G5.
2. Incremental census on mid-project source edits (reuse ids) — sketch yes; decide at G5.
3. `claim_tension` UX: Morpheus auto-propose vs flag list.
4. Stage 2 reading enrichment ledger to skip re-asking filled fields — cost win after G6 ablation.
5. Whether `dialogue_gist` is claim-mandatory or soft — lean mandatory under `strict`/`balanced`.
6. Companion docs `rep_deepseek_execution_plan.md` / `rep_stage1_design_lock.md`: write or retire references once Stage-2 chunk plan is locked.
7. **MapCog deploy topology:** sidecar per worker vs shared cluster service; auth between morpheuse and MapCog.
8. **Spatial gate required before Phase 5?** Recommended for expensive runs; optional for micro/auto budgets.
9. **How much floorplan does Bible still author** once MapCog BUILD expands multi-scale worlds? Lean: seeds only.
10. **Frame vs beat as ACT marker granularity** — default **frame-level** (one S-PLACE form per FrameNode); beat-level cheap mode optional via flag.
11. **S-CAM model:** single sliding-window agent vs one agent per frame with neighbor packet — pick in D5.
12. **How many alternate takes** to store vs render — default rank-1 only for previs cost.

---

## 15. Success criteria

A redesign is successful when:

1. **Cost:** claim-path Stage 1 total LLM $ ≤ manifest-path baseline for entity+structure detail, with re-enrich-on-edit << full re-skeleton; spatial re-ACT on one marker << full world rebuild.
2. **Structure:** zero parser-heal dependency on claim path; id stability across reruns; provisional entities explicit.
3. **Quality / narrative tracking:** non-empty spine + entry/exit on every project; threads + beat presence materialized on graph; story-projection findings computable without LLM; Stage 2 packets carry spine + active threads + temporal slice; advisory violations drop vs Q0 baseline.
4. **Spatial:** after graph, S-BUILD world from defined location/world details; each FrameNode has a placement-only act form; S-CAM places cameras for sequence takes; identical world version + act → identical solve; camera-only dirty does not re-place cast; leaf path still works under flag.
5. **Operability:** every step flag-revertible; dual-mode time-boxed; truth-pass CI prevents schema/prompt drift; MapCog health is a first-class dependency check.

---

## Appendix A — Prompt surface (claim mode)

```
agent_prompts/
  stage1/
    bible_claim.md              # 1B structure
    story_claim.md              # 1B narrative (Architect-as-JSON)
    fields/<scope>.<field>.md   # 1D one-string enrichers
  spatial/
    camera_take_agent.md        # S-CAM sequence shot takes (no cast moves)
    place_anchor_agent.md       # optional soft place → catalog anchors
  stage2/phase2/                # prose/FCW consume spatial stamps when present
  shared/                       # craft modules (writing, wardrobe, world, charter, …)
  manifest_hermetic_*.md        # legacy until G6
```

## Appendix B — Mental checklist when implementing

1. Structure or prose? → claim JSON vs field string.  
2. Spatial or narrative? → **MapCog waves** vs spine packet — never mix.  
3. After graph: world+locations → **S-BUILD** before any act form.  
4. Per FrameNode: **S-PLACE form first (no cameras)** → then **S-CAM takes**.  
5. Authored once? → project + hash; never re-derive.  
6. Dirty story / place / camera? → narrative footprint / re-S-PLACE / re-S-CAM only.  
7. Does BeatNode actually store this? → if not, stop and fix schema (Q1).  
8. Crossing the MapCog wire? → stable ids only; construct immutable; acts are overlays.

---

## 16. Confirmable implementation slices (operational + refactor + extract)

**Status of this plan as of the §16 addition:** architecture and source maps in §§0–15 are design-complete enough to start work. **This section is the missing execution layer** — PR-sized slices with extract→land paths, ops changes, and pass/fail acceptance. Earlier Q/G/D tables in §10 are summaries; **§16 is authoritative for shipping order**.

### 16.0 Track O + G (foundation) — full text in `REFACTOR_GAPS_AND_ROUTES.md`

| ID | Goal | Confirm (summary) |
|---|---|---|
| **O1 / G-C1** | `graph_schema_version` + Scene/Beat/Frame dual-read + v1→v2 migrator + worker max-version guard | **DONE** — v1 load; v2 round-trip; reject version 99; ids preserved (Q-C) |
| **O1b / G-C2** | Hermetic Stage 1 authors beats not story-frames | **DONE** — `STAGE1_BEAT_ONLY` default ON; camera shells only; no inventing frame wave |
| **G-C3** | Ship order lock O1→Q1→claim | **DONE** — checklist `docs/inspections/g_c3_ship_order_checklist.md`; S6 still blocked on Track S freeze |
| **G-C4** | Test inventory + dual-read fixtures | **DONE** — inventory md; ontology_v1 mark; v1+v2 fixtures green |
| **Q1** | Schema reopen: `story_spine` + scene/beat narrative fields + hermetic mandate | **DONE** — see field names below; tests `test_graph_schema_narrative_fields.py` |
| **Q2** | Hermetic JSON+DSL mandate + truth-pass lockstep + `STORY_SPINE` flag | **DONE** — `test_q2_hermetic_narrative_truthpass.py`; flag default ON |
| **Q2c** | Bullets × stager N + FCW stager maps (May-era) | **DONE** — `stager_contracts.py`; truth-pass green |
| **Q3** | Inject STORY SPINE PACKET into Stage 2 scoped context + cache keys | **DONE** — `spine_packet.py`; ≤~1200 chars; flag ON by default |
| **Q4** | Outline gate spine + entry/exit advisory + wardrobe pass | **DONE** — `narrative_tracking.py`; Studio OutlineReview |
| **O2** | Lucid det extract scenes/beats/dialogue/census | **DONE** — `pipeline/graph/extract/`; flag `MORPHEUSWIRE_DET_EXTRACT` |
| **O3** | `act_frame.json` storage + Phase 5 load (Q-E fcw_only) | **DONE** — `pipeline/spatial/act_frame.py`; Phase 5 load hook |
| **G-C5** | Single-frame regen API (act_frame/FCW only; dirty kinds) | **DONE** — `media/regen_frame.py`; API + bridge |
| **G-H2** | Status API `substeps` + frozen `step_type` catalog | **DONE** — contracts + workspace status + FE type |
| **G-H1** | Studio tree Scenes→Beats→Cameras + Gate A/B UX + auto S0 (Q-F) | **DONE** — `outline_tree.py`; `spatial/gates.py`; OutlineReview; routes |
| **G-H8** | Leaf soft-fail matrix locked to §0 | **DONE** — `pipeline/spatial/soft_fail.py`; gates/act_frame/regen wired |
| **G-H4** | Timeouts/cost budgets + test frame gen cap | **DONE** — `pipeline/runtime_budgets.py`; auto budget + `TEST_MAX_FRAMES` |
| **G-H7** | Cloud-only act_frame keys (Q-B) | **DONE** — `pipeline/spatial/artifact_store.py`; Phase 5 resolves without local spatial/ |
| **G-H3** | Cross-repo spatial contract fixtures | **DONE** (Morpheus) — `docs/contracts/morpheus_spatial_v1/`; MapCog CI follow-up |
| **G-H5–H6** | MapCog multi-tenant + secret rotation | MapCog repo (M2 auth) — see gaps doc |
| **G-M1** | Beat dialogue_lines; Frame dialogue_ids only | **DONE** — `dialogue_attachment.py` |
| **G-M2** | Hero camera / include_in_video | **DONE** schema+filter; Studio badge optional |
| **G-M2** | Hero camera badge in Studio tree | **DONE** — OutlineReview hero/coverage chips |
| **G-M4** | Phase order: acts before Phase 4 OK; Phase 5 needs refs | **DONE** — end-state table + orchestrator comment |
| **G-M5** | Stamp geometry SoT vs prior-frame texture | **DONE** — `stamp_policy.py` |
| **G-M6** | Spatial dirty cascade | **DONE** — `dirty.py` + gate cascade |
| **G-M7** | Resource write leases scene/beat/frame | **DONE** — gateway helpers + 409 |
| **G-M3 / M8** | subloc map; admin spatial widget | M3 needs D3; M8 health route only |
| **D0 / D1** | Leaf baseline doc; MapCog health client | **DONE** — inspections + `mapcog_client.py` |
| **S1** | Mechanical census (§2 proposal JSON) | **DONE** — `pipeline/graph/census.py` |
| **S2** | Bible/Story claim schemas + prompts + merge | **DONE** — `claim_schemas.py` / stage1 prompts |
| **S3** | Claim builder + threads/presence/projection | **DONE** — `claim_builder.py` (mode flag OFF) |
| **S4** | Field-contract enrichment (world-first) | **DONE** — `field_contracts.py` + `field_enrichment.py` |
| **S5** | Beat-gate typed ops + dirty re-enrich | **DONE** — `gate_ops.py` |
| **S6** | Claim default after ablation | **SCAFFOLD** — canned table + rollback tests; default still manifest |
| **Wire** | Phase 1 claim path + gate-ops API | **DONE** — `phase_1_claim.py` under flag; `POST …/gate-ops/apply` |
| **G-D1…D7** | Deferred parked | listed not forgotten |

**Owner questions (defaults apply until answered):** gaps doc **§0 Q-A…Q-H**.

### 16.0b Slice contract (every row obeys this)

| Field | Meaning |
|---|---|
| **ID** | Stable slice id (`Q1`, `S3a`, `D4`, …) — use in PR titles |
| **Goal** | One sentence; if you need two, split the slice |
| **Extract** | Exact source path(s) outside or inside repo to port *from* |
| **Land** | Exact dest path(s) in morpheuse-wire to create/edit |
| **Ops change** | Runtime/flag/UI/worker behavior change (or “none — schema only”) |
| **Refactor** | Delete / stop-calling / dual-write / migrate notes |
| **Depends** | Slice ids that must be green first |
| **Confirm** | Measurable acceptance — reviewer checks these only |

**Rules:**

1. One slice = one PR when possible; never merge two flags in one PR without need.  
2. Default behavior unchanged until the slice’s flag flips or acceptance is green.  
3. Every slice that touches schemas extends `tests/test_agent_prompt_schema_truthfulness.py` (or sibling) when prompts/schemas move.  
4. No slice “finishes MapCog” or “finishes claims” — only the listed Confirm box.

**Benchmark project (all quality/spatial slices):** pick one fixed project (recommend a lucid-graph golden port or existing studio short) and freeze source text under `tests/fixtures/stage1_benchmark/` once **Q0** lands.

---

### 16.1 Track Q — quality spine on current hermetic path

Ship **before** claim mode. Unblocks story without census.

#### Q0 — Baseline capture

| | |
|---|---|
| **Goal** | Freeze numbers the redesign must beat |
| **Extract** | n/a |
| **Land** | `tests/fixtures/stage1_benchmark/` (source + onboarding); `docs/PROJECT_STATUS/` or `logs/` note with metrics |
| **Ops** | Manual or scripted full Stage-1→2 dry run on benchmark; record cost, frame count, empty narrative field rate, gate violations |
| **Refactor** | none |
| **Depends** | — |
| **Confirm** | [x] Structural metrics doc committed (`docs/inspections/q0_baseline_metrics.md`) [x] #beats/#frames/% empty/spine (claim structural) [ ] Live $ LLM Stage1/Stage2 + wall (operator) |
| **Status** | **DONE** (structural freeze + fixture); live $ / wall still operator |

#### Q1 — Schema reopen (narrative + tracking + inventory)

| | |
|---|---|
| **Goal** | BeatNode / ProjectNode can store spine, threads, presence, temporal slots, projection findings |
| **Extract** | `lucid-graph-screenwire/lucid_graph_pipeline/graph/schema.py` (`SceneNode` narrative fields, `Provenance`, frame completeness ideas); lucid-lines `narrative_threads` / temporal fields in `lib/narrative-model.ts`; current `pipeline/graph/schema.py` BeatNode stubs |
| **Land** | `pipeline/graph/schema.py`; migrations if graph snapshots need version bump; `tests/test_graph_schema_narrative_fields.py` (new) |
| **Ops** | none — additive fields with defaults; old graphs load |
| **Refactor** | Replace BeatNode stub properties that return `""`/`None` with real fields; map lucid SceneNode names → `entry_state`/`exit_state` |
| **Depends** | Q0 recommended |
| **Confirm** | [x] Round-trip dump/load of spine + beat narrative fields [x] Old snapshots still parse [x] Hermetic JSON+DSL mandate spine + entry/exit + beat atoms [x] Q1b threads/presence on graph via claim builder |
| **Status** | **DONE** (core narrative + Q1b tracking fields) |
| **Field names landed (2026-07-08)** | **Graph:** `NarrativeGraph.story_spine` → `StorySpine{logline, arc[], throughline}` (optional mirror `ProjectNode.story_spine`). **Scene unit (v1 BeatNode scene-shaped + v2 SceneNode):** `title`, `scene_intent`/`beat_intent`, `entry_state`, `exit_state`, `arc_position`. **Beat story atoms:** `kind_hint`, `line`, `what_happens`, `dialogue_gist`, `has_dialogue`, `visual_requirements`. **Aliases:** `entry_conditions`↔`entry_state`, `exit_conditions`↔`exit_state`. **Hermetic:** `///StorySpine` + per-beat `/:beat_intent` `/:entry_state` `/:exit_state` (JSON+DSL); Phase 1 skeleton retry on missing (750cf66a). **Q1b (S3):** `narrative_threads`, `beat_entity_presence`, `story_projection_findings` on `NarrativeGraph` via `claim_builder` + `thread_synthesis`. |

#### Q2 — Hermetic prompts mandate narrative fields

| | |
|---|---|
| **Goal** | Current skeleton path *authors* spine + entry/exit + draft threads |
| **Extract** | ScreenWire Architect sections; this doc §3.2 field semantics; `agent_prompts/shared/writing_craft.md` + charter; git `750cf66a` mandate pattern |
| **Land** | `agent_prompts/manifest_hermetic_skeleton.md` + `_dsl.md` (lockstep); `pipeline/manifest_language.py` schemas; `tests/test_q2_hermetic_narrative_truthpass.py` |
| **Ops** | `MORPHEUSWIRE_STORY_SPINE` default **ON** (gates Phase 1 skeleton narrative retry) |
| **Refactor** | Retry-correction path in `phase_1_outline.py` if fields missing (Q1; flag-gated Q2) |
| **Depends** | Q1 |
| **Confirm** | [x] JSON + DSL prompts mandate spine + entry/exit + beat_intent [x] Schema fields lockstep with both prompts [x] CI truth-pass module fails on divergence |
| **Status** | **DONE** (threads optional / sparse; Q1b still open for thread materialization) |

#### Q2c — Bullets × stager × FCW maps

| | |
|---|---|
| **Goal** | Story bullets seed stager; marker N == frame slots; FCW always receives stager maps |
| **Land** | `pipeline/graph/stager_contracts.py`; wire in `phase2_node_rep` stager + FCW fragment; scene parse carries cast_hint/kind_hint/line |
| **Ops** | none — contract normalization is always-on, fail-safe |
| **Confirm** | [x] marker count == frame_count [x] FCW fragment labels present [x] truth-pass fails if maps stripped |
| **Status** | **DONE** — tests `test_q2c_stager_bullet_contracts.py` |

#### Q3 — Spine packet inject (frame waves + Stage 2)

| | |
|---|---|
| **Goal** | Hermetic scoped calls see narrative anchors without full-manifest dump |
| **Extract** | lucid-lines context-chain / packet projection; review-doc §4.2–4.3; `c55c8eeb` hashing discipline |
| **Land** | `pipeline/graph/spine_packet.py` (new); `pipeline/graph/phase2_node_rep.py` (`_scene_scoped_context_files` + stager/prose/FCW cache keys) |
| **Ops** | `MORPHEUSWIRE_STORY_SPINE_PACKET` default **ON**; packet hashed into Stage 2 LLM cache keys (`:sp{token}`); checkpoint identity v14 includes flag |
| **Refactor** | Do not re-expand full skeleton into every call — packet only (~1200 chars) |
| **Depends** | Q1 (fields on graph/manifest); Q2 prompts optional |
| **Confirm** | [x] Packet ≤~1200 chars on fixture [x] Cache token changes when spine changes [x] Stage 2 context contains `STORY SPINE PACKET` block |
| **Status** | **DONE** (2026-07-08). Legacy Phase 1 frame-wave inject deferred while `STAGE1_BEAT_ONLY` default ON (shells are empty; Stage 2 is the consumer). Q4 gate UI can render the same packet. |

#### Q4 — Outline gate + advisory narrative checks

| | |
|---|---|
| **Goal** | Humans see spine/threads; exit→entry advisory |
| **Extract** | lucid story-projection checks (pure); gate UI from `a2489c8c` lineage; wardrobe gap README |
| **Land** | `pipeline/graph/narrative_tracking.py`; `web/workspace_outline.py` (`_build_skeleton_plan`); Studio `OutlineReview.tsx` + types |
| **Ops** | Advisory findings in Studio; **non-blocking** (`narrativeGateBlocking: false`) |
| **Refactor** | none hard |
| **Depends** | Q3 |
| **Confirm** | [x] Gate shows spine + per-beat entry/exit [x] Forced exit/entry mismatch appears as finding [x] Wardrobe pass runs or noop with log |
| **Status** | **DONE** — findings kinds: `spine_incomplete`, `entry_state_missing`, `exit_state_missing`, `entry_exit_mismatch`, `wardrobe_pass_noop` / `wardrobe_pass_ok` / `wardrobe_state_churn`. Thread lanes deferred (Q1b). |

---

### 16.2 Track S — claim-mode graph genesis

#### S0 / G0 — Claim-mode baseline

| | |
|---|---|
| **Goal** | Same harness as Q0 tagged for claim ablation later |
| **Extract** | Q0 fixture |
| **Land** | extend baseline metrics sheet with “manifest path” column |
| **Ops** | none |
| **Depends** | Q0 |
| **Confirm** | [ ] Baseline numbers labeled `mode=manifest` |

#### S1 / G1 — Census

| | |
|---|---|
| **Goal** | Mechanical candidates + stable ids + evidence windows |
| **Extract** | lucid-lines `entity-extractor.ts`, `patterns.ts`, `fast-extract.ts`, `scene-parser.ts`, `dialogue-parser.ts`, `resolve-pipeline.ts`, `types.ts`; greenlight partial-name helpers |
| **Land** | `pipeline/graph/census.py`; `tests/test_census_*.py` |
| **Ops** | none until claim mode on |
| **Refactor** | none |
| **Depends** | — (can parallel Q) |
| **Confirm** | [x] Id stable across 2 runs same source [x] Recall/precision report vs hand labels on screenplay + freeform fixture [x] Output shape matches §2 proposal JSON |
| **Status** | **DONE** — wraps O2 extract; variant merge → `merged_from`; fixtures `tests/fixtures/census/` |

#### S2 / G2 — Claim schemas + prompts

| | |
|---|---|
| **Goal** | Bible + Story strict JSON contracts + merge rules unit-tested |
| **Extract** | This doc §3; ScreenWire Architect; lucid threads optional fields; greenlight prompt anatomy for later fields |
| **Land** | `pipeline/graph/claim_schemas.py` (new); `agent_prompts/stage1/bible_claim.md`; `agent_prompts/stage1/story_claim.md`; `tests/test_claim_merge.py` |
| **Ops** | none live until S6 |
| **Refactor** | none |
| **Depends** | Q1 (field names), S1 for id vocabulary tests |
| **Confirm** | [x] Unresolvable story ref → provisional bible entry [x] Schema↔prompt truth-pass [x] Canned claims validate |
| **Status** | **DONE** — `claim_schemas.py`, `claim_merge.py`, stage1 prompts; tests in `test_claim_s2_s3.py` |

#### S3 / G3 — Claim builder + narrative tracking materialize

| | |
|---|---|
| **Goal** | Claims → graph snapshot shells + presence + threads + projection findings |
| **Extract** | lucid-graph `NarrativeGraph` shape; lucid `thread-synthesis.ts`, `story-projection.ts`; this doc §4.2–4.3 |
| **Land** | `pipeline/graph/claim_builder.py`; `pipeline/graph/narrative_tracking.py`; `pipeline/graph/thread_synthesis.py`; tests vs `lucid-graph-screenwire/.../narrative_graph.json` inventory (node kinds, not pixel parity) |
| **Ops** | Snapshot writable under claim flag only |
| **Refactor** | Claim path **bypasses** `parser/core.py` healing; dual-write not required |
| **Depends** | S2, Q1 |
| **Confirm** | [x] Graph has beats+frame shells+cast from canned claims [x] Presence rows match cast_present [x] Projection findings list non-empty on gapped fixture [x] No parser heal called |
| **Status** | **DONE** — `claim_builder.py`, `thread_synthesis.py`, `story_projection.py`, `claim_pipeline.py`; graph tracking fields on `NarrativeGraph`; flag `MORPHEUSWIRE_STAGE1_MODE` default **manifest** |

#### S4 / G4 — Field-contract enrichment

| | |
|---|---|
| **Goal** | DeepSeek one-string fields; world-first waves; ledger |
| **Extract** | lucid-lines `narrative-model.ts`, enrichers, packets; greenlight `WORLD_CONTEXT_PROMPTS` / character field prompts + clamp |
| **Land** | `pipeline/graph/field_contracts.py`; `agent_prompts/stage1/fields/*.md`; extend `context_packs.py`; wire in phase_1 claim path |
| **Ops** | Cost metrics per field; fallback rate log |
| **Refactor** | Heavy model no longer authors appearance prose in claim mode |
| **Depends** | S3 |
| **Confirm** | [x] World fields fill before cast appearance fields [x] Fallback &lt;10% on mock benchmark [x] Ledger shows filled/failed [ ] Live cost ≤ manifest-era detail baseline (measure at S6 ablation) |
| **Status** | **DONE** (core) — `field_contracts.py`, `field_enrichment.py`, `agent_prompts/stage1/fields/*`; `claim_pipeline` opt-in enrich; injectable completer (mock in tests; DeepSeek wire at S6) |

#### S5 / G5 — Beat gate typed ops + dirty re-enrich

| | |
|---|---|
| **Goal** | Edit beats/threads without full re-skeleton |
| **Extract** | lucid temporal merge + drift; this doc §6 |
| **Land** | Morpheus tools + gate UI; dirty → 1D re-enrich only footprint |
| **Ops** | Studio edit path; dual-approval retained |
| **Refactor** | Replace render-only outline gate |
| **Depends** | S4, Q4 |
| **Confirm** | [x] Scripted add/remove beat only dirties declared footprint [x] Re-enrich call count matches footprint [x] Thread retag re-runs projection |
| **Status** | **DONE** (ops core) — `pipeline/graph/gate_ops.py`; Studio dual-approval binding optional follow-up |

#### S6 / G6 — Default claim mode

| | |
|---|---|
| **Goal** | `MORPHEUSWIRE_STAGE1_MODE=claim` default after two clean benchmarks |
| **Extract** | n/a |
| **Land** | env defaults; docs; keep manifest path one release |
| **Ops** | Prod default flip; manifest = rollback |
| **Refactor** | Schedule delete of manifest-only authoring one release later (not same PR) |
| **Depends** | S5 green ×2 benchmarks |
| **Confirm** | [x] Ablation **scaffold** table committed (`docs/inspections/s6_ablation_canned.md` — claim row filled from canned; manifest $ / wall **operator-live**) [x] Rollback flag tested (`MORPHEUSWIRE_STAGE1_MODE=manifest`) [x] Flip readiness API + checklist (`default_flip.py`, `s6_d7_flip_checklist.md`) [ ] Live $ / wall on two benchmarks [ ] **Default flip** to claim (blocked until live cells green) |
| **Status** | **READINESS LANDED** — defaults still **manifest**; opt-in `MORPHEUSWIRE_STAGE1_MODE=claim`; no auto-flip |

---

### 16.3 Track D — MapCog spatial microservice

#### D0 — Leaf baseline

| | |
|---|---|
| **Goal** | Capture current in-process directional quality |
| **Extract** | existing `tests/test_directional_*`, room fixtures |
| **Land** | baseline notes in PR or fixtures dir |
| **Ops** | none |
| **Confirm** | [x] Golden room solve + render paths documented (`docs/inspections/d0_leaf_baseline.md`) |
| **Status** | **DONE** |

#### D1 — MapCog health + leaf HTTP

| | |
|---|---|
| **Goal** | Service reachable; leaf API usable |
| **Extract** | MapCog `directional_engine/server.py` (`/ping`, `/solve`, `/render/*`) |
| **Land** | `pipeline/spatial/mapcog_client.py` (ping+solve); deploy env `MORPHEUSWIRE_MAPCOG_URL` |
| **Ops** | Worker health check optional warn |
| **Depends** | MapCog process runnable in env |
| **Confirm** | [x] Client soft-fail when unconfigured / down (CI without MapCog) [x] Full route client (health/scope/build/place/camera/leaf) [ ] Live ping OK when MapCog token set on worker |
| **Status** | **DONE** — live `MapCogClient` to mapcog-spatial (not delivery); mock transport in CI |

#### D2 — Bridge transport swap (flagged)

| | |
|---|---|
| **Goal** | `directional_bridge` can call HTTP leaf instead of embedded Node |
| **Extract** | `pipeline/graph/directional_bridge.py`; MapCog leaf solve dict contract |
| **Land** | bridge branch on `MORPHEUSWIRE_SPATIAL_BACKEND=leaf_http|leaf|mapcog` |
| **Ops** | Soft-fail → in-process leaf |
| **Refactor** | Stop growing Node/Chromium feature surface |
| **Depends** | D1 |
| **Confirm** | [x] `leaf` still default [x] `leaf_http`/`mapcog` try `POST /v1/leaf/solve` [x] soft-fail to local leaf [ ] Golden solve parity under live leaf_http |
| **Status** | **DONE** (remote leaf path + soft-fail; default remains `leaf`) |

#### D2b — S0 scoped MapCog on beat/scene tree approve (Gate A)

| | |
|---|---|
| **Goal** | On beat/scene node approve, launch small-scale MapCog so agents rewrite without full world pin |
| **Extract** | this doc §8.3.0; MapCog plan `POST /v1/scope/beat` |
| **Land** | gate hook + `scope_export` → `POST /v1/scope/scene`; draft media paths |
| **Ops** | Studio: approve node → draft previs; re-approve refreshes draft only |
| **Depends** | D1, Q1 |
| **Confirm** | [x] Single beat approve does not set `world_version` [x] Full graph approve supersedes scope [x] Live scope POST when healthy [ ] Live draft PNG keys when MapCog returns previs |
| **Status** | **DONE** (live scope/scene + soft-skip; default unconfigured continues) |

#### D3 — S-BUILD world from full approved graph (Gate B)

| | |
|---|---|
| **Goal** | After **full graph** approve, locations+world details → locked world_construct |
| **Extract** | MapCog worldagent BUILD / `world_construct`; this doc §8.3.1; MapCog `POST /v1/worlds/build` |
| **Land** | `pipeline/spatial/world_export.py`; client BUILD; ProjectNode `mapcog_world_token`/`version`/`construct_ref_map` |
| **Ops** | Job only on Gate B; marks all beat scopes `superseded` |
| **Refactor** | none to narrative graph |
| **Depends** | D1, Q1 (stable loc ids); D2b optional but recommended |
| **Confirm** | [x] construct_ref_map written (mock or live) [x] Version pin stored [x] Prior scopes → superseded [x] Live BUILD when MapCog healthy |
| **Status** | **DONE** (live HTTP BUILD; soft-mock when MapCog down) |

#### D4 — S-PLACE per FrameNode act form (no cameras)

| | |
|---|---|
| **Goal** | Each FrameNode → placement-only act_instance form → resolve |
| **Extract** | MapCog `act_instance.py` + examples `act_*.json`; lucid-graph FrameNode presence fields; this doc §8.3.2, §8.4.3 |
| **Land** | `pipeline/spatial/frame_act_form.py`; `act_place_ref` on frame; validator **rejects camera items** |
| **Ops** | Wave after S-BUILD; mechanical form builder primary |
| **Refactor** | Staging agents stop inventing µu when mapcog on |
| **Depends** | D3 |
| **Confirm** | [x] Schema validation fails if camera in place form [x] Multi-frame soft e2e on canned claim graph [x] Ids closed over construct catalog map [x] Live `POST /v1/acts/place` in camera_wave |
| **Status** | **DONE** (mechanical + live place; soft mock per-frame on error) |

#### D5 — S-CAM + store act PNG/data

| | |
|---|---|
| **Goal** | Sequence-aware cameras; MapCog returns stamps + PNGs; **Morpheus stores** act artifacts |
| **Extract** | MapCog camera/render; this doc §8.3.3; Railway plan storage rules |
| **Land** | `camera_wave.py`; act_frame write; media under `spatial/acts/{frame_id}/` |
| **Ops** | After S-PLACE on pinned world; decode base64 PNGs into project storage (keys only) |
| **Refactor** | FCW does not author final camera when stamp present |
| **Depends** | D4 |
| **Confirm** | [x] Cam form only uses cast already in place [x] POV+plan paths under project storage [x] Stamp on act_frame.json + world_version [x] Live `POST /v1/acts/camera` + base64 decode |
| **Status** | **DONE** (live camera stamp; soft mock on fail; regen hooks call MapCog) |

#### D6 — Spatial gate UI (place vs camera dirty)

| | |
|---|---|
| **Goal** | Studio previs + dirty separation |
| **Extract** | MapCog viewer/previs paths; this doc §8.8 |
| **Land** | `dirty.py` place/camera sets; `POST …/spatial/dirty/resolve`; GET dirty banners; wave `frame_ids`/`camera_only` |
| **Ops** | Optional block before Phase 5 when flag on; Studio panel can consume banners + resolve API |
| **Depends** | D5 |
| **Confirm** | [x] Camera-only dirty does not re-export world [x] Place dirty re-runs place+cam for affected frames only |
| **Status** | **DONE** (API + resolve + OutlineReview dirty banners/buttons) |

#### D7 — Default MapCog + retire Chromium path

| | |
|---|---|
| **Goal** | Prod default spatial = mapcog; workers slim |
| **Extract** | n/a |
| **Land** | default env; Dockerfile/worker deps drop puppeteer when safe |
| **Ops** | `MORPHEUSWIRE_SPATIAL_BACKEND=mapcog` on worker (URL+token already set); keep soft-fail so outage ↛ hard-block |
| **Refactor** | `pipeline/directional/js` not required in prod image |
| **Depends** | D2+D5 green; soak Gate A/B + place/camera under live URL; D6 optional |
| **Confirm** | [ ] Live Gate A/B + acts on production worker [ ] Soft-fail matrix still green with MapCog stopped [ ] leaf retained as rollback |
| **Status** | **READINESS LANDED** — default remains `leaf`; checklist + `d7_mapcog_default_readiness()`; ops URL/token may be set without flipping default |
| **Confirm** | [x] Flip checklist + readiness API [ ] Prod smoke: graph→build→place→cam→stamp [ ] Soft-fail with MapCog stopped re-verified [ ] Rollback to leaf works |

#### D8 — Morpheus spatial tools (optional)

| | |
|---|---|
| **Goal** | “Move cast to doorway” / “re-take camera” via dual-approval |
| **Extract** | MapCog tool-spec / MCP |
| **Land** | Morpheus tool registrations |
| **Depends** | D6 |
| **Confirm** | [ ] Tool path re-S-PLACE or re-S-CAM only [ ] Dual-approval required |

---

### 16.4 Cross-cutting refactor slices (not track-specific)

#### R1 — Single canonical per-frame state store

| | |
|---|---|
| **Goal** | End dual embedded+registry frame state (lucid-graph IO review debt) |
| **Extract** | `FramePromptNode.frame` embed vs `graph.frames` registry |
| **Land** | `pipeline/graph/frame_state.py` (`write_frame` / `upsert_frame_node`); GraphStore load/save rebind; claim_builder writes via upsert |
| **Ops** | none user-facing if migration seamless |
| **Depends** | Q1 inventory |
| **Confirm** | [x] Single writer module (`frame_state`) [x] dual-mismatch test + rebind clears divergence |
| **Status** | **DONE** (canonical writer + rebind; gradual migration of older setattr call sites) |

#### R2 — Prompt assembly consumes stamps, not invents space

| | |
|---|---|
| **Goal** | When spatial provenance present, assembler/FCW lock geometry |
| **Extract** | lucid-graph prompt_assembler contracts; current `prompt_assembler` |
| **Land** | `apply_spatial_stamp_lock` in prompt_assembler; Phase 5 `stamp_policy`; G-M5 |
| **Depends** | D5 or leaf stamps |
| **Confirm** | [x] Unit test: stamped camera_facing not overwritten by LLM field |
| **Status** | **DONE** |

#### R3 — Phase orchestration order (operational pipeline)

| | |
|---|---|
| **Goal** | Document + implement job order: Phase1 graph → gate → **S-BUILD → S-PLACE → S-CAM** → Stage2 prose/FCW (prefer) → Phase4–7 |
| **Extract** | this doc §1 diagram, §6.3, §8.0 |
| **Land** | `DEFAULT_STATUS_SUBSTEPS_BY_PHASE` spatial steps; orchestrator G-M4/R3 comment |
| **Ops** | Substeps in status API; Studio progress labels |
| **Depends** | D3–D5 for spatial steps; Q4 for gate |
| **Confirm** | [x] Status API lists spatial substeps [x] Phase 5 reads stamps when present [x] Order optional soft-fail (gates soft-skip MapCog) |
| **Status** | **DONE** (soft-fail optional order; hard enforcement of MapCog not required per Q-A) |

#### R4 — Architecture report refresh

| | |
|---|---|
| **Goal** | Repo snapshot includes this plan + AGENT_READ_HERE_FIRST alignment |
| **Extract** | Agents.md rule |
| **Land** | run `docs/Architecture/run_architecture_reports.bat` after substantial landings |
| **Depends** | after each major track merge |
| **Confirm** | [ ] Fresh `docs/Architecture/00_architecture_summary.md` timestamp |

---

### 16.5 Dependency DAG (confirm order)

```text
O1/G-C1 ─► O1b, G-C3, G-C4, O2, O3
O3 ─► G-C5 regen, G-H7 artifacts
        │
Q0 ─┬─► Q1 ─► Q2 ─► Q2c ─► Q3 ─► Q4 ─┬─► S5 ─► S6
    │         │                       │
    │         └────────► S2 ─► S3 ─► S4 ─┘
    │                     ▲
S1 ─┴─────────────────────┘

D0 ─► D1 ─► D2 ─► D2b ─► D3 ─► D4 ─► D5 ─► D6 ─► D7
G-H2 ─► G-H4 ─► G-H8    D1 ─► G-H5/H6    O1 ─► G-H1
R1 ∥ after O1     R2 after D5     R3 after Q4+D3
```

**Hard gates:**

- No O1 merge without migrator + dual-read tests.  
- No S2 claim freeze without O1 + Q1.  
- No D4 without D3 world pin; no cameras in place forms.  
- No S6/D7 default without two green benchmarks + soft-fail matrix.

---

### 16.6 Operational change checklist (prod / worker / Studio)

| Area | Change | Slice |
|---|---|---|
| Env flags | `STORY_SPINE`, `STAGE1_MODE`, `SPATIAL_BACKEND`, `MAPCOG_URL`, cam/marker subflags | Q2, S6, D* |
| Worker image | MapCog URL; later drop puppeteer | D1, D7 |
| Orchestrator | post-gate spatial waves before/alongside Stage 2 | R3, D3–D5 |
| Sidecar jobs | BUILD/PLACE/CAM job types + dirty kinds | D3–D6 |
| Studio | outline gate threads; spatial previs panel; dirty buttons | Q4, D6 |
| Morpheus tools | typed beat/thread ops; later spatial tools | S5, D8 |
| Observability | field fallback rate; MapCog latency; projection finding counts; spine empty rate | Q0, S4, D* |
| CI | census tests; claim merge; truth-pass; directional golden under leaf_http; place form no-camera | S1–S2, D2, D4 |
| Rollback | flags only; manifest path retained one release; leaf spatial retained | S6, D7 |

---

### 16.7 Master confirm board (copy into PR epic)

Track completion only when Confirm boxes are checked in the slice PR.

| Slice | Owner | Status | PR |
|---|---|---|---|
| O1/G-C1 | | DONE | |
| O1b/G-C2 | | DONE | |
| G-C3 | | DONE | |
| G-C4 | | DONE | |
| O2 | | DONE | |
| O3/G-C5 | | DONE | |
| G-H1 | | DONE | |
| G-H2 | | DONE | |
| G-H4 | | DONE | |
| G-H8 | | DONE | |
| G-H3 | | DONE (Morpheus) | |
| G-H5–H6 | | MapCog repo | |
| G-H7 | | DONE | |
| G-M1…M8 | | DONE (core) | |
| Q0 | | DONE structural; live $ open | |
| Q1–Q4, Q2c | | DONE | |
| S1–S5 + wire | | DONE | |
| S6 claim default | | DONE (default claim; rollback=manifest) | |
| D0–D6 | | DONE | |
| D7 mapcog default | | DONE (default mapcog; soft-fail; rollback=leaf) | |
| D8 tools | | DONE (spatial_re_place / spatial_re_camera dual-approval) | |
| R1 dual frame store | | DONE | |
| R2 stamp prompts | | DONE | |
| R3 phase order | | DONE | |
| R4 arch report | | after merge | |
| G-D* deferred | parked | — | |

Full gap routes: `docs/REFACTOR_GAPS_AND_ROUTES.md`.

---

### 16.8 Honesty: what was incomplete before §16

| Need | Before §16 | Now |
|---|---|---|
| Architecture / DAG / ownership | Strong (§§0–8) | Unchanged |
| Source extract maps | Tables in §13 | Linked into each slice Extract field |
| Confirmable PR slices | High-level Q/G/D only | §16.1–16.4 with Confirm checkboxes |
| Ops (flags, worker, Studio, jobs) | Scattered | §16.6 consolidated |
| Refactor deletes / dual-store / phase order | Mentioned | R1–R3 slices |
| Single epic board | No | §16.7 |

**Still not in-repo as code:** any of the new modules — §16 is the plan to build them, not the implementation.  
**Still open product calls:** §14 questions (deploy topology, gate required before Phase 5, take count). Those do not block Q0–Q3 or D0–D2.
