# LucidLines AI — Product Decisions v1
## Locked: 2026-03-03 | Session 1 Brainstorm
## Status: APPROVED — Foundation Document
## Decisions: 32 locked | 2 parked

---

## 1. PLATFORM
- **Electron desktop app**, local-first
- **Pluggable AI** — local models, API routes, MCP server plugins (Claude Code, Kimi, JetBrains, VS Code)
- App is the creative workspace + orchestration layer — does NOT ship its own LLM
- **Paid tool** — some features free with local compute, paid for API routes. Pricing TBD.
- **Audience**: Anyone making a show, feature film, or short film — hobbyist to serious

## 2. CORE PHILOSOPHIES
1. Plots are progressed by a Scene
2. Telescopic writing is fastest for planning
3. Not every narrative is shaped the same
4. AI is ambient, pull-based, never forced
5. Speed + Consistency + Coherency — user steers, AI executes

## 3. STRUCTURAL HIERARCHY
- **Series**: Series > Season > Episode > Scene
- **Feature Film**: Feature > Act > Scene
- **Short Film**: Short > Scene
- Outline mode above Scene level (cards/summaries)
- **Prose only at Scene level** (hard line)
- Higher-scope prose trickles down as AI context, not script

## 4. OWNED TERMINOLOGY
| Term | Definition |
|------|-----------|
| Plot Point | Polymorphic story event — different expression at different scopes |
| Narrative | Collection of related plot points progressing same story thread |
| Bounce | Pattern of how narratives land across episodes |
| Washing | Progressive refinement pipeline — passes adding depth |
| Nudge | Mid-wash correction (back/current/next), stackable, cumulative |
| Table Read | Fast character improv using cheap/local models |
| Dirty | Content downstream of edit needing re-wash |
| Context Bus | System assembling right context for AI at any scope |
| Frame | Atomic visual unit on the Board |

## 5. CHRONOGRAPH
- THE primary planning tool
- Interactive: drag-and-drop plot points between episodes
- Swimlanes = minimized view (simplest, persistent)
- Tension curves = expanded view
- Tension relative to last same-narrative plot point
- Scope-aware fractal zoom (series→season→episode→scene)
- Alt+click/right-click to add points on swimlanes
- Click point to edit details at current scope
- Detects: open-ended plots, conflicting timing, state changes

## 6. INLINE SCRIPT NOTATION
| Notation | Name | Function |
|----------|------|----------|
| `(f)...(f)` | Frame In/Out | Demanded visual moment — high priority frame |
| `(a)...(a)` | Ask Morpheus | Inline AI chat invocation |
| `(n)...(n)` | Narrative In/Out | Thread enters/exits scene |
| `(v)...(v)` | Visual Tone Set | Cascading visual mood/style |
| `[[...]]` | Beat Point | Story beat for Chronograph |
- Beginners ignore notation — AI handles plain prose
- Power users use notation for directorial control

## 7. MORPHEUS
- Point-and-chat ambient AI partner
- Points at any element → inherits context via Context Bus
- Conversational: confirm, suggest, then results flow into workspace
- Always available, never forced, pull-based

## 8. TABLE READ
- Actor Agents roleplay characters from Bible profiles
- Fast/local models only — cheap, disposable sketch
- User watches, steers, halts, accepts as starting point
- Preview of scene shape before Washing

## 9. WASHING
- Progressive passes: Skeleton → Flesh → Texture → Polish
- Auto-advances with ~10 second checkpoint pauses
- Progress bar with checkpoint markers
- Controls: ✓ continue (default), Nudge (back/current/next), Try Again, Halt
- Nudges stackable and cumulative
- Content live in scene — no separate inject step
- Halt = current state becomes draft

## 10. BOARD & FRAMES
- Board explicitly assigned to Scene (not automatic)
- Scene = production unit, Frame = visual atom
- Frame generation automatic, user controls via (f) notation
- Demanded frames = high priority, AI fills connective frames
- Episode Board assembles all Scene Boards in order
- Board is full video editor at episode level
- Scenes carry Boards — move on Chronograph, Board follows

## 11. MEDIA OUTPUT TYPES
| Type | Description |
|------|------------|
| Script | Exportable formatted script |
| Story Card | Single frame, no dialogue, storyboard sequential |
| Comic Card | 1-8 frames, multi-panel page with dialogue |
| Video | Motion clips with native audio |

## 12. PRODUCTION PIPELINE (Audio-First)
**Phase 1 — Audio:**
- Script → Dialogue Parser → 11Labs Voice Gen (character Voice IDs from Bible)
- Suno Music Gen (mood from scene context + tension)
- 11Labs SFX (environment/action from descriptions)
- All audio → timecode mapping → complete audio timeline

**Phase 2 — Visual:**
- Video prompts = visual + audio + timecode as ONE package
- Story Card path → Video Prompt → Video Gen
- Comic Card path → direct to Video Gen as visual reference

**Phase 3 — Sync & Assembly:**
- Generated clips already have audio (native)
- Auto lip sync check against character-timecode map
- User highlights ranges for Infinity Talk correction
- Timeline assembly → Mix → Export

