/**
 * Polish Rubrics — Entity-Type-Specific Extraction Templates
 * ===========================================================
 * Each entity type has a rubric that defines:
 *   - Fields to extract (with token budgets per importance tier)
 *   - Validation rules (consistency checks)
 *   - LLM instructions tailored per type
 *
 * These rubrics guide the Polisher's LLM calls. They're lighter than
 * the full extraction rubrics (prompts.ts) — focused on:
 *   - Type verification & correction
 *   - Alias confirmation
 *   - Key identifying fields (brief, not full extraction)
 *   - Relationship hints from batch context
 *
 * Zero API cost (template definitions only).
 */

// ─── Types ─────────────────────────────────────────────────

export interface FieldSpec {
  /** Field name in output JSON */
  field: string;
  /** Brief description for the LLM */
  instruction: string;
  /** Maximum tokens for this field's value */
  maxTokens: number;
  /** Whether this field is required or optional */
  required: boolean;
}

export interface EntityRubric {
  /** Entity type this rubric applies to */
  type: 'character' | 'location' | 'faction' | 'prop';
  /** Brief description of this entity type */
  description: string;
  /** Fields to extract, ordered by importance */
  fields: FieldSpec[];
  /** Validation rules the LLM should check */
  validationRules: string[];
  /** Type-specific hints for the LLM */
  hints: string[];
}

export interface ImportanceTier {
  /** Tier name */
  name: 'protagonist' | 'major' | 'supporting' | 'minor' | 'background';
  /** Minimum mention count for this tier */
  minMentions: number;
  /** Token budget multiplier (1.0 = base) */
  tokenMultiplier: number;
  /** Max fields to extract (high-importance = more fields) */
  maxFields: number;
}

// ─── Importance Tiers ─────────────────────────────────────

export const IMPORTANCE_TIERS: ImportanceTier[] = [
  { name: 'protagonist', minMentions: 50, tokenMultiplier: 2.0, maxFields: 12 },
  { name: 'major',       minMentions: 20, tokenMultiplier: 1.5, maxFields: 10 },
  { name: 'supporting',  minMentions: 10, tokenMultiplier: 1.0, maxFields: 8 },
  { name: 'minor',       minMentions: 5,  tokenMultiplier: 0.7, maxFields: 6 },
  { name: 'background',  minMentions: 0,  tokenMultiplier: 0.5, maxFields: 4 },
];

/**
 * Get importance tier for an entity based on mention count.
 */
export function getImportanceTier(mentionCount: number): ImportanceTier {
  for (const tier of IMPORTANCE_TIERS) {
    if (mentionCount >= tier.minMentions) return tier;
  }
  return IMPORTANCE_TIERS[IMPORTANCE_TIERS.length - 1];
}

// ─── Character Rubric ─────────────────────────────────────

export const CHARACTER_RUBRIC: EntityRubric = {
  type: 'character',
  description: 'A person, creature, or sentient being that acts within the story.',
  fields: [
    { field: 'role',              instruction: 'Role in the story (protagonist, antagonist, mentor, etc.) and brief occupation/position.', maxTokens: 32, required: true },
    { field: 'key_trait',         instruction: 'The single most defining personality trait or quality.', maxTokens: 16, required: true },
    { field: 'motivation',        instruction: 'What drives this character — their primary goal or desire.', maxTokens: 32, required: true },
    { field: 'arc_hint',          instruction: 'Brief description of character development (how they change). "static" if they don\'t change.', maxTokens: 32, required: true },
    { field: 'speech_style',      instruction: 'How they speak — formal, slang, accent, verbal tics, catchphrases.', maxTokens: 24, required: false },
    { field: 'appearance_hint',   instruction: 'Brief physical description if mentioned in text.', maxTokens: 24, required: false },
    { field: 'species',           instruction: 'Species/race. Default "human" unless text says otherwise.', maxTokens: 8, required: false },
    { field: 'faction_affiliation', instruction: 'Group/organization they belong to, if any.', maxTokens: 16, required: false },
    { field: 'first_impression',  instruction: 'How are they first introduced to the reader?', maxTokens: 32, required: false },
    { field: 'fears',             instruction: 'What they fear or want to avoid.', maxTokens: 16, required: false },
    { field: 'relationship_style', instruction: 'How they relate to others — controlling, warm, distant, manipulative.', maxTokens: 16, required: false },
    { field: 'conflict_role',     instruction: 'Their role in the central conflict.', maxTokens: 24, required: false },
  ],
  validationRules: [
    'Species must be explicitly stated or reasonably inferred from the text.',
    'Do NOT invent personality traits not supported by evidence.',
    'If the character only appears once or briefly, mark optional fields as "unknown".',
    'Appearance must match species biology (if non-human world).',
    'Arc hint should reflect actual change shown in text, not speculation.',
  ],
  hints: [
    'Characters who SPEAK have dialogue lines — check the evidence for quoted speech.',
    'Characters who are SPOKEN ABOUT but never speak may be referenced characters (dead, absent, mythical).',
    'If name sounds like a title + name (e.g., "Captain Torres"), they are likely a character.',
    'Names that only appear in stage directions (all-caps) without dialogue may be action characters.',
  ],
};

