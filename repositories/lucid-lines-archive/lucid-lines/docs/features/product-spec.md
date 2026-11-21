# Lucid Lines AI — Product Specification

> Canonical source of truth for product design decisions. Last updated: 2026-03-14.

---

## 1. Overview

Lucid Lines is a narrative composition and worldbuilding platform that manages stories through a living system of **context graphing**. Stories are decomposed into granular information units called **Points**, which telescope between high-level summaries and full prose. Points live in a schedulable timeline (the **Chronograph**), are enriched with extracted **Entities** (characters, locations, factions, props, world), and feed into an AI production suite (the **Lucidboard**) for media generation.

The platform supports creating series, feature films, books, and comic books — all from a single pitch idea or uploaded reference material.

---

## 2. Project Types & Scope Naming

Users select a **project type** at creation time. The project type determines the **display labels** for each scope level, but the underlying data model always uses the canonical CP3/CP2/CP1 and GP1/GP2/GP3 hierarchy.

| Canonical Level | Series       | Feature      | Book        |
|-----------------|-------------|-------------|-------------|
| **CP3**         | Series      | Feature     | Book        |
| **CP2**         | Season      | Act         | Chapter     |
| **CP1**         | Episode     | Sequence    | Panel       |

A **project type switcher** button in the workspace top bar allows relabeling at any time. This only changes display names — the point structure remains identical.

### Grain Points (inside CP1)

| Canonical Level | Description                                    |
|-----------------|------------------------------------------------|
| **GP1**         | Scene — top-level prose division within a CP1  |
| **GP2**         | Beat — narrative beat within a scene           |
| **GP3**         | Frame — atomic moment within a beat            |

Grain points are extracted from prose via inline notation: `/s/` (scene break), `/b/` (beat break), `/f/` (frame break). Dialogue `" "`, action `(a)`, and signals `[[ ]]` are fine-grain components extractable from frames.

---

## 3. Point Hierarchy

Points telescope: viewing a coarse point shows summaries of its children.

- **CP3 scope** → sees CP2 summaries. Example: Season 4 — *"The antagonist goes into hiding while the protagonist searches for the path to regain their power."*
- **CP2 scope** → sees CP1 summaries. Example: Season 4, Episode 2 — *"Protagonist fails to secure the decisive blow to the antagonist who narrowly escapes."*
- **CP1 scope** → full prose with grain points (Writer View).

Points can be manually edited, AI-generated via LLM, or extracted via context graph from existing prose. The relationship is bidirectional: prose can generate higher-level summaries, and coarse summaries can provide context to prose out grain points.

---

## 4. Project Initialization Flow

### Dashboard

The Dashboard shows the user's projects in a gallery layout. A **+ New Project** button opens a creation modal with:

1. **Project name** — text input
2. **Project type selector** — Series / Feature / Book (sets scope display labels)
3. **Pitch idea** — textarea for the story concept
4. **File upload** — optional reference material upload

### On Create

1. A **source** is auto-created from the pitch text + any uploaded file
2. The **bootstrap pipeline** is auto-triggered (no separate upload step)
3. An **initialization loading screen** displays pipeline progress
4. On completion, the user lands directly in the **Workspace**

There is **no separate source upload step** — project creation and source initialization are unified into a single flow.

### Bootstrap Pipeline Stages

The bootstrap pipeline runs these extraction stages:

1. **Scene Parsing** — divide source into scenes/beats/frames
2. **Entity Extraction** — identify characters, locations, factions, props
3. **Entity Enrichment** — synthesize detailed fields (appearance, psychology, tendencies, language) via LLM
4. **Graph Building** — resolve entity relationships and cross-references
5. **World Context Building** — extract principles, technology, events, flora, temporal patterns
6. **Narrative Extraction** — identify plot threads and their points
7. **Point Generation** — create the CP3/CP2/CP1 hierarchy with summaries
8. **Chronograph Population** — map narrative points to timeline positions

---

## 5. Navigation & Scope Views

Navigation is scope-based. Users drill down by clicking scope segments.

### CP3 / CP2 Scope Views

- **Chronograph** is visible at top, showing narrative threads at the current scope level
- **Script viewer** shows **boxed summary cards** (not full text) — one card per child scope segment
- Cards display the point summary text for that scope level
- Clicking a card or Chronograph x-axis segment drills into that scope

