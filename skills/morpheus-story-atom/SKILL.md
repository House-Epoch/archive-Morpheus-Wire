---
name: morpheus-story-atom
description: Graph the story as the six-level Story Atom v2.0 vault (35 canonical node types across Levels 1–6) by stepping through each level's lens in chunks, before any media is made.
---

# Morpheus Story Atom — Six-Level Agent-Driven Lens Orchestration (v2.0)

Every new project is a **Story Atom v2.0 vault** (`graph_skeleton: "vault-v1"`). The story lives in `mwcp_story_nodes` and `mwcp_story_edges` as notes across **six levels (L1 through L6, 35 canonical node types plus `span`/`point`)**, bound to time (`at` for points, `during` for spans) and wired with downward dependencies (`depends_on`) and peer links (`relates_to`).

This is an **agent-driven level-by-level lens orchestration**: you read the source once, then step sequentially through **Level 1 → Level 2 → Level 3 → Level 4 → Level 5 → Level 6** in level-scoped chunks. At each level, you put on that level's lens, graph every item belonging to that layer found in the source, connect it downward to the existing graph via `depends_on` and time bindings (`at` / `during`), confirm the level pass (`complete_level`), and immediately advance to the next level's lens until all six levels are complete.

**Never call any `plan_*`, `prepare_provider_job`, or `execute_provider_job` tool while graphing the story.** Story Atom is free; it reads the conversation and the uploaded text documents and writes the vault.

---

## 1. Converse, read the source, and graph live

Learn from the creator, a question or two at a time, until you could write the story down:
- what kind of piece it is (`film`, `short_story`, `trailer`, `music_video`, `comic`) and how long it runs;
- the premise, who it is about, where it happens, how it turns, and how it ends;
- the look (one of the eleven media style presets, plus mood, palette, and camera) and any images or scripts they uploaded;
- what must stay word-for-word (`strict`), what may be shaped (`balanced`), and where you may invent (`creative` or `unbounded`).

Record the brief with `questionnaire` (`premise`, `media_scope`, `visual_style`, `aspect_ratio`, `approved_by_user: true` once the creator agrees) and complete the `brief` stage (`complete_stage` with `stage: "brief"`). If the creator uploaded text documents (`list_documents` / `read_document`), read them in full before your first level pass.

**Images are never sent into Story Atom as raw files.** When the creator uploads a character portrait, location photo, or prop image, inspect it yourself, write its concrete visual traits (`gender`, `hair`, `eyes`, `skin`, `wardrobe`, `architecture`, `material`) into the note's `fields` and `body`, and link the uploaded asset to the note with `link_node_media` (`role: "reference"`, `association_meta: { plate: "base" }`).

---

## 2. The Six-Level Schema & Lens Table (35 Canonical Node Types)

Each level pass puts on a specific lens and graphs only the allowed kinds of that level, building upward from root atoms to surface expression:

| Level | Lens Name | Allowed Kinds (`kind` / `<kind>_<slug>`) | What This Lens Graphs |
| --- | --- | --- | --- |
| **1** | **Root atoms** | `span`, `point`, `time`, `space`, `genre`, `theme` | The root `span` (`fields.root: true`, holding the synopsis in `body`), child `span`s, atomic `point` beats (`point_0001`… in world chronological order), macro `time` index, topological `space` ground plane, `genre`, and `theme`. |
| **2** | **Story foundations** | `setting`, `era`, `principles`, `tone`, `story_time`, `progression` | Macro `setting` & sensory baseline, historical/tech `era` & anachronism denylist, non-negotiable world `principles`, emotional `tone`, narrative `story_time` lanes, and beat `progression` pacing. |
| **3** | **World and events** | `world`, `culture`, `existence`, `advancement`, `event` | Geopolitical `world` structure, social `culture` & cadence, species/biological `existence`, tech/craft `advancement`, and causal world/story `event`s. |
| **4** | **Entities and narratives** | `character`, `location`, `prop`, `faction`, `narrative`, `information` | Cast `character`s (with folded `ages[]`), `location`s (with folded `places[]`), `prop`s (with folded `modes[]`), `faction`s, `narrative` threads (A/B/C story), and tracked secrets/facts (`information` with `holder_ledger[]`). |
| **5** | **Narrative development** | `goal`, `conflict`, `arc`, `plot`, `perspective`, `narrator`, `relationship`, `motifs`, `character_interior` | External/internal `goal`s, `conflict` escalation ladders, transformation `arc`s, telling-order `plot` steps, POV `perspective`, `narrator`, interpersonal `relationship` state vectors, symbolic `motifs`, and sub-surface `character_interior` psychology/tells. |
| **6** | **Expression** | `color`, `media_style`, `sound`, `ambience`, `wardrobe`, `camera`, `movement`, `dialogue`, `narrative_voice` | Palette `color`, root-span `media_style` (`fields.style_id`), diegetic/score `sound`, atmospheric `ambience`, scoped character `wardrobe` (with folded `conditions[]`), `camera` optics/rig, physical `movement`, spoken `dialogue`, and prose `narrative_voice`. |

