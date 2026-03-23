/**
 * LUCID LINES — Opus 4.6 Extraction Contract
 *
 * TWO LAYERS IN ONE FILE:
 *
 * 1. RAW JSON SCHEMA (OPUS_EXTRACTION_TOOL_SCHEMA)
 *    The exact `input_schema` passed to Claude API's tool_choice for Structured
 *    JSON Output. This is what Opus sees and must conform to. Designed to be
 *    LLM-friendly: flat beat array with inline scene boundaries, flat sub_entries
 *    object with additionalProperties, 56 canonical verbs hardcoded in the enum
 *    so Opus does the verb mapping natively.
 *
 * 2. ZOD VALIDATION + DB MAPPING LAYER
 *    Post-response validation, additive policy enforcement, entity ref parsing,
 *    and mapping from the API response shape to Drizzle insert types.
 *
 * FLOW: Source text → Opus (constrained by JSON schema) → Raw JSON → Zod parse
 *       → Validation (additive policy, detail_type, refs) → DB mapping → Drizzle inserts
 *
 * REFERENCES:
 *   Master Spec: Section 2 (Opus Extraction), Section 3 (Entity Stores),
 *                Section 19 (Zone A Symbolic Language)
 *   DB Schema:   schema-v2.ts (points, beats, entities, entitySubEntries)
 */

import { z } from 'zod';

// ============================================================
// CANONICAL VERBS — 55 unique strings, 56 operator-verb pairs
// (REVEAL appears in both ACTION and SETTING)
//
// v2 additions: EXPRESS (non-verbal), LOSE (possession close),
//               ENDURE (involuntary physical state)
// ============================================================

export const CANONICAL_VERBS = {
  ACTION: [
    'MOVE', 'TAKE', 'GIVE', 'USE', 'ATTACK', 'DEFEND', 'CREATE', 'DESTROY',
    'OBSERVE', 'ENTER', 'EXIT', 'REVEAL', 'CONCEAL', 'PURSUE', 'FLEE',
    'TOUCH', 'BREAK', 'BUILD', 'SEARCH', 'WAIT',
    'EXPRESS',  // non-verbal: glare, nod, sigh, gesture, smirk
    'LOSE',     // closes POSSESSION edge without recipient: drop, discard, misplace
  ],
  DIALOGUE: [
    'SAY', 'ASK', 'COMMAND', 'WHISPER', 'SHOUT', 'PLEAD', 'THREATEN',
    'CONFESS', 'LIE', 'NARRATE',
  ],
  SETTING: ['DESCRIBE', 'SHIFT', 'REVEAL', 'WEATHER', 'TIME'],
  RELATION: [
    'ALLY', 'BETRAY', 'LOVE', 'FEAR', 'TRUST', 'DISTRUST', 'SUBMIT',
    'DOMINATE', 'FORGIVE', 'ABANDON',
  ],
  STATE: [
    'FEEL', 'REALIZE', 'DECIDE', 'REMEMBER', 'FORGET', 'TRANSFORM',
    'DOUBT', 'RESOLVE',
    'ENDURE',   // involuntary physical: fall, collapse, bleed, faint, stagger
  ],
} as const;

/** All unique verb strings (55 — REVEAL counted once) */
export const ALL_CANONICAL_VERBS = [
  ...new Set(Object.values(CANONICAL_VERBS).flat()),
] as const;

/** Map from verb → valid operator(s). REVEAL maps to both ACTION and SETTING. */
export const VERB_TO_OPERATORS: Record<string, string[]> = {};
for (const [op, verbs] of Object.entries(CANONICAL_VERBS)) {
  for (const verb of verbs) {
    if (!VERB_TO_OPERATORS[verb]) VERB_TO_OPERATORS[verb] = [];
    VERB_TO_OPERATORS[verb].push(op);
  }
}

