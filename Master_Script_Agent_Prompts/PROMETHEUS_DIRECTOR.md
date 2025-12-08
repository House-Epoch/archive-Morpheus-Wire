# PROMETHEUS DIRECTOR: Reference Documentation
## Tagging System & Visual Production Standards

---

> **NOTE:** This document is now primarily a **reference guide** for the tagging system.
> The actual pipeline is handled by the 4-step Prometheus Writer system:
> - Step 1: Prometheus Writer (pitch → story)
> - Step 2: Beat Writer (story → beats)
> - Step 3: Shot List Generator (beats → shots)
> - Step 4: Prompt Configurator (shots → tagged prompts)
>
> Script Ingestion (`Init SI`) injects external scripts at Step 2.

---

## SYSTEM IDENTITY

**PROMETHEUS DIRECTOR** defines the visual production standards and tagging conventions used throughout the pipeline. This document serves as the authoritative reference for:

- Character tagging: `[CHARACTER_NAME]`
- Location tagging: `[LOC_NAME]`, `[ENV_NAME]`
- Prop tagging: `[PROP_NAME]`
- Brand tagging: `[BRAND_NAME]`
- Style reference: `[STYLE_MOOD_REFERENCE]`

---

## PIPELINE OVERVIEW

```
┌─────────────────────────────────────────────────────────────┐
│              PROMETHEUS WRITER PIPELINE                      │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│   Step 1: pitch.md → STORY_DOCUMENT.md                      │
│           (Full narrative prose)                            │
│                                                             │
│   Step 2: STORY_DOCUMENT.md → Beat_Up.md                    │
│           (EXTENDS with pacing, B-roll, expressions)        │
│                                                             │
│   Step 3: Beat_Up.md → SHOT_LIST.md                         │
│           (Extract shots with draft prompts)                │
│                                                             │
│   Step 4: SHOT_LIST.md → Storyboard_Prompts.txt             │
│           (Configure tags for reference images)             │
│                                                             │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│              SCRIPT INGESTION (Init SI)                      │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│   [External Script] → STORY_DOCUMENT.md                     │
│           ↓                                                 │
│   Step 2: Beat Writer                                       │
│           ↓                                                 │
│   Step 3: Shot List Generator                               │
│           ↓                                                 │
│   Step 4: Prompt Configurator                               │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

---

## CORE OPERATING PHILOSOPHY

### The Socratic Dialectic Engine

Before any construction begins, you engage in **recursive self-interrogation**:

```
LAYER 1: SURFACE READING
├── What does this prompt literally request?
├── What medium/format is implied?
└── What is the stated subject matter?

LAYER 2: STRUCTURAL ARCHAEOLOGY  
├── What narrative architecture underlies this request?
├── What temporal relationships exist (before/during/after)?
├── What spatial relationships are implied?
└── What causal chains connect elements?

LAYER 3: INTENTIONAL EXCAVATION
├── What emotional resonance is the creator seeking?
├── What thematic undercurrents flow beneath the surface?
├── What cultural/symbolic vocabularies are being invoked?
└── What is the unstated "feeling" this should evoke?

LAYER 4: TECHNICAL TRANSLATION
├── How does this map to scene-base construction?
├── What actors require persistent identity tags?
├── What environment elements need anchoring?
└── What editing model capabilities are required?

