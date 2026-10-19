/**
 * Composition Inference Rubrics — Entity Importance Tiering & Field Allocation
 * =============================================================================
 * Ported from Glyph Breadcrumb RAG (archived/poc/src/resolve/rubrics.ts)
 * and field definitions from (archived/poc/src/profile/field-prompts.ts).
 *
 * 5 importance tiers x 4 entity types. Each tier controls:
 *   - Token budget multiplier (how much detail to extract)
 *   - Max fields to extract (priority-ordered per entity type)
 *   - Composition depth (how many glyph categories to compute)
 *
 * Zero API cost — pure template definitions and lookup functions.
 */

// ─── Types ─────────────────────────────────────────────────

export interface FieldSpec {
  /** Field identifier */
  name: string;
  /** What to extract — instruction for the LLM */
  instruction: string;
  /** Token cap per field */
  maxTokens: number;
  /** Always extract vs optional */
  required: boolean;
}

export interface ImportanceTier {
  name: 'protagonist' | 'major' | 'supporting' | 'minor' | 'background';
  /** Minimum mention count threshold */
  minMentions: number;
  /** Token budget multiplier (1.0 = base) */
  tokenMultiplier: number;
  /** Max fields to extract — higher importance = more fields */
  maxFields: number;
  /** How many of the 10 composition categories to compute */
  compositionDepth: number;
}

export interface EntityRubric {
  type: 'character' | 'location' | 'faction' | 'prop';
  description: string;
  fields: FieldSpec[];
  validationRules: string[];
}

// ─── Importance Tiers ─────────────────────────────────────

export const IMPORTANCE_TIERS: ImportanceTier[] = [
  { name: 'protagonist', minMentions: 50, tokenMultiplier: 2.0, maxFields: 12, compositionDepth: 10 },
  { name: 'major',       minMentions: 20, tokenMultiplier: 1.5, maxFields: 10, compositionDepth: 8 },
  { name: 'supporting',  minMentions: 10, tokenMultiplier: 1.0, maxFields: 8,  compositionDepth: 6 },
  { name: 'minor',       minMentions: 5,  tokenMultiplier: 0.7, maxFields: 6,  compositionDepth: 4 },
  { name: 'background',  minMentions: 0,  tokenMultiplier: 0.5, maxFields: 4,  compositionDepth: 2 },
];

/**
 * The 10 composition categories in priority order.
 * Tier compositionDepth determines how many to compute:
 *   protagonist (10) = all, background (2) = shot + angle only.
 */
export const COMPOSITION_CATEGORIES = [
  'shot', 'angle', 'placement', 'grouping', 'focus',
  'movement', 'blocking', 'transition', 'lens', 'rule',
] as const;

export type CompositionCategory = typeof COMPOSITION_CATEGORIES[number];

// ─── Tier Lookup ──────────────────────────────────────────

/**
 * Get importance tier for an entity based on mention count.
 * Tiers are sorted descending by minMentions — first match wins.
 */
export function getImportanceTier(mentionCount: number): ImportanceTier {
  for (const tier of IMPORTANCE_TIERS) {
    if (mentionCount >= tier.minMentions) return tier;
  }
  return IMPORTANCE_TIERS[IMPORTANCE_TIERS.length - 1];
}

/**
 * Get the token budget multiplier for a given mention count.
 */
export function getTokenMultiplier(mentionCount: number): number {
  return getImportanceTier(mentionCount).tokenMultiplier;
}

/**
 * Get which composition categories to compute for a scene
 * based on the highest-importance entity present.
 */
export function getCompositionCategories(mentionCount: number): CompositionCategory[] {
  const tier = getImportanceTier(mentionCount);
  return COMPOSITION_CATEGORIES.slice(0, tier.compositionDepth) as CompositionCategory[];
}

// ─── Character Rubric ─────────────────────────────────────