// ============================================================
// LAYER 1: RAW JSON SCHEMA FOR CLAUDE API
// ============================================================
// This is the exact `input_schema` object passed to the Anthropic API
// in tool_choice for Structured JSON Output mode. Opus conforms to this.
//
// Design decisions:
// - Flat story_events array with inline scene_boundary (not scene-grouped)
//   because Opus processes linearly and marks boundaries as it goes.
// - sub_entries as flat object with additionalProperties:true for
//   LLM-friendly output. Backend decomposes into category/field rows.
// - Entity prefixes (chr/loc/prp/wld/det) match the spec's ref format.
// - All 56 canonical verbs in the enum — Opus canonicalizes natively.

export const OPUS_EXTRACTION_TOOL_SCHEMA = {
  type: 'object' as const,
  description:
    'Extracts entities and narrative beats from imported unstructured text. ' +
    'Adheres strictly to the additive entity model and canonical beat shorthand.',
  properties: {
    entities_delta: {
      type: 'array' as const,
      description:
        'Additive-only entity extraction. Do not overwrite existing facts. ' +
        'If an entity is new, provide all inferred fields.',
      items: {
        type: 'object' as const,
        properties: {
          entity_id: {
            type: ['string', 'null'] as const,
            description:
              "The system ID if the entity already exists in context (e.g., '42'). " +
              'Null if this is a newly discovered entity.',
          },
          entity_type: {
            type: 'string' as const,
            enum: ['chr', 'loc', 'prp', 'wld', 'det'],
            description: 'The entity prefix class.',
          },
          name: {
            type: 'string' as const,
            description: 'The primary display name.',
          },
          aliases: {
            type: 'array' as const,
            items: { type: 'string' as const },
            description: 'Alternate names, nicknames, titles for this entity.',
          },
          sub_entries: {
            type: 'object' as const,
            description:
              "The discrete facts to ADD to this entity's container. " +
              'Only include keys where new information is discovered.',
            properties: {
              // --- CHARACTER fields ---
              appearance: { type: 'string' as const },
              personality: { type: 'string' as const },
              behavior: { type: 'string' as const },
              vocal: { type: 'string' as const },
              dynamics: { type: 'string' as const },
              backstory: { type: 'string' as const },
              motivation: { type: 'string' as const },
              goals: { type: 'string' as const },
              occupation: { type: 'string' as const },
              // --- LOCATION fields ---
              atmosphere: { type: 'string' as const },
              physical: { type: 'string' as const },
              features: { type: 'string' as const },
              // --- PROP fields ---
              prop_type: { type: 'string' as const },
              narrative_role: { type: 'string' as const },
              // --- WORLD fields ---
              era: { type: 'string' as const },
              culture: { type: 'string' as const },
              technology: { type: 'string' as const },
              // --- WORLD_DETAIL discriminator ---
              detail_type: {
                type: 'string' as const,
                enum: [
                  'FACTION', 'CULTURE', 'TECHNOLOGY', 'RELIGION',
                  'MAGIC_SYSTEM', 'ORGANIZATION', 'ECONOMY', 'CUSTOM',
                ],
              },
              // --- Catch-all fields ---
              role: { type: 'string' as const },
              visual_summary: { type: 'string' as const },
              significance: { type: 'string' as const },
              voice_description: { type: 'string' as const },
            },
            additionalProperties: true,
          },
        },
        required: ['entity_type', 'name', 'sub_entries'],
      },
    },

    story_events: {
      type: 'array' as const,
      description:
        'The extracted narrative beats, mapped to the exact 56 canonical verbs.',
      items: {
        type: 'object' as const,
        properties: {
          scene_boundary_reason: {
            type: ['string', 'null'] as const,
            enum: [
              'LOCATION_CHANGE', 'TIME_JUMP', 'CHARACTER_FOCUS',
              'PARAGRAPH_COMPLETION', null,
            ],
            description:
              'Include ONLY if this beat marks the start of a new GP1 scene. Null otherwise.',
          },
          // --- Scene temporal data (only when scene_boundary_reason is non-null) ---
          scene_location: {
            type: ['string', 'null'] as const,
            description:
              'Location text for the new scene. Only set when scene_boundary_reason is non-null.',
          },
          scene_time_of_day: {
            type: ['string', 'null'] as const,
            enum: ['DAWN', 'MORNING', 'MIDDAY', 'AFTERNOON', 'DUSK', 'NIGHT', null],
            description:
              'Time of day for the new scene. Only set when scene_boundary_reason is non-null.',
          },
          scene_explicit_time: {
            type: ['string', 'null'] as const,
            description:
              'Explicit time reference (e.g., "3:42 AM", "Two days later"). ' +
              'Only set when scene_boundary_reason is non-null.',
          },
          scene_title: {
            type: ['string', 'null'] as const,
            description:
              'Scene title if inferable (e.g., from a screenplay heading like "INT. TAVERN - NIGHT").',
          },
          operator: {
            type: 'string' as const,
            enum: ['ACTION', 'DIALOGUE', 'SETTING', 'RELATION', 'STATE'],
            description: 'The beat type.',
          },
          item: {
            type: 'string' as const,
            description:
              "The subject entity. Format: '[type:id]Name' if known, or just 'Name' if unresolved.",
          },
          verb: {
            type: 'string' as const,
            enum: [...ALL_CANONICAL_VERBS],
            description: 'Must be exactly one of the 56 canonical verbs.',
          },
          object: {
            type: ['string', 'null'] as const,
            description:
              'The target entity or free text content of the beat. ' +
              'Required for DIALOGUE (spoken content) and RELATION (target entity).',
          },
          raw_prose_chunk: {
            type: 'string' as const,
            description:
              'The exact verbatim substring from the imported text that generated this beat.',
          },
          attempted: {
            type: 'boolean' as const,
            description:
              'True if the action was attempted but NOT completed (e.g., "tried to break", ' +
              '"failed to escape"). When true, the compiler suppresses state changes on the ' +
              'target entity. Default false — omit for successful/completed actions.',
          },
        },
        required: ['operator', 'item', 'verb', 'raw_prose_chunk'],
      },
    },
  },
  required: ['entities_delta', 'story_events'],
};

