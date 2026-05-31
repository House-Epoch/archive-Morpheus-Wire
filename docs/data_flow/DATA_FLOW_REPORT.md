# Pipeline Data-Flow Evaluation

**A data-analyst pass over what the Morpheus Wire generation pipeline builds,
which fields are created, and a map of everything that lands.**

- Author surface: data analysis of the pipeline core
- Method: a single mechanical recording of a local, API-free pipeline run
- Recorder: [`scripts/pipeline_data_flow_probe.py`](../../scripts/pipeline_data_flow_probe.py)
- Mechanical companion (generated, regenerable): [`MECHANICAL_RECORDING.md`](./MECHANICAL_RECORDING.md)
- Evidence: [`landing_manifest.json`](./landing_manifest.json) ·
  [`field_inventory.csv`](./field_inventory.csv) ·
  [`schema_surface.json`](./schema_surface.json) · [`sample_run/`](./sample_run/)

---

## 1. TL;DR

A single representative run of the pipeline's **API-free core**
(`build graph → save → materialize → assemble prompts`) lands **18 files**
carrying **924 leaf field paths** in **~57 KB** — before a single image or
video byte is generated. Those 18 files are the entire contract the
generation tail (reference images, frames, video) consumes.

Underneath them sits a declared schema of **494 fields** across **33 node
models**. Of those, **393 are active and 101 (20%) are deprecated** — kept
import-compatible but excluded from fresh graph JSON. One model, `CastVoice`,
is **100% deprecated** (0 of 9 fields active).

The headline data-flow shape is a **funnel then a fan-out**: one
`NarrativeGraph` blob (418 field paths) is the single source of truth; it is
flattened into 6 node-export files and then **fanned out into per-entity and
per-frame prompt packets** — the video prompt alone explodes a frame into
**81–93 fields** of derived motion, dialogue-timing, and duration metadata.

The recording also surfaced **two concrete data-quality findings** (§9):
authored cast appearance silently collapsing to `"lean"` because it was
written into deprecated fields, and the per-field provenance instrument
shipping empty in this run.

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

**No Replicate, no xAI, no Supabase, no network.** Reference-image, frame, and
video *generation* are the API-bound tail and are intentionally out of scope —
this report maps the **data** the pipeline produces, which is fully
determined before the tail runs. The seed is the maintained
`build_live_smoke_graph` fixture (a 2-frame rooftop scene: 1 cast, 1 location,
1 prop, 1 dialogue line), so the recording reflects a real pipeline input
rather than an ad-hoc graph.

Reproduce:

```bash
python3 scripts/pipeline_data_flow_probe.py        # writes docs/data_flow/
```

