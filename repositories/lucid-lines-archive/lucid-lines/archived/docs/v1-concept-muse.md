# Lucid Lines AI — v1 Product Concept
**Produced by:** Muse | **Phase:** Concept | **Date:** 2026-03-12
**UX Model:** Hybrid Boot (user-confirmed)

---

## What v1 Is

Lucid Lines v1 is a Railway-deployed web app for writers managing complex narratives. The core experience has two phases:

1. **Bootstrap Phase** — The user uploads a script (or enters a pitch). The multi-graph cascade pipeline runs in parallel, extracting the world automatically. When it finishes, the user's world — entities, points, and Chronograph — is pre-populated and ready.

2. **Permanent Workspace** — A script writer paired with the Chronograph. The pipeline is done; it was a one-time setup. The user writes, edits, rearranges story points on the timeline, and refines their world. This is where 90% of time is spent.

**v2 adds:** Lucid Board (media generation), multi-format export, advanced AI generation, collaboration.

---

## Bootstrap Phase — Detailed UX

### Entry
The user arrives at a new project screen. Two paths:
- **Upload** — drag/drop or file picker for MD, TXT, PDF script
- **Pitch** — text field to describe the story concept (LLM generates a seed world from the pitch)

### Cascade Execution (Parallel)
The cascade runs visually — the user sees a progress screen with four graph stages lighting up as they complete:

1. **Entity Graph** starts immediately on ingest output
   - Extracts: characters, locations, factions, props, world parameters
   - Output: entity roster with confidence scores, relationship edges

2. **Point Graph** starts as soon as Entity Graph output is available (~entity list locked)
   - Extracts: story structure (Series → Season → Episode → Act → Scene)
   - Input: entity roster + script segments
   - Output: point hierarchy with entity references

3. **Narrative Graph** starts partially with entity outputs, completes after Point Graph finishes
   - Extracts: story threads, narrative arcs, conflict pairs, thematic connections
   - Input: entity relationships + point sequence
   - Output: narrative thread definitions, character arc classifications, tension curve data

4. **Project Graph** runs after all three are done
   - Aggregates: entity data + point structure + narrative threads → unified world model
   - Output: Chronograph data (timeline positions, thread tracks), entity profiles, full world bible

### Bootstrap Review
Before entering the workspace, the user sees a **World Review screen**:
- Entity count by type (X characters, Y locations, Z factions, N props)
- Chronograph preview — timeline populated with initial points
- Any low-confidence extractions flagged for review
- "Looks good, enter workspace" button — or they can edit entities before proceeding

---

## Permanent Workspace — Detailed UX

**CORRECTED from UI mockups** — The workspace is NOT a split panel. It uses a left sidebar for top-level navigation and three tab views within the Writer section.

### Left Sidebar Navigation
Three sections:
- **World** — entity browser and profiles
- **Writer** (active pill) — the primary writing workspace
- **Boards** — media production (v2)

### World Section
Accessed by clicking "World" in the left sidebar. Has its own horizontal sub-tabs:
- **World** — world parameters (principles, tech level, lore, geography)
- **Characters** — list of all characters; click to open full profile
- **Locations** — list of all locations; click to open profile
- **Factions** — list of all factions; click to open profile
- **Props** — list of all props; click to open profile

Each entity profile shows: image slot (Upload / Generate), Summary, Appearance, Physiology, Tendencies, Relationships, Language — all as editable text areas with a "Saved" status indicator.

### Writer Section — Three Tab Views

The Writer section has a top nav with three tabs: **Scripts | Chronograph | Prompts**. These are completely separate views — NOT a split panel. The breadcrumb below the tabs shows the current scope (Series > Season > Episode).

---

#### Scripts Tab

At **Series scope** ("Series>"):
- Left column: "Series - Summary" card (auto-generated project description)
- Right grid: "Outline - Season X" cards (one per season), each editable. Click + to add a season.
- Right sidebar: Entities (Character tag, Prop tag, Location tag, Faction tag) + Narratives section