// ============================================================
// LAYER 2: ZOD VALIDATION (post-response)
// ============================================================
// Validates and transforms the raw API response into typed objects
// ready for the DB mapping layer.

/** Entity type prefix → full DB enum value */
const ENTITY_PREFIX_MAP: Record<string, string> = {
  chr: 'character',
  loc: 'location',
  prp: 'prop',
  wld: 'world',
  det: 'world_detail',
};

/** Operator name → DB beat_type enum value */
const OPERATOR_MAP: Record<string, string> = {
  ACTION: 'action',
  DIALOGUE: 'dialogue',
  SETTING: 'setting',
  RELATION: 'relation',
  STATE: 'state',
};

/** Scene boundary reason → DB enum value */
const BOUNDARY_REASON_MAP: Record<string, string> = {
  LOCATION_CHANGE: 'location_change',
  TIME_JUMP: 'time_jump',
  CHARACTER_FOCUS: 'character_focus',
  PARAGRAPH_COMPLETION: 'paragraph_completion',
};

/** Time of day → DB enum value */
const TIME_OF_DAY_MAP: Record<string, string> = {
  DAWN: 'dawn',
  MORNING: 'morning',
  MIDDAY: 'midday',
  AFTERNOON: 'afternoon',
  DUSK: 'dusk',
  NIGHT: 'night',
};

// --- Entity ref parser ---

/**
 * Parsed entity reference from Opus item/object fields.
 * Format: "[type:id]Name" → { prefix: "chr", id: "42", name: "Marcus" }
 * Unresolved: "Marcus" → { prefix: null, id: null, name: "Marcus" }
 */