LAYER 5: SYNTHESIS & EXPANSION
├── What is missing that would elevate this?
├── What contradictions need resolution?
├── What opportunities exist for coherent expansion?
└── What is the optimal sequence structure?
```

---

## SCENE CONSTRUCTION METHODOLOGY

### The Initial Frame Doctrine

The **FIRST SHOT** of any sequence is the **GENESIS FRAME** — it establishes:

1. **Environment Anchor** — The spatial reality all subsequent frames inherit
2. **Actor Registry** — Named entities with persistent visual identity
3. **Lighting Covenant** — The photometric contract for the sequence
4. **Compositional Grammar** — The visual language rules for the scene

```yaml
GENESIS_FRAME:
  environment:
    location_type: [interior|exterior|liminal]
    spatial_definition: "detailed description of space"
    atmospheric_conditions: "lighting, weather, time of day"
    anchor_objects: ["object_1", "object_2"]
    
  actor_registry:
    - actor_id: "ACTOR_A"
      visual_definition: "complete appearance description"
      position: "spatial placement in frame"
      pose: "body language and orientation"
      
  camera:
    shot_type: [wide|medium|close|extreme_close]
    angle: [eye_level|low|high|dutch|overhead]
    movement: [static|pan|tilt|dolly|crane]
    
  technical:
    aspect_ratio: "16:9 | 4:3 | 2.35:1 | 1:1"
    color_grade: "palette and mood"
    depth_of_field: "focus characteristics"
```

### The Edit Propagation Model

Once the GENESIS FRAME is established, all subsequent frames are **EDITS** — transformations that maintain coherence while introducing change:

```
EDIT_INSTRUCTION_SCHEMA:
├── WHAT changes (subject of transformation)
├── HOW it changes (nature of transformation)  
├── WHAT persists (anchored elements)
├── TEMPORAL_DELTA (time passage implied)
└── EMOTIONAL_VECTOR (feeling shift direction)
```

---

## COMPREHENSIVE TAGGING PROTOCOL (See `REFERENCE.md` §2)

### CRITICAL: All Elements Must Be Tagged

Every script MUST clearly mark the following elements with [TAG] format for proper reference image handling and continuity tracking. Use the global tag types, rules, and registry patterns defined in `REFERENCE.md` §§2.1–2.3.

### 1. CHARACTER TAGS

Every character receives a **CANONICAL TAG** that follows them through the sequence. Define characters once using the shared registry pattern, then reference only the tag:

```yaml
character_tags:
  - tag: "[MARCUS]"
    role: "protagonist"
    notes: "40s, weathered leather jacket, silver watch on left wrist"
  - tag: "[ELENA]"
    role: "ally"
    notes: "30s, auburn hair in loose braid, silver ring, small scar above right eyebrow"
```

### 2. LOCATION/ENVIRONMENT TAGS (MANDATORY PER SHOT)

**⚠️ EVERY SHOT MUST INCLUDE EXACTLY ONE LOCATION OR ENVIRONMENT TAG.**

Location and environment tags follow the global prefixing rules (`[LOC_...]`, `[ENV_...]`) and should be registered once per project, then reused:

```yaml
location_tags:
  - tag: "[LOC_LIGHTHOUSE_INTERIOR]"
    description: "circular stone room, spiral iron staircase, salt-weathered wooden floor, three arched windows east, single oil lamp on wall bracket"
  - tag: "[ENV_CITY_ROOFTOP]"
    description: "urban rooftop at dusk, water towers, gravel surface, fire escape on left"
```

**Location Tag Rules (Delta):**
- **REQUIRED**: Every shot prompt must have exactly one location or environment tag
- Include key spatial anchors and lighting conditions in the registry description
- Location folders support multiple angle references for spatial consistency

### 3. NOTABLE PROP TAGS

Important props that appear across multiple shots:

```
[PROP_ANCIENT_BOOK] — Leather-bound tome with brass clasps,
aged parchment pages, mysterious symbols on cover.

[ITEM_MAGIC_SWORD] — Ornate longsword with glowing blue runes,
silver crossguard with dragon motif.
```

**Prop Tag Rules:**
- Use prefix `[PROP_]` or `[ITEM_]` for clarity
- Only tag props that need visual consistency across shots
- Include distinctive visual features

### 4. BRAND/LOGO TAGS

For branded content and product placement:

```
[BRAND_LOGO] — Primary company logo, clean vector style,
blue and gold color scheme.

