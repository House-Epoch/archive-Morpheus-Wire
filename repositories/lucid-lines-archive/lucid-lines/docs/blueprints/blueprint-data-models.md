# Blueprint — Data Models & API Schema

> Forge | arch-003 | 2026-03-16 (rev 2)
> Canonical TypeScript interfaces for all Lucid Lines AI entities.
> Derived from `src/db/schema.ts`, `src/types/index.ts`, `src/context_engine/types.ts`, and `client/src/lib/api.ts`.

---

## Table of Contents

1. [Project Type Taxonomy](#1-project-type-taxonomy)
2. [User & AuthSession](#2-user--authsession)
3. [Project](#3-project)
4. [Script & SourceVersion](#4-script--sourceversion)
5. [PointGraph Hierarchy](#5-pointgraph-hierarchy)
6. [Point, ScopePoint, PointDetail](#6-point-scopepoint-pointdetail)
7. [Frame Components (GP3)](#7-frame-components-gp3)
8. [PointGraph (In-Memory Composite)](#8-pointgraph-in-memory-composite)
9. [Entity System](#9-entity-system)
10. [Character](#10-character)
11. [Location](#11-location)
12. [World Context](#12-world-context)
13. [Narrative Threads](#13-narrative-threads)
14. [Chronograph](#14-chronograph)
15. [Glyph System](#15-glyph-system)
16. [Context Engine — Extraction Types](#16-context-engine--extraction-types)
17. [Entity Resolution & Enrichment](#17-entity-resolution--enrichment)
18. [Pipeline Jobs](#18-pipeline-jobs)
19. [Image Generation](#19-image-generation)
20. [Database Relationship Map](#20-database-relationship-map)
21. [Key Enumerations](#21-key-enumerations)

---

## 1. Project Type Taxonomy

The `projectType` field drives scope-level display labels throughout the UI. The underlying data model is always CP3 / CP2 / CP1 regardless of media type.

```typescript
export type ProjectType =
  | 'series'
  | 'feature'
  | 'short_film'
  | 'comic_book'
  | 'novel'
  | 'book'

export const SCOPE_LABELS: Record<ProjectType, { cp3: string; cp2: string; cp1: string }> = {
  series:     { cp3: 'Series',     cp2: 'Season',   cp1: 'Episode'  },
  feature:    { cp3: 'Feature',    cp2: 'Act',      cp1: 'Sequence' },
  short_film: { cp3: 'Short Film', cp2: 'Act',      cp1: 'Sequence' },
  comic_book: { cp3: 'Comic Book', cp2: 'Issue',    cp1: 'Page'     },
  novel:      { cp3: 'Novel',      cp2: 'Chapter',  cp1: 'Section'  },
  book:       { cp3: 'Book',       cp2: 'Chapter',  cp1: 'Panel'    },
}
```

---

## 2. User & AuthSession

```typescript
export interface User {
  id: string            // UUID v4
  email: string         // Unique across all users
  name: string | null
  createdAt: string     // ISO-8601 with timezone
}

// Shape returned by POST /auth/login and POST /auth/register
export interface AuthSession {
  token: string                              // Signed JWT (HS256)
  user: Pick<User, 'id' | 'name' | 'email'>
}

// Decoded JWT payload (never returned to client)
export interface JwtPayload {
  id: string
  email: string
  iat: number
  exp: number
}
```

---

## 3. Project

```typescript
export type ProjectStatus = 'bootstrap' | 'active' | 'archived'

export interface Project {
  id: string
  userId: string
  name: string
  description: string | null
  projectType: ProjectType
  status: ProjectStatus
  mediaStyle: string | null     // e.g. 'live_action', 'animation', 'comic', '2.5d'
  coverImageUrl: string | null
  createdAt: string
  updatedAt: string
}

export interface CreateProjectInput {
  name: string
  description?: string
  projectType?: ProjectType
  pitchText?: string            // Used as first source content when no file is attached
  fileContent?: string          // Raw script text from a file upload
  fileName?: string
}

export interface CreateProjectResult {
  project: Project
  source?: { id: string }       // Created if pitchText or fileContent was provided
  job?: Job                     // Created if bootstrap was triggered immediately
}
```

---

## 4. Script & SourceVersion

A `Source` is an uploaded or pitch-generated script document. One project can have multiple sources (for future multi-source comparison), but the active workspace always operates on a single source at a time.

```typescript
export type ScriptFormat =
  | 'screenplay'
  | 'markdown_script'
  | 'prose'
  | 'document'
  | 'lore'

export interface Script {
  id: string
  projectId: string
  name: string
  filePath: string | null       // Path in Supabase storage
  format: ScriptFormat
  rawText: string | null        // Full plain-text content (stored after ingest)
  tokenCount: number | null     // Approximate token count (for LLM budget planning)
  createdAt: string
  updatedAt: string
}

// Full version snapshot — one row per save/upload
export interface ScriptVersion {
  id: string
  sourceId: string
  versionNumber: number         // Monotonically increasing per source
  content: string               // Full text snapshot at this version
  diff: string | null           // Unified diff from prior version (optional)
  createdAt: string
}

// Lightweight shape used in version history list UI
export interface SourceVersionPreview {
  id: string
  versionNumber: number
  contentPreview: string        // First ~200 characters
  createdAt: string
}
```

---

## 5. PointGraph Hierarchy

The PointGraph is the central data structure. It represents the entire narrative hierarchy from the macro story level (CP3) down to frame-level story atoms (GP3).

```
CP3  coarse_level=3  ──  Series / Feature / Book
  CP2  coarse_level=2  ──  Season / Act / Chapter
    CP1  coarse_level=1  ──  Episode / Sequence / Panel
      GP1  grain_level=1  ──  Scene
        GP2  grain_level=2  ──  Beat
          GP3  grain_level=3  ──  Frame  (contains FrameComponents)
```

### Level Semantics

| Level | Class  | Field        | Value | Canonical Label  | Contains           |
|-------|--------|--------------|-------|------------------|--------------------|
| CP3   | coarse | coarseLevel  | 3     | Series / Feature | CP2 children       |
| CP2   | coarse | coarseLevel  | 2     | Season / Act     | CP1 children       |
| CP1   | coarse | coarseLevel  | 1     | Episode / Seq.   | GP1 children       |
| GP1   | grain  | grainLevel   | 1     | Scene            | GP2 children       |
| GP2   | grain  | grainLevel   | 2     | Beat             | GP3 children       |
| GP3   | grain  | grainLevel   | 3     | Frame            | FrameComponents    |

### Transition Points

The boundary between coarse and grain levels always occurs at **CP1 → GP1**. A CP1 point is the last coarse container; its children are GP1 (scene) grain points.

---

## 6. Point, ScopePoint, PointDetail

```typescript
export type PointClass = 'coarse' | 'grain'

// Full database row — used by API responses and internal engine
export interface Point {
  id: string
  sourceId: string
  parentId: string | null         // null only for CP3 root

  pointClass: PointClass
  pointType: string | null        // 'series' | 'season' | 'episode' | 'scene' | 'beat' | 'frame'
  coarseLevel: number | null      // 3, 2, or 1 (only set when pointClass='coarse')
  grainLevel: number | null       // 1, 2, or 3 (only set when pointClass='grain')

  title: string | null
  summary: string | null          // LLM-generated or user-written summary
  prose: string | null            // Full prose passage (typically CP1/GP1 only)
  ordinal: number                 // Display order among siblings (1-based)
  breadcrumb: string | null       // Human-readable path, e.g. "Series > Season 1 > Episode 2"

  createdAt: string
}

// Lightweight shape for scope navigation, tree rendering, and Chronograph binding
export interface ScopePoint {
  id: string
  title: string | null
  summary: string | null
  prose: string | null
  ordinal: number | null
  coarseLevel: number | null
  grainLevel: number | null
  parentId: string | null
  pointClass: PointClass
  pointType: string | null
  breadcrumb: string | null
}

// Full point with all relational data — returned by GET /points/:id
export interface PointDetail extends ScopePoint {
  characters: Array<{
    id: string
    name: string
    entityType: string            // Always 'character' in practice
  }>
  glyphs: Array<{
    id: string
    label: string
    glyphType: string             // Glyph domain (e.g. 'composition', 'mood', 'environment')
  }>
  frameComponents: FrameComponent[]
}
```

---

## 7. Frame Components (GP3)

GP3 frames contain fine-grain story atoms — dialogue lines, action blocks, and signals (visual/narrative cues).

```typescript
export type FrameComponentType = 'dialogue' | 'action' | 'signals'

export interface FrameComponent {
  id: string
  framePointId: string            // FK → points (must be a GP3 grain point)
  componentType: FrameComponentType
  content: string                 // Full text of this atom
  speaker: string | null          // Character name — populated for 'dialogue' type only
  ordinal: number                 // Ordering within the parent frame
}
```

---

## 8. PointGraph (In-Memory Composite)

The PointGraph is assembled in-memory from the flat `points` table rows for a given source. Used by the renderer and navigation components.

```typescript
export interface PointGraph {
  sourceId: string
  root: Point                     // The single CP3 root node
  index: Map<string, Point>       // pointId → Point (for O(1) lookup)
  children: Map<string, Point[]>  // parentId → sorted children (by ordinal)
}

// Graph traversal helpers (implemented in src/context_engine/structure/point-engine.ts)
export function getChildren(graph: PointGraph, pointId: string): Point[]
export function getParent(graph: PointGraph, pointId: string): Point | null
export function getAncestors(graph: PointGraph, pointId: string): Point[]  // Root → node path
export function getSiblings(graph: PointGraph, pointId: string): Point[]
export function getBreadcrumb(graph: PointGraph, pointId: string): string
export function getDescendants(graph: PointGraph, pointId: string): Point[]
export function getGrainPoints(graph: PointGraph): Point[]                  // All GP1/GP2/GP3 nodes
export function getFrames(graph: PointGraph): Point[]                       // GP3 only
```

---

## 9. Entity System

Entities are extracted narrative elements — the characters, locations, factions, props, and world attributes discovered during the pipeline bootstrap.

```typescript
export type EntityType = 'character' | 'location' | 'faction' | 'prop' | 'world'

// Core entity row — base shape returned by GET /sources/:id/entities
export interface Entity {
  id: string
  sourceId: string
  name: string                    // Canonical name (after alias resolution)
  entityType: EntityType
  mentionCount: number            // Raw mention count in source text
  confidence: number | null       // 0.0–1.0 from resolve pipeline scoring
  isNoise: boolean                // true = filtered out, not surfaced in UI

  // Populated only on GET /entities/:id (detail endpoint)
  fields: Record<string, string>  // entity_fields rows keyed by fieldName
  aliases: string[]               // Alternate names detected (entity_aliases)
  images: EntityImage[]
  createdAt: string
}
```

---

## 10. Character

Characters are entities with `entityType = 'character'`. Their structured fields live in `entity_fields` and are typed here for UI consumption.

```typescript
export interface CharacterFields {
  // Physical Appearance
  hairLength: string | null       // e.g. 'short', 'mid-length', 'long'
  hairStyle: string | null        // e.g. 'wavy', 'tied back', 'buzzed'
  hairColor: string | null        // e.g. 'dark brown', 'platinum'
  build: string | null            // e.g. 'lean', 'broad', 'slight'
  skin: string | null             // e.g. 'pale', 'warm brown', 'olive'
  ageDescriptor: string | null    // e.g. 'mid-30s', 'elderly', 'teen'

  // Clothing & Props
  clothing: string[]              // List of worn items
  clothingStyle: string | null    // e.g. 'military', 'period-accurate', 'street'
  props: string[]                 // Associated hand-props or objects

  // Psychology
  motive: string | null           // Core driving goal
  morale: string | null           // Moral alignment or ethical stance
  introspect: string | null       // Internal emotional life
  outrospect: string | null       // How they relate to others
  association: string | null      // Social group, faction, or institution

  // Speech & Language
  vocalStyle: string | null       // e.g. 'clipped', 'verbose', 'formal'
  speechPatterns: string | null   // Tics, habits, idiosyncrasies
  vocabulary: string | null       // Register: elevated, slang, technical
  dialect: string | null          // Accent or regional variation

  // Narrative role
  tendencies: string | null       // Behavioral patterns across scenes
  narrativeDevice: string | null  // Archetype: protagonist, foil, herald, etc.

  // Glyph outputs
  glyphChain: string[]            // Ordered list of assigned glyph IDs
  glyphPromptFragment: string | null  // Assembled NL prompt fragment for image gen
}

// Faction membership (stored in entity_factions)
export interface EntityFactionMembership {
  entityId: string                // The character
  factionId: string               // The faction (another entity row)
  role: string                    // Role within the faction
}
```

---

## 11. Location

Locations are entities with `entityType = 'location'`. Their structured fields describe spatial and environmental attributes.

```typescript
export interface LocationFields {
  locationType: string | null     // 'indoor' | 'outdoor' | 'urban' | 'wilderness' | 'mixed'
  era: string | null              // Historical or fictional period context
  architectureStyle: string | null // e.g. 'brutalist', 'gothic', 'sci-fi industrial'
  environment: string | null      // General environment descriptor
  spatialContext: string | null   // Layout, size, density
  materialContext: string[]       // Dominant materials: stone, glass, wood, etc.
  dynamics: string | null         // Atmospheric activity: 'crowded', 'abandoned', 'alive'

  // Glyph outputs
  glyphChain: string[]
  glyphPromptFragment: string | null
}
```

---

## 12. World Context

World context is source-level metadata inferred from the entire script via LLM. One row per source.

```typescript
export interface WorldContext {
  id: string
  sourceId: string

  // Temporal
  era: string | null              // Historical or fictional period
  timeDistribution: Record<string, number> | null  // e.g. { day: 0.6, night: 0.4 }

  // Cultural & Social
  culture: string | null          // Dominant cultural influences
  clothingNorms: string | null    // Period and social class clothing norms
  technologyLevel: string | null  // 'pre-industrial' | 'contemporary' | 'futuristic' | etc.
  technologyItems: string | null  // Specific notable technology present

  // Built Environment
  architectureStyle: string | null
  infrastructure: string | null   // Roads, transit, urban density

  // Natural Environment
  biome: string | null            // Forest, desert, urban, ocean, etc.
  climate: string | null          // Temperature, weather, season
  floraDesc: string | null        // Plant life present
  naturalMood: string | null      // The emotional quality of natural spaces

  // Aesthetic & Tone
  colorPalette: string | null     // Dominant color story
  lightingStyle: string | null    // e.g. 'high contrast', 'diffused', 'neon'
  mood: string | null             // Overall narrative mood

  rawJson: unknown                // Full LLM response for debugging
}
```

---

## 13. Narrative Threads

Narrative threads represent story throughlines — character arcs, subplots, thematic motifs. They exist as named tracks in the Chronograph.

```typescript
export interface NarrativeThread {
  id: string
  sourceId: string
  name: string                    // Display name, e.g. "Marcus's redemption arc"
  description: string | null      // Optional longer description
  threadType: string | null       // e.g. 'character_arc', 'subplot', 'theme', 'mystery'
  color: string                   // Hex color for line rendering, e.g. '#e85d4a'
}

// A single plot event — the intersection of a thread and a point
export interface ThreadPoint {
  id: string
  threadId: string
  pointId: string
  intensity: number               // 0.0–1.5 — narrative weight at this moment
  position: number                // x-axis position (integer = scene, decimal = beat within scene)
}
```

---

## 14. Chronograph

The Chronograph is the visualization layer over narrative threads. It renders thread intensity as line charts plotted across the point timeline.

```typescript
// Individual data point on the Chronograph x-axis
export interface ChronoPoint {
  position: number
  intensity: number
  label: string | null            // Point title for tooltip
  pointId: string | null
}

// A single rendered thread track
export interface ChronoThread {
  threadId: string
  name: string
  color: string                   // Hex color
  threadType: string | null
  description: string | null
  data: ChronoPoint[]             // Sorted by position ascending
}

// API response shape from GET /sources/:id/chronograph
export interface ChronographResponse {
  threadTracks: Array<{
    threadId: string
    threadName: string
    color: string
    dataPoints: Array<{
      pointId: string
      position: number
      intensity: number
      title: string
    }>
  }>
  pointCount: number              // Total number of GP1 scene points
}
```

---

## 15. Glyph System

Glyphs are semantic units that map entity fields and point attributes to visual vocabulary domains. They feed the image generation prompt assembler.

```typescript
export type NodeType =
  | 'entity'
  | 'field'
  | 'relation'
  | 'domain'
  | 'category'
  | 'value'

export interface GlyphNode {
  glyphId: string                 // Unique glyph identifier
  label: string                   // Human-readable label
  content: string                 // Prompt-ready text fragment
  nodeType: NodeType
  metadata: Record<string, string>
}

export interface GlyphEdge {
  sourceGlyph: string
  targetGlyph: string
  relation: string                // e.g. 'has_value', 'part_of', 'implies'
}

// Flat lookup: glyphId → prompt fragment
export type GlyphTable = Record<string, string>

// Domains used in entity_glyphs and point_glyphs tables
export type EntityGlyphDomain =
  | 'hairLength'
  | 'hairStyle'
  | 'hairColor'
  | 'build'
  | 'clothing'
  | 'era'
  | 'locationType'

export type PointGlyphDomain =
  | 'composition'
  | 'environment'
  | 'time'
  | 'mood'
  | 'action'

// Assembled prompt structure sent to image model
export interface CompositionResult {
  shot: string                    // Shot type: close-up, medium, wide, etc.
  angle: string                   // Camera angle: eye-level, low, high, dutch
  placement: string               // Subject placement: centered, rule of thirds, etc.
  grouping: string                // Single, paired, group, crowd
  focus: string                   // What is in sharp focus
  movement: string                // Camera or subject movement
  blocking: string                // Character positions and staging
  transition: string              // Transition type if applicable
  lens: string                    // Lens descriptor: 35mm, fisheye, telephoto
  rule: string                    // Compositional rule applied
}
```

---

## 16. Context Engine — Extraction Types

These types are used internally by the context engine pipeline (`src/context_engine/`). They are not exposed via the public API but inform what ends up in the database.

### Scene Parsing

```typescript
export type Emotion =
  | 'hostile' | 'tense' | 'fearful'
  | 'warm'    | 'playful' | 'reverent' | 'neutral'

export interface DialogueLine {
  character: string               // Speaker name as it appears in the script
  text: string                    // Dialogue content
  emotion?: Emotion               // Inferred emotional register
  parenthetical?: string          // Parenthetical direction (e.g. "quietly")
  offset: number                  // Character offset in source text
}

export interface SceneFrame {
  scene_number: number
  location: string                // INT./EXT. location name
  time_of_day: string             // DAY, NIGHT, CONTINUOUS, etc.
  int_ext: string                 // 'INT' | 'EXT' | 'INT/EXT'
  characters_present: string[]    // All character names mentioned in scene
  action_description: string      // Combined action block text
  mood_keywords: string[]         // Extracted mood/tone words
  dialogue_lines: DialogueLine[]
  scene_heading: string           // Full original slug line
  raw_text: string                // Unprocessed scene text
  offset: number                  // Character offset of slug line in source
}
```

### Behavior Graph

The behavior graph is a grammatical pattern analysis used to score entity type confidence.

```typescript
export interface BehaviorHints {
  dialogueCount: number           // Lines of dialogue spoken by this name
  actionSubject: number           // Times name appears as grammatical subject
  passiveContext: number          // Times name appears in passive constructions
  possessiveLinks: number         // Times "Name's X" pattern found
  headerPresence: number          // Times name appears in INT./EXT. slug lines
  possessedObjects: string[]      // Objects linked via possessive patterns
}

export interface BehaviorEdge {
  source: string
  target: string
  edgeType: 'possession' | 'contains' | 'action' | 'dialogue' | 'co-occurrence'
  weight: number
  evidence: string[]              // Supporting text excerpts
}
```

### Entity Graph

The entity graph captures co-occurrence and interaction patterns between entities.

```typescript
export interface GraphNode {
  name: string
  entityType: 'character' | 'location'
  sceneCount: number              // Number of scenes entity appears in
  dialogueCount: number           // Lines of dialogue (characters only)
  importance: number              // Composite importance score
}

export interface GraphEdge {
  source: string
  target: string
  weight: number
  edgeType: 'co-occurrence' | 'dialogue' | 'transition'
}

export interface EntityGraph {
  nodes: Record<string, GraphNode>  // name → GraphNode
  edges: GraphEdge[]
  sceneTransitions: Array<[number, number]>  // [fromScene, toScene] location transition pairs
}
```

---

## 17. Entity Resolution & Enrichment

These types govern the pipeline stages from raw name extraction through alias detection, noise filtering, and field enrichment.

```typescript
// Raw candidate before scoring
export interface RawCandidate {
  name: string
  mentionCount: number
  firstOffset: number             // Position of first mention in source
  contexts: string[]              // Surrounding text windows
}

// Scored entity from the resolve pipeline
export interface ScoredEntity {
  name: string
  mentionCount: number
  deducedType: string             // Best-guess entity type before confirmation
  confidence: number              // 0.0–1.0 composite score
  scores: Record<string, unknown> // Per-signal score breakdown
  reasoning: string               // Human-readable scoring explanation
}

// Alias cluster detected by alias grouping pass
export interface AliasGroup {
  canonical: string               // The primary name used going forward
  aliases: string[]               // Alternative forms of the same entity
  confidence: number
  signals: string[]               // Evidence signals that led to grouping
}

// Result of the full resolve pipeline pass
export interface ResolveResult {
  confirmed: ScoredEntity[]       // Entities that passed noise threshold
  noise: ScoredEntity[]           // Entities filtered out (isNoise=true)
  aliases: AliasGroup[]           // Detected alias clusters
  stats: Record<string, number>   // e.g. { totalCandidates: 84, confirmed: 31 }
}

// Enriched field set produced by entity-enricher.ts (stored in entity_fields)
export interface EntityFields {
  name: string
  entityType: string

  // Appearance (characters)
  hairLength: string | null
  hairStyle: string | null
  hairColor: string | null
  build: string | null
  skin: string | null
  clothing: string[]
  clothingStyle: string | null
  props: string[]

  // Location attributes
  locationType: string | null
  era: string | null
  spatialContext: string | null
  materialContext: string[]

  // Narrative attributes
  ageDescriptor: string | null
  vocalStyle: string | null
  dynamics: string | null
  narrativeDevice: string | null

  rawDescription: string          // Full consolidated description text
}

// Gate input for POST /jobs/:id/confirm-entities
export interface ExtractedEntity {
  id: string
  name: string
  entityType: EntityType
  mentionCount: number | null
  confidence: number | null
}

export type EntityEditAction = 'keep' | 'remove' | 'add' | 'merge'

export interface EntityEdit {
  id?: string                     // Existing entity ID (required for keep/remove/merge)
  name: string
  entityType: EntityType
  action: EntityEditAction
  mergeIntoId?: string            // Target entity ID when action = 'merge'
}
```

### Entity Relationships

```typescript
export interface EntityRelationship {
  id: string
  sourceEntityId: string
  targetEntityId: string
  relationshipType: string | null  // 'ally', 'enemy', 'member_of', 'transition', etc.
  weight: number | null            // Edge weight from co-occurrence graph
}
```

---

## 18. Pipeline Jobs

```typescript
export type JobStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'failed'
  | 'awaiting_confirmation'

// Bootstrap pipeline stages (in execution order)
export type BootstrapStage =
  | 'ingest'
  | 'extract_entities'
  | 'awaiting_confirmation'        // Paused — waiting for user entity review
  | 'extract_points'
  | 'world_context'
  | 'threading'
  | 'glyphing'
  | 'image_generation'
  | 'complete'

// Rerun targets — user can rerun individual pipeline stages
export type RerunStage =
  | 'extract'
  | 'enrich'
  | 'points'
  | 'world'
  | 'threads'
  | 'glyphs'
  | 'images'
  | 'all'

export interface Job {
  id: string
  projectId: string
  jobType: string                  // 'bootstrap' | 'rerun'
  status: JobStatus
  stage: string | null             // Current BootstrapStage name
  progress: number                 // 0–100
  result: Record<string, unknown> | null
  error: string | null
  createdAt: string
  updatedAt: string
}

// Real-time progress event (emitted via SSE or polling)
export interface JobProgress {
  jobId: string
  stage: BootstrapStage
  progress: number                 // 0–100
  message: string                  // Human-readable status message
}

// Structured log entry written by pipeline-logger.ts
export interface PipelineLogEntry {
  timestamp: string
  jobId: string
  stage: string
  level: 'info' | 'warn' | 'error' | 'debug'
  message: string
  durationMs: number | null
  data: Record<string, unknown> | null
}
```

---

## 19. Image Generation

```typescript
// Input to POST /images/generate
export interface GenerateImageInput {
  entityId: string
  imageType: ImageType             // 'profile' | 'reference'
  overridePrompt?: string          // Optional manual prompt override
}

// Response from POST /images/generate
export interface GenerateImageResult {
  imageUrl: string                 // Public URL in Supabase storage
  prompt: string                   // Full assembled prompt sent to image model
  glyphCount: number               // Number of glyphs that contributed to prompt
}

export type ImageType = 'profile' | 'reference'

export interface EntityImage {
  id: string
  entityId: string
  imageUrl: string
  imageType: ImageType
  createdAt: string
}
```

---

## 20. Database Relationship Map

All tables use UUID primary keys. All timestamps are `timestamptz`.

```
users
  └── projects ── (userId FK)
        ├── sources ── (projectId FK)
        │     ├── source_versions ── (sourceId FK)
        │     │
        │     ├── world_context ── (sourceId FK)
        │     │
        │     ├── entities ── (sourceId FK)
        │     │     ├── entity_fields ── (entityId FK)
        │     │     │     fieldName: appearance, hairColor, build, motive, etc.
        │     │     ├── entity_evidence ── (entityId FK)
        │     │     │     sceneNumber, mentionText, contextWindow
        │     │     ├── entity_glyphs ── (entityId FK)
        │     │     │     glyphId, glyphDomain
        │     │     ├── entity_aliases ── (entityId FK)
        │     │     │     aliasName
        │     │     ├── entity_images ── (entityId FK)
        │     │     │     imageUrl, imageType
        │     │     ├── entity_factions ── (entityId FK member, factionId FK faction)
        │     │     └── entity_relationships ── (sourceEntityId FK, targetEntityId FK)
        │     │
        │     ├── points ── (sourceId FK, parentId self-ref)
        │     │     ├── point_characters ── (pointId FK, entityId FK)
        │     │     │     characterName, role
        │     │     ├── point_glyphs ── (pointId FK)
        │     │     │     glyphId, glyphDomain
        │     │     ├── frame_components ── (framePointId FK → GP3 points only)
        │     │     │     componentType, content, speaker, ordinal
        │     │     └── thread_points ── (pointId FK, threadId FK)
        │     │           intensity, position
        │     │
        │     └── narrative_threads ── (sourceId FK)
        │           └── thread_points ── (threadId FK)
        │
        └── jobs ── (projectId FK)

news_posts
  └── news_reads ── (postId FK, userId FK)
```

### Key Constraints

| Relationship | Type | Notes |
|---|---|---|
| `projects.userId` → `users.id` | N:1 | One user, many projects |
| `sources.projectId` → `projects.id` | N:1 | One project, many sources |
| `points.parentId` → `points.id` | Self-ref N:1 | CP3 root has null parentId |
| `entity_factions.entityId` → `entities.id` | N:1 | The member character |
| `entity_factions.factionId` → `entities.id` | N:1 | The faction entity |
| `entity_relationships` | N:N | Both FKs reference `entities.id` |
| `thread_points` | N:N junction | Joins `narrative_threads` ↔ `points` |
| `point_characters` | N:N junction | Joins `points` ↔ `entities` |

---

## 21. Key Enumerations

```typescript
// Project state
export type ProjectStatus   = 'bootstrap' | 'active' | 'archived'
export type ProjectType     = 'series' | 'feature' | 'short_film' | 'comic_book' | 'novel' | 'book'

// Source format
export type ScriptFormat    = 'screenplay' | 'markdown_script' | 'prose' | 'document' | 'lore'

// Entities
export type EntityType      = 'character' | 'location' | 'faction' | 'prop' | 'world'

// Point hierarchy
export type PointClass      = 'coarse' | 'grain'
// coarseLevel: 3=CP3  2=CP2  1=CP1
// grainLevel:  1=GP1  2=GP2  3=GP3

// Frame atoms
export type FrameComponentType = 'dialogue' | 'action' | 'signals'

// Dialogue affect
export type Emotion         = 'hostile' | 'tense' | 'fearful' | 'warm' | 'playful' | 'reverent' | 'neutral'

// Jobs
export type JobStatus       = 'pending' | 'running' | 'completed' | 'failed' | 'awaiting_confirmation'
export type BootstrapStage  = 'ingest' | 'extract_entities' | 'awaiting_confirmation' | 'extract_points' | 'world_context' | 'threading' | 'glyphing' | 'image_generation' | 'complete'
export type RerunStage      = 'extract' | 'enrich' | 'points' | 'world' | 'threads' | 'glyphs' | 'images' | 'all'

// Images
export type ImageType       = 'profile' | 'reference'

// Entity edits (confirmation gate)
export type EntityEditAction = 'keep' | 'remove' | 'add' | 'merge'
```