// ─── Location Rubric ──────────────────────────────────────

export const LOCATION_RUBRIC: EntityRubric = {
  type: 'location',
  description: 'A physical place, geographic area, building, room, or named region.',
  fields: [
    { field: 'location_type',    instruction: 'Type: city, building, room, planet, region, landscape, vehicle, etc.', maxTokens: 8, required: true },
    { field: 'atmosphere',       instruction: 'The mood/feel of this place — dark, bustling, serene, oppressive, etc.', maxTokens: 24, required: true },
    { field: 'significance',     instruction: 'Why this location matters to the story.', maxTokens: 32, required: true },
    { field: 'visual_summary',   instruction: 'Brief visual description.', maxTokens: 32, required: false },
    { field: 'inhabitants',      instruction: 'Who frequents or lives here.', maxTokens: 24, required: false },
    { field: 'state_changes',    instruction: 'How does this place change during the story? "static" if unchanged.', maxTokens: 24, required: false },
    { field: 'connections',      instruction: 'Other locations this connects to (e.g., "leads to the throne room").', maxTokens: 24, required: false },
    { field: 'time_context',     instruction: 'When scenes occur here — day/night, season, story phase.', maxTokens: 16, required: false },
  ],
  validationRules: [
    'Must be a physical place, not a metaphor or concept.',
    'If used with prepositions "in/at/from/to", strong location signal.',
    'Vehicles and ships count as locations if characters are inside them.',
    'Named rooms within buildings are separate locations.',
  ],
  hints: [
    'Locations often follow INT./EXT. scene headers in screenplays.',
    'If preceded by "in", "at", "to", "from" — strong location signal.',
    'Check for descriptive passages that establish the setting.',
    'Some locations are mentioned but never visited (off-screen/referenced).',
  ],
};

// ─── Faction Rubric ───────────────────────────────────────

export const FACTION_RUBRIC: EntityRubric = {
  type: 'faction',
  description: 'An organization, group, family, team, government body, or alliance.',
  fields: [
    { field: 'faction_type',     instruction: 'Type: military, family, corporation, guild, government, religious, criminal, etc.', maxTokens: 8, required: true },
    { field: 'goal',             instruction: 'Primary objective or mission.', maxTokens: 32, required: true },
    { field: 'leader',           instruction: 'Who leads this group, if known.', maxTokens: 16, required: true },
    { field: 'structure',        instruction: 'How is it organized — hierarchy, democracy, cell-based, etc.', maxTokens: 24, required: false },
    { field: 'key_members',      instruction: 'Named members from the text.', maxTokens: 32, required: false },
    { field: 'territory',        instruction: 'What areas/resources they control.', maxTokens: 24, required: false },
    { field: 'theme',            instruction: 'What this faction represents thematically.', maxTokens: 16, required: false },
    { field: 'conflict_stance',  instruction: 'Their position in the central conflict.', maxTokens: 24, required: false },
  ],
  validationRules: [
    'Must be a named or identifiable group, not just a vague reference.',
    'Leader must be a character that exists in the roster.',
    'Members listed must be characters from the roster.',
    'A family counts as a faction if it operates as a power structure.',
  ],
  hints: [
    'Keywords: "army", "guild", "house", "clan", "team", "organization", "council".',
    'Factions often have possessive references ("the Guild\'s forces").',
    'Two factions may be on the same side but have different goals.',
  ],
};

// ─── Prop Rubric ──────────────────────────────────────────