> Re-running regenerates the four machine artifacts and `sample_run/`.
> Some recorded values are intentionally volatile per run (ISO timestamps,
> the `cast_bible` version stamp); the field *shape* is stable.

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
   source_files/pitch.md                  (418 field paths,            │     locations/{id}.json     ──▶   locations/prompts/{id}_location.json ─▶ Phase 4
                                           1 blob = everything)        │     props/{id}.json         ──▶   props/prompts/{id}_prop.json        ─▶ Phase 4
                                                                       │     dialogue.json           ──▶   frames/prompts/{id}_image.json     ─▶ Phase 5
                                                                       │     visual_analysis.json    ──▶   video/prompts/{id}_video.json      ─▶ Phase 6
                                                                       └──▶  project_manifest.json
                                                                             graph/cast_bible/*.json
        2 files / 5 fields                1 file / 418 fields                6 files / 190 fields + 2/66      7 files / 245 fields
              GraphStore.save               materialize_all                          assemble_all_prompts
```

Three movements, each measured directly from the recording:

1. **Funnel (input → graph).** Two onboarding files (5 fields) plus the
   upstream creative phases collapse into **one** `narrative_graph.json` —
   418 distinct leaf paths, every cast/location/prop/beat/frame/dialogue node
   in a single keyed-registry blob. This is the only file the whole pipeline
   treats as authoritative.

2. **Materialize (graph → flat files).** `materialize_all` projects the graph
   into 6 "flat" files (190 field paths) that downstream skills and the web
   studio expect: per-entity profiles, a flat dialogue ledger, the visual
   direction, and the master `project_manifest.json`. This is a **lossy,
   renamed re-projection** (snake_case graph → camelCase manifest), not a
   copy — see §6.

3. **Fan-out (graph → prompt packets).** `assemble_all_prompts` expands the
   graph into 7 prompt files (245 field paths). This is where field count
   *grows*: a frame node becomes a 28-field image packet **and** an 81–93
   field video packet, each stamped with the project style prefix, resolved
   reference paths, and (for video) a full dialogue-timing/duration model.

---

## 5. The landing map — everything that lands

Every file the core wrote, grouped by the role it plays downstream. Field
counts are distinct leaf paths; full inventory in `field_inventory.csv`.

### By layer

| Layer | Files | Fields | Bytes | What it is |
|---|--:|--:|--:|---|
| input | 2 | 5 | 422 | onboarding config + source prose |
| graph | 1 | 418 | 16,252 | the canonical `NarrativeGraph` |
| node_export | 6 | 190 | 11,343 | flat profiles + manifest + dialogue + visual analysis |
| bible | 2 | 66 | 3,984 | versioned cast/location appearance bible |
| reference_prompt | 3 | 15 | 3,148 | cast/location/prop reference prompts → Phase 4 |
| frame_prompt | 2 | 56 | 9,959 | image-generation prompts → Phase 5 |
| video_prompt | 2 | 174 | 13,322 | video-generation prompts → Phase 6 |
| **Total** | **18** | **924** | **58,430** | |

### Every artifact

| Artifact | Layer | Fields | Producer | Consumed by |
|---|---|--:|---|---|
| `graph/narrative_graph.json` | graph | 418 | `GraphStore.save` | everything |
| `project_manifest.json` | node_export | 78 | `materialize_manifest` | web studio + all phases |
| `cast/cast_nova.json` | node_export | 39 | `materialize_cast_profiles` | reference + frame gen |
| `graph/cast_bible/latest.json` | bible | 33 | `build_cast_bible` | frame prompt snapshots |
| `graph/cast_bible/versions/…json` | bible | 33 | `build_cast_bible` | audit / rollback |
| `dialogue.json` | node_export | 30 | `materialize_dialogue` | video + transcription |
| `locations/loc_rooftop.json` | node_export | 22 | `materialize_location_profiles` | reference + frame gen |
| `props/prop_signal_pager.json` | node_export | 16 | `materialize_prop_profiles` | reference + frame gen |
| `logs/scene_coordinator/visual_analysis.json` | node_export | 5 | `materialize_visual_analysis` | generation priority |
| `frames/prompts/f_001_image.json` | frame_prompt | 28 | `assemble_image_prompt` | Phase 5 |
| `frames/prompts/f_002_image.json` | frame_prompt | 28 | `assemble_image_prompt` | Phase 5 |
| `video/prompts/f_001_video.json` | video_prompt | 81 | `assemble_video_prompt` | Phase 6 |
| `video/prompts/f_002_video.json` | video_prompt | 93 | `assemble_video_prompt` | Phase 6 |
| `cast/prompts/cast_nova_composite.json` | reference_prompt | 5 | `assemble_composite_prompt` | Phase 4 |
| `locations/prompts/loc_rooftop_location.json` | reference_prompt | 5 | `assemble_location_prompt` | Phase 4 |
| `props/prompts/prop_signal_pager_prop.json` | reference_prompt | 5 | `assemble_prop_prompt` | Phase 4 |
| `source_files/onboarding_config.json` | input | 5 | seed / onboarding | Phase 0–1 |
| `source_files/pitch.md` | input | 0 | seed / onboarding | Phase 1 |

**Read of the distribution:** 45% of all landed fields live in the single
graph blob (418/924). The next densest surface is the **video prompt** — two
frames produce 174 fields, more than the entire 6-file node-export layer
(190). Image prompts are comparatively lean (28 each): a still needs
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
only in the video packet (verified: the string `They're early` appears 6× in
the video prompt, 0× in the image prompt). Clean separation of concerns — the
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

### Thread C — cast appearance (a field-mapping gap — see §9.1)

```
graph: cast.cast_nova.identity.build = "lean"   (the ONE populated active field)
  └─ materialize ─▶ cast/cast_nova.json: appearance = "lean", identityPrompt = "lean"
  └─ build_cast_bible ─▶ cast_bible: characters.cast_nova.description = "Nova"
```

The seed *also* authored a full sentence — "lean woman with shoulder-length
auburn hair and a hard watchful stare" — but into `identity.physical_description`,
a **deprecated/excluded** field (§9.1). It never reaches the prompt.

---

## 7. Schema surface — the declared field catalog

Introspecting the 33 pydantic node models (`schema_surface.json`):

- **494 fields** declared, across **7 domains**.
- **393 active** vs **101 deprecated** (`Field(exclude=True)` — readable on
  old graphs, omitted from fresh JSON). **20% of the declared surface is
  deprecated debt.**

| Domain | Active | Deprecated | Notably |
|---|--:|--:|---|
| Project / World | 30 | 31 | `WorldContext` 9 active / 24 deprecated |
| Cast | 55 | 35 | `CastVoice` **0 active / 9 deprecated (fully retired)** |
| Location | 68 | 11 | directional/floorplan geometry mostly active |
| Prop | 29 | 9 | |
| Beat / Frame | 130 | 15 | `FrameNode` is the heaviest node: 58 active / 64 total |
| Prompt packets | 63 | 0 | output packets carry no dead fields |
| Provenance | 18 | 0 | node-level + per-field instruments |
| **Total** | **393** | **101** | 20% of declared surface deprecated |

Two structural reads:

- **The output layer is clean.** All 6 prompt-packet models (63 fields) and
  both provenance models are 100% active — the surfaces that touch the
  generation APIs carry no deprecated cruft.
- **The debt is concentrated upstream** in the world/cast description models.
  `CastVoice` is fully retired (the schema notes "cast voice no longer done");
  `WorldContext` keeps 24 excluded free-text fields behind 9 active ones. This
  is the natural sediment of a schema mid-migration (the file header calls out
  "Older classes remain import-compatible while the pipeline migrates").

---

## 8. Provenance instrumentation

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
real run populates it (see §9).

---

## 9. Analyst observations & findings

Ordered by how much a downstream consumer would care.

### 9.1 — Authored cast appearance collapses to one word *(data-loss, verify)*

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
way it is exactly the failure class the per-field provenance system (§8) was
built to catch, and a good argument for a validator that flags "node has
deprecated description fields populated but active structured fields empty."

### 9.2 — The video prompt is the heaviest derived surface

`assemble_video_prompt` turns a frame into **81–93 fields** — duration model
(`duration_model_min/max_seconds`, `duration_allocation_details`), dialogue
timing (`estimated_speech_seconds`, `dialogue_word_count`,
`dialogue_exceeds_model_max`), and a nested `video_prompt_node`. The frame
*with* dialogue (`f_002`, 93) carries 12 more fields than the silent frame
(`f_001`, 81). For cost/latency analysis, the video packet — not the image
packet — is where per-frame complexity concentrates.

### 9.3 — `cast_bible/latest.json` duplicates the latest version file

`graph/cast_bible/latest.json` and
`graph/cast_bible/versions/cast_bible_<ts>.json` are **byte-identical**
(1,992 B, 33 fields each). Intentional (a stable pointer + an immutable
history entry), but worth noting for anyone sizing storage: the bible is
written twice per assembly.

### 9.4 — The manifest preserves unknown runtime fields

`materialize_manifest` projects a fixed key set but **re-attaches any
unrecognized keys** already on an existing frame record (`runtime_fields`).
Good for resilience (a later phase's annotations survive re-materialization),
but it means `project_manifest.json` can accumulate fields no single writer
owns — a thing to watch when auditing manifest schema drift.

### 9.5 — Snake_case → camelCase rename at the materialize boundary

The graph is snake_case (`media_style_prefix`); the manifest and prompt
packets are camelCase (`mediaStylePrefix`). The rename is the
graph→export boundary. Anyone joining graph data to manifest data must map
names — there is no shared field-name namespace across the boundary.

### 9.6 — 20% of the declared schema is deprecated

101 of 494 fields are excluded (§7). This is healthy for a migrating schema
*if* it keeps shrinking; it becomes a liability if writers keep populating the
excluded fields (cf. 9.1). A periodic re-run of this recorder makes the trend
measurable.

---

## 10. Artifact index

| File | What |
|---|---|
| [`MECHANICAL_RECORDING.md`](./MECHANICAL_RECORDING.md) | Generated tables (regenerate via the probe) |
| [`landing_manifest.json`](./landing_manifest.json) | Per-artifact field inventory (structured) |
| [`field_inventory.csv`](./field_inventory.csv) | One row per (artifact × field × type × sample) |
| [`schema_surface.json`](./schema_surface.json) | Per-model active/deprecated field catalog |
| [`sample_run/`](./sample_run/) | The actual project tree that landed |
| [`../../scripts/pipeline_data_flow_probe.py`](../../scripts/pipeline_data_flow_probe.py) | The recorder |

*Counts in this report are from the recording dated in
`MECHANICAL_RECORDING.md`; re-run the probe to refresh both together.*