const CHARACTER_RUBRIC: EntityRubric = {
  type: 'character',
  description: 'A person, creature, or sentient being that acts within the story.',
  fields: [
    { name: 'role',              instruction: 'Role in the story (protagonist, antagonist, mentor, etc.) and brief occupation/position.', maxTokens: 32, required: true },
    { name: 'race',              instruction: 'Race or ethnicity. Infer from context clues, setting, names if not explicit.', maxTokens: 16, required: false },
    { name: 'age',               instruction: 'Age or life stage. Infer from role, relationships, dialogue style if not stated.', maxTokens: 16, required: false },
    { name: 'personality',       instruction: 'Core personality traits inferred from dialogue, actions, relationships.', maxTokens: 32, required: true },
    { name: 'motivation',        instruction: 'What drives this character — primary goal or desire.', maxTokens: 32, required: true },
    { name: 'appearance',        instruction: 'Key visual details informed by race, age, build, role, world setting.', maxTokens: 32, required: true },
    { name: 'speech_pattern',    instruction: 'How they speak — formal, slang, accent, verbal tics, catchphrases.', maxTokens: 24, required: false },
    { name: 'physiology',        instruction: 'Build, height, physical traits. Infer from actions, species, role.', maxTokens: 24, required: false },
    { name: 'fears',             instruction: 'What they fear or want to avoid.', maxTokens: 16, required: false },
    { name: 'flaws',             instruction: 'Key character flaws inferred from mistakes, conflicts, arc tension.', maxTokens: 24, required: false },
    { name: 'arc_hint',          instruction: 'Character development arc — how they change. "static" if unchanged.', maxTokens: 32, required: false },
    { name: 'faction_affiliation', instruction: 'Group/organization they belong to, if any.', maxTokens: 16, required: false },
  ],
  validationRules: [
    'Species must be explicitly stated or reasonably inferred from the text.',
    'Do NOT invent personality traits not supported by evidence.',
    'If the character only appears once or briefly, mark optional fields as "unknown".',
    'Arc hint should reflect actual change shown in text, not speculation.',
  ],
};

// ─── Location Rubric ──────────────────────────────────────

const LOCATION_RUBRIC: EntityRubric = {
  type: 'location',
  description: 'A physical place, geographic area, building, room, or named region.',
  fields: [
    { name: 'location_type',    instruction: 'Type: city, building, room, planet, region, landscape, vehicle, etc.', maxTokens: 8, required: true },
    { name: 'atmosphere',       instruction: 'The mood/feel of this place — dark, bustling, serene, oppressive, etc.', maxTokens: 24, required: true },
    { name: 'significance',     instruction: 'Why this location matters to the story.', maxTokens: 32, required: true },
    { name: 'visual_summary',   instruction: 'Brief visual description.', maxTokens: 32, required: false },
    { name: 'inhabitants',      instruction: 'Who frequents or lives here.', maxTokens: 24, required: false },
    { name: 'state_changes',    instruction: 'How does this place change during the story? "static" if unchanged.', maxTokens: 24, required: false },
    { name: 'connections',      instruction: 'Other locations this connects to.', maxTokens: 24, required: false },
    { name: 'time_context',     instruction: 'When scenes occur here — day/night, season, story phase.', maxTokens: 16, required: false },
  ],
  validationRules: [
    'Must be a physical place, not a metaphor or concept.',
    'Vehicles and ships count as locations if characters are inside them.',
    'Named rooms within buildings are separate locations.',
  ],
};

// ─── Faction Rubric ───────────────────────────────────────