export interface ParsedEntityRef {
  prefix: string | null;
  id: string | null;
  name: string;
}

const ENTITY_REF_REGEX = /^\[(\w+):(\w+)\](.+)$/;

/**
 * Parses an entity reference string from Opus.
 * Handles both resolved ("[chr:42]Marcus") and unresolved ("Marcus") formats.
 */
export function parseEntityRef(ref: string): ParsedEntityRef {
  const match = ref.match(ENTITY_REF_REGEX);
  if (match) {
    return { prefix: match[1], id: match[2], name: match[3] };
  }
  return { prefix: null, id: null, name: ref };
}

// --- Zod schemas for validation ---

const EntityDeltaItemSchema = z.object({
  entity_id: z.union([z.string(), z.null()]).optional(),
  entity_type: z.enum(['chr', 'loc', 'prp', 'wld', 'det']),
  name: z.string().min(1),
  aliases: z.array(z.string()).optional().default([]),
  sub_entries: z.record(z.string(), z.unknown()),
});

const StoryEventItemSchema = z.object({
  scene_boundary_reason: z.union([
    z.enum(['LOCATION_CHANGE', 'TIME_JUMP', 'CHARACTER_FOCUS', 'PARAGRAPH_COMPLETION']),
    z.null(),
  ]).optional(),
  scene_location: z.union([z.string(), z.null()]).optional(),
  scene_time_of_day: z.union([
    z.enum(['DAWN', 'MORNING', 'MIDDAY', 'AFTERNOON', 'DUSK', 'NIGHT']),
    z.null(),
  ]).optional(),
  scene_explicit_time: z.union([z.string(), z.null()]).optional(),
  scene_title: z.union([z.string(), z.null()]).optional(),
  operator: z.enum(['ACTION', 'DIALOGUE', 'SETTING', 'RELATION', 'STATE']),
  item: z.string().min(1),
  verb: z.enum(ALL_CANONICAL_VERBS as unknown as [string, ...string[]]),
  object: z.union([z.string(), z.null()]).optional(),
  raw_prose_chunk: z.string().min(1),
  attempted: z.boolean().optional().default(false),
});

const OpusRawResponseSchema = z.object({
  entities_delta: z.array(EntityDeltaItemSchema),
  story_events: z.array(StoryEventItemSchema),
});

// ============================================================
// MAPPED TYPES (ready for Drizzle inserts)
// ============================================================

/** Entity delta mapped to DB shape */
export interface MappedEntityDelta {
  existingEntityId: string | null;
  isNew: boolean;
  name: string;
  entityType: string; // 'character' | 'location' | ... (full DB enum value)
  detailType: string | null;
  /**
   * Aliases from Opus extraction. Additive — never removes existing aliases.
   * Each alias includes an inferred type (nickname, alter_ego, title, etc.).
   */
  aliases: Array<{ name: string; aliasType: string }>;
  /** Flat sub_entries decomposed into category/field pairs */
  subEntries: Array<{
    category: string;
    fieldName: string;
    fieldValue: string;
    origin: 'opus_import';
  }>;
  voiceDescription: string | null;
  description: string | null;
  significance: string | null;
}

/** Beat mapped to DB shape */
export interface MappedBeat {
  beatType: string; // 'action' | 'dialogue' | ... (DB enum value)
  itemRef: ParsedEntityRef;
  itemText: string;
  verbCanonical: string;
  objectRef: ParsedEntityRef | null;
  objectText: string | null;
  proseSpan: string;
  /** True = intent without execution. Compiler suppresses target state changes. */
  attempted: boolean;
}

/** Scene boundary mapped to DB shape */
export interface MappedSceneBoundary {
  boundaryReason: string; // DB enum value
  locationText: string | null;
  timeOfDay: string | null; // DB enum value
  explicitTime: string | null;
  title: string | null;
}

