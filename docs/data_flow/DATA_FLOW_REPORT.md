# Pipeline Data-Flow Evaluation

**A data-analyst pass over what the Morpheus Wire generation pipeline builds,
which fields are created, and a map of everything that lands.**

- Method: a mechanical recording of a local pipeline run — a deterministic core,
  the directional geometry engine (§7), and a real live API tail (§8)
- Recorder: [`scripts/pipeline_data_flow_probe.py`](../../scripts/pipeline_data_flow_probe.py)
  (`--directional`, `--live`)
- Mechanical companion (generated, regenerable): [`MECHANICAL_RECORDING.md`](./MECHANICAL_RECORDING.md)
- Snapshot: **2026-06-10** — core + directional layers re-recorded against `dev`
  after the pipeline-audit merge (PR #176) and the floorplan stable layer
  (PR #169); the live tail (§8) is the 2026-05-31 recording (paid calls, not
  re-run). Status of the §11 findings on current dev: see the
  [dated addendum](#addendum--2026-06-10-re-recording-against-dev).
- Evidence: [`landing_manifest.json`](./landing_manifest.json) ·
  [`field_inventory.csv`](./field_inventory.csv) ·
  [`schema_surface.json`](./schema_surface.json) · [`sample_run/`](./sample_run/) ·
  [`directional_recording.json`](./directional_recording.json) ·
  [`directional_sample/`](./directional_sample/) ·
  [`live_recording.json`](./live_recording.json)

---

## 1. TL;DR

A single representative run of the pipeline's **API-free core**
(`build graph → save → materialize → assemble prompts`) lands **19 files**
carrying **950 leaf field paths** in **~59 KB** — before a single image or
video byte is generated. Those 19 files are the entire contract the
generation tail (reference images, frames, video) consumes.

Underneath them sits a declared schema of **497 fields** across **33 node
models**. Of those, **400 are active and 97 (19.5%) are deprecated** — kept
import-compatible but excluded from fresh graph JSON. One model, `CastVoice`,
is **100% deprecated** (0 of 9 fields active).

The headline data-flow shape is a **funnel then a fan-out**: one
`NarrativeGraph` blob (428 field paths) is the single source of truth; it is
flattened into 6 node-export files and then **fanned out into per-entity and
per-frame prompt packets** — the video prompt alone explodes a frame into
**85–102 fields** of derived motion, dialogue-timing, and duration metadata.

Two layers beyond the static map make this concrete rather than paper-only. The
**directional engine** (§7) deterministically solves `camera_facing` — it swaps
`north → west → east` across a master and two over-the-shoulder shots and
projects per-entity blocking, emitting 21 continuity contacts that are **100%
`source=engine`** (zero silent LLM/fallback drift). The **live API tail** (§8)
runs the real generation chain — grok LLM + xAI image — and exposes a field the
schema map can't: `rep_video_prompt` is born **empty** at assembly and authored
by a Phase-6 **grok-vision** pass that *looks at the rendered frame*.

The recording also surfaced **two concrete data-quality findings** (§11):
authored cast appearance silently collapsing to `"lean"` because it was
written into deprecated fields, and the per-field provenance instrument
shipping empty in the core (deterministic-assembly) run. The 2026-06-10
re-recording (see addendum) shows the audit merge fixed the excluded
*presence* fields on `FrameCastVisible`, while the cast-identity collapse
and the empty `FieldProvenance` map still reproduce.

---

## 2. How this was recorded

This is a **mechanical recording**, not a hand-written survey. The recorder
drives the exact chain the live pipeline smoke test runs *before* it makes any
generation calls, then walks the project tree and inventories every field that
landed:

```
build_live_smoke_graph(dir)      # canonical seed fixture (tests/test_pipeline_smoke_e2e.py)
        │
        ▼
GraphStore(dir).save(graph)      # → graph/narrative_graph.json   (source of truth)
        │
        ▼
materialize_all(graph, dir)      # → cast/ locations/ props/ dialogue.json,
        │                        #   project_manifest.json, visual_analysis.json
        ▼
assemble_all_prompts(graph, dir) # → frames/prompts/  video/prompts/
                                 #   cast/prompts/  locations/prompts/  props/prompts/
```

The default core makes **no network calls** — it maps the **data** the pipeline
produces, which is fully determined before any media generates. The seed is the
maintained `build_live_smoke_graph` fixture (a 2-frame rooftop scene: 1 cast,
1 location, 1 prop, 1 dialogue line), so the recording reflects a real pipeline
input rather than an ad-hoc graph.

The recorder has **three layers**, each adding a slice of "everything that
lands":

| Layer | Flag | What it adds | Cost |
|---|---|---|---|
| **Mechanical core** | (default) | graph → exports → prompt packets; full field inventory + schema surface | none (no network) |
| **Directional engine** | `--directional` | the deterministic geometry solve (`camera_facing` + blocking), continuity contacts, blocking renders (§7) | Node.js, local only |
| **Live API tail** | `--live` | real xAI image generation + real grok LLM actions on the recorded prompts (§8) | paid xAI/Replicate |

```bash
python3 scripts/pipeline_data_flow_probe.py                       # core only
python3 scripts/pipeline_data_flow_probe.py --directional         # + engine solve
python3 scripts/pipeline_data_flow_probe.py --directional --live  # + real generation
```

> The directional layer is deterministic and free (Node + cairosvg); the live
> layer makes paid calls and needs `XAI_API_KEY` + `REPLICATE_API_TOKEN`. Some
> recorded values are volatile per run (timestamps, byte sizes, latencies, the
> `cast_bible` version stamp); the field *shape* is stable. This report's
> numbers are from the run dated in `MECHANICAL_RECORDING.md`.

---

## 3. The pipeline at a glance

The generation pipeline is **8 phases** (`pipeline/phases/phase_0…7`). The
recorder exercises the data-producing heart of phases 1–3 and the prompt
packets that phases 4–6 consume.

| Phase | Purpose | Entry point | Primary outputs |
|---|---|---|---|
| 0 | Verify scaffold | `phase_0_onboard.run_phase_0` | manifest validation (no writes) |
| 1 | Creative outline | `phase_1_outline.run_phase_1_outline` | `creative_output/outline_skeleton.md`, `manifest.md`, scene packs |
| 2 | Creative writer REP | `phase_2_writer.run_phase_2_writer` | enriched cast/location/prop/dialogue nodes |
| 3 | **Graph build + materialize** | `phase_3_graph.run_phase_3_graph` | **`graph/narrative_graph.json`**, node exports, prompt packets |
| 4 | Reference images | `phase_4_references.run_phase_4_references` | cast/location/prop reference `.png` |
| 5 | Frame generation | `phase_5_frames.run_phase_5_frames` | composed frame `.png` |
| 6 | Video generation | `phase_6_video.run_phase_6_video` | per-frame `.mp4` clips |
| 7 | Export | `phase_7_export.run_phase_7_export` | stitched final `.mp4` |

The key architectural fact for a data analyst: **Phase 3 is the watershed.**
Everything upstream is text (markdown skeletons, LLM-enriched prose);
everything from `graph/narrative_graph.json` onward is **typed, deterministic,
and fanned out from one canonical object**. The phases that cost money (4, 5,
6) read only the JSON packets Phase 3 lands.

---

## 4. The data-flow spine — funnel, then fan-out

```
                 INPUT                    SOURCE OF TRUTH                 EXPORTS                           HANDOFF PACKETS
   source_files/onboarding_config   ──▶   graph/narrative_graph.json ──┬──▶  cast/{id}.json          ──▶   cast/prompts/{id}_composite.json   ─▶ Phase 4
   source_files/pitch.md                  (428 field paths,            │     locations/{id}.json     ──▶   locations/prompts/{id}_location.json ─▶ Phase 4
                                           1 blob = everything)        │     props/{id}.json         ──▶   props/prompts/{id}_prop.json        ─▶ Phase 4
                                                                       │     dialogue.json           ──▶   frames/prompts/{id}_image.json     ─▶ Phase 5
                                                                       │     visual_analysis.json    ──▶   video/prompts/{id}_video.json      ─▶ Phase 6
                                                                       └──▶  project_manifest.json
                                                                             graph/cast_bible/*.json
        2 files / 6 fields                1 file / 428 fields                6 files / 190 fields + 2/66      7 files / 260 fields
              GraphStore.save               materialize_all                          assemble_all_prompts
```

Three movements, each measured directly from the recording:

1. **Funnel (input → graph).** Two onboarding files (6 fields) plus the
   upstream creative phases collapse into **one** `narrative_graph.json` —
   428 distinct leaf paths, every cast/location/prop/beat/frame/dialogue node
   in a single keyed-registry blob. This is the only file the whole pipeline
   treats as authoritative.

2. **Materialize (graph → flat files).** `materialize_all` projects the graph
   into 6 "flat" files (190 field paths) that downstream skills and the web
   studio expect: per-entity profiles, a flat dialogue ledger, the visual
   direction, and the master `project_manifest.json`. This is a **lossy,
   renamed re-projection** (snake_case graph → camelCase manifest), not a
   copy — see §6.

3. **Fan-out (graph → prompt packets).** `assemble_all_prompts` expands the
   graph into 7 prompt files (260 field paths). This is where field count
   *grows*: a frame node becomes a 29-field image packet **and** an 85–102
   field video packet, each stamped with the project style prefix, resolved
   reference paths, and (for video) a full dialogue-timing/duration model.

---

## 5. The landing map — everything that lands

Every file the core wrote, grouped by the role it plays downstream. Field
counts are distinct leaf paths; full inventory in `field_inventory.csv`.

### By layer

| Layer | Files | Fields | Bytes | What it is |
|---|--:|--:|--:|---|
| input | 2 | 6 | 445 | onboarding config + source prose |
| graph | 1 | 428 | 16,564 | the canonical `NarrativeGraph` |
| node_export | 6 | 190 | 11,408 | flat profiles + manifest + dialogue + visual analysis |
| bible | 2 | 66 | 4,020 | versioned cast/location appearance bible |
| reference_prompt | 3 | 15 | 3,148 | cast/location/prop reference prompts → Phase 4 |
| frame_prompt | 2 | 58 | 9,583 | image-generation prompts → Phase 5 |
| video_prompt | 2 | 187 | 13,720 | video-generation prompts → Phase 6 |
| observability | 1 | 0 | 1,140 | default-on continuity contact ledger (JSONL) |
| **Total** | **19** | **950** | **60,028** | |

### Every artifact

| Artifact | Layer | Fields | Producer | Consumed by |
|---|---|--:|---|---|
| `graph/narrative_graph.json` | graph | 428 | `GraphStore.save` | everything |
| `project_manifest.json` | node_export | 78 | `materialize_manifest` | web studio + all phases |
| `cast/cast_nova.json` | node_export | 39 | `materialize_cast_profiles` | reference + frame gen |
| `graph/cast_bible/latest.json` | bible | 33 | `build_cast_bible` | frame prompt snapshots |
| `graph/cast_bible/versions/…json` | bible | 33 | `build_cast_bible` | audit / rollback |
| `dialogue.json` | node_export | 30 | `materialize_dialogue` | video + transcription |
| `locations/loc_rooftop.json` | node_export | 22 | `materialize_location_profiles` | reference + frame gen |
| `props/prop_signal_pager.json` | node_export | 16 | `materialize_prop_profiles` | reference + frame gen |
| `logs/scene_coordinator/visual_analysis.json` | node_export | 5 | `materialize_visual_analysis` | generation priority |
| `logs/continuity_contacts.jsonl` | observability | 0 | `continuity_report.record_contact` | continuity audits (§7) |
| `frames/prompts/f_001_image.json` | frame_prompt | 29 | `assemble_image_prompt` | Phase 5 |
| `frames/prompts/f_002_image.json` | frame_prompt | 29 | `assemble_image_prompt` | Phase 5 |
| `video/prompts/f_001_video.json` | video_prompt | 85 | `assemble_video_prompt` | Phase 6 |
| `video/prompts/f_002_video.json` | video_prompt | 102 | `assemble_video_prompt` | Phase 6 |
| `cast/prompts/cast_nova_composite.json` | reference_prompt | 5 | `assemble_composite_prompt` | Phase 4 |
| `locations/prompts/loc_rooftop_location.json` | reference_prompt | 5 | `assemble_location_prompt` | Phase 4 |
| `props/prompts/prop_signal_pager_prop.json` | reference_prompt | 5 | `assemble_prop_prompt` | Phase 4 |
| `source_files/onboarding_config.json` | input | 6 | seed / onboarding | Phase 0–1 |
| `source_files/pitch.md` | input | 0 | seed / onboarding | Phase 1 |

**Read of the distribution:** 45% of all landed fields live in the single
graph blob (428/950). The next densest surface is the **video prompt** — two
frames produce 187 fields, nearly as many as the entire 6-file node-export
layer (190). Image prompts are comparatively lean (29 each): a still needs
composition and references; a clip needs motion, audio, dialogue performance,
and a duration model.

---

## 6. Field creation & lineage — where fields are born and where they go

Major field groups and the phase that first authors them (verified against
`pipeline/graph/schema.py` docstrings and the phase map):

| Field group | Born in | First written by | Lands as |
|---|---|---|---|
| Cast identity (head/eyes/hair/face/build…) | Phase 1→2 | manifest parser / node-REP | `CastIdentity` → `cast/{id}.json.appearance`, cast bible |
| Cast wardrobe / state | Phase 1→2 | `CastStateVariant` | `cast/{id}.json.stateVariants`, frame prompt |
| Location geometry + directional views | Phase 1→2 | `LocationNode` + `Floorplan` | `locations/{id}.json`, frame prompt position block |
| Prop description / states | Phase 1→2 | `PropNode` | `props/{id}.json`, frame prompt |
| Frame shot / lighting / emotion | Phase 1→3 | `FrameNode` | `frames/prompts/*_image.json`, `video/prompts/*` |
| Dialogue line + performance | Phase 2→3 | `FrameDialogueTurn` | `dialogue.json`, **video prompt only** |
| World / era / style prefix | Phase 1 + onboarding | `WorldContext` / `ProjectNode` | manifest + **every** prompt prefix |
| Video motion / duration model | Phase 3→6 | `assemble_video_prompt` | `video/prompts/*` (derived) |

Three lineage threads traced **mechanically** through the recording (exact
paths in `field_inventory.csv`):

### Thread A — a dialogue line is video-only

```
graph    frames.f_002.dialogue[].text            = "They're early."
  └─ materialize ─▶ dialogue.json: dialogue[].line / dialogue[].rawLine
  └─ materialize ─▶ project_manifest.json: frames[].dialogue[].text
  └─ assemble ───▶ video/prompts/f_002_video.json:
                     dialogue_line, dialogue,
                     video_prompt_node.dialogue_text,
                     video_prompt_node.dialogue_turns[].text,
                     and woven into `prompt`  ('DIALOGUE: - Nova: "They're early."')
  ╳ NOT present in frames/prompts/f_002_image.json
```

The spoken line is deliberately **absent from the image prompt** and present
only in the video packet (verified: the string `They're early` appears 7× in
the video prompt — now including the per-turn `dialogue_turns[].text` — and
0× in the image prompt). Clean separation of concerns — the
still carries composition; the clip carries audio and performance.

### Thread B — one onboarding field fans out to every prompt

```
source_files/onboarding_config.json: mediaStylePrefix  ("clinical midnight thriller…")
  └─▶ graph: project.media_style_prefix
       └─▶ project_manifest.json: mediaStylePrefix
            ├─▶ cast/prompts/cast_nova_composite.json: prompt
            ├─▶ locations/prompts/loc_rooftop_location.json: prompt
            ├─▶ props/prompts/prop_signal_pager_prop.json: prompt
            └─▶ frames/prompts/f_00X_image.json: style_prefix_used  (×2)
```

A single authored field becomes the visual-style stamp on **6 downstream
prompt surfaces** — the clearest 1-to-many in the pipeline, and the reason a
style change at onboarding propagates everywhere without re-touching entities.

### Thread C — cast appearance (a field-mapping gap — see §11.1)

```
graph: cast.cast_nova.identity.build = "lean"   (the ONE populated active field)
  └─ materialize ─▶ cast/cast_nova.json: appearance = "lean", identityPrompt = "lean"
  └─ build_cast_bible ─▶ cast_bible: characters.cast_nova.description = "Nova"
```

The seed *also* authored a full sentence — "lean woman with shoulder-length
auburn hair and a hard watchful stare" — but into `identity.physical_description`,
a **deprecated/excluded** field (§11.1). It never reaches the prompt.

---

## 7. Directional engine output — deterministic geometry, not LLM guessing

The smoke seed carries no `floorplan` or `scene_intent`, so one subsystem stays
silent in the core recording: the **directional engine**. It is the pipeline's
answer to *"where is the camera and who stands where"* — a **deterministic**,
Node-backed geometry solver that turns a location's top-down `floorplan` plus a
frame's `scene_intent` (cast/prop room XY + camera placement) into
`camera_facing` and per-entity screen blocking. No LLM guesses spatial relations.

To record what it lands, the probe's `--directional` mode builds a minimal
floorplan'd scene — a tea house, two cast across a table, three shots (a master
plus two over-the-shoulder reverses) — and drives the real Phase-5 prep path
(`frame_prompt_node_to_handler_prompt` → `apply_frame_geometry` →
`render_frame_blocking`). Output: `directional_recording.json`; contacts +
renders under `directional_sample/`.

**The camera swaps deterministically.** Authoring left `camera_facing` *empty*
on every frame; the engine resolved it, and it flips with the shot — and every
blocking value below is engine-sourced (the authored blocking was empty):

| Frame | shot | camera_facing | Nova | Kenji |
|---|---|:--:|---|---|
| `f_001` | master (cam south→north) | **north** | frame_left_third · profile_right | frame_right_third · profile_left |
| `f_002` | OTS onto Nova (over Kenji) | **west** | frame_center · **forward** | foreground · backward |
| `f_003` | OTS onto Kenji (over Nova) | **east** | foreground · backward | frame_center · **forward** |

The master holds both in profile across the table; each OTS reverse pivots the
cardinal axis 90° and puts the focal subject `forward` (facing camera) with the
shoulder subject `foreground/backward` (occluding). Computed, not authored.

**What the engine lands:**
- **onto the graph** — `frame.camera_facing` + per-cast `position / depth /
  head_facing / body_facing / eye_direction` projected onto `FrameCastVisible`.
- **the cardinal location pointer** — each frame resolves to the tagged cardinal
  reference matching its solved facing (`loc_teahouse_{north,west,east}.png`):
  the camera-view swap that keeps the background consistent with the camera.
- **on disk** — a top-down schematic + a camera-POV render per frame
  (`frames/blocking/{frame_id}_{topdown,cam}.png`; cairosvg raster fallback when
  the Node/Chromium 3D capture is unavailable). Samples in `directional_sample/`.
- **the continuity-contact ledger** (`continuity_contacts.jsonl`) — **21 records
  this run, every one `source=engine`**: `directional_solve` ×3, `camera_facing`
  ×3, `cardinal_location_ref` ×3, `frame_cast_blocking` ×6, `frame_blocking_render`
  ×6.

That ledger is the analyst's audit surface: each contact is stamped
`engine` / `llm` / `fallback` / `mechanical`, so a real project can be swept for
any frame whose geometry silently degraded to an LLM guess or an empty fallback.
This run has **zero** non-engine sources — the load-bearing "no silent drift"
signal.

---

## 8. Live API tail — the recording is not paper-only

Everything above is determined *before* any media generates. To prove the data
actually drives real output, the probe's `--live` mode runs the **real**
generation tail on the recorded prompts — real xAI image generation and real
grok LLM calls, no mocks. Output: `live_recording.json` (metadata only; the
binary media is not committed). The probe makes **no Supabase writes** — the
generation calls hit xAI/Replicate directly.

**Live LLM action** (`grok-latest`): a probe returns `live grok online` in ~3s
through the pipeline's own `XAIClient` (the circuit-breaker + telemetry path).

**Live image generation** (`grok-imagine-image-pro`) — the real Phase-4→5
reference-driven chain: 3 entity references generated text-to-image, then each
frame generated *using the resolved references as a reference sheet*:

| Asset | refs_sent | ~bytes | ~latency |
|---|--:|--:|--:|
| cast composite (Nova) | 0 | 180 KB | 4.5s |
| location (rooftop) | 0 | 324 KB | 4.8s |
| prop (pager) | 0 | 238 KB | 3.8s |
| frame `f_001` | 1 | 296 KB | 6.0s |
| frame `f_002` | **2** | 221 KB | 7.2s |

`f_002` consumed 2 references (location + prop; the cast had no direct state
reference in this seed) — the real reference-driven frame path, not naive
text-to-image. (Renders shown in the PR thread.)

**Live multimodal LLM action — a field created by *looking at* the image.** The
sharpest data-flow point the live tail exposes: deterministic assembly leaves
`rep_video_prompt` **empty (`∅`)**; it is *Phase 6* that fills it, via a
**grok-vision** pass that reads the generated frame and authors the motion prompt.

| Frame | `rep_video_prompt` before | after | duration |
|---|:--:|--:|--:|
| `f_001` | ∅ (empty) | 535 chars | 5s |
| `f_002` | ∅ (empty) | 329 chars | 6s |

So this field's provenance is *a multimodal LLM that looked at a generated
image* — lineage the static schema map cannot show, and the reason the
deterministic recording alone is necessary but not sufficient. It composes with
§6 Thread A: the dialogue line is video-only at assembly time, and the live REP
pass weaves it into the motion prompt with the rendered frame in view.

---

## 9. Schema surface — the declared field catalog

Introspecting the 33 pydantic node models (`schema_surface.json`):

- **497 fields** declared, across **7 domains**.
- **400 active** vs **97 deprecated** (`Field(exclude=True)` — readable on
  old graphs, omitted from fresh JSON). **19.5% of the declared surface is
  deprecated debt.**

| Domain | Active | Deprecated | Notably |
|---|--:|--:|---|
| Project / World | 30 | 31 | `WorldContext` 9 active / 24 deprecated |
| Cast | 55 | 35 | `CastVoice` **0 active / 9 deprecated (fully retired)** |
| Location | 69 | 11 | directional/floorplan geometry mostly active |
| Prop | 29 | 9 | |
| Beat / Frame | 135 | 11 | `FrameNode` is the heaviest node: 59 active / 65 total |
| Prompt packets | 64 | 0 | output packets carry no dead fields |
| Provenance | 18 | 0 | node-level + per-field instruments |
| **Total** | **400** | **97** | 19.5% of declared surface deprecated |

Two structural reads:

- **The output layer is clean.** All 6 prompt-packet models (64 fields) and
  both provenance models are 100% active — the surfaces that touch the
  generation APIs carry no deprecated cruft.
- **The debt is concentrated upstream** in the world/cast description models.
  `CastVoice` is fully retired (the schema notes "cast voice no longer done");
  `WorldContext` keeps 24 excluded free-text fields behind 9 active ones. This
  is the natural sediment of a schema mid-migration (the file header calls out
  "Older classes remain import-compatible while the pipeline migrates").

---

## 10. Provenance instrumentation

The graph ships **two** provenance mechanisms, both fully active in the schema:

- **Node-level `Provenance`** (9 fields: `run_id`, `last_modified_by`,
  `source_prose_chunk`, …) — attached to every node. **Populated** in this run
  (18 `source_prose_chunk` / `generated_by` paths recorded).
- **Per-field `FieldProvenance`** (9 fields: `written_by`, `written_at`,
  `supersedes_count`, `prior_value_hash`, …) — a `field_provenance` sidecar
  map keyed by dotted path, designed to answer "*which writer set this exact
  value*" for forensic audits and targeted re-runs.

**Finding:** the per-field map is **empty (`{}`) on all 9 nodes** in this run
(0 `field_provenance.*` paths recorded). The instrument is wired into the
schema but the seed fixture constructs nodes without stamping it — so in this
recording, field-level lineage is *traceable by design but not yet populated*.
In the production flow it is the deterministic Phase-3 parser and Phase-2
writers that stamp it; a fixture-built graph skips that. Worth confirming the
real run populates it (see §11).

---

## 11. Analyst observations & findings

Ordered by how much a downstream consumer would care.

### 11.1 — Authored cast appearance collapses to one word *(data-loss, verify)*

In the recorded run, the cast member's materialized `appearance` is the
literal string **`"lean"`** and the cast-bible `description` is just
**`"Nova"`** — because the only populated *active* identity field was
`build="lean"`. The rich description the fixture authored landed in
`identity.physical_description` / `wardrobe_description` / `clothing`, all of
which are `Field(exclude=True)` and are dropped before serialization. The
materializer builds `appearance` from `head/eyes/hair/face/skin/build/
stature/upperbody/lowerbody` — eight of which were empty.

This is a **field-mapping gap between what gets authored and what gets read.**
Likely the seed fixture predates the structured-identity convention (the real
Phase-2 node-REP writes head/eyes/hair/face, not the free-text field). Either
way it is exactly the failure class the per-field provenance system (§10) was
built to catch, and a good argument for a validator that flags "node has
deprecated description fields populated but active structured fields empty."

### 11.2 — The video prompt is the heaviest derived surface

`assemble_video_prompt` turns a frame into **85–102 fields** — duration model
(`duration_model_min/max_seconds`, `duration_allocation_details`), dialogue
timing (`estimated_speech_seconds`, `dialogue_word_count`,
`dialogue_exceeds_model_max`), per-turn `dialogue_turns[]` (speaker, tone
delivery, text coordinate), and a nested `video_prompt_node`. The frame
*with* dialogue (`f_002`, 102) carries 17 more fields than the silent frame
(`f_001`, 85). For cost/latency analysis, the video packet — not the image
packet — is where per-frame complexity concentrates.

### 11.3 — `cast_bible/latest.json` duplicates the latest version file

`graph/cast_bible/latest.json` and
`graph/cast_bible/versions/cast_bible_<ts>.json` are **byte-identical**
(2,010 B, 33 fields each). Intentional (a stable pointer + an immutable
history entry), but worth noting for anyone sizing storage: the bible is
written twice per assembly.

### 11.4 — The manifest preserves unknown runtime fields

`materialize_manifest` projects a fixed key set but **re-attaches any
unrecognized keys** already on an existing frame record (`runtime_fields`).
Good for resilience (a later phase's annotations survive re-materialization),
but it means `project_manifest.json` can accumulate fields no single writer
owns — a thing to watch when auditing manifest schema drift.

### 11.5 — Snake_case → camelCase rename at the materialize boundary

The graph is snake_case (`media_style_prefix`); the manifest and prompt
packets are camelCase (`mediaStylePrefix`). The rename is the
graph→export boundary. Anyone joining graph data to manifest data must map
names — there is no shared field-name namespace across the boundary.

### 11.6 — ~20% of the declared schema is deprecated

97 of 497 fields are excluded (§9). This is healthy for a migrating schema
*if* it keeps shrinking; it becomes a liability if writers keep populating the
excluded fields (cf. 11.1). A periodic re-run of this recorder makes the trend
measurable.

### Addendum — 2026-06-10 (re-recording against dev)

The core + directional layers were re-recorded after `dev` absorbed the
pipeline-audit merge (PR #176) and the floorplan stable layer (PR #169). The
live tail (§8) was **not** re-run (paid calls); its numbers remain from
2026-05-31. Status of the findings above, as actually observed in this run:

- **11.1 — partially FIXED on dev.** The audit removed `Field(exclude=True)`
  from the four `FrameCastVisible` presence fields (`frame_role`,
  `looking_at`, `emotion`, `emotion_intensity`): the model moved from
  24 active / 8 deprecated to **28 active / 4 deprecated**, and this
  recording shows the authored values now *persisting* in fresh graph JSON
  (`frames.f_00X.cast_visible[].frame_role/looking_at/emotion/
  emotion_intensity` land in `narrative_graph.json`; they were dropped in
  the 2026-05-31 snapshot). **Still standing:** the cast-identity half —
  `CastIdentity.physical_description` / `wardrobe_description` remain
  `exclude=True`, and this run still materializes `appearance: "lean"` and
  bible `description: "Nova"` from the lone populated structured field.
- **§10 / FieldProvenance — still stands.** Re-verified in this run: the
  `field_provenance` map is `{}` on all 9 nodes (0 `field_provenance.*`
  leaf paths in the inventory).
- **11.6 — the deprecated share is shrinking:** 101/494 (20.4%) →
  **97/497 (19.5%)**.
- **New dev surfaces this snapshot captures:** (a) the default-on continuity
  contact ledger now lands in the *core* run (`logs/continuity_contacts.jsonl`,
  new `observability` layer — for this floorplan-less seed all 4 records are
  `cardinal_location_ref::fallback`, the no-silent-drift visibility of §7
  working on a degraded path); (b) frame prompts add `dialogue_coverage_ids[]`
  alongside `dialogue_coverage_roles[]`; (c) video prompts add per-turn
  `dialogue_turns[]` (speaker tag, tone delivery, text coordinate) and
  `background_visual`; (d) `FrameNode`/`VideoPromptNode` gain
  `background_visual` and `Floorplan` gains `marks` (497 declared fields, up
  from 494). The headline counts moved 18 → 19 files, 924 → 950 leaf paths.
- **§7 directional probe seed** was re-authored to PR #169's agent-space
  z-convention (+z = north; `directional_bridge._to_world_z` is the flip
  boundary) — the master camera is authored at `z=-0.9` (south of the table)
  now. The solve is unchanged: `north → west → east`, 21 contacts, 100%
  `source=engine`.

---

## 12. Artifact index

| File | What |
|---|---|
| [`MECHANICAL_RECORDING.md`](./MECHANICAL_RECORDING.md) | Generated tables (regenerate via the probe) |
| [`landing_manifest.json`](./landing_manifest.json) | Per-artifact field inventory (structured) |
| [`field_inventory.csv`](./field_inventory.csv) | One row per (artifact × field × type × sample) |
| [`schema_surface.json`](./schema_surface.json) | Per-model active/deprecated field catalog |
| [`sample_run/`](./sample_run/) | The actual project tree that landed |
| [`directional_recording.json`](./directional_recording.json) | §7 engine solve: camera_facing + blocking + contact taxonomy |
| [`directional_sample/`](./directional_sample/) | §7 `continuity_contacts.jsonl` + top-down/cam blocking renders |
| [`live_recording.json`](./live_recording.json) | §8 live tail metadata: LLM probe, image gen, REP refine before/after |
| [`../../scripts/pipeline_data_flow_probe.py`](../../scripts/pipeline_data_flow_probe.py) | The recorder (`--directional`, `--live`) |

*Counts in this report are from the recording dated in
`MECHANICAL_RECORDING.md`; re-run the probe to refresh both together.*