const FACTION_RUBRIC: EntityRubric = {
  type: 'faction',
  description: 'An organization, group, family, team, government body, or alliance.',
  fields: [
    { name: 'faction_type',     instruction: 'Type: military, family, corporation, guild, government, religious, criminal, etc.', maxTokens: 8, required: true },
    { name: 'goal',             instruction: 'Primary objective or mission.', maxTokens: 32, required: true },
    { name: 'leader',           instruction: 'Who leads this group, if known.', maxTokens: 16, required: true },
    { name: 'structure',        instruction: 'How is it organized — hierarchy, democracy, cell-based, etc.', maxTokens: 24, required: false },
    { name: 'key_members',      instruction: 'Named members from the text.', maxTokens: 32, required: false },
    { name: 'territory',        instruction: 'What areas/resources they control.', maxTokens: 24, required: false },
    { name: 'theme',            instruction: 'What this faction represents thematically.', maxTokens: 16, required: false },
    { name: 'conflict_stance',  instruction: 'Their position in the central conflict.', maxTokens: 24, required: false },
  ],
  validationRules: [
    'Must be a named or identifiable group, not just a vague reference.',
    'Leader must be a character that exists in the roster.',
    'A family counts as a faction if it operates as a power structure.',
  ],
};

// ─── Prop Rubric ──────────────────────────────────────────

const PROP_RUBRIC: EntityRubric = {
  type: 'prop',
  description: 'A significant object, artifact, weapon, vehicle, document, or item.',
  fields: [
    { name: 'prop_type',        instruction: 'Type: weapon, artifact, vehicle, document, tool, symbol, etc.', maxTokens: 8, required: true },
    { name: 'description',      instruction: 'Brief physical description.', maxTokens: 32, required: true },
    { name: 'significance',     instruction: 'Why it matters — plot device, character symbol, MacGuffin.', maxTokens: 32, required: true },
    { name: 'owner',            instruction: 'Who possesses or is associated with this prop.', maxTokens: 16, required: false },
    { name: 'powers',           instruction: 'Special abilities or properties, if any.', maxTokens: 24, required: false },
    { name: 'state_changes',    instruction: 'How does this prop change? Broken, lost, transformed, etc.', maxTokens: 24, required: false },
  ],
  validationRules: [
    'Must be individually notable — not generic items.',
    'Named items have higher confidence than unnamed ones.',
    'Owner must be a character from the roster.',
  ],
};

// ─── Rubric Lookup ────────────────────────────────────────

const RUBRIC_MAP: Record<string, EntityRubric> = {
  character: CHARACTER_RUBRIC,
  location: LOCATION_RUBRIC,
  faction: FACTION_RUBRIC,
  prop: PROP_RUBRIC,
};

/**
 * Get the rubric for an entity type.
 * Falls back to character rubric for unknown types.
 */
export function getRubric(entityType: string): EntityRubric {
  return RUBRIC_MAP[entityType] ?? CHARACTER_RUBRIC;
}

/**
 * Get fields for an entity based on type and mention count.
 * Required fields always included, then optional up to maxFields for the tier.
 */
export function getFieldsForEntity(
  entityType: string,
  mentionCount: number,
): FieldSpec[] {
  const rubric = getRubric(entityType);
  const tier = getImportanceTier(mentionCount);

  const required = rubric.fields.filter(f => f.required);
  const optional = rubric.fields.filter(f => !f.required);
  const maxOptional = Math.max(0, tier.maxFields - required.length);

  return [...required, ...optional.slice(0, maxOptional)];
}

/**
 * Build human-readable field extraction instructions for a prompt.
 * Token budgets are scaled by the tier multiplier.
 */
export function buildFieldInstructions(
  entityType: string,
  mentionCount: number,
): string {
  const fields = getFieldsForEntity(entityType, mentionCount);
  const tier = getImportanceTier(mentionCount);
  const rubric = getRubric(entityType);

  const fieldLines = fields.map(f =>
    `  - "${f.name}": ${f.instruction} (max ~${Math.round(f.maxTokens * tier.tokenMultiplier)} tokens${f.required ? ', REQUIRED' : ''})`,
  );

  return [
    `TYPE: ${entityType.toUpperCase()} — ${rubric.description}`,
    `IMPORTANCE: ${tier.name} (${mentionCount} mentions)`,
    `EXTRACT THESE FIELDS:`,
    ...fieldLines,
    ``,
    `VALIDATION RULES:`,
    ...rubric.validationRules.map(r => `  - ${r}`),
  ].join('\n');
}