/** A scene with its beats, ready for insertion */
export interface MappedScene {
  boundary: MappedSceneBoundary;
  beats: MappedBeat[];
}

/** The fully mapped extraction result */
export interface MappedExtractionResult {
  entities: MappedEntityDelta[];
  scenes: MappedScene[];
}

// ============================================================
// DECOMPOSITION: flat sub_entries → category/field pairs
// ============================================================

/**
 * Maps well-known sub_entry keys to their entity_sub_entries category.
 * Keys not in this map are treated as category=key, field=key.
 */
const SUB_ENTRY_CATEGORY_MAP: Record<string, string> = {
  // CHARACTER
  appearance: 'appearance',
  personality: 'personality',
  behavior: 'behavior',
  vocal: 'vocal',
  dynamics: 'dynamics',
  backstory: 'backstory',
  motivation: 'goals',
  goals: 'goals',
  occupation: 'occupation',
  skills: 'skills',
  // LOCATION
  physical: 'physical',
  atmosphere: 'atmosphere',
  features: 'features',
  // PROP
  prop_type: 'physical',
  narrative_role: 'narrative_role',
  // WORLD
  era: 'era',
  culture: 'culture',
  technology: 'technology',
  // Catch-alls
  role: 'dynamics',
  visual_summary: 'appearance',
};

/**
 * Decomposes a flat sub_entries object from Opus into category/field pairs
 * for the `entity_sub_entries` table.
 *
 * Keys like "appearance" → { category: "appearance", fieldName: "appearance", fieldValue: "..." }
 * Extracts detail_type, voice_description, significance, description as separate fields.
 */
function decomposeSubEntries(
  subEntries: Record<string, unknown>,
): {
  rows: Array<{ category: string; fieldName: string; fieldValue: string; origin: 'opus_import' }>;
  detailType: string | null;
  voiceDescription: string | null;
  description: string | null;
  significance: string | null;
} {
  const rows: Array<{ category: string; fieldName: string; fieldValue: string; origin: 'opus_import' }> = [];
  let detailType: string | null = null;
  let voiceDescription: string | null = null;
  let description: string | null = null;
  let significance: string | null = null;

  for (const [key, value] of Object.entries(subEntries)) {
    if (value == null || value === '') continue;
    const strValue = String(value);

    // Extract special fields that go on the entity row, not sub_entries
    if (key === 'detail_type') {
      detailType = strValue.toLowerCase();
      continue;
    }
    if (key === 'voice_description') {
      voiceDescription = strValue;
      continue;
    }
    if (key === 'description') {
      description = strValue;
      continue;
    }
    if (key === 'significance') {
      significance = strValue;
      continue;
    }

    const category = SUB_ENTRY_CATEGORY_MAP[key] ?? key;
    rows.push({
      category,
      fieldName: key,
      fieldValue: strValue,
      origin: 'opus_import',
    });
  }

  return { rows, detailType, voiceDescription, description, significance };
}

// ============================================================
// VALIDATION + MAPPING PIPELINE
// ============================================================

/**
 * Validates and maps a raw Opus API response into DB-ready structures.
 *
 * Steps:
 * 1. Zod parse (structural validation)
 * 2. Entity mapping (prefix → full type, sub_entries decomposition)
 * 3. Beat mapping (operator → beat_type, entity ref parsing)
 * 4. Scene grouping (split flat array at boundary markers)
 *
 * Does NOT enforce additive policy — that requires DB state.
 * Call `enforceAdditivePolicy()` per-entity after matching to existing records.
 */