export const PROP_RUBRIC: EntityRubric = {
  type: 'prop',
  description: 'A significant object, artifact, weapon, vehicle, document, or item.',
  fields: [
    { field: 'prop_type',        instruction: 'Type: weapon, artifact, vehicle, document, tool, symbol, etc.', maxTokens: 8, required: true },
    { field: 'description',      instruction: 'Brief physical description.', maxTokens: 32, required: true },
    { field: 'significance',     instruction: 'Why it matters to the story — plot device, character symbol, MacGuffin.', maxTokens: 32, required: true },
    { field: 'owner',            instruction: 'Who possesses or is associated with this prop.', maxTokens: 16, required: false },
    { field: 'powers',           instruction: 'Special abilities or properties, if any.', maxTokens: 24, required: false },
    { field: 'state_changes',    instruction: 'How does this prop change? Broken, lost, transformed, etc.', maxTokens: 24, required: false },
  ],
  validationRules: [
    'Must be individually notable — not generic items (a chair, a cup).',
    'Named items have higher confidence (e.g., "Excalibur" vs "a sword").',
    'Owner must be a character from the roster.',
  ],
  hints: [
    'Props are often mentioned by name and tied to specific characters.',
    'A prop that changes state is more significant than a static one.',
    'Vehicles used as settings are LOCATIONS, not props.',
  ],
};

// ─── Uncertain/Pitch Rubric ──────────────────────────────

export const UNCERTAIN_RUBRIC: EntityRubric = {
  type: 'character', // default assumption for uncertain
  description: 'An entity whose type could not be determined programmatically.',
  fields: [
    { field: 'likely_type',      instruction: 'What type is this most likely? character, location, faction, or prop.', maxTokens: 8, required: true },
    { field: 'type_reasoning',   instruction: 'Brief explanation of why you chose this type.', maxTokens: 32, required: true },
    { field: 'role_or_function', instruction: 'What role does this entity play in the text?', maxTokens: 32, required: true },
    { field: 'confidence_note',  instruction: 'How confident are you? If unsure, explain what information would help.', maxTokens: 24, required: false },
  ],
  validationRules: [
    'Base your type decision on text evidence, not the entity name alone.',
    'If the entity appears only once, acknowledge limited evidence.',
    'Check context: does it speak? Is it a place? Is it a group?',
  ],
  hints: [
    'This entity was not confidently typed by programmatic analysis.',
    'Look at surrounding context carefully — prepositions suggest location, dialogue suggests character.',
    'Short names (single word) may be partial references or nicknames.',
  ],
};

// ─── Rubric Lookup ────────────────────────────────────────

const RUBRIC_MAP: Record<string, EntityRubric> = {
  character: CHARACTER_RUBRIC,
  location: LOCATION_RUBRIC,
  faction: FACTION_RUBRIC,
  prop: PROP_RUBRIC,
  uncertain: UNCERTAIN_RUBRIC,
};

/**
 * Get the rubric for an entity type.
 * Falls back to UNCERTAIN_RUBRIC for unknown types.
 */
export function getRubric(entityType: string): EntityRubric {
  return RUBRIC_MAP[entityType] ?? UNCERTAIN_RUBRIC;
}

/**
 * Get fields for an entity based on type and importance tier.
 * Higher importance = more fields extracted.
 */
export function getFieldsForEntity(
  entityType: string,
  mentionCount: number
): FieldSpec[] {
  const rubric = getRubric(entityType);
  const tier = getImportanceTier(mentionCount);

  // Required fields always included, then optional up to maxFields
  const required = rubric.fields.filter(f => f.required);
  const optional = rubric.fields.filter(f => !f.required);
  const maxOptional = Math.max(0, tier.maxFields - required.length);

  return [...required, ...optional.slice(0, maxOptional)];
}

/**
 * Build the field extraction instructions for a prompt.
 */
export function buildFieldInstructions(
  entityType: string,
  mentionCount: number
): string {
  const fields = getFieldsForEntity(entityType, mentionCount);
  const tier = getImportanceTier(mentionCount);
  const rubric = getRubric(entityType);

  const fieldLines = fields.map(f =>
    `  - "${f.field}": ${f.instruction} (max ~${Math.round(f.maxTokens * tier.tokenMultiplier)} tokens${f.required ? ', REQUIRED' : ''})`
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

// ─── Pitch Mode ───────────────────────────────────────────

export interface PitchConfig {
  /** Lower confidence threshold for type confirmation */
  confirmThreshold: number;
  /** Lower minimum mentions */
  minMentions: number;
  /** Don't require dialogue signals for character detection */
  relaxDialogueRequirement: boolean;
  /** Weight name structure more (titles, proper nouns) */
  boostNameStructure: boolean;
  /** All uncertain entities get LLM classification */
  classifyAllUncertain: boolean;
}

export const PITCH_DEFAULTS: PitchConfig = {
  confirmThreshold: 0.4,
  minMentions: 1,
  relaxDialogueRequirement: true,
  boostNameStructure: true,
  classifyAllUncertain: true,
};

export const STANDARD_DEFAULTS: PitchConfig = {
  confirmThreshold: 0.7,
  minMentions: 2,
  relaxDialogueRequirement: false,
  boostNameStructure: false,
  classifyAllUncertain: false,
};
