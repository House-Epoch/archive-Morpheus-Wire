/**
 * ENTITY CONTAINER MODEL — Type Definitions
 *
 * All entity types are containers of discrete sub-entries.
 * Every fact is individually addable, editable, removable.
 */

// ============================================================
// ENTITY TYPES
// ============================================================

export type EntityType = 'character' | 'location' | 'prop' | 'world' | 'world_detail';

export type WorldDetailType =
  | 'faction'
  | 'culture'
  | 'technology'
  | 'religion'
  | 'magic_system'
  | 'organization'
  | 'economy'
  | 'custom';

// ============================================================
// SUB-ENTRY CATEGORIES PER ENTITY TYPE
// ============================================================

/** Character [chr] sub-entry categories */
export const CHARACTER_CATEGORIES = [
  'identity',       // name, aliases, role, age, gender, race, faction_affiliation
  'appearance',     // appearance, body, head_face, hair, skin, clothing, posture
  'personality',    // personality, motivation, behavior, psychology, fears, flaws
  'voice',          // vocal, speech_pattern, vocalStyle, voiceDescription
  'narrative',      // skills, arc_hint, arc_start, arc_end, dynamics, relationships
  'goals',          // primary_goal, secondary_goals, motivation
  'backstory',      // origin, formative_events, secrets
  'occupation',     // title, skills, workplace
] as const;

/** Location [loc] sub-entry categories */
export const LOCATION_CATEGORIES = [
  'core',           // name, location_type, locationType
  'description',    // visual_summary, atmosphere, architecture, lighting, significance
  'connections',    // connections, inhabitants
  'temporal',       // state_changes, time_context
  'features',       // landmarks, hazards, resources
  'access',         // routes, barriers, visibility
] as const;

/** Prop [prp] sub-entry categories */
export const PROP_CATEGORIES = [
  'core',           // name, prop_type, category
  'description',    // description, visual, significance
  'ownership',      // owner, ownership_history
  'properties',     // powers, state_changes, narrative_role
  'function',       // purpose, capabilities, limitations
] as const;

/** World [wld] sub-entry categories */
export const WORLD_CATEGORIES = [
  'core',           // name, era, genre
  'technology',     // technologyLevel, technologyItems
  'society',        // governance, laws, socialStructure, socialNorms, clothingNorms, traditions
  'geography',      // biome, regions, climate
  'time',           // calendarSystem
  'conflict',       // centralConflict, conflictFactions, conflictStakes
  'tone',           // mood, themes
  'species',        // species, speciesTraits, agingRules, lifespans
  'history',        // historicalEvents
  'visual',         // colorPalette, lightingStyle, architectureStyle
] as const;

/** World Detail [det] categories vary by detail_type */
export const WORLD_DETAIL_CATEGORIES = {
  faction: ['core', 'structure', 'goals', 'members', 'territory', 'theme'] as const,
  culture: ['core', 'customs', 'language', 'beliefs', 'taboos', 'values', 'art'] as const,
  technology: ['core', 'capabilities', 'limitations', 'availability', 'impact'] as const,
  religion: ['core', 'deities', 'practices', 'hierarchy', 'tenets'] as const,
  magic_system: ['core', 'rules', 'cost', 'source', 'practitioners', 'limitations'] as const,
  organization: ['core', 'structure', 'membership', 'resources', 'public_face'] as const,
  economy: ['core', 'currency', 'exports', 'scarcity', 'trade', 'black_market'] as const,
  custom: ['core'] as const,
} as const;

export type CharacterCategory = typeof CHARACTER_CATEGORIES[number];
export type LocationCategory = typeof LOCATION_CATEGORIES[number];
export type PropCategory = typeof PROP_CATEGORIES[number];
export type WorldCategory = typeof WORLD_CATEGORIES[number];

// ============================================================
// CHARACTER IMPORTANCE TIERS
// ============================================================

export interface ImportanceTier {
  label: string;
  minMentions: number;
  maxFields: number;
}

export const IMPORTANCE_TIERS: ImportanceTier[] = [
  { label: 'Protagonist', minMentions: 50, maxFields: 12 },
  { label: 'Major', minMentions: 20, maxFields: 10 },
  { label: 'Supporting', minMentions: 10, maxFields: 8 },
  { label: 'Minor', minMentions: 5, maxFields: 6 },
  { label: 'Background', minMentions: 0, maxFields: 4 },
];

export function getImportanceTier(mentionCount: number): ImportanceTier {
  for (const tier of IMPORTANCE_TIERS) {
    if (mentionCount >= tier.minMentions) return tier;
  }
  return IMPORTANCE_TIERS[IMPORTANCE_TIERS.length - 1];
}

// ============================================================
// CHARACTER STATE TYPES
// ============================================================

export type CharacterStateType =
  | 'mood'
  | 'outfit'
  | 'injury'
  | 'status'
  | 'power_level'
  | 'possession'
  | 'transformation';

// ============================================================
// SUB-ENTRY ORIGIN
// ============================================================

export type SubEntryOrigin = 'user' | 'opus_import' | 'tagger' | 'enrichment' | 'migration';

// ============================================================
// ALIAS TYPES
// ============================================================

export type AliasType = 'nickname' | 'alter_ego' | 'title' | 'code_name' | 'birth_name';