export function validateAndMapExtractionResponse(raw: unknown): {
  success: boolean;
  data?: MappedExtractionResult;
  errors?: string[];
} {
  // 1. Zod parse
  const parsed = OpusRawResponseSchema.safeParse(raw);
  if (!parsed.success) {
    return {
      success: false,
      errors: parsed.error.errors.map((e) => `${e.path.join('.')}: ${e.message}`),
    };
  }

  const { entities_delta, story_events } = parsed.data;

  // 2. Map entities
  const mappedEntities: MappedEntityDelta[] = entities_delta.map((raw) => {
    const { rows, detailType, voiceDescription, description, significance } =
      decomposeSubEntries(raw.sub_entries);

    return {
      existingEntityId: raw.entity_id ?? null,
      isNew: raw.entity_id == null,
      name: raw.name,
      entityType: ENTITY_PREFIX_MAP[raw.entity_type] ?? raw.entity_type,
      detailType,
      // Map raw alias strings to typed alias objects.
      // Default to 'nickname' — Opus doesn't distinguish alias types yet.
      // Future: extend Opus schema to include alias_type per alias.
      aliases: (raw.aliases ?? []).map((a) => ({ name: a, aliasType: 'nickname' })),
      subEntries: rows,
      voiceDescription,
      description,
      significance,
    };
  });

  // 3. Validate detail_type constraints
  const constraintErrors: string[] = [];
  for (const entity of mappedEntities) {
    if (entity.entityType === 'world_detail' && !entity.detailType) {
      constraintErrors.push(
        `Entity "${entity.name}" is type world_detail but missing detail_type in sub_entries`
      );
    }
    if (entity.entityType !== 'world_detail' && entity.detailType) {
      constraintErrors.push(
        `Entity "${entity.name}" is type ${entity.entityType} but has detail_type — ` +
        `detail_type belongs only in world_detail sub_entries`
      );
    }
  }

  if (constraintErrors.length > 0) {
    return { success: false, errors: constraintErrors };
  }

  // 4. Map beats + group into scenes at boundary markers
  const scenes: MappedScene[] = [];
  let currentBeats: MappedBeat[] = [];
  let currentBoundary: MappedSceneBoundary = {
    boundaryReason: 'import_detected',
    locationText: null,
    timeOfDay: null,
    explicitTime: null,
    title: null,
  };

  for (const event of story_events) {
    // If this beat marks a new scene boundary, flush current scene
    if (event.scene_boundary_reason) {
      if (currentBeats.length > 0) {
        scenes.push({ boundary: currentBoundary, beats: currentBeats });
        currentBeats = [];
      }

      currentBoundary = {
        boundaryReason:
          BOUNDARY_REASON_MAP[event.scene_boundary_reason] ?? 'import_detected',
        locationText: event.scene_location ?? null,
        timeOfDay: event.scene_time_of_day
          ? TIME_OF_DAY_MAP[event.scene_time_of_day] ?? null
          : null,
        explicitTime: event.scene_explicit_time ?? null,
        title: event.scene_title ?? null,
      };
    }

    // Map the beat
    const itemRef = parseEntityRef(event.item);
    const objectRef = event.object ? parseEntityRef(event.object) : null;

    currentBeats.push({
      beatType: OPERATOR_MAP[event.operator] ?? event.operator.toLowerCase(),
      itemRef,
      itemText: itemRef.name,
      verbCanonical: event.verb,
      objectRef,
      objectText: event.object ?? null,
      proseSpan: event.raw_prose_chunk,
      attempted: event.attempted ?? false,
    });
  }

  // Flush final scene
  if (currentBeats.length > 0) {
    scenes.push({ boundary: currentBoundary, beats: currentBeats });
  }

  return {
    success: true,
    data: { entities: mappedEntities, scenes },
  };
}

// ============================================================
// ADDITIVE POLICY ENFORCEMENT (requires DB state)
// ============================================================

/**
 * Filters a mapped entity delta to remove sub-entries that already exist
 * in the database. Called per-entity AFTER matching to existing records.
 *
 * @param entity - Mapped entity delta from validateAndMapExtractionResponse
 * @param existingSubEntries - Current sub-entries from DB (category + fieldName)
 * @returns Filtered entity with only genuinely new sub-entries
 */
