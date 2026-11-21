# POC Review — Lucid Lines AI
**Produced by:** Muse | **Date:** 2026-03-12 | **Phase:** Idea

---

## What the POC Is

Lucid Lines AI is a narrative world-building tool for writers and creators. It ingests raw scripts (MD, TXT, PDF) and builds a structured world model — extracting characters, locations, factions, props, narratives, and story structure — then runs a full graph analysis layer on top to compute entity importance, relationships, tension curves, and character arcs.

The POC is a TypeScript/Node.js CLI application backed by SQLite. All AI calls go to xAI Grok 4-1-Fast via an OpenAI-compatible endpoint.

---

## Core Capabilities (What the POC Can Do)

### 1. Script Ingestion & Cleaning
- Parse MD, TXT, PDF into token-bounded chunks
- Detect naming variants / inconsistencies via regex heuristics
- LLM-verify variant groups (merge, blocklist, review)
- CAPS-tag confirmed entities in cleaned script
- **Cost:** ~$0.005 per script

### 2. 7-Phase Entity Extraction Pipeline
Each phase cascades prior outputs as context, ensuring consistency:
1. World Parameters (rules, tech, geography, customs)
2. Locations
3. Factions
4. Characters (full profiles: identity, psychology, arcs, relationships)
5. Props
6. Narratives (plot threads, plot points)
7. Structure (Series → Season → Episode → Act → Scene)

- **Cost:** ~$0.03–0.10 per 1K tokens (Grok 4-1-Fast rates)

### 3. Graph Engine
- PageRank (structural importance)
- Betweenness centrality (bridge characters)
- Degree centrality
- Community detection (Louvain modularity)
- Temporal positioning (when entities enter/peak/exit)
- Scene co-presence matrix
- Dialogue analysis with 7 emotion categories
- Composite importance score (5-factor weighted)

### 4. Narrative Intelligence
- Tension curve computation
- Narrative anchors (turning points, climaxes)
- Character arc classification (growth/fall/static/cyclical)
- Story role assignment (protagonist, antagonist, mentor, foil, catalyst)
- Conflict pair tracking
- Thematic thread extraction

### 5. Resolve Pipeline
- Entity type auditing (confirm/ambiguous/noise)
- Alias detection and merging
- Scene boundary detection

---

## Technology Stack
| Layer | Technology |
|-------|-----------|
| Runtime | Node.js + TypeScript |
| Database | SQLite (better-sqlite3, WAL mode) |
| LLM | xAI Grok 4-1-Fast (OpenAI-compatible) |
| Validation | Zod |
| CLI | Commander.js |
| Graph Algorithms | Custom implementations |

---

## What the Draw.io Diagram Shows

The context diagram describes the **intended UI layer** on top of this engine. Key concepts:

### Tiered Story Hierarchy
- Series → Seasons → Episodes → Scenes → **Grain Points** (prose-level)
- Grain notation: `/f/` (frame), `/b/` (beat), `/s/` (scene)
- Each tier telescopes: shows summaries of children

### Major UI Components
1. **Chronograph** — Visual timeline of all entities, points, and narrative threads
2. **Story View** — Narrative-focused alternative view
3. **Point Editor** — Scope/tier editor, narrative highlighting, timeline positioning
4. **Board** — Canvas for arranging points, attaching entities, media generation
5. **Entity Chains** — World → Characters → Locations → Factions with field-level storage
6. **Media Generation** — Submit prompts with entity references for image/video/dialogue/music

---

## Key Observations for Web Conversion

### Strengths to Preserve
- The 7-phase pipeline is clean and modular — maps well to async API endpoints
- SQLite schema is comprehensive and well-normalized — can migrate to Postgres straightforwardly
- Free + LLM hybrid approach keeps costs low and latency manageable
- The graph engine produces genuinely useful outputs for the UI (entity importance rankings, relationship clusters)

### Gaps to Fill
- Zero HTTP/API layer — all logic is CLI-only
- No user/project management layer
- No streaming support (LLM calls are batch/blocking)
- No file upload handling
- The UI design exists as mockups (Draw.io) but has no frontend implementation

### The Core Loop (What the Web App Must Support)
```
Upload script → Clean + discover entities → Extract world bible →
Resolve + audit → Graph analysis → Browse entities + relationships →
Edit / refine → Export / use for generation
```

---

## Summary

The POC is a solid, well-engineered engine. The hard AI/graph work is done. The gap between POC and deployable web app is primarily **infrastructure and UI** — an API layer wrapping the existing pipeline, a project management system, and the frontend described in the diagram. This is achievable and the POC gives the new build a significant head start.