At **Episode scope** ("Series>Season>Episode 1>Script"):
- Left column: "Episode - Summary" + "Title" with summary text
- Right column: full script prose with inline color-coded notation:
  - `(f) description (f)` — green text: frame/visual description
  - `(a) question/action (a)` — yellow text: active beat prompts or AI questions
  - `[[ beat point ]]` — red text: beat markers
  - `//r` line — scene break divider
- Right sidebar: Entities tags (Character, Prop, Location, Faction) + Narratives

**Morpheus AI Copilot** (within Scripts tab):
- Triggered from within the script (inline yellow `(a)` prompt or clicking an action)
- Opens as a modal dialog: "Morpheus — Context Aware Assistant"
- Shows the current context path (Series → Season → Episode)
- Displays 2 suggestion variants (dark olive = "thoughts", green = "insights")
- Actions: "Insert to Script", "Revise", "Dismiss"
- Also available as a persistent chat panel on the left sidebar: "Ask Gemini…" input

---

#### Chronograph Tab

The Chronograph is a **narrative intensity line graph** — NOT a Gantt timeline with blocks.

**Structure:**
- Color spectrum axis on the left (orange = high intensity/importance, cyan = low)
- X-axis: story units at current scope level (Season for Series scope, Episode for Season scope, Beat for Episode scope)
- Each narrative thread is a **colored line** connecting dot nodes at each story unit
  - Examples: Main Plot (green), Mel and Lin Romance (pink), Lu Xian's Finances (teal), Min Zhoe Debt Collector (gold)
- Large yellow-ringed dot = current position cursor
- Red vertical line = a position marker (current read/write position)

**Interaction:**
- Click a dot node → opens the Details panel below the graph
- Change scope by changing the breadcrumb (Series > → Season > → Episode >)
- Right sidebar: Narrative thread tags (colored pills, one per thread) + Characters section

**Details Panel** (below the graph):
- Shows "Details > [path] > [narrative thread name]"
- Text area for the point's content (editable)
- "Board Image" slot — image placeholder for media generation

---

#### Prompts Tab

The Prompts tab is a **beat-level media generation interface** — the bridge between the script and the Lucid Board.

**Structure:**
- Left column: "Series - Summary" (same as Scripts tab)
- Right grid: "Prompt - Season X > Episode X > Beat X" cards, one per beat
- Each prompt card:
  - Editable text area with the beat's content/prompt
  - Three action icons: book (text), camera (video), music note (audio)
  - Click + to add a new beat prompt

- Top right: "Generate Prompts" button — auto-generates prompts for all beats from the script
- Right sidebar: Entities + Narratives

**Note:** This tab may qualify for v1 inclusion given it's already designed — confirm scope with user.

---

## v1 Feature Scope — What's IN

| Feature | v1 Status | Notes |
|---------|-----------|-------|
| Script Upload (MD, TXT, PDF) | IN | Core bootstrap entry |
| Pitch entry (text → seed world) | IN | Easy reach — LLM from Grok |
| Entity Graph extraction | IN | Ports from POC |
| Point Graph extraction | IN | New layer on top of POC |
| Narrative Graph extraction | IN | Ports from POC narrative engine |
| Project Graph aggregation | IN | New integration layer |
| Parallel cascade execution | IN | User-confirmed |
| Bootstrap Review screen | IN | World preview before workspace |
| Script Writer (tiered Points) | IN | Primary editing surface |
| Chronograph (interactive) | IN | Draggable sockets, thread tracks |
| Entity System (all 4 types) | IN | Characters, Locations, Factions, Props |
| World Parameters | IN | Top-level entity: rules, lore, eras |
| AI Copilot (prose generation) | IN | Top-down + bottom-up |
| Entity auto-tagging in writer | IN | Easy reach |
| Grain Points (/f/, /b/, /s/) | IN (basic) | Notation support, no deep grain UI |
| Story View (hierarchy browser) | IN | Collapsible tier view |

## v1 Feature Scope — What's OUT (v2)