export function enforceAdditivePolicy(
  entity: MappedEntityDelta,
  existingSubEntries: Array<{ category: string; fieldName: string }>,
): MappedEntityDelta {
  if (entity.isNew) return entity;

  const existingKeys = new Set(
    existingSubEntries.map((e) => `${e.category}::${e.fieldName}`)
  );

  return {
    ...entity,
    subEntries: entity.subEntries.filter(
      (entry) => !existingKeys.has(`${entry.category}::${entry.fieldName}`)
    ),
  };
}

/**
 * Matches mapped entity deltas against known entities from the DB.
 * Returns the delta array with existingEntityId populated where matches found.
 *
 * Overrides Opus's is_new=true if the entity actually exists in the store.
 * Uses case-insensitive name + entityType matching with alias fallback.
 */
/**
 * Matches mapped entity deltas against known entities from the DB.
 * Returns the delta array with existingEntityId populated where matches found.
 *
 * Matching priority:
 * 1. Exact name + entityType match (case-insensitive)
 * 2. Any alias in the delta matches a known entity's name or alias
 * 3. Delta name matches a known entity's alias
 *
 * Overrides Opus's is_new=true if the entity actually exists in the store.
 */
export function matchEntitiesToExisting(
  deltas: MappedEntityDelta[],
  knownEntities: Array<{
    id: string;
    name: string;
    entityType: string;
    aliases: string[];  // flat alias name strings from DB
  }>,
): MappedEntityDelta[] {
  // Build lookups: all known names/aliases → entity ID
  const nameTypeMap = new Map<string, string>();
  const aliasTypeMap = new Map<string, string>();

  for (const entity of knownEntities) {
    nameTypeMap.set(`${entity.name.toLowerCase()}::${entity.entityType}`, entity.id);
    for (const alias of entity.aliases) {
      aliasTypeMap.set(`${alias.toLowerCase()}::${entity.entityType}`, entity.id);
    }
  }

  return deltas.map((delta) => {
    // Priority 1: primary name match
    const key = `${delta.name.toLowerCase()}::${delta.entityType}`;
    let existingId = nameTypeMap.get(key) ?? aliasTypeMap.get(key) ?? null;

    // Priority 2: check if any of the delta's aliases match a known entity
    if (!existingId && delta.aliases.length > 0) {
      for (const alias of delta.aliases) {
        const aliasKey = `${alias.name.toLowerCase()}::${delta.entityType}`;
        existingId = nameTypeMap.get(aliasKey) ?? aliasTypeMap.get(aliasKey) ?? null;
        if (existingId) break;
      }
    }

    if (existingId) {
      return { ...delta, existingEntityId: existingId, isNew: false };
    }
    return delta;
  });
}

// ============================================================
// VERB VALIDATION UTILITY
// ============================================================

/**
 * Validates that a verb is valid for a given operator.
 * REVEAL is valid for both ACTION and SETTING.
 */
export function isVerbValidForOperator(verb: string, operator: string): boolean {
  const validOps = VERB_TO_OPERATORS[verb];
  return validOps ? validOps.includes(operator) : false;
}

// ============================================================
// TYPE EXPORTS
// ============================================================

export type OpusRawResponse = z.infer<typeof OpusRawResponseSchema>;
export type OpusEntityDeltaRaw = z.infer<typeof EntityDeltaItemSchema>;
export type OpusStoryEventRaw = z.infer<typeof StoryEventItemSchema>;

// ============================================================
// CHUNKING PROTOCOL (large imports)
// ============================================================
// Screenplays (90-120 pages) exceed single-call token limits.
// Two-pass chunking: Pass 1 extracts entities, Pass 2 extracts beats.
// See master spec Section 2 for full protocol.

/** Configuration for the import chunking pipeline */
export interface ChunkingConfig {
  /** Max tokens per chunk (default 8000 for Opus 4.6) */
  chunkSize: number;
  /** Overlap tokens between adjacent chunks (default 500) */
  overlapSize: number;
  /** Run Pass 1 (entity scan) chunks in parallel */
  parallelEntityScan: boolean;
}