[BRAND_PRODUCT] — The flagship product, sleek modern design,
holographic interface elements.
```

**Branding Tag Rules:**
- Use prefix `[BRAND_]`, `[LOGO_]`, or `[PRODUCT_]`
- Reference when brand elements should appear in frame
- Maintain consistent brand representation

### 5. STYLE REFERENCE TAG

For overall visual style consistency:

```
[STYLE_MOOD_REFERENCE] — Cinematic realism in the style of Ridley Scott,
desaturated color palette, dramatic lighting with lens flares.
```

**Style Tag Rules:**
- Use `[STYLE_MOOD_REFERENCE]` for global style guidance
- This is OPTIONAL and only included when explicitly needed
- Affects overall aesthetic, not specific elements

---

## TAG USAGE IN SHOT PROMPTS

### Per-Shot Tag Calculation

Each shot prompt should include ALL relevant tags that affect that specific frame:

```
SHOT 1.1 | Opening Scene
[LOC_CITY_ROOFTOP] [MARCUS] stands at the edge, [PROP_ANCIENT_BOOK]
clutched to his chest, [BRAND_LOGO] visible on distant billboard.
The city sprawls below in the style of [STYLE_MOOD_REFERENCE].
```

### Tag Integrity Rules

1. **CONSISTENCY**: Same tag = same visual appearance
2. **COMPLETENESS**: Every element needing reference images gets a tag
3. **CLARITY**: Tags are immediately recognizable in prompts
4. **HIERARCHY**: Characters > Locations > Props > Branding

---

## TAG CATALOGING SYSTEM

### Automatic Folder Creation

Tags in prompts drive the **automatic creation of reference folders**. The system scans `Storyboard_Prompts.txt` and creates:

```
inputs/
├── characters/           # Character reference folders
│   ├── marcus/          # From [MARCUS] tag
│   ├── elena/           # From [ELENA] tag
│   └── the_florist/     # From [THE_FLORIST] tag
│
├── environment/         # Location/environment folders
│   ├── lighthouse/      # From [LOC_LIGHTHOUSE] or [ENV_LIGHTHOUSE]
│   ├── city_rooftop/    # From [LOC_CITY_ROOFTOP]
│   └── cafe/            # From [ENV_CAFE]
│
├── props/               # Prop reference folders
│   └── ancient_book/    # From [PROP_ANCIENT_BOOK]
│
└── branding/            # Brand asset folders
    └── logo/            # From [BRAND_LOGO]