### CP1 Scope — Writer View

- **Full text document layout** — prose is directly editable
- **GP2 beats** are soft-highlighted with color backgrounds defining beat context
- User writes naturally in a flowing document
- No boxed cards — this is a continuous prose editing surface

---

## 6. Writer View (CP1) — Editing, Auto-Save, Version Tracking

### Auto-Save

- Text **auto-saves to backend every 10 seconds** (debounced on change)
- Each save creates a **lightweight version snapshot** (git-like diff tracking)

### Version History

- User can **see revision history** and compare versions
- **Revert to any previous version** at will

### On Each Auto-Save

The backend runs **scene parser** to update:
- Beat highlights (GP2 boundaries and context colors)
- Entity mentions (inline tags)
- Frame components (dialogue, action, signals)

The UI reflects parse results (beat highlights, entity tags) after each auto-save response.

### Full Re-Process

Full pipeline re-extraction (entities, points, glyphs, narratives) runs **only on explicit "Re-process" action**, NOT on every 10-second auto-save. This is a deliberate separation: lightweight parsing on save, heavy extraction on demand.

---

## 7. Chronograph

The Chronograph is the narrative thread tracker — a visual timeline showing how plot threads (narratives) progress through the story's point structure.

### Axes

- **X-axis** = point scope segments at the current scope level (CP3 segments, CP2 segments, or CP1 segments depending on where the user is scoped)
- **Lines on graph** = narratives (plot threads), each with a distinct color

### Plot Points

- Plot points are **narrative-owned events** — each belongs to a specific narrative and lands in a specific point segment
- When a plot point is **hovered/highlighted**, a tooltip shows the summary of that narrative event at that point

### Selection Model

- **Default state**: All narratives are visible but **muted/transparent** (faded background lines)
- **Clicking a narrative** selects it — the line becomes **neon-lit and pointed** (bright, prominent dots at each plot point)
- **Multiple narratives** can be selected simultaneously to compare side by side
- **Unselected narratives** remain visible but faded, providing context without clutter

### Drill-Down