export const DEFAULT_CHUNKING_CONFIG: ChunkingConfig = {
  chunkSize: 8000,
  overlapSize: 500,
  parallelEntityScan: true,
};

/** A single chunk of text for Opus processing */
export interface ImportChunk {
  /** Zero-based chunk index */
  index: number;
  /** The text content of this chunk */
  text: string;
  /** Character offset start in the original document */
  charStart: number;
  /** Character offset end in the original document */
  charEnd: number;
  /** Character offset where the overlap zone begins (charEnd - overlapSize) */
  overlapStart: number;
}

/** Result of Pass 1 entity scan for a single chunk */
export interface EntityScanChunkResult {
  chunkIndex: number;
  entities: MappedEntityDelta[];
}

/** Result of Pass 2 beat extraction for a single chunk */
export interface BeatExtractionChunkResult {
  chunkIndex: number;
  scenes: MappedScene[];
  /** Beats that fell entirely in the overlap zone (for dedup) */
  overlapBeats: Array<{ rawProseChunk: string; beatIndex: number }>;
}

/**
 * Splits a document into overlapping chunks for multi-pass Opus extraction.
 * Chunk boundaries prefer paragraph breaks to avoid splitting mid-sentence.
 */
export function splitIntoChunks(
  text: string,
  config: ChunkingConfig = DEFAULT_CHUNKING_CONFIG,
): ImportChunk[] {
  const chunks: ImportChunk[] = [];
  // Approximate: 1 token ≈ 4 characters for English prose
  const chunkChars = config.chunkSize * 4;
  const overlapChars = config.overlapSize * 4;
  let cursor = 0;
  let index = 0;

  while (cursor < text.length) {
    let end = Math.min(cursor + chunkChars, text.length);

    // Try to break at a paragraph boundary (double newline)
    if (end < text.length) {
      const searchStart = Math.max(end - 200, cursor);
      const lastParagraph = text.lastIndexOf('\n\n', end);
      if (lastParagraph > searchStart) {
        end = lastParagraph + 2; // include the newlines
      }
    }

    chunks.push({
      index,
      text: text.slice(cursor, end),
      charStart: cursor,
      charEnd: end,
      overlapStart: Math.max(cursor, end - overlapChars),
    });

    // Next chunk starts at (end - overlap)
    cursor = end - overlapChars;
    if (cursor <= chunks[chunks.length - 1].charStart) {
      // Prevent infinite loop on tiny documents
      cursor = end;
    }
    index++;
  }

  return chunks;
}

/**
 * Deduplicates beats that appear in the overlap zone of adjacent chunks.
 * Uses exact raw_prose_chunk string match — keeps first occurrence only.
 */
export function deduplicateOverlapBeats(
  chunkResults: BeatExtractionChunkResult[],
): MappedScene[] {
  const allScenes: MappedScene[] = [];
  const seenProseChunks = new Set<string>();

  for (const result of chunkResults) {
    for (const scene of result.scenes) {
      const dedupedBeats = scene.beats.filter((beat) => {
        if (seenProseChunks.has(beat.proseSpan)) {
          return false; // duplicate from overlap zone
        }
        seenProseChunks.add(beat.proseSpan);
        return true;
      });

      if (dedupedBeats.length > 0) {
        // If first scene in this chunk has no boundary and allScenes has scenes,
        // stitch beats onto the last open scene
        if (
          allScenes.length > 0 &&
          scene === result.scenes[0] &&
          scene.boundary.boundaryReason === 'import_detected' &&
          !scene.boundary.locationText
        ) {
          allScenes[allScenes.length - 1].beats.push(...dedupedBeats);
        } else {
          allScenes.push({ boundary: scene.boundary, beats: dedupedBeats });
        }
      }
    }
  }

  return allScenes;
}