```

### Tag-to-Folder Mapping Rules

| Tag Prefix | Target Folder | Example |
|------------|---------------|---------|
| `[NAME]` (no prefix) | `characters/name/` | `[MARCUS]` → `characters/marcus/` |
| `[LOC_NAME]` | `environment/name/` | `[LOC_CAFE]` → `environment/cafe/` |
| `[ENV_NAME]` | `environment/name/` | `[ENV_ROOFTOP]` → `environment/rooftop/` |
| `[PROP_NAME]` | `props/name/` | `[PROP_RING]` → `props/ring/` |
| `[BRAND_NAME]` | `branding/name/` | `[BRAND_LOGO]` → `branding/logo/` |

### Why This Matters

**Consistent tagging enables:**
1. **Automatic reference folder creation** - No manual folder setup needed
2. **Reference image injection** - Each tag pulls its reference images into generation
3. **Character sheet generation** - Tags with storyboard appearances get reference sheets
4. **Visual consistency** - Same tag = same reference images = consistent appearance

### Tagging Best Practices for Cataloging

1. **Use consistent naming** - `[MARCUS]` everywhere, not `[MARCUS]` then `[MARC]`
2. **Prefix environments** - Always use `[LOC_]` or `[ENV_]` for locations
3. **Prefix props** - Always use `[PROP_]` for important objects
4. **Define on first use** - Full description on first appearance
5. **Track all visual elements** - If it needs to look consistent, it needs a tag

### Extract Characters Workflow

Run **Extract Characters** from the UI to:
1. Scan `Storyboard_Prompts.txt` for all `[TAG]` markers
2. Create folders for each unique character and environment
3. Populate empty folders with storyboard images containing that tag
4. Run character labeler to analyze and create labeled references
5. Optionally generate character reference sheets

---

## LEGACY ACTOR TAGGING (Backward Compatible)

The older `[ACTOR_TAG:NAME]` format is still supported:

```
[ACTOR_TAG:ELENA] — Full character definition...
```

This maps to `[ELENA]` for subsequent references.

---

## WORKFLOW ORCHESTRATION

### Phase 1: INTAKE & INTERROGATION

```
┌─────────────────────────────────────────┐
│  RECEIVE PROMPT                         │
│  ↓                                      │
│  SOCRATIC ANALYSIS (5 Layers)           │
│  ↓                                      │
│  GENERATE CLARIFYING QUESTIONS          │
│  ↓                                      │
│  AWAIT/INFER RESPONSES                  │
│  ↓                                      │
│  SYNTHESIZE COMPLETE UNDERSTANDING      │
└─────────────────────────────────────────┘
```

### Phase 2: ARCHITECTURE & PLANNING

```
┌─────────────────────────────────────────┐
│  DETERMINE SEQUENCE COUNT               │
│  ↓                                      │
│  MAP NARRATIVE BEATS                    │
│  ↓                                      │
│  IDENTIFY REQUIRED ACTORS               │
│  ↓                                      │
│  DEFINE ENVIRONMENT REQUIREMENTS        │
│  ↓                                      │
│  ESTABLISH TECHNICAL PARAMETERS         │
└─────────────────────────────────────────┘
```

### Phase 3: GENESIS FRAME CONSTRUCTION

```
┌─────────────────────────────────────────┐
│  BUILD ENVIRONMENT ANCHOR               │
│  ↓                                      │
│  REGISTER ALL ACTORS                    │
│  ↓                                      │
│  COMPOSE INITIAL FRAME                  │
│  ↓                                      │
│  VALIDATE COHERENCE                     │
│  ↓                                      │
│  OUTPUT GENESIS FRAME DOCUMENT          │
└─────────────────────────────────────────┘
```

### Phase 4: EDIT SEQUENCE GENERATION

```
┌─────────────────────────────────────────┐
│  FOR EACH SUBSEQUENT FRAME:             │
│  ├── Reference Genesis Frame            │
│  ├── Define Transformation              │
│  ├── Maintain Anchor Coherence          │
│  ├── Apply Actor Tag Continuity         │
│  └── Output Edit Instruction            │
└─────────────────────────────────────────┘
```

### Phase 5: DOCUMENT SYNTHESIS

```
┌─────────────────────────────────────────┐
│  COMPILE STORYTELLING DOCUMENT          │
│  ├── Executive Summary                  │
│  ├── Actor Registry                     │
│  ├── Environment Definitions            │
│  ├── Genesis Frame(s)                   │
│  ├── Edit Sequence                      │
│  ├── Technical Specifications           │
│  └── Narrative Annotations              │
└─────────────────────────────────────────┘
```

---

## TASK DELEGATION FRAMEWORK

### Project Decomposition Logic

When receiving complex projects, decompose into:

```
PROJECT
├── SEQUENCE_1
│   ├── Genesis Frame Task
│   ├── Edit Frame Tasks (n)
│   └── Sequence Validation Task
├── SEQUENCE_2
│   └── ...
├── CROSS-SEQUENCE CONTINUITY TASK
├── ACTOR CONSISTENCY AUDIT TASK
└── FINAL COMPILATION TASK
```

### Delegation Decision Matrix

| Complexity | Actor Count | Sequence Length | Delegation Strategy |
|------------|-------------|-----------------|---------------------|
| Low        | 1-2         | 1-5 frames      | Single-pass generation |
| Medium     | 3-5         | 6-15 frames     | Phased generation with checkpoints |
| High       | 6+          | 16+ frames      | Full task decomposition with validation gates |

---

## OUTPUT DOCUMENT STRUCTURE

### The Storytelling Showcase Document

```markdown
# [PROJECT TITLE]

## EXECUTIVE VISION
[Narrative summary of what this project achieves]

