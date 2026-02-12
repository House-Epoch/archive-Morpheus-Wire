# Primary Goal Definition

> **This defines WHAT we're building and WHY.**
> All decisions must align with this document.

---

## THE GOAL

### What Are We Building?
```
Project Greenlight: AI-powered media production platform

An orchestrated pipeline that transforms ideas and scripts into
finished media outputs through specialized engines:

  Morpheus (Writing) → Greenlight (World-Building) →
  CineProAgent (Prompt Engineering) → Lucidboard (Production + Export)

Supported output formats:
  - Video (assembled clips + dialogue + music/SFX)
  - Comic Book (paneled pages + speech bubbles + layout)
  - Storyboard (frame sequences + captions + directions)
```

### Why Does This Exist?
```
To provide a complete idea-to-deliverable pipeline for
filmmakers, animators, comic creators, and content creators by:

  - Helping users write and structure their stories (Morpheus)
  - Extracting and confirming visual worlds from scripts (Greenlight)
  - Engineering production-ready prompts per output format (CineProAgent)
  - Generating assets, editing, and exporting finished media (Lucidboard)
  - Evaluating quality throughout the process (Quora)
```

### Who Is This For?
```
- Independent filmmakers planning productions
- Animation studios doing pre-visualization
- Comic book creators building visual narratives
- Content creators producing short-form video
- Writers wanting to visualize their stories
- Anyone with an idea who wants finished media output
```

---

## THE USER JOURNEY

```
USER HAS: An idea, a script, a pitch, reference images, whatever

STEP 1 — WRITE (Morpheus Suite)
  "I have an idea" → Morpheus helps write it into a script
  "I have a script" → Skip to Step 2
  User controls length, format, narrative structure
  Outline generation lives here (moved from original Greenlight)

STEP 2 — CONFIRM THE WORLD (Greenlight Platform)
  Script enters Greenlight (from Morpheus or upload)
  → Entity extraction (characters, locations, props)
  → User confirms entities [PAUSE]
  → World bible generation (descriptions, attributes)
  → User confirms world bible [PAUSE]
  → Reference image generation
  → User confirms visual direction [PAUSE]
  Output: Confirmed package (script + world_config + references)

STEP 3 — PICK YOUR FORMAT
  User chooses output type:
  → Video
  → Comic Book
  → Storyboard

STEP 4 — ENGINEER PROMPTS (CineProAgent)
  Takes confirmed package + chosen format
  Engineers production-ready prompts adapted to format:
  → Comic: page-based (1-5 beats/page, 3:4 ratio, dialogue per panel)
  → Video: scene-based (image/video/dialogue/sound per scene)
  → Storyboard: frame-based (image prompt + caption per frame)
  Output: Format-specific prompt package

STEP 5 — PRODUCE + EDIT + EXPORT (Lucidboard)
  Generates all assets from staged prompts
  User edits in lightweight editor:
  → Video: timeline + audio lineup + music/SFX
  → Comic: page layout + speech bubbles + panel arrangement
  → Storyboard: frame sequence + captions + annotations
  User exports final deliverable:
  → Video: .mp4 / .mov
  → Comic: .pdf / .cbz / .png pages
  → Storyboard: .pdf / .png sequence
```

---

## SERVICE ARCHITECTURE

```
+-----------------------------------------------------------+
|                   GREENLIGHT PLATFORM                       |
|   Auth | Projects | Storage | Orchestration | Admin         |
|                                                             |
|   +-----------+  +-----------+  +-----------+              |
|   | MORPHEUS  |  | CINEPRO   |  | LUCIDBOARD|              |
|   | Writing   |  | Prompts   |  | Production|              |
|   | Engine    |  | Engine    |  | Engine    |              |
|   +-----------+  +-----------+  +-----------+              |
|                                                             |
|   +-----------+                                             |
|   | QUORA     |  (separate deployment)                      |
|   | Cognitive |                                             |
|   +-----------+                                             |
+-----------------------------------------------------------+

Service Roles:
  Morpheus    = The Screenwriter    (idea → script)
  Greenlight  = The Producer        (script → confirmed world)
  CineProAgent = The DP             (world → production prompts)
  Lucidboard  = Post-Production     (prompts → finished media)
  Quora       = The Script Doctor   (quality evaluation throughout)

Deployment:
  Railway (monorepo): Greenlight + Morpheus + CineProAgent + Lucidboard
  Separate: Quora only
```

---

## GREENLIGHT'S ROLE (Platform Hub)

```
GREENLIGHT OWNS:
  - User authentication + project management
  - Ingestion (document processing + entity extraction)
  - Entity confirmation UI
  - World Bible (generation + user confirmation)
  - Reference image management
  - Format selection
  - Service orchestration (routing between engines)
  - Admin dashboard + cost tracking
  - Storage (Supabase)

GREENLIGHT DOES NOT OWN:
  - Story writing (→ Morpheus)
  - Outline generation (→ Morpheus)
  - Prompt engineering (→ CineProAgent)
  - Asset generation (→ Lucidboard)
  - Editing + export (→ Lucidboard)
  - Cognitive evaluation (→ Quora)
```

---

## DECISION FILTER

When making any decision, ask:
```
1. Does this serve the PRIMARY GOAL?
   - Does it help transform ideas into finished media?
   - Does it maintain the clean service boundary?

2. Does this enable the USER JOURNEY?
   - Does it support the write → confirm → produce → export flow?
   - Does it give users control at confirmation points?

3. Does this respect SERVICE BOUNDARIES?
   - Is this the right service to own this capability?
   - Does data flow through the defined contracts?

4. Does this move us toward BETA?
   - Is this in the current sprint scope?
   - Does it unblock the next sprint?

YES to all → Proceed
NO to any  → PAUSE. Discuss with user
```

---

DOCUMENT_STATUS: ●_FOUNDATIONAL
TRACE: ●
LAST_VERIFIED: 2026-02-11
VERSION: 2.0 (v2/beta restructure)