- Clicking an **x-axis segment** drills down into that scope (e.g., clicking a Season segment enters that Season's Episode view)

---

## 8. World View

The World View manages all entities in the project. Entities are anything existing in the story world worth noting.

### Entity Types

| Type       | Description                                          |
|-----------|------------------------------------------------------|
| Character | People, creatures, or sentient beings in the story   |
| Location  | Places, regions, structures, environments            |
| Faction   | Organizations, groups, alliances, cultures            |
| Prop      | Significant objects, weapons, artifacts, vehicles     |
| World     | The world itself — top-level entity owning global context |

### Character Tabs

| Tab          | Content                                              |
|-------------|------------------------------------------------------|
| **General**     | Summary, appearance (clothing, physiology, vocal), psychology (motive, morale, introspect, outrospect, association) |
| **Tendencies**  | Behavioral patterns, habits, reactions, decision-making style |
| **Language**    | Speech patterns, vocabulary, dialect, catchphrases, tone |

### World Tabs

| Tab            | Content                                           |
|---------------|---------------------------------------------------|
| **Principles**   | Core rules, values, and governing laws of the world |
| **Technology**   | Technology level, key inventions, infrastructure, capabilities |
| **Events**       | Historical events, eras, lore, timeline of the world |
| **Flora**        | Natural environment — biome, climate, flora, fauna, natural mood |
| **Clocks**       | Time distribution, temporal patterns, day/night cycles, calendars |

The World entity is the highest hierarchy — its context chains downward through all other entities, ensuring narrative consistency.

---

## 9. Morpheus — AI Copilot

Morpheus is a **context-aware AI copilot** that assists the writer. It operates as a **read-only side chat panel** — it does not directly modify the script.

### Interaction Model

- Opens as a **modal/side panel** in the workspace
- Writer asks questions, requests suggestions, or asks for content generation
- Morpheus responds with **context-aware suggestions** drawing from the project's entities, world context, and point structure

### Response Actions

Each Morpheus response offers three actions:

| Action       | Behavior                                           |
|-------------|-----------------------------------------------------|
| **Insert to Script** | Appends the generated content into the active script at cursor position |
| **Revise**           | Sends the response back to Morpheus with revision instructions |
| **Dismiss**          | Discards the response                              |

---

## 10. Prompts View

The Prompts View shows **beat-level prompt cards** — one card per GP2 beat in the current CP1 scope.

### Features

- **Generate Prompts** button — triggers LLM to create media prompts for each beat based on prose content, entity references, and world context
- Each prompt card displays:
  - Beat summary text
  - Generated prompt text
  - **Media type icons** — indicating which media types the prompt targets (image, video, dialogue, SFX, music)
- Prompts are editable before being sent to the Lucidboard for generation

---

## 11. Boards View — Lucidboard

The Lucidboard is the **media editing and export platform** — the final stage of the production pipeline.

### Layout

- **Frame panels** — visual grid of generated media arranged by beat/frame
- Each panel corresponds to a frame-level prompt output

### Features

| Feature        | Description                                         |
|---------------|------------------------------------------------------|
| **Save**       | Persist current board state                          |
| **Export**      | Export to comic book, storyboard, screenplay, or video format |
| **Media type**  | Each panel is tagged with its media type (image, video, dialogue, SFX) |
| **Detail panel** | Click a frame panel to open a detail view with full prompt, generation settings, and entity references |

### Export Formats

- Comic book (panel layout with speech bubbles)
- Storyboard (frame sequence with shot descriptions)
- Screenplay (formatted script output)
- Video (timeline-based media composition)

---

## 12. Entity System

### Entity Extraction

Entities are extracted from source material during bootstrap and can be re-extracted on explicit "Re-process" action. The extraction pipeline:

1. **Scene Parser** → identifies entity mentions in prose
2. **Entity Extractor** → resolves mentions to canonical entities with type classification
3. **Entity Enricher** → synthesizes detailed fields via LLM (appearance, psychology, tendencies, language for characters; environment, structures, cardinals for locations)
4. **Graph Builder** → establishes relationships between entities (character-to-faction, character-to-location, faction-to-faction, etc.)

### Entity Fields

Characters have the richest field model:

- **Appearance**: clothing, physiology, vocal characteristics
- **Psychology**: motive, morale, introspect, outrospect, association
- **Tendencies**: behavioral patterns (extracted/generated by LLM)
- **Language**: speech patterns, vocabulary, dialect (extracted/generated by LLM)

### World Context Fields

The world entity stores foundational context:

- **Principles** — core rules and values
- **Eras** — historical periods and their characteristics
- **Advancements** — technology and capabilities
- **Lore** — backstory, myths, legends
- **Cultures** — societies, customs, traditions
- **Technology level & items** — specific inventions and infrastructure
- **Flora & environment** — biome, climate, natural mood
- **Time distribution** — temporal patterns and cycles

---

## 13. Pipeline Architecture

### Bootstrap Pipeline

Triggered automatically on project creation. Runs the full extraction and enrichment suite:

1. Scene parsing → entity extraction → entity enrichment → graph building → world context → narrative extraction → point generation → chronograph population

### Auto-Parse on Save (Writer View)

- Triggered every 10 seconds (debounced) when user edits prose in CP1/Writer View
- **Lightweight**: runs scene parser only
- Updates: beat highlights, entity mentions, frame components
- Creates version snapshot for revision history

### Full Re-Process

- Triggered by explicit **"Re-process"** button
- **Heavy**: runs full pipeline (entity extraction, point generation, narrative extraction, glyph prompting)
- Rebuilds all derived data from current prose state

### LLM Integration

- Uses xAI Grok via OpenAI-compatible API for all AI synthesis tasks
- Entity enrichment, narrative extraction, prompt generation, and Morpheus chat all route through the same LLM integration layer

---

## Appendix: Technical Stack

| Layer     | Technology                                    |
|----------|-----------------------------------------------|
| Frontend | React 19, Vite, TypeScript, Tailwind, shadcn/Radix, Recharts |
| Backend  | Fastify, TypeScript, Drizzle ORM, BullMQ      |
| Database | PostgreSQL                                     |
| LLM      | xAI Grok (OpenAI-compatible API)              |
| Pipeline | `context_engine/` module (ported from Python POC) |
