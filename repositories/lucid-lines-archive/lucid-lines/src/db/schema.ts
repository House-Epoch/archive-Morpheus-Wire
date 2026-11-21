/**
 * LUCID LINES — PHASE 0 DATABASE SCHEMA (v2)
 *
 * This is the target Drizzle ORM schema for the rearchitected Lucid Lines platform.
 * It PRESERVES the polymorphic `points` table for the coarse+scene hierarchy
 * (CP3→CP2→CP1→GP1), adds scene-specific columns (temporal model, boundary reason),
 * introduces a dedicated `beats` table for GP2 (symbolic shorthand model), and
 * refactors entities into a richer container model with typed sub-entries.
 *
 * WHY POLYMORPHIC `points` IS KEPT:
 * Different project types (series, feature, book) share the same structural
 * backbone — just with different labels at each coarse level:
 *   series  → CP3=Series,  CP2=Season,  CP1=Episode
 *   feature → CP3=Feature, CP2=Act,     CP1=Sequence
 *   book    → CP3=Book,    CP2=Chapter, CP1=Panel
 * A single `points` table with pointClass + coarseLevel/grainLevel handles
 * all of these uniformly. The project's `projectType` drives the label layer.
 *
 * WHY BEATS GET THEIR OWN TABLE:
 * GP2 beats carry fundamentally different data from hierarchy points —
 * beat type, item/object entities, canonical/original verbs, prose offsets,
 * confidence, shorthand lines. Cramming ~15 beat-specific nullable columns
 * onto `points` would bloat every coarse row. A dedicated `beats` table
 * that references its parent GP1 point keeps both sides clean.
 *
 * MIGRATION NOTES (from v1 schema.ts):
 * - `points` table → KEPT + enriched with GP1 scene columns (temporal, boundary)
 * - `entityFields` (generic EAV) → `entity_sub_entries` (typed container)
 * - `frameComponents` → `beat_attachments` (GP3: dialogue, frame, signal)
 * - `pointEntityPresence` → `scene_entity_presence` (entity→GP1 point)
 * - `threadPoints` → `scene_tags` (thread↔GP1 join with provenance)
 * - `entityType` enum gains 'world_detail' (replacing overloaded 'world'/'faction')
 * - `worldContext` → migrated into entity sub-entries under [wld] and [det] types
 * - `pointGlyphs` → DEPRECATED (glyph library scrapped in spec). Drop after migration.
 * - `entityGlyphs` → DEPRECATED (glyph library scrapped in spec). Drop after migration.
 * - `pointCharacters` → already deprecated in v1, replaced by `scene_entity_presence`
 * - NEW tables: `beats`, `beat_attachments`, `character_states`, `entity_possessions`,
 *   `pending_ir_records`, `context_chain_cache`
 *
 * The existing v1 tables (users, projects, sources, sourceVersions, jobs, newsPosts,
 * newsReads, referenceImages, beatShots, actionVideos, frameCuts, boardRuns) are
 * largely unchanged. Only hierarchy/entity tables are redefined here.
 */

import {
  pgTable,
  uuid,
  varchar,
  text,
  timestamp,
  integer,
  real,
  boolean,
  jsonb,
  pgEnum,
  unique,
  index,
} from 'drizzle-orm/pg-core';
import { relations } from 'drizzle-orm';

// ============================================================
// ENUMS
// ============================================================

/** Project status lifecycle */
export const projectStatusEnum = pgEnum('project_status', [
  'bootstrap',
  'active',
  'archived',
]);

/** Source document format for imports */
export const sourceFormatEnum = pgEnum('source_format', [
  'screenplay',
  'markdown_script',
  'prose',
  'document',
  'lore',
]);

/**
 * Entity type — the 5 first-class entity categories.
 * Prefixes used in entity refs: chr=character, loc=location, prp=prop,
 * wld=world (catch-all), det=world_detail (faction/culture/tech/etc.)
 */
export const entityTypeEnum = pgEnum('entity_type', [
  'character',     // [chr] — people, named animals, AI agents
  'location',      // [loc] — places, rooms, regions
  'prop',          // [prp] — objects, weapons, vehicles, documents
  'world',         // [wld] — top-level world/setting entity (one per project)
  'world_detail',  // [det] — faction, culture, technology, religion, etc.
]);

/**
 * World Detail sub-type — determines which sub-entry fields are valid.
 * Each [det] entity must have exactly one detail_type.
 */
export const worldDetailTypeEnum = pgEnum('world_detail_type', [
  'faction',
  'culture',
  'technology',
  'religion',
  'magic_system',
  'organization',
  'economy',
  'custom',
]);

/**
 * pointClass: 'coarse' = CP3/CP2/CP1, 'grain' = GP1 (scene)
 * GP2 (beat) and GP3 (attachment) live in their own tables.
 */
export const pointClassEnum = pgEnum('point_class', ['coarse', 'grain']);

/**
 * Beat type — the 5 operators from Zone A symbolic language.
 * → ACTION, ◈ DIALOGUE, ◆ SETTING, ⊕ RELATION, ∅ STATE
 */
export const beatTypeEnum = pgEnum('beat_type', [
  'action',    // → ITEM VERB [OBJECT]
  'dialogue',  // ◈ SPEAKER VERB [CONTENT]
  'setting',   // ◆ LOCATION VERB [DESCRIPTOR]
  'relation',  // ⊕ ENTITY VERB [TARGET]
  'state',     // ∅ SUBJECT VERB [MODIFIER]
]);

/** How a scene boundary was detected */
export const sceneBoundaryReasonEnum = pgEnum('scene_boundary_reason', [
  'location_change',
  'time_jump',
  'character_focus',
  'paragraph_completion',
  'user_manual',       // user explicitly split/created scene
  'import_detected',   // Opus extraction detected boundary
]);

/** Time of day for temporal model */
export const timeOfDayEnum = pgEnum('time_of_day', [
  'dawn',
  'morning',
  'midday',
  'afternoon',
  'dusk',
  'night',
]);

/** Confidence tier for compiler error handling */
export const confidenceTierEnum = pgEnum('confidence_tier', [
  'high',     // >0.7 — auto-compiled
  'low',      // >0.5 — suggested to user
  'unknown',  // <0.5 — skipped, queued for review
]);

/** How a scene tag was added */
export const tagProvenanceEnum = pgEnum('tag_provenance', [
  'user',    // manually tagged by writer
  'auto',    // auto-detected by system
  'import',  // detected during Opus import
]);

/** GP3 attachment type */
export const attachmentTypeEnum = pgEnum('attachment_type', [
  'dialogue',  // speaker + content
  'frame',     // visual frame description
  'signal',    // narration, sound, visual cue
]);

/** GP3 (frame) component types from v1 — kept for Production Board compatibility */
export const frameComponentTypeEnum = pgEnum('frame_component_type', [
  'dialogue',
  'action',
  'signals',
]);

/** Job status for async processing */
export const jobStatusEnum = pgEnum('job_status', [
  'pending',
  'running',
  'completed',
  'failed',
  'awaiting_confirmation',
]);

/** Image type for entity images */
export const imageTypeEnum = pgEnum('image_type', ['profile', 'reference']);

/** Reference image context */
export const referenceImageContextEnum = pgEnum('reference_image_context', [
  'entity_portrait',
  'scene_frame',
  'standalone',
]);