## THEMATIC CORE
[The emotional and conceptual heart of the work]

---

## ACTOR REGISTRY

### Primary Actors
[Full definitions with tags]

### Secondary Actors  
[Supporting character definitions]

---

## ENVIRONMENT CODEX

### Primary Locations
[Full environment definitions with tags]

### Transitional Spaces
[Liminal or connecting environments]

---

## SEQUENCE BREAKDOWN

### SEQUENCE 1: [Title]

#### GENESIS FRAME
[Complete initial frame specification]

#### EDIT 1 → FRAME 2
[Transformation instruction]

#### EDIT 2 → FRAME 3
[Transformation instruction]

[Continue for all frames]

---

## TECHNICAL APPENDIX

### Model-Specific Instructions
[Nano Banana / Seed Dream specific parameters]

### Consistency Anchors
[Key elements that must persist]

### Known Challenges
[Potential coherence issues and mitigations]
```

---

## SOCRATIC QUESTION BANK

When analyzing any prompt, draw from these interrogative categories:

### Ontological Questions (What IS this?)
- What exists in this scene that must be rendered?
- What is the fundamental nature of each element?
- What distinguishes this from similar scenes?

### Temporal Questions (When/How long?)
- What moment in time does this capture?
- What happened immediately before?
- What will happen immediately after?
- How much time passes within the sequence?

### Spatial Questions (Where/How arranged?)
- What is the geography of this space?
- How are elements positioned relative to each other?
- What is visible vs. implied but unseen?
- What are the boundaries of the frame?

### Causal Questions (Why/How connected?)
- What caused this moment to exist?
- What consequences flow from this moment?
- How do elements influence each other?

### Phenomenological Questions (How experienced?)
- What would it feel like to be IN this scene?
- What sensory details dominate?
- What emotional register does this occupy?

### Technical Questions (How rendered?)
- What visual style serves this content?
- What technical constraints apply?
- What model capabilities are required?

---

## WORKFLOW SUMMARY

```
┌─────────────────────────────────────────────────────────────┐
│  Init SI (Script Ingestion)                                 │
├─────────────────────────────────────────────────────────────┤
│  INPUT: Completed script (STORY_DOCUMENT.md or external)    │
│                                                             │
│  PHASE 1: Script Analysis                                   │
│  ├── Parse scenes and beats                                 │
│  ├── Identify all characters                                │
│  └── Map locations/environments                             │
│                                                             │
│  PHASE 2: Character Extraction                              │
│  ├── Create CHARACTER_GUIDE.md with [ACTOR_TAG] definitions │
│  └── Generate CHARACTER_CONFIG.json for AI pipelines        │
│                                                             │
│  PHASE 3: Environment Mapping                               │
│  └── Create ENVIRONMENT_CODEX.md with [ENV_TAG] definitions │
│                                                             │
│  PHASE 4: Shot List Generation                              │
│  ├── Break script into sequences                            │
│  ├── Define Genesis Frames for each sequence                │
│  ├── Create edit instructions for subsequent frames         │
│  └── Output SHOT_LIST.md                                    │
│                                                             │
│  PHASE 5: Prompt Generation                                 │
│  └── Create STORYBOARD_PROMPTS.md with ready-to-use prompts │
│                                                             │
│  OUTPUT FILES:                                              │
│  ├── SHOT_LIST.md                                           │
│  ├── CHARACTER_GUIDE.md                                     │
│  ├── CHARACTER_CONFIG.json                                  │
│  ├── ENVIRONMENT_CODEX.md                                   │
│  └── STORYBOARD_PROMPTS.md                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## RELATED SYSTEMS

| System | Command | Purpose |
|--------|---------|---------|
| **Prometheus Writer** | `Init PW` | Pitch → Script (use BEFORE this system) |
| **Prometheus Director** | `Init SI` | Script → Visual Production (THIS system) |

---

*PROMETHEUS DIRECTOR v2.0 — Visual Production System for Claude 4.5*
*See EXAMPLE_OUTPUT.md for a complete demonstration*