| Feature | Reason Deferred |
|---------|----------------|
| Lucid Board (media generation) | User explicitly said v2 |
| Image / video / dialogue gen | Lucid Board dependency |
| Comic page / storyboard export | Lucid Board dependency |
| Multi-user collaboration | Infrastructure complexity |
| Real-time co-editing | Same |
| Deep grain view (frame-level) | Chronograph performance risk |
| Re-extraction (live pipeline) | v1: bootstrap only; v1.1: re-run |

---

## Data Flow — Upload to Writer

```
1. User uploads script.md
   ↓
2. Ingest (existing POC)
   → Segment script into token-bounded chunks
   → Save segments + token counts

3. Entity Graph (parallel start)
   → Lint + normalize naming
   → Extract: characters, locations, factions, props, world params
   → Resolve + deduplicate entities
   → Output: entity_registry + entity_profiles in DB

4. Point Graph (starts when Entity done)
   → 7-phase cascade: world → locations → factions → characters → props → narratives → structure
   → Each phase gets prior phase outputs as context
   → Output: structure table (Series → Scene), narrative table, plot_points

5. Narrative Graph (partial: starts with Entity, completes after Point)
   → Graph engine: PageRank, betweenness, community detection, temporal positioning
   → Dialogue analysis, emotion edges, tension curve
   → Character arc classification, story roles, conflict pairs
   → Output: graph_signals, narrative_anchors, character_arcs, story_roles tables

6. Project Graph (runs after all three)
   → Aggregate entity profiles + point structure + narrative signals
   → Build Chronograph data: timeline positions per point, thread assignments
   → Output: chronograph_data (positions, thread_id, entity_references)

7. Bootstrap Review
   → UI renders: entity counts + Chronograph preview
   → User reviews, edits low-confidence items, confirms

8. Permanent Workspace
   → Script Writer loads point hierarchy from structure table
   → Chronograph loads from chronograph_data
   → Entity sidebar loads from entity_registry
   → User writes, Chronograph updates on point edits
```

---

## Screen Inventory — v1 vs v2

### v1 Screens (ship with launch)

1. **Landing / New Project** — project name, upload or pitch entry
2. **Bootstrap Progress** — four graph stages with live status, estimated time
3. **Bootstrap Review** — entity summary, Chronograph preview, confirm/edit before workspace
4. **Main Workspace** — split: Script Writer (left) + Chronograph (right/bottom overlay)
5. **Story View** — collapsible tier hierarchy of all points (can live within workspace)
6. **Point Editor** — inline within Script Writer: edit title, summary, entity references, tier
7. **Entity Browser** — sidebar: World → Characters → Locations → Factions → Props
8. **Character Profile** — full profile card: identity, appearance, psychology, relationships
9. **Location Profile** — description, type, inhabitants, significance
10. **Faction Profile** — goals, hierarchy, members, relationships
11. **Prop Profile** — description, history, significance
12. **World Profile** — principles, tech level, lore, geography
13. **Narrative Thread View** — list of all threads with connected points (accessed from Chronograph)
14. **Project Settings** — name, API key config, export options
15. **Auth / Account** — login, register, project list

### v2 Screens (defer)

16. **Lucid Board** — canvas for media generation
17. **Media Prompt Builder** — attach entity refs to generation prompts
18. **Export Suite** — storyboard, comic, screenplay formats
19. **Grain View** — frame-level notation editor
20. **Collaboration** — invite, co-editing
21. **Analytics** — narrative analytics dashboard
22. **Version History** — point edit history

---

## Known Risks (Concept Phase)

| Risk | Severity | Mitigation |
|------|----------|-----------|
| Chronograph interactive rendering | HIGH | Forge to evaluate React Flow vs Canvas — recommend one before build starts |
| Parallel cascade orchestration | MEDIUM | Forge to design job queue with clean dependency contracts |
| Point Graph is new (not in POC) | MEDIUM | POC has extraction phases but not a distinct "Point Graph" layer — Forge must define this schema |
| Bootstrap time UX | LOW | Progress screen manages expectation; Forge to estimate latency |

---

## What This Is NOT

- Not a novel-writing app (no free prose entry without structure)
- Not a project management tool (no tasks, deadlines, team)
- Not a screenplay formatter (no Final Draft / Celtx export in v1)
- Not a real-time collaboration tool (v1 is single-user)