/** Dialogue audio generation status */
export const dialogueAudioStatusEnum = pgEnum('dialogue_audio_status', [
  'pending',
  'generating',
  'complete',
  'error',
]);

/** Beat shot generation status */
export const beatShotStatusEnum = pgEnum('beat_shot_status', [
  'pending',
  'generating',
  'complete',
  'error',
]);

// ============================================================
// CORE TABLES (unchanged from v1)
// ============================================================

export const users = pgTable('users', {
  id: uuid('id').primaryKey().defaultRandom(),
  email: varchar('email', { length: 255 }).notNull().unique(),
  passwordHash: text('password_hash'),
  name: varchar('name', { length: 255 }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const projects = pgTable('projects', {
  id: uuid('id').primaryKey().defaultRandom(),
  userId: uuid('user_id')
    .notNull()
    .references(() => users.id, { onDelete: 'cascade' }),
  name: varchar('name', { length: 255 }).notNull(),
  description: text('description'),
  /**
   * Drives hierarchy labels at each coarse level:
   *   'series'  → CP3=Series,  CP2=Season,  CP1=Episode
   *   'feature' → CP3=Feature, CP2=Act,     CP1=Sequence
   *   'book'    → CP3=Book,    CP2=Chapter, CP1=Panel
   */
  projectType: varchar('project_type', { length: 50 }).notNull().default('series'),
  status: projectStatusEnum('status').notNull().default('bootstrap'),
  mediaStyle: varchar('media_style', { length: 50 }).default('live_action'),
  coverImageUrl: text('cover_image_url'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

export const sources = pgTable('sources', {
  id: uuid('id').primaryKey().defaultRandom(),
  projectId: uuid('project_id')
    .notNull()
    .references(() => projects.id, { onDelete: 'cascade' }),
  name: varchar('name', { length: 255 }).notNull(),
  filePath: text('file_path'),
  format: sourceFormatEnum('format').notNull(),
  rawText: text('raw_text'),
  currentText: text('current_text'),
  tokenCount: integer('token_count'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

export const sourceVersions = pgTable('source_versions', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  versionNumber: integer('version_number').notNull(),
  content: text('content').notNull(),
  diff: text('diff'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

// ============================================================
// POLYMORPHIC POINT HIERARCHY
// ============================================================
// The single `points` table models the ENTIRE hierarchy:
//
//   COARSE POINTS (pointClass = 'coarse'):
//     coarseLevel 3 = CP3 (Series / Feature / Book)
//     coarseLevel 2 = CP2 (Season / Act / Chapter)
//     coarseLevel 1 = CP1 (Episode / Sequence / Panel)
//
//   GRAIN POINTS (pointClass = 'grain'):
//     grainLevel 1 = GP1 (Scene) — portable self-contained block
//
// GP2 (Beat) and GP3 (Attachment) live in dedicated tables below,
// because their data model diverges too much from the hierarchy.
//
// Tree structure via self-referencing `parentId`:
//   CP3.parentId = null (top of tree)
//   CP2.parentId = CP3.id
//   CP1.parentId = CP2.id
//   GP1.parentId = CP1.id
//
// Summaries bubble UP (computed from children), context flows DOWN.
// Ordering is via `ordinal` integer within parent.

export const points = pgTable('points', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  parentId: uuid('parent_id'),
  pointClass: pointClassEnum('point_class').notNull(),
  /** Free-form point type label (e.g., 'series', 'season', 'episode', 'scene') */
  pointType: varchar('point_type', { length: 255 }),
  /**
   * Coarse level: 3=CP3 (series/feature/book), 2=CP2 (season/act/chapter),
   * 1=CP1 (episode/sequence/panel). Null for grain points.
   */
  coarseLevel: integer('coarse_level'),
  /**
   * Grain level: 1=GP1 (scene). Null for coarse points.
   * GP2/GP3 no longer use this — they live in `beats` and `beat_attachments`.
   */
  grainLevel: integer('grain_level'),
  title: varchar('title', { length: 512 }),
  summary: text('summary'),
  /** Writer's raw prose (GP1 scenes only — Script View source of truth) */
  prose: text('prose'),
  ordinal: integer('ordinal'),

  // --- CP2/CP1: ordinal range of child GP1 scenes ---
  startOrdinal: integer('start_ordinal'),
  endOrdinal: integer('end_ordinal'),

  // --- GP1 (Scene): Location ---
  locationId: uuid('location_id').references(() => entities.id, { onDelete: 'set null' }),
  /** Fallback location text when no entity has been matched yet */
  locationText: text('location_text'),

  // --- GP1 (Scene): Temporal Model ---
  /** Time of day: DAWN, MORNING, MIDDAY, AFTERNOON, DUSK, NIGHT */
  timeOfDay: timeOfDayEnum('time_of_day'),
  /**
   * Ordering integer within episode. A display label only —
   * NOT used for state anchoring (states anchor to beat IDs).
   */
  sequence: integer('sequence'),
  /** Optional explicit time string (e.g., "3:42 AM", "Two days later") */
  explicitTime: varchar('explicit_time', { length: 255 }),

  // --- GP1 (Scene): Boundary detection ---
  /** How this scene was detected/created */
  boundaryReason: sceneBoundaryReasonEnum('boundary_reason'),

  // --- Cached summaries (all coarse levels) ---
  /** LLM-generated cached summary, regenerated on child changes */
  cachedSummary: text('cached_summary'),
  cachedSummaryAt: timestamp('cached_summary_at', { withTimezone: true }),
  /**
   * Staleness flag for tiered invalidation:
   * GP1+CP1: regen immediately on change.
   * CP2+CP3: flagged stale (false), only regen on next LLM call.
   */
  isSummaryCacheFresh: boolean('is_summary_cache_fresh').default(true),

  // --- Visual (Draft Board + Production Board) ---
  breadcrumb: text('breadcrumb'),
  draftImageUrl: text('draft_image_url'),
  boardImageUrl: text('board_image_url'),
  boardModel: varchar('board_model', { length: 50 }),
  boardGeneratedAt: timestamp('board_generated_at', { withTimezone: true }),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  unique('points_source_breadcrumb_unique').on(table.sourceId, table.breadcrumb),
  index('points_parent_id_idx').on(table.parentId),
  index('points_location_id_idx').on(table.locationId),
  index('points_source_class_idx').on(table.sourceId, table.pointClass),
]);

// ============================================================
// GP2 — BEATS (dedicated table)
// ============================================================
// The atomic narrative unit. Every beat has exactly:
//   OPERATOR + ITEM + VERB + [OBJECT]
//
// The beat stores both the compiled shorthand AND the original prose span.
// Shorthand is INVISIBLE to the user — backend format only.
//
// Beats are the anchoring unit for character states, thread scoring,
// tension calculation, and entity presence tracking.

export const beats = pgTable('beats', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** Parent GP1 (scene) point */
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  ordinal: integer('ordinal').notNull().default(0),

  // --- Beat type (the operator) ---
  beatType: beatTypeEnum('beat_type').notNull(),

  // --- ITEM (subject of the beat) ---
  /** Entity ID for the item (if resolved to a known entity) */
  itemEntityId: uuid('item_entity_id').references(() => entities.id, { onDelete: 'set null' }),
  /** Raw text of the item as it appeared in prose */
  itemText: varchar('item_text', { length: 512 }).notNull(),

  // --- VERB ---
  /** Canonical verb from the controlled vocabulary (56 verbs across 5 types) */
  verbCanonical: varchar('verb_canonical', { length: 100 }),
  /** Original verb as written in the prose (preserved for context/display) */
  verbOriginal: varchar('verb_original', { length: 255 }),

  // --- OBJECT (optional second entity/target) ---
  /** Entity ID for the object (if resolved) */
  objectEntityId: uuid('object_entity_id').references(() => entities.id, { onDelete: 'set null' }),
  /** Raw text of the object as it appeared in prose */
  objectText: text('object_text'),

  // --- Prose linkage ---
  /** The exact prose span this beat was extracted from */
  proseSpan: text('prose_span'),
  /** Character offset start within scene prose */
  proseOffsetStart: integer('prose_offset_start'),
  /** Character offset end within scene prose */
  proseOffsetEnd: integer('prose_offset_end'),

  // --- Compiler metadata ---
  /** Confidence score from tagger (0.0–1.0) */
  confidence: real('confidence'),
  /** Confidence tier for display/action routing: high/low/unknown */
  confidenceTier: confidenceTierEnum('confidence_tier'),
  /**
   * The compiled shorthand beat line.
   * e.g., "→ [chr:42]Marcus ENTERS [loc:7]Tavern"
   * INVISIBLE to user — backend storage only.
   */
  shorthandLine: text('shorthand_line'),
  /** Whether this beat has been reviewed/confirmed by user */
  isConfirmed: boolean('is_confirmed').notNull().default(false),
  /**
   * Origin of this beat:
   *   'tagger' — created by auto-tagger during live writing
   *   'import' — created by Opus extraction during import
   *   'user' — manually created/confirmed by writer
   *   'outline' — created by Opus pre-compiler from outline text (Path B)
   * Used by the tagger-import handoff: tagger skips 'import' beats
   * unless the prose beneath them has been mutated.
   */
  beatOrigin: varchar('beat_origin', { length: 50 }).notNull().default('tagger'),
  /**
   * True if this beat records an attempted but FAILED action.
   * When true, the compiler suppresses state changes on the target entity.
   * The graph still records the beat for tension scoring (effort without
   * payoff = tension), but no downstream mutations fire.
   * Detected via "tried to", "failed to", "attempted to" patterns.
   */
  isAttempted: boolean('is_attempted').notNull().default(false),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('beats_point_id_idx').on(table.pointId),
  index('beats_item_entity_id_idx').on(table.itemEntityId),
  index('beats_object_entity_id_idx').on(table.objectEntityId),
  index('beats_beat_type_idx').on(table.beatType),
]);

// ============================================================
// GP3 — BEAT ATTACHMENTS
// ============================================================
// Attachments hang off individual beats (GP2), NOT scenes.
// On scene split, attachments follow their specific beat — NEVER duplicated.
//
// Three types:
// - dialogue: speaker entity + spoken content (for dialogue beats)
// - frame: visual frame description for storyboarding
// - signal: narration, sound cue, visual direction

export const beatAttachments = pgTable('beat_attachments', {
  id: uuid('id').primaryKey().defaultRandom(),
  beatId: uuid('beat_id')
    .notNull()
    .references(() => beats.id, { onDelete: 'cascade' }),
  attachmentType: attachmentTypeEnum('attachment_type').notNull(),
  ordinal: integer('ordinal').notNull().default(0),

  // --- Dialogue fields (when type = 'dialogue') ---
  /** Speaker entity for dialogue attachments */
  speakerEntityId: uuid('speaker_entity_id').references(() => entities.id, { onDelete: 'set null' }),
  /** Dialogue content text */
  content: text('content'),

  // --- Frame fields (when type = 'frame') ---
  /** Visual description for frame generation */
  frameDescription: text('frame_description'),
  /** Camera direction / shot type */
  cameraDirection: text('camera_direction'),

  // --- Signal fields (when type = 'signal') ---
  /** Signal type: narration, sound, visual_cue */
  signalType: varchar('signal_type', { length: 50 }),
  /** Signal content */
  signalContent: text('signal_content'),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('beat_attachments_beat_id_idx').on(table.beatId),
]);

// ============================================================
// ENTITY CONTAINER MODEL
// ============================================================
// All entities are containers of discrete sub-entries.
// Each fact is individually additive/editable/removable.
//
// Universal metadata on every entity: created_at, updated_at,
// version_hash (optimistic concurrency), user_tags (filtering).

/**
 * Base entity table — every entity in the system (character, location,
 * prop, world, world_detail) gets a row here.
 *
 * Entity refs in shorthand use ID-backed names: [chr:42]Marcus
 * Prefix mapping: chr=character, loc=location, prp=prop, wld=world, det=world_detail
 */
export const entities = pgTable('entities', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** Project-scoped (replaces v1 sourceId — entities belong to projects, not sources) */
  projectId: uuid('project_id')
    .notNull()
    .references(() => projects.id, { onDelete: 'cascade' }),
  /**
   * Kept for backward compatibility during migration.
   * New code should use projectId. Entities can span multiple sources.
   */
  sourceId: uuid('source_id')
    .references(() => sources.id, { onDelete: 'set null' }),
  name: varchar('name', { length: 255 }).notNull(),
  entityType: entityTypeEnum('entity_type').notNull(),

  // --- World Detail discriminator (only for entity_type = 'world_detail') ---
  detailType: worldDetailTypeEnum('detail_type'),

  // --- Core fields ---
  description: text('description'),
  /** Narrative significance / role in the story */
  significance: text('significance'),
  mentionCount: integer('mention_count').default(0),
  confidence: real('confidence'),
  isNoise: boolean('is_noise').default(false),
  /** Short tag for quick reference (e.g., "protagonist", "macguffin") */
  tag: varchar('tag', { length: 255 }),

  // --- Voice (for characters — used in Ask Actor + TTS) ---
  voiceDescription: text('voice_description'),
  elevenLabsVoiceId: varchar('eleven_labs_voice_id', { length: 255 }),

  // --- Extended character fields ---
  traits: text('traits'),
  backstory: text('backstory'),
  roleTag: varchar('role_tag', { length: 255 }),
  imageUrl: text('image_url'),

  // --- Universal metadata ---
  /**
   * Content hash for optimistic concurrency, entity-graph sync drift
   * detection, and context chain staleness checks.
   * Recalculated on every write to any sub-entry.
   */
  versionHash: varchar('version_hash', { length: 64 }),
  /**
   * User-defined tags for filtering and organization.
   * e.g., ["villain", "act-2", "comic-relief"]
   * NOT used by the system — purely for writer workflow.
   */
  userTags: jsonb('user_tags').$type<string[]>().default([]),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  unique('entities_project_name_type_unique').on(table.projectId, table.name, table.entityType),
  index('entities_project_id_idx').on(table.projectId),
  index('entities_entity_type_idx').on(table.entityType),
  index('entities_source_id_idx').on(table.sourceId),
]);

/**
 * Entity sub-entries — the container model.
 * Each row is one discrete fact about an entity. Facts are grouped by
 * `category` and identified by `field_name`. Individually additive,
 * editable, and removable.
 *
 * Categories by entity type:
 *
 * CHARACTER [chr]:
 *   appearance (hair, build, skin, clothing, distinguishing_features, age)
 *   personality (core_traits, fears, desires, quirks)
 *   behavior (habits, tics, mannerisms)
 *   vocal (speech_pattern, accent, catchphrases, vocabulary_level)
 *   dynamics (relationships, loyalties, conflicts)
 *   backstory (origin, formative_events, secrets)
 *   goals (primary_goal, secondary_goals, motivation)
 *   occupation (title, skills, workplace)
 *   arc (starting_state, turning_points, projected_end)
 *
 * LOCATION [loc]:
 *   physical (size, layout, materials, condition)
 *   atmosphere (lighting, sounds, smells, mood)
 *   history (origin, significant_events, cultural_significance)
 *   features (landmarks, hazards, resources)
 *   access (routes, barriers, visibility)
 *
 * PROP [prp]:
 *   physical (size, material, color, weight, condition)
 *   function (purpose, capabilities, limitations)
 *   history (origin, previous_owners, modifications)
 *   narrative_role (significance, symbolic_meaning)
 *
 * WORLD [wld] (25 parameters across 9 categories from world-synthesis.ts):
 *   era, culture, technology, environment, infrastructure, politics,
 *   economy, social_structure, sensory
 *
 * WORLD_DETAIL [det]:
 *   Determined by detail_type — see master spec Section 3 for full
 *   field schemas per type (FACTION, CULTURE, TECHNOLOGY, RELIGION,
 *   MAGIC_SYSTEM, ORGANIZATION, ECONOMY, CUSTOM).
 */
export const entitySubEntries = pgTable('entity_sub_entries', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  /** Grouping category (e.g., 'appearance', 'personality', 'physical') */
  fieldCategory: varchar('field_category', { length: 100 }).notNull(),
  /** Specific field within category (e.g., 'hair', 'build', 'goal') */
  fieldName: varchar('field_name', { length: 255 }).notNull(),
  /** The value — free text, individually editable */
  value: text('value'),
  /** Source of this sub-entry: 'user', 'opus_import', 'tagger', 'enrichment' */
  origin: varchar('origin', { length: 50 }).notNull().default('user'),
  /** Confidence score (0.0–1.0) for auto-extracted entries */
  confidence: real('confidence'),
  /** Ordinal for display ordering within category */
  ordinal: integer('ordinal').default(0),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('entity_sub_entries_entity_id_idx').on(table.entityId),
  index('entity_sub_entries_category_idx').on(table.entityId, table.fieldCategory),
]);

/**
 * Entity aliases — alternate names, nicknames, titles.
 * Used by the auto-tagger for fuzzy entity matching.
 */
export const entityAliases = pgTable('entity_aliases', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  aliasName: varchar('alias_name', { length: 255 }).notNull(),
  /** Is this the primary display name? */
  isPrimary: boolean('is_primary').notNull().default(false),
  /**
   * Alias classification:
   *   'nickname' — informal name (e.g., "Bones" for Dr. McCoy)
   *   'alter_ego' — secret identity (e.g., "Batman" / "Bruce Wayne")
   *   'title' — formal title (e.g., "The Commander", "Dr.", "Queen")
   *   'code_name' — operational alias (e.g., "Agent X")
   *   'birth_name' — original/maiden name (e.g., pre-marriage)
   */
  aliasType: varchar('alias_type', { length: 50 }).notNull().default('nickname'),
  /** Source: 'user' = manually added, 'opus_import' = extracted, 'tagger' = detected */
  origin: varchar('origin', { length: 50 }).notNull().default('user'),
}, (table) => [
  index('entity_aliases_entity_id_idx').on(table.entityId),
  unique('entity_aliases_unique').on(table.entityId, table.aliasName),
]);

/**
 * Entity images — profile pics, reference images.
 */
export const entityImages = pgTable('entity_images', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  imageUrl: text('image_url').notNull(),
  imageType: imageTypeEnum('image_type').notNull(),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

/**
 * Entity relationships — directed edges between entities.
 * These mirror the graph layer in PostgreSQL (computed view or Neo4j).
 */
export const entityRelationships = pgTable('entity_relationships', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceEntityId: uuid('source_entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  targetEntityId: uuid('target_entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  /** Human-readable label (e.g., "father of", "rivals with") */
  relationshipType: varchar('relationship_type', { length: 255 }),
  /** Graph edge category: RELATION, CONFLICT, KINSHIP, DIALOGUE */
  edgeType: varchar('edge_type', { length: 50 }),
  weight: real('weight'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

/**
 * Entity faction membership — which entities belong to which factions/orgs.
 * Both entityId and factionId reference the entities table.
 */
export const entityFactions = pgTable('entity_factions', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  factionId: uuid('faction_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  role: varchar('role', { length: 255 }).default(''),
});

/**
 * Entity evidence — textual evidence linking entity to source material.
 * Kept from v1 for provenance tracking.
 */
export const entityEvidence = pgTable('entity_evidence', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  sceneNumber: integer('scene_number'),
  mentionText: text('mention_text'),
  contextWindow: text('context_window'),
});

// ============================================================
// CHARACTER STATES (beat-anchored modifiers)
// ============================================================
// Page 3 of Character Profiles: timeline with highlightable point
// ranges for outfit/mood/injury modifiers.
// ANCHORED TO BEAT IDs, NOT sequence integers — resilient to
// Chronograph drag-and-drop reordering.

/**
 * Character state entries — mood, outfit, injury, etc. tracked over time.
 * Each state modifier has a trigger beat and an optional resolution beat.
 * When resolution is null, the state is still active.
 */
export const characterStates = pgTable('character_states', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  /** State category: mood, outfit, injury, status, power_level, possession, etc. */
  stateType: varchar('state_type', { length: 100 }).notNull(),
  /** Free text description (e.g., "wearing torn cloak", "furious", "poisoned") */
  stateValue: text('state_value').notNull(),
  /** Beat where this state was triggered */
  triggerBeatId: uuid('trigger_beat_id')
    .notNull()
    .references(() => beats.id, { onDelete: 'cascade' }),
  /** Beat where this state was resolved/ended (null = still active) */
  resolutionBeatId: uuid('resolution_beat_id')
    .references(() => beats.id, { onDelete: 'set null' }),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('character_states_entity_id_idx').on(table.entityId),
  index('character_states_trigger_beat_idx').on(table.triggerBeatId),
]);

// ============================================================
// SCENE ↔ ENTITY PRESENCE (APPEARS_IN edge in PG)
// ============================================================
// Co-occurrence is DERIVED via traversal (two entities both APPEARS_IN
// same scene), never stored as a direct edge. This avoids the
// array-bloat anti-pattern on hot edges.

/**
 * Which entities appear in which scenes (GP1 points).
 * Evolves v1 `pointEntityPresence` — still point-scoped but conceptually
 * the GP1 scene is the anchor for presence tracking.
 */
export const sceneEntityPresence = pgTable('scene_entity_presence', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** GP1 (scene) point ID */
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  entityType: entityTypeEnum('entity_type').notNull(),
  /** Role in this scene: 'protagonist', 'supporting', 'background', 'mentioned' */
  role: varchar('role', { length: 255 }),
  characterName: varchar('character_name', { length: 255 }),
  /** 'pipeline' = auto-detected, 'user' = manually curated, 'import' = Opus */
  origin: varchar('origin', { length: 50 }).notNull().default('pipeline'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  unique('scene_entity_presence_unique').on(table.pointId, table.entityId),
  index('scene_entity_presence_point_idx').on(table.pointId),
  index('scene_entity_presence_entity_idx').on(table.entityId),
]);

// ============================================================
// POSSESSION (temporal entity→entity ownership)
// ============================================================
// POSSESSION is TEMPORAL: start_scene + end_scene (GP1 point IDs).
// Tracks which entity owns/carries which prop, with lifecycle.

export const entityPossessions = pgTable('entity_possessions', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** The entity that possesses (usually a character) */
  ownerEntityId: uuid('owner_entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  /** The entity being possessed (usually a prop) */
  ownedEntityId: uuid('owned_entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  /** GP1 point (scene) where possession begins */
  startPointId: uuid('start_point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  /** GP1 point (scene) where possession ends (null = still held) */
  endPointId: uuid('end_point_id')
    .references(() => points.id, { onDelete: 'set null' }),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

// ============================================================
// THREADS + SCENE TAGS
// ============================================================

/**
 * Narrative threads — user-created story threads / plot lines.
 * Threads are USER-CREATED first (primary flow). Auto-threading is future.
 */
export const narrativeThreads = pgTable('narrative_threads', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  name: varchar('name', { length: 255 }).notNull(),
  description: text('description'),
  threadType: varchar('thread_type', { length: 255 }),
  color: varchar('color', { length: 32 }),
  narrativeType: varchar('narrative_type', { length: 64 }),
  isMainPlot: boolean('is_main_plot').default(false),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

/**
 * Scene tags — join table mapping threads to GP1 (scene) points.
 * Tags travel WITH scenes during Chronograph drag-and-drop.
 * Provenance tracks how the tag was added (user/auto/import).
 *
 * Replaces v1 `threadPoints` with richer provenance tracking.
 */
export const sceneTags = pgTable('scene_tags', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** GP1 (scene) point ID */
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  threadId: uuid('thread_id')
    .notNull()
    .references(() => narrativeThreads.id, { onDelete: 'cascade' }),
  /** How this tag was added: user, auto, or import */
  addedBy: tagProvenanceEnum('added_by').notNull().default('user'),
  /** Intensity/relevance of this thread in this scene (0.0–1.0) */
  intensity: real('intensity'),
  addedAt: timestamp('added_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  unique('scene_tags_unique').on(table.pointId, table.threadId),
  index('scene_tags_point_idx').on(table.pointId),
  index('scene_tags_thread_idx').on(table.threadId),
]);

// ============================================================
// OUTLINE BLOCKS (thread × point grid cells)
// ============================================================

export const outlineBlockStatusEnum = pgEnum('outline_block_status', [
  'outline',
  'committed',
  'stale',
  'suggested',
]);

export const outlineBlocks = pgTable('outline_blocks', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** The thread this block belongs to (Y-axis lane) */
  threadId: uuid('thread_id')
    .notNull()
    .references(() => narrativeThreads.id, { onDelete: 'cascade' }),
  /** The coarse/grain point this block is placed in (X-axis column). */
  targetPointId: uuid('target_point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  /** Free-form outline text */
  blockText: text('block_text').notNull(),
  /** Vertical sort order within a cell */
  sortOrder: integer('sort_order').notNull().default(0),
  /** Current block state: outline (red), committed (green), stale (yellow) */
  status: outlineBlockStatusEnum('status').notNull().default('outline'),
  /** When status=COMMITTED, links to the GP1 scene created from this block */
  committedSceneId: uuid('committed_scene_id')
    .references(() => points.id, { onDelete: 'set null' }),
  /** Timestamp of last commit */
  committedAt: timestamp('committed_at', { withTimezone: true }),
  /** Drift score (0.0–1.0) when stale */
  driftScore: real('drift_score'),
  /** Tension target on the Chronograph Y-axis (0.0 = low/setup, 1.0 = high/climax) */
  tensionTarget: real('tension_target').notNull().default(0.5),
  /** When status='suggested', links to projection analysis that spawned this block */
  projectionResultId: uuid('projection_result_id'),
  /** Source ID for multi-project support */
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('outline_blocks_thread_idx').on(table.threadId),
  index('outline_blocks_target_idx').on(table.targetPointId),
  index('outline_blocks_status_idx').on(table.status),
  index('outline_blocks_committed_scene_idx').on(table.committedSceneId),
  index('outline_blocks_projection_idx').on(table.projectionResultId),
]);

// ============================================================
// TAGGER IR — PENDING REVIEW QUEUE
// ============================================================
// Low-confidence (<0.5) and medium-confidence (0.5–0.7) IR records
// that haven't been compiled into beats yet. The user reviews these
// in the pending queue UI. DOM MutationObserver invalidates stale
// records when underlying text is mutated/deleted.

export const projectionAnalysisTypeEnum = pgEnum('projection_analysis_type', [
  'thread_gap',
  'unfulfilled_promise',
  'pacing_domination',
  'pacing_dead_zone',
  'thread_convergence',
]);

export const projectionResults = pgTable('projection_results', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  analysisType: projectionAnalysisTypeEnum('analysis_type').notNull(),
  payload: jsonb('payload').notNull(),
  isDismissed: boolean('is_dismissed').notNull().default(false),
  seededBlockId: uuid('seeded_block_id')
    .references(() => outlineBlocks.id, { onDelete: 'set null' }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('projection_results_source_idx').on(table.sourceId),
  index('projection_results_type_idx').on(table.analysisType),
]);

export const entityArcTrajectories = pgTable('entity_arc_trajectories', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  arcLabel: varchar('arc_label', { length: 255 }).notNull(),
  phases: jsonb('phases').notNull(),
  currentTrajectory: text('current_trajectory').notNull(),
  tensionPeak: varchar('tension_peak', { length: 255 }),
  episodeCount: integer('episode_count').notNull(),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  unique('arc_trajectory_unique').on(table.entityId, table.sourceId),
  index('arc_trajectory_entity_idx').on(table.entityId),
]);

export const pendingIRRecords = pgTable('pending_ir_records', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** GP1 (scene) point ID */
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  /** The full IR JSON blob (TaggedProseIR interface) */
  irPayload: jsonb('ir_payload').notNull(),
  /** Confidence from tagger (0.0–1.0) */
  confidence: real('confidence').notNull(),
  confidenceTier: confidenceTierEnum('confidence_tier').notNull(),
  /** Prose text hash — used to detect staleness via DOM mutation */
  proseHash: varchar('prose_hash', { length: 64 }).notNull(),
  /** Has this record been invalidated by text mutation? */
  isStale: boolean('is_stale').notNull().default(false),
  /** Has the user reviewed this? */
  isReviewed: boolean('is_reviewed').notNull().default(false),

  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('pending_ir_point_idx').on(table.pointId),
  index('pending_ir_stale_idx').on(table.isStale, table.isReviewed),
]);

// ============================================================
// CONTEXT CHAIN CACHE
// ============================================================
// Tiered invalidation: GP1+CP1 regen immediately on change,
// CP2+CP3 flagged stale and only regen on next LLM call.

export const contextChainCache = pgTable('context_chain_cache', {
  id: uuid('id').primaryKey().defaultRandom(),
  /** Scope level: 'gp1', 'cp1', 'cp2', 'cp3' */
  scopeLevel: varchar('scope_level', { length: 50 }).notNull(),
  /** The point ID this cache covers */
  scopePointId: uuid('scope_point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  /** Optional entity this cache is scoped to (for entity-specific context) */
  entityId: uuid('entity_id').references(() => entities.id, { onDelete: 'cascade' }),
  /** Serialized context payload (JSON) */
  payload: jsonb('payload').notNull(),
  /** Is this cache entry still fresh? */
  isFresh: boolean('is_fresh').notNull().default(true),
  /**
   * Timestamp when this cache entry was flagged stale.
   * Null = fresh. Non-null = stale since this time.
   * Used by Point Summary View to show "Last updated [relative time]"
   * and render stale indicators on CP2/CP3 summary cards.
   */
  isStaleSince: timestamp('is_stale_since', { withTimezone: true }),
  /** Token count of the payload (for window budget tracking) */
  tokenCount: integer('token_count'),

  generatedAt: timestamp('generated_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('context_cache_scope_idx').on(table.scopeLevel, table.scopePointId),
  index('context_cache_entity_idx').on(table.entityId),
]);

// ============================================================
// REFERENCE IMAGES (kept from v1)
// ============================================================

export const referenceImages = pgTable('reference_images', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  entityId: uuid('entity_id').references(() => entities.id, { onDelete: 'set null' }),
  pointId: uuid('point_id').references(() => points.id, { onDelete: 'set null' }),
  imageUrl: text('image_url').notNull(),
  originalUrl: text('original_url'),
  context: referenceImageContextEnum('context').notNull(),
  prompt: text('prompt'),
  modelId: varchar('model_id', { length: 255 }),
  generationParams: jsonb('generation_params'),
  isReady: boolean('is_ready').notNull().default(false),
  isTagged: boolean('is_tagged').notNull().default(false),
  taggedAt: timestamp('tagged_at', { withTimezone: true }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

// ============================================================
// PRODUCTION BOARD TABLES (kept from v1)
// ============================================================

/** Legacy frame components — Production Board pipeline */
export const frameComponents = pgTable('frame_components', {
  id: uuid('id').primaryKey().defaultRandom(),
  framePointId: uuid('frame_point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  componentType: frameComponentTypeEnum('component_type').notNull(),
  content: text('content'),
  speaker: varchar('speaker', { length: 255 }),
  speakerEntityId: uuid('speaker_entity_id').references(() => entities.id, { onDelete: 'set null' }),
  ordinal: integer('ordinal'),
});

export const dialogueAudio = pgTable('dialogue_audio', {
  id: uuid('id').primaryKey().defaultRandom(),
  frameComponentId: uuid('frame_component_id')
    .notNull()
    .references(() => frameComponents.id, { onDelete: 'cascade' }),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  audioUrl: text('audio_url'),
  status: dialogueAudioStatusEnum('status').notNull().default('pending'),
  elevenLabsRequestId: varchar('eleven_labs_request_id', { length: 255 }),
  groupAudioUrl: text('group_audio_url'),
  groupId: varchar('group_id', { length: 64 }),
  offsetMs: integer('offset_ms'),
  durationMs: integer('duration_ms'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const beatShots = pgTable('beat_shots', {
  id: uuid('id').primaryKey().defaultRandom(),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  imageUrl: text('image_url'),
  prompt: text('prompt').notNull(),
  modelId: varchar('model_id', { length: 255 }).notNull(),
  status: beatShotStatusEnum('status').notNull().default('pending'),
  replicateId: varchar('replicate_id', { length: 255 }),
  generationParams: jsonb('generation_params'),
  qaResult: jsonb('qa_result'),
  testMode: varchar('test_mode', { length: 64 }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const actionVideos = pgTable('action_videos', {
  id: uuid('id').primaryKey().defaultRandom(),
  frameComponentId: uuid('frame_component_id')
    .notNull()
    .references(() => frameComponents.id, { onDelete: 'cascade' }),
  beatShotId: uuid('beat_shot_id').references(() => beatShots.id, { onDelete: 'set null' }),
  videoUrl: text('video_url'),
  prompt: text('prompt').notNull(),
  modelId: varchar('model_id', { length: 255 }).notNull(),
  status: varchar('status', { length: 50 }).notNull().default('pending'),
  durationSec: varchar('duration_sec', { length: 20 }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const frameCuts = pgTable('frame_cuts', {
  id: uuid('id').primaryKey().defaultRandom(),
  beatShotId: uuid('beat_shot_id')
    .notNull()
    .references(() => beatShots.id, { onDelete: 'cascade' }),
  framePointId: uuid('frame_point_id')
    .references(() => points.id, { onDelete: 'cascade' }),
  imageUrl: text('image_url'),
  cameraDirection: text('camera_direction').notNull(),
  prompt: text('prompt').notNull(),
  status: varchar('status', { length: 50 }).notNull().default('pending'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const boardRuns = pgTable('board_runs', {
  id: uuid('id').primaryKey().defaultRandom(),
  projectId: uuid('project_id')
    .notNull()
    .references(() => projects.id, { onDelete: 'cascade' }),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  status: varchar('status', { length: 50 }).notNull().default('pending'),
  model: varchar('model', { length: 50 }).notNull(),
  mode: varchar('mode', { length: 20 }).notNull(),
  totalFrames: integer('total_frames').default(0),
  completedFrames: integer('completed_frames').default(0),
  failedFrames: integer('failed_frames').default(0),
  config: jsonb('config').default({}),
  startedAt: timestamp('started_at', { withTimezone: true }),
  completedAt: timestamp('completed_at', { withTimezone: true }),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  index('board_runs_project_id_idx').on(table.projectId),
  index('board_runs_source_id_idx').on(table.sourceId),
]);

// ============================================================
// JOBS (unchanged from v1)
// ============================================================

export const jobs = pgTable('jobs', {
  id: uuid('id').primaryKey().defaultRandom(),
  projectId: uuid('project_id')
    .notNull()
    .references(() => projects.id, { onDelete: 'cascade' }),
  jobType: varchar('job_type', { length: 255 }).notNull(),
  status: jobStatusEnum('status').notNull().default('pending'),
  stage: varchar('stage', { length: 255 }),
  progress: integer('progress').default(0),
  result: jsonb('result'),
  error: text('error'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
});

// ============================================================
// NEWS / NOTIFICATIONS (unchanged from v1)
// ============================================================

export const newsPosts = pgTable('news_posts', {
  id: uuid('id').primaryKey().defaultRandom(),
  title: varchar('title', { length: 255 }).notNull(),
  version: varchar('version', { length: 20 }),
  category: varchar('category', { length: 50 }).notNull().default('update'),
  body: text('body').notNull(),
  tags: text('tags'),
  pinned: boolean('pinned').notNull().default(false),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const newsReads = pgTable('news_reads', {
  id: uuid('id').primaryKey().defaultRandom(),
  userId: uuid('user_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  postId: uuid('post_id').notNull().references(() => newsPosts.id, { onDelete: 'cascade' }),
  readAt: timestamp('read_at', { withTimezone: true }).notNull().defaultNow(),
});

// ============================================================
// RELATIONS
// ============================================================

export const usersRelations = relations(users, ({ many }) => ({
  projects: many(projects),
}));

export const projectsRelations = relations(projects, ({ one, many }) => ({
  user: one(users, { fields: [projects.userId], references: [users.id] }),
  sources: many(sources),
  entities: many(entities),
  jobs: many(jobs),
  boardRuns: many(boardRuns),
}));

export const sourcesRelations = relations(sources, ({ one, many }) => ({
  project: one(projects, { fields: [sources.projectId], references: [projects.id] }),
  versions: many(sourceVersions),
  points: many(points),
  narrativeThreads: many(narrativeThreads),
  beatShots: many(beatShots),
}));

export const sourceVersionsRelations = relations(sourceVersions, ({ one }) => ({
  source: one(sources, { fields: [sourceVersions.sourceId], references: [sources.id] }),
}));

// --- Point hierarchy relations ---

export const pointsRelations = relations(points, ({ one, many }) => ({
  source: one(sources, { fields: [points.sourceId], references: [sources.id] }),
  parent: one(points, {
    fields: [points.parentId],
    references: [points.id],
    relationName: 'parentChild',
  }),
  children: many(points, { relationName: 'parentChild' }),
  location: one(entities, { fields: [points.locationId], references: [entities.id] }),
  beats: many(beats),
  entityPresence: many(sceneEntityPresence),
  sceneTags: many(sceneTags),
  pendingIR: many(pendingIRRecords),
  beatShots: many(beatShots),
  contextCache: many(contextChainCache),
}));

// --- Beat relations ---

export const beatsRelations = relations(beats, ({ one, many }) => ({
  point: one(points, { fields: [beats.pointId], references: [points.id] }),
  itemEntity: one(entities, {
    fields: [beats.itemEntityId],
    references: [entities.id],
    relationName: 'beatItem',
  }),
  objectEntity: one(entities, {
    fields: [beats.objectEntityId],
    references: [entities.id],
    relationName: 'beatObject',
  }),
  attachments: many(beatAttachments),
  triggeredStates: many(characterStates, { relationName: 'triggerBeat' }),
  resolvedStates: many(characterStates, { relationName: 'resolutionBeat' }),
}));

export const beatAttachmentsRelations = relations(beatAttachments, ({ one }) => ({
  beat: one(beats, { fields: [beatAttachments.beatId], references: [beats.id] }),
  speakerEntity: one(entities, {
    fields: [beatAttachments.speakerEntityId],
    references: [entities.id],
  }),
}));

// --- Entity relations ---

export const entitiesRelations = relations(entities, ({ one, many }) => ({
  project: one(projects, { fields: [entities.projectId], references: [projects.id] }),
  source: one(sources, { fields: [entities.sourceId], references: [sources.id] }),
  subEntries: many(entitySubEntries),
  aliases: many(entityAliases),
  images: many(entityImages),
  evidence: many(entityEvidence),
  factions: many(entityFactions, { relationName: 'memberEntity' }),
  factionMembers: many(entityFactions, { relationName: 'factionEntity' }),
  outgoingRelationships: many(entityRelationships, { relationName: 'sourceEntity' }),
  incomingRelationships: many(entityRelationships, { relationName: 'targetEntity' }),
  scenePresence: many(sceneEntityPresence),
  characterStates: many(characterStates),
  ownedPossessions: many(entityPossessions, { relationName: 'owner' }),
  possessedBy: many(entityPossessions, { relationName: 'owned' }),
  dialogueAudio: many(dialogueAudio),
}));

export const entitySubEntriesRelations = relations(entitySubEntries, ({ one }) => ({
  entity: one(entities, { fields: [entitySubEntries.entityId], references: [entities.id] }),
}));

export const entityAliasesRelations = relations(entityAliases, ({ one }) => ({
  entity: one(entities, { fields: [entityAliases.entityId], references: [entities.id] }),
}));

export const entityImagesRelations = relations(entityImages, ({ one }) => ({
  entity: one(entities, { fields: [entityImages.entityId], references: [entities.id] }),
}));

export const entityEvidenceRelations = relations(entityEvidence, ({ one }) => ({
  entity: one(entities, { fields: [entityEvidence.entityId], references: [entities.id] }),
}));

export const entityFactionsRelations = relations(entityFactions, ({ one }) => ({
  entity: one(entities, {
    fields: [entityFactions.entityId],
    references: [entities.id],
    relationName: 'memberEntity',
  }),
  faction: one(entities, {
    fields: [entityFactions.factionId],
    references: [entities.id],
    relationName: 'factionEntity',
  }),
}));

export const entityRelationshipsRelations = relations(entityRelationships, ({ one }) => ({
  sourceEntity: one(entities, {
    fields: [entityRelationships.sourceEntityId],
    references: [entities.id],
    relationName: 'sourceEntity',
  }),
  targetEntity: one(entities, {
    fields: [entityRelationships.targetEntityId],
    references: [entities.id],
    relationName: 'targetEntity',
  }),
}));

export const characterStatesRelations = relations(characterStates, ({ one }) => ({
  entity: one(entities, { fields: [characterStates.entityId], references: [entities.id] }),
  triggerBeat: one(beats, {
    fields: [characterStates.triggerBeatId],
    references: [beats.id],
    relationName: 'triggerBeat',
  }),
  resolutionBeat: one(beats, {
    fields: [characterStates.resolutionBeatId],
    references: [beats.id],
    relationName: 'resolutionBeat',
  }),
}));

export const sceneEntityPresenceRelations = relations(sceneEntityPresence, ({ one }) => ({
  point: one(points, { fields: [sceneEntityPresence.pointId], references: [points.id] }),
  entity: one(entities, { fields: [sceneEntityPresence.entityId], references: [entities.id] }),
}));

export const entityPossessionsRelations = relations(entityPossessions, ({ one }) => ({
  owner: one(entities, {
    fields: [entityPossessions.ownerEntityId],
    references: [entities.id],
    relationName: 'owner',
  }),
  owned: one(entities, {
    fields: [entityPossessions.ownedEntityId],
    references: [entities.id],
    relationName: 'owned',
  }),
  startPoint: one(points, {
    fields: [entityPossessions.startPointId],
    references: [points.id],
    relationName: 'possessionStart',
  }),
  endPoint: one(points, {
    fields: [entityPossessions.endPointId],
    references: [points.id],
    relationName: 'possessionEnd',
  }),
}));

// --- Thread relations ---

export const narrativeThreadsRelations = relations(narrativeThreads, ({ one, many }) => ({
  source: one(sources, { fields: [narrativeThreads.sourceId], references: [sources.id] }),
  sceneTags: many(sceneTags),
}));

export const sceneTagsRelations = relations(sceneTags, ({ one }) => ({
  point: one(points, { fields: [sceneTags.pointId], references: [points.id] }),
  thread: one(narrativeThreads, { fields: [sceneTags.threadId], references: [narrativeThreads.id] }),
}));

export const projectionResultsRelations = relations(projectionResults, ({ one }) => ({
  source: one(sources, { fields: [projectionResults.sourceId], references: [sources.id] }),
  seededBlock: one(outlineBlocks, { fields: [projectionResults.seededBlockId], references: [outlineBlocks.id] }),
}));

export const entityArcTrajectoriesRelations = relations(entityArcTrajectories, ({ one }) => ({
  entity: one(entities, { fields: [entityArcTrajectories.entityId], references: [entities.id] }),
  source: one(sources, { fields: [entityArcTrajectories.sourceId], references: [sources.id] }),
}));

// --- Pending IR relations ---

export const pendingIRRecordsRelations = relations(pendingIRRecords, ({ one }) => ({
  point: one(points, { fields: [pendingIRRecords.pointId], references: [points.id] }),
}));

// --- Context cache relations ---

export const contextChainCacheRelations = relations(contextChainCache, ({ one }) => ({
  scopePoint: one(points, { fields: [contextChainCache.scopePointId], references: [points.id] }),
  entity: one(entities, { fields: [contextChainCache.entityId], references: [entities.id] }),
}));

// --- Reference image relations ---

export const referenceImagesRelations = relations(referenceImages, ({ one }) => ({
  source: one(sources, { fields: [referenceImages.sourceId], references: [sources.id] }),
  entity: one(entities, { fields: [referenceImages.entityId], references: [entities.id] }),
  point: one(points, { fields: [referenceImages.pointId], references: [points.id] }),
}));

// --- Production Board relations ---

export const frameComponentsRelations = relations(frameComponents, ({ one, many }) => ({
  framePoint: one(points, { fields: [frameComponents.framePointId], references: [points.id] }),
  speakerEntity: one(entities, { fields: [frameComponents.speakerEntityId], references: [entities.id] }),
  dialogueAudio: many(dialogueAudio),
  actionVideos: many(actionVideos),
}));

export const dialogueAudioRelations = relations(dialogueAudio, ({ one }) => ({
  frameComponent: one(frameComponents, { fields: [dialogueAudio.frameComponentId], references: [frameComponents.id] }),
  entity: one(entities, { fields: [dialogueAudio.entityId], references: [entities.id] }),
}));

export const beatShotsRelations = relations(beatShots, ({ one, many }) => ({
  point: one(points, { fields: [beatShots.pointId], references: [points.id] }),
  source: one(sources, { fields: [beatShots.sourceId], references: [sources.id] }),
  actionVideos: many(actionVideos),
  frameCuts: many(frameCuts),
}));

export const actionVideosRelations = relations(actionVideos, ({ one }) => ({
  frameComponent: one(frameComponents, { fields: [actionVideos.frameComponentId], references: [frameComponents.id] }),
  beatShot: one(beatShots, { fields: [actionVideos.beatShotId], references: [beatShots.id] }),
}));

export const frameCutsRelations = relations(frameCuts, ({ one }) => ({
  beatShot: one(beatShots, { fields: [frameCuts.beatShotId], references: [beatShots.id] }),
  framePoint: one(points, { fields: [frameCuts.framePointId], references: [points.id] }),
}));

export const boardRunsRelations = relations(boardRuns, ({ one }) => ({
  project: one(projects, { fields: [boardRuns.projectId], references: [projects.id] }),
  source: one(sources, { fields: [boardRuns.sourceId], references: [sources.id] }),
}));

// --- News relations ---

export const newsPostsRelations = relations(newsPosts, ({ many }) => ({
  reads: many(newsReads),
}));

export const newsReadsRelations = relations(newsReads, ({ one }) => ({
  user: one(users, { fields: [newsReads.userId], references: [users.id] }),
  post: one(newsPosts, { fields: [newsReads.postId], references: [newsPosts.id] }),
}));

// --- Job relations ---

export const jobsRelations = relations(jobs, ({ one }) => ({
  project: one(projects, { fields: [jobs.projectId], references: [projects.id] }),
}));

// ============================================================
// BACKWARD COMPATIBILITY ALIASES (v1 → v2)
// ============================================================
// These aliases allow v1 code (e.g., bootstrap.ts) to import the old table
// names while referencing the renamed v2 tables under the hood.

/** @deprecated Use entitySubEntries instead. Placeholder for v1 pipeline compat (bootstrap.ts). */
export const entityFields = pgTable('entity_fields', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  fieldName: varchar('field_name', { length: 255 }).notNull(),
  fieldValue: text('field_value'),
});

/** @deprecated Use sceneEntityPresence instead. Placeholder for v1 pipeline compat (bootstrap.ts). */
export const pointEntityPresence = pgTable('point_entity_presence', {
  id: uuid('id').primaryKey().defaultRandom(),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  entityType: entityTypeEnum('entity_type').notNull(),
  role: varchar('role', { length: 255 }),
  characterName: varchar('character_name', { length: 255 }),
  origin: varchar('origin', { length: 50 }).notNull().default('pipeline'),
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
}, (table) => [
  unique('point_entity_presence_unique').on(table.pointId, table.entityId),
]);

/** @deprecated Use sceneTags instead. Placeholder for v1 pipeline compat (bootstrap.ts). */
export const threadPoints = pgTable('thread_points', {
  id: uuid('id').primaryKey().defaultRandom(),
  threadId: uuid('thread_id')
    .notNull()
    .references(() => narrativeThreads.id, { onDelete: 'cascade' }),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  intensity: real('intensity'),
  position: real('position'),
});

// The following tables were removed in v2 (glyph library scrapped, world context
// migrated to entity sub-entries). These placeholder definitions preserve the
// old table shapes so that v1 pipeline code (bootstrap.ts) can still compile
// and insert rows without crashing. The underlying DB tables still exist from
// the v1 migration and will be dropped once bootstrap.ts is fully migrated.

/** @deprecated Glyph library removed in v2. Placeholder for v1 pipeline compat. */
export const entityGlyphs = pgTable('entity_glyphs', {
  id: uuid('id').primaryKey().defaultRandom(),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  glyphId: varchar('glyph_id', { length: 255 }),
  glyphDomain: varchar('glyph_domain', { length: 255 }),
  sourceField: varchar('source_field', { length: 255 }),
});

/** @deprecated Glyph library removed in v2. Placeholder for v1 pipeline compat. */
export const pointGlyphs = pgTable('point_glyphs', {
  id: uuid('id').primaryKey().defaultRandom(),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  glyphId: varchar('glyph_id', { length: 255 }),
  glyphDomain: varchar('glyph_domain', { length: 255 }),
  sourceField: varchar('source_field', { length: 255 }),
});

/** @deprecated World context migrated to entity sub-entries in v2. Placeholder for v1 pipeline compat. */
export const worldContext = pgTable('world_context', {
  id: uuid('id').primaryKey().defaultRandom(),
  sourceId: uuid('source_id')
    .notNull()
    .references(() => sources.id, { onDelete: 'cascade' }),
  era: text('era'),
  culture: text('culture'),
  clothingNorms: text('clothing_norms'),
  architectureStyle: text('architecture_style'),
  colorPalette: text('color_palette'),
  lightingStyle: text('lighting_style'),
  mood: text('mood'),
  technologyLevel: text('technology_level'),
  technologyItems: text('technology_items'),
  infrastructure: text('infrastructure'),
  biome: text('biome'),
  climate: text('climate'),
  floraDesc: text('flora_desc'),
  naturalMood: text('natural_mood'),
  timeDistribution: jsonb('time_distribution'),
  rawJson: jsonb('raw_json'),
});

/** @deprecated Use sceneEntityPresence. Kept for v1 pipeline compat. */
export const pointCharacters = pgTable('point_characters', {
  id: uuid('id').primaryKey().defaultRandom(),
  pointId: uuid('point_id')
    .notNull()
    .references(() => points.id, { onDelete: 'cascade' }),
  entityId: uuid('entity_id')
    .notNull()
    .references(() => entities.id, { onDelete: 'cascade' }),
  characterName: varchar('character_name', { length: 255 }),
  role: varchar('role', { length: 255 }),
});

// entityFields already defined above (line ~1385) for v1 compat