## 13. WORLD BIBLE ENTITIES (APPROVED)
**Character:** Identity, Appearance, Psychology, Tendencies, Relationships, Language, Voice/Production (11Labs Voice ID), Arc, Freeform
**Location:** Identity, Description (sensory), Significance, Inhabitants, Rules, Visual Ref, Audio Profile, State Changes
**Faction:** Identity, Goals (public/hidden), Hierarchy, Members, Territories, Relationships, Resources, Visual Identity, Theme
**Prop:** Identity, Description, Significance, History, State tracking, Visual Ref, Interaction Sounds

## 14. WORLD PARAMETERS (APPROVED)
Principles, Technology, Customs & Appearance, Events, Civics, Geography, Calendar & Time, Conflict Landscape, Tone & Genre Rules

## 15. MEDIA TYPE FIELD (APPROVED)
- **Dropdown in World Bible** — project-level setting
- Inserts style prefix into ALL image generation prompts automatically
- **Options:** Live Action, Anime, 3D Animation, 2D Animation, Mixed Reality
- Affects everything: Reference Cards, Frames, Story Cards, Comic Cards, Cover Image, Moodboard
- Changing mid-project marks all visual content Dirty for optional re-wash

## 16. UI ELEMENTS
- Entity sidebar: read-only context health indicator (right side)
- Minimized Chronograph: persistent swimlane strip during writing
- Board View: only appears when Board assigned to scene
- **Board Style Panel:** read-only collapsible panel showing Project Visual Style Guide, palette, lighting, moodboard, Media Type. Edits in World Bible only.

## 17. ENTITY REFERENCE CARDS (APPROVED)
**Purpose:** Standardized multi-angle reference images — single stitched horizontal image per entity used as visual source of truth for all downstream generation.

**Character Reference Card:**
- 4 fullbody shots on neutral grey background
- Poses: Front (lead/dossier image), Left Profile, Right Profile, Back
- Stitched horizontally into single image
- Labeled with character name + entity ID on the image
- Front shot = dossier thumbnail in World Bible

**Location Reference Card:**
- 4 rotational views: North, South, East, West
- Same horizontal stitch + label format

**Prop Reference Card:**
- 2 views: Front, Back
- Same horizontal stitch + label format

**World Reference Material:**
- Premise Moodboard: generated from Visual Style + World Details/Parameters
- Cover Image: movie poster style → landing page project preview

**Usage:** Attached to generation requests for any frame where the entity is tagged. Acts as the AI's visual anchor for consistency.

**Generation:** Powered by Nana Banana 2 as default reference image backend.
**Upload Override:** User uploads own image → system generates remaining angles FROM the uploaded image as seed → complete card always results.
**Promotion:** Right-click any Board frame → "Promote to Reference Card" → mini-editor to crop/select angle → old angle archived (version history) → card rebuilt → future gen uses updated card → existing frames marked Dirty for optional re-wash.

## 18. VISUAL STYLE ASSERTION (APPROVED)
Three-layer cascade system for visual consistency:

| Layer | Scope | What It Controls |
|-------|-------|-----------------|
| Project Visual Style Guide | Global | Art direction, palette, lighting, camera language, period |
| (v) Visual Tone Cascade | Scene-local | Mood shifts, atmosphere, lighting changes within scene |
| Entity Style Locks | Per-entity | Character/location/prop appearance consistency |

**Cascade Priority (highest wins):** Entity Style Lock > (v) Tone Directive > Project Visual Style Guide
**Rule:** An entity always looks like itself (Style Lock), but scene mood (v) and project aesthetic shape everything around it.

## 19. INITIALIZATION PIPELINE (APPROVED)
**Step 1 Modal:** Project Name, Scope (Series/Feature/Short), conditional fields (Seasons+Episodes / Acts), Media Type dropdown, Genre/Tone multi-select tag picker, Import Bible button
**Step 2 Modal:** Pitch Idea textarea + file upload (scripts, images, docs)
**Processing:** Background non-blocking — spinner card in Recent row. Random dictionary of creative phrases for loading personality.
**Pipeline:** Ingestion → Isaac image analysis → Context Engine → Extract Entities → Define Narratives → Timeline Events → World Bible Population → Script Structure → Cover Image (Nana Banana 2)
**Post-Init Landing:** User opens project → World Bible already populated with auto-extracted draft entities

## 20. GALLERY TAB (APPROVED)
Account-level asset library spanning all projects.
**Sections:** Entities | Media | Bibles | Reference Cards
**Key Features:** Cross-project import/export, Bible fork (duplicate for sequel/spin-off), entity diff (compare across projects), bulk import, global search
**Entities:** Grid cards with thumbnail + name + type + source project. Import to any project as draft.
**Media:** All generated visuals (Frames, Story Cards, Comic Cards, etc.). Filterable, exportable.
**Bibles:** Full World Bible packages. Import with conflict resolution. Fork for new projects.
**Reference Cards:** All stitched cards across projects. Version history. Cross-project comparison.