### Folded Sub-Facts (Never Emit as Separate Node Kinds)
These facts live inside their owning note's `fields`, never as standalone node kinds:
- Character ages → `character.fields.ages[]` (`{ slug, age, at, during, appearance }`)
- Sublocations / rooms → `location.fields.places[]` (`{ slug, title, at, during, description }`)
- Prop modes → `prop.fields.modes[]` (`{ slug, title, at, during, appearance }`)
- Temporary outfit/body conditions → `wardrobe.fields.conditions[]` (`{ slug, label, at, during, appearance }`)
- Speech delivery tag → `dialogue.fields.speech_tag`
- Choreography → `movement.fields.choreography`
- Synopsis → the root `span`'s `body`

---

## 3. Structural & Graph Integrity Rules

1. **ID Prefix Rule:** Every note's `id` starts with `<kind>_` (e.g., `span_main`, `point_0001`, `space_strait`, `story_time_present`, `progression_crossing`, `character_ren`, `information_signal_code`, `character_interior_ren_storm`, `wardrobe_ren_oilskin`, `camera_0002_bow`, `dialogue_0002_ren`).
2. **Time Binding Rule (`at` and `during`):**
   - `at` lists `point_*` IDs; `during` lists `span_*` (or `time_*`) IDs.
   - Every `point` must belong to **exactly one** parent `span` (`during: ["span_main"]`).
   - Level 1 `genre`, `theme`, `time`, `space`, and `span` are timeless or root-scoped; every other note without `at` or `during` is marked `unresolved: true` and cannot be depended on until bound to time.
3. **Downward Dependency Rule (`depends_on`) & "Inherit, Do Not Repeat":**
   - `depends_on` may point **only** to stored notes (or notes in the same batch) at the **same level or an earlier level** (`target.level <= note.level`).
   - **Level 6 rule:** Level 6 notes may depend **only on Levels 1–5** (`target.level <= 5`), never on another Level 6 note. Link peer Level 6 notes (such as a `dialogue` and a `movement` at the same point) using `relates_to`.
   - **Inherit, Do Not Repeat:** Once a note links to a foundation via `depends_on`, it automatically inherits that foundation's rules, climate, era, or biography. Never copy-paste lower-level descriptions into higher-level notes.
   - No `depends_on` cycles are permitted.
4. **Narrative Thread Rule:** Every `narrative` note at Level 4 must be bound `during` a `span` (and include that `span` in `during` / `depends_on`).
5. **Principles Protection:** Updating an existing `principles` note after creation requires `approved_by_user: true`.

---

## 4. Step-by-Step Level-by-Level Lens Procedure (L1 → L6 in Chunks)

Execute all six level passes in order as one continuous synchronous MCP operation—no separate approval is asked per level:

1. **Open the native graph explorer first:** Call `open_workspace({ project_id, tab: "graph" })` so the creator sees the graph grow live as each level chunk lands.
2. **For each level `L` from `1` to `6` in order:**
   - **Step A — Pull the level lens pack:** Call `vault_pack({ project_id, level: L })`. It returns the canonical prompt for Level `L` (`prompts/levels/{L}.md`), the `allowed_kinds` for Level `L`, and the budgeted `dependable` notes from Levels `1..L` already in the vault.
   - **Step B — Apply the Level `L` lens to the source:** Identify every item in the source and conversation that belongs to Level `L`'s allowed kinds. Construct each note's envelope (`id`, `level: L`, `kind`, `title`, `body`, `at`, `during`, `depends_on`, `relates_to`, `fields`) following the level prompt's payload contract.
   - **Step C — Write the Level `L` chunk:** Call `run_graph_batch({ project_id, idempotency_key, notes })` with all notes for Level `L` (one `run_graph_batch` call confirms one level at a time; split notes by level).
   - **Step D — Complete the Level `L` pass:** Call `complete_level({ project_id, idempotency_key, level: L })`. Do not pause for creator confirmation between levels; immediately proceed to `L + 1`.
3. **Verify and present the completed 6-level graph:**
   - After Level 6 is confirmed, call `verify_workspace({ project_id })` and `vault_communities({ project_id })` (or `vault_at_time`) to verify there are no dangling edges, stale notes, or missing actor/time bindings.
   - Present a clear, creator-friendly summary of the completed 6-level Story Atom graph (time & space spine, world & principles, cast, locations, props, arcs, wardrobe, and key moments) while keeping the Graph tab open, and ask for the creator's approval to complete the `story` stage (`complete_stage` with `stage: "story"`, `approved_by_user: true`). This is the only approval in the story stage, right at the story-to-media transition before moodboard and reference plates begin.

---

## 5. Navigating & Editing the Vault After Graphing

- **Inspect a beat or span:** `vault_at_time({ project_id, time: "point_0002", entity: "character_ren" })` returns the exact actor/time spine (cast, dialogue, movement) and the full `depends_on` chain upward to Level 1.
- **Filter by what a viewer knows:** Pass `viewer: "audience"` (or a `character_<slug>`) and `at: "point_0001"` to `vault_pack` or `vault_at_time` to withhold facts marked `["Unknowing"]` at that point.
- **Search, walk, or export:** Use `vault_search`, `vault_node`, `vault_neighbors`, `vault_path`, `vault_subgraph`, `vault_communities`, and `vault_export` (`format: "obsidian"` or `"electron"`).
- **Targeted revisions & staleness:** When the creator changes a story fact later, update the owning note with `update_story_node`. Staleness propagates automatically along `depends_on` (`is_stale: true`, `stale_reason: "possibly_wrong: ..."`), never along `at`, `during`, or `relates_to`. Refresh only the affected downstream notes so no stale shared node remains.