## 21. MODEL PICKER SYSTEM (APPROVED)
**Three Domains:** 🧠 LLM | 🎨 Image | 🎬 Video — each with independent default selection
**Audio:** Fixed integrations (11Labs voice/SFX, Suno music) — no picker, little competition
**Connection Types:** MCP Server, API Key, Local, CLI
**Registry Wrapper:** Standardized model entries — app never talks directly to a provider
**Picker UI:** Settings → Model Configuration → three columns with add/test/configure/deprecate per model
**Per-Task Assignment:** Available in Advanced Settings from v1 — override domain default for specific pipeline tasks (Washing passes, Morpheus, Table Read, Reference Cards, Frames, Video, Isaac, Cover Image)
**Lifecycle:** Active → Deprecated → Removed. Known models manifest ships with app updates. User custom models never auto-removed.
**Isaac:** Default image analysis model, overridable in Advanced Settings

## 22. JOURNEYS TAB (DEFERRED)
RPG role game play mode. Future feature — not in initial release. Tab exists as placeholder ("Coming Soon"). Revisit after core pipeline ships.

## 23. FEATURE FILM & SHORT FILM SCOPE (APPROVED)
Same UX as Series — only structural hierarchy differs:
- **Feature Film:** Feature > Act > Scene (no Episodes, no Seasons)
- **Short Film:** Short > Scene (flattest structure)
- Board, Writer, World Bible, production pipeline, notation, Washing, Morpheus — all identical
- Chronograph adapts: Series=fractal zoom, Feature=Act swimlanes, Short=flat scene timeline
- Scope dropdown in New Project is the only branching point

## 24. DATA STORAGE (APPROVED)
**SQLite + JSON Hybrid** — Electron local-first
- **SQLite:** Structural hierarchy, relationships (many-to-many), junction tables, indexing, ordering, status/state, version history
- **JSON blobs (TEXT columns):** Prose, entity profiles, generation prompts, World Parameters, Visual Style Guide, notation data, model config
- **Project = one .db file** (portable, backupable, shareable)
- **Account = separate account.db** (Gallery index, model config, preferences)
- **Media assets = filesystem** alongside .db, referenced by path
- **Engine:** better-sqlite3 (sync, fast, Electron-friendly)
- **Migrations:** version table per .db

## 25. CONTEXT ENGINE (APPROVED)
**Three-Layer Architecture:**
1. **Manifest** — SQLite live index of all entities. Pre-computed token estimates at 3 tiers (Full/Summary/Minimal). Incremental updates on content change.
2. **Scope Filter** — Per-consumer context recipes (Washing, Morpheus, Table Read, Frame Gen, Cover Image, Narrative Analysis). Selects only what's relevant for the task.
3. **Budget Packer** — Priority waterfall fitting content into model's context window. P1 never cut → P2 compress → P3 include if room → P4 luxury. Warns user if even minimal doesn't fit.

**Transparency:** AI Verbose mode (toggle) — collapsible thinking block above responses showing what context AI received. No separate inspector panel.

**Entity Extraction:** Parser → Dedup (exact/fuzzy/ambiguous) → Profile Scaffolding (inferred fields) → Draft Entities. Continuous passive extraction during writing. Relationship + narrative extraction included.

**Trickle-Down Init Order:** World Params → Locations → Factions → Characters (physiology/phenology/clothing bounded by world) → Props → Narratives → Structure. Each phase receives all prior phases as bounding context.

**38 Total Entity Types** across 8 categories (Structural 5, World Bible 5, Narrative 3, Production 6, Reference & Style 5, Inline Notation 5, System 7, Account 2). 26 core storable types needing SQLite tables.

## 26. CONTEXT ENGINE POC (APPROVED — FIRST BUILD MILESTONE)
**Purpose:** Validate Context Engine architecture before building full Electron app.
**Test Model:** Grok 4-1-Fast (xAI API) — cheapest/fastest for rapid iteration
**Core Flow:** Real Script → Parse → 7-Phase Trickle-Down → World Bible → You Judge It
**Judge:** Simple pass/fail. LLM sanity check + human eyes. Does the World Bible represent the script? Yes = move forward. No = fix pipeline, run again.
**Budget Test:** Simulate packing at 8K / 32K / 200K context windows
**CLI Only:** ingest, extract, judge, budget-test commands. Zero UI.
**Test Scripts:**
- SHORT: `poc/scripts/pitch-flower-courtesan.md` (4KB — "The Flower and the Courtesan")
- MEDIUM: `poc/scripts/inter-knotted-s1.txt` (154KB — Inter/Knotted Season 1, user's own series)
- LARGE: `poc/scripts/batman-begins.pdf` (231KB — Batman Begins, stress test)
**API Key:** Stored in `.env` (XAI_API_KEY)
**Success = green light to build full Electron app with confidence.**

---

## PARKED (Future Sessions)
- Pricing model (handle last)
- Onboarding / first-time user flow (user working on mockup)
