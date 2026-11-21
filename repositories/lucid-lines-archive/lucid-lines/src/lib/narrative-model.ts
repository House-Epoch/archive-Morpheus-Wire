export const WORLD_ENTITY_NAME = 'World';

export interface WorldSubEntryDefinition {
  fieldName: string;
  category: string;
  sourceKeys: string[];
}

export type NarrativeFieldScope = 'world' | 'entity' | 'scene' | 'beat';
export type NarrativeFieldValueType = 'text' | 'list' | 'enum';
export type NarrativeFieldMergeStrategy = 'replace' | 'append' | 'temporal';

export interface NarrativeFieldDefinition {
  fieldName: string;
  category: string;
  allowedScopes: NarrativeFieldScope[];
  valueType: NarrativeFieldValueType;
  mergeStrategy: NarrativeFieldMergeStrategy;
  temporal?: boolean;
  aliases?: string[];
}

export interface NormalizeNarrativeFieldOptions {
  scopeHint?: NarrativeFieldScope;
  categoryHint?: string;
}

export interface NormalizedNarrativeFieldInput {
  fieldName: string;
  category: string;
  value: string;
  allowedScopes: NarrativeFieldScope[];
  valueType: NarrativeFieldValueType;
  mergeStrategy: NarrativeFieldMergeStrategy;
  temporal: boolean;
  registryMatch: boolean;
}

export const WORLD_SUB_ENTRY_DEFINITIONS: WorldSubEntryDefinition[] = [
  { fieldName: 'era', category: 'world_setting', sourceKeys: ['era'] },
  { fieldName: 'culture', category: 'world_setting', sourceKeys: ['culture'] },
  { fieldName: 'technology_level', category: 'technology', sourceKeys: ['technology_level', 'technologyLevel'] },
  { fieldName: 'technology_items', category: 'technology', sourceKeys: ['technology_items', 'technologyItems'] },
  { fieldName: 'biome', category: 'environment', sourceKeys: ['biome'] },
  { fieldName: 'climate', category: 'environment', sourceKeys: ['climate'] },
  { fieldName: 'mood', category: 'world_setting', sourceKeys: ['mood'] },
  { fieldName: 'clothing_norms', category: 'appearance', sourceKeys: ['clothing_norms', 'clothingNorms'] },
  { fieldName: 'architecture_style', category: 'appearance', sourceKeys: ['architecture_style', 'architectureStyle'] },
  { fieldName: 'color_palette', category: 'appearance', sourceKeys: ['color_palette', 'colorPalette'] },
  { fieldName: 'lighting_style', category: 'appearance', sourceKeys: ['lighting_style', 'lightingStyle'] },
  { fieldName: 'infrastructure', category: 'technology', sourceKeys: ['infrastructure'] },
  { fieldName: 'flora_desc', category: 'environment', sourceKeys: ['flora_desc', 'floraDesc'] },
  { fieldName: 'natural_mood', category: 'world_setting', sourceKeys: ['natural_mood', 'naturalMood'] },
];

export const NARRATIVE_FIELD_DEFINITIONS: NarrativeFieldDefinition[] = [
  { fieldName: 'summary', category: 'identity', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'role', category: 'identity', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'type', category: 'identity', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'race', category: 'identity', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'age', category: 'identity', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'significance', category: 'identity', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'appearance', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'body', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'head_face', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'hair', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'clothing', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'visual', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'uniform', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'insignia', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'color_scheme', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'hierarchy_look', category: 'appearance', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'posture', category: 'behavior', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'tendencies', category: 'behavior', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'psychology', category: 'personality', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'personality', category: 'personality', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'language', category: 'speech', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'speech_pattern', category: 'speech', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'voice_description', category: 'voice', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace', aliases: ['voiceDescription'] },
  { fieldName: 'skills', category: 'abilities', allowedScopes: ['entity'], valueType: 'list', mergeStrategy: 'append' },
  { fieldName: 'goals_public', category: 'goals', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'goals_hidden', category: 'goals', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'faction_affiliation', category: 'affiliation', allowedScopes: ['entity'], valueType: 'list', mergeStrategy: 'append' },
  { fieldName: 'arc_start', category: 'arc', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'arc_end', category: 'arc', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'equipment', category: 'equipment', allowedScopes: ['entity'], valueType: 'list', mergeStrategy: 'append' },
  { fieldName: 'material', category: 'physical', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'function', category: 'identity', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'structure', category: 'organization', allowedScopes: ['entity'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'props', category: 'environment', allowedScopes: ['entity', 'scene'], valueType: 'list', mergeStrategy: 'append' },
  { fieldName: 'atmosphere', category: 'environment', allowedScopes: ['entity', 'scene'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'architecture', category: 'environment', allowedScopes: ['entity', 'scene'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'era', category: 'world_setting', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'culture', category: 'world_setting', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'technology_level', category: 'technology', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['technologyLevel'] },
  { fieldName: 'technology_items', category: 'technology', allowedScopes: ['world'], valueType: 'list', mergeStrategy: 'append', aliases: ['technologyItems'] },
  { fieldName: 'biome', category: 'environment', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'climate', category: 'environment', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'mood', category: 'world_setting', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'clothing_norms', category: 'appearance', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['clothingNorms'] },
  { fieldName: 'architecture_style', category: 'appearance', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['architectureStyle'] },
  { fieldName: 'color_palette', category: 'appearance', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['colorPalette'] },
  { fieldName: 'lighting_style', category: 'appearance', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['lightingStyle'] },
  { fieldName: 'infrastructure', category: 'technology', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace' },
  { fieldName: 'flora_desc', category: 'environment', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['floraDesc'] },
  { fieldName: 'natural_mood', category: 'world_setting', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['naturalMood'] },
  { fieldName: 'time_distribution', category: 'world_setting', allowedScopes: ['world'], valueType: 'text', mergeStrategy: 'replace', aliases: ['timeDistribution'] },
  { fieldName: 'mood', category: 'state', allowedScopes: ['beat'], valueType: 'text', mergeStrategy: 'temporal', temporal: true },
  { fieldName: 'status', category: 'state', allowedScopes: ['beat'], valueType: 'text', mergeStrategy: 'temporal', temporal: true },
  { fieldName: 'condition', category: 'state', allowedScopes: ['beat'], valueType: 'text', mergeStrategy: 'temporal', temporal: true },
  { fieldName: 'injury', category: 'state', allowedScopes: ['beat'], valueType: 'text', mergeStrategy: 'temporal', temporal: true },
  { fieldName: 'outfit', category: 'state', allowedScopes: ['beat'], valueType: 'text', mergeStrategy: 'temporal', temporal: true },
  { fieldName: 'power_level', category: 'state', allowedScopes: ['beat'], valueType: 'text', mergeStrategy: 'temporal', temporal: true },
  { fieldName: 'possession', category: 'state', allowedScopes: ['beat'], valueType: 'text', mergeStrategy: 'temporal', temporal: true },
];

const TEMPORAL_FIELD_NAMES = new Set([
  'mood',
  'status',
  'condition',
  'injury',
  'outfit',
  'power_level',
  'possession',
]);

const TEMPORAL_CATEGORY_HINTS = new Set([
  'state',
  'status',
  'mood',
  'condition',
  'injury',
  'outfit',
  'possession',
  'power',
]);

const FIELD_DEFINITION_INDEX = new Map<string, NarrativeFieldDefinition[]>();

for (const definition of NARRATIVE_FIELD_DEFINITIONS) {
  const keys = [definition.fieldName, ...(definition.aliases ?? [])];
  for (const key of keys) {
    const normalizedKey = normalizeNarrativeFieldName(key);
    const current = FIELD_DEFINITION_INDEX.get(normalizedKey) ?? [];
    current.push(definition);
    FIELD_DEFINITION_INDEX.set(normalizedKey, current);
  }
}

export function normalizeNarrativeFieldName(fieldName: string): string {
  return fieldName
    .trim()
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .replace(/[\s\-\/]+/g, '_')
    .replace(/[^\w]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .replace(/__+/g, '_')
    .toLowerCase();
}

export function normalizeNarrativeCategoryName(category: string): string {
  return category
    .trim()
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .replace(/[\s\-\/]+/g, '_')
    .replace(/[^\w]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .replace(/__+/g, '_')
    .toLowerCase();
}

export function resolveNarrativeFieldDefinition(
  fieldName: string,
  options: NormalizeNarrativeFieldOptions = {},
): NarrativeFieldDefinition | null {
  const normalizedFieldName = normalizeNarrativeFieldName(fieldName);
  const candidates = FIELD_DEFINITION_INDEX.get(normalizedFieldName) ?? [];
  if (candidates.length === 0) return null;

  const normalizedCategory = options.categoryHint
    ? normalizeNarrativeCategoryName(options.categoryHint)
    : null;

  const scoped = candidates.filter((candidate) => (
    !options.scopeHint || candidate.allowedScopes.includes(options.scopeHint)
  ));
  const pool = scoped.length > 0 ? scoped : candidates;

  if (normalizedCategory) {
    const exactCategory = pool.find((candidate) => candidate.category === normalizedCategory);
    if (exactCategory) return exactCategory;
  }

  return pool[0] ?? null;
}

function looksTemporalField(
  fieldName: string,
  categoryHint?: string,
  scopeHint?: NarrativeFieldScope,
): boolean {
  if (scopeHint === 'world') return false;

  const normalizedFieldName = normalizeNarrativeFieldName(fieldName);
  if (TEMPORAL_FIELD_NAMES.has(normalizedFieldName)) return true;

  if (!categoryHint) return false;
  return TEMPORAL_CATEGORY_HINTS.has(normalizeNarrativeCategoryName(categoryHint));
}

export function normalizeNarrativeFieldInput(
  fieldName: string,
  rawValue: unknown,
  options: NormalizeNarrativeFieldOptions = {},
): NormalizedNarrativeFieldInput | null {
  const value = serializeSubEntryValue(rawValue);
  if (!value) return null;

  const normalizedFieldName = normalizeNarrativeFieldName(fieldName);
  if (!normalizedFieldName) return null;

  const definition = resolveNarrativeFieldDefinition(fieldName, options);
  if (definition) {
    if (options.scopeHint && !definition.allowedScopes.includes(options.scopeHint)) {
      const temporal = looksTemporalField(fieldName, options.categoryHint, options.scopeHint);
      if (temporal) {
        return {
          fieldName: normalizedFieldName,
          category: 'state',
          value,
          allowedScopes: ['beat'],
          valueType: 'text',
          mergeStrategy: 'temporal',
          temporal: true,
          registryMatch: false,
        };
      }
    }

    return {
      fieldName: definition.fieldName,
      category: definition.category,
      value,
      allowedScopes: definition.allowedScopes,
      valueType: definition.valueType,
      mergeStrategy: definition.mergeStrategy,
      temporal: definition.temporal ?? false,
      registryMatch: true,
    };
  }

  const temporal = looksTemporalField(fieldName, options.categoryHint, options.scopeHint);
  const normalizedCategory = options.categoryHint
    ? normalizeNarrativeCategoryName(options.categoryHint)
    : temporal
      ? 'state'
      : getFieldCategory(normalizedFieldName);

  return {
    fieldName: normalizedFieldName,
    category: normalizedCategory,
    value,
    allowedScopes: options.scopeHint ? [options.scopeHint] : ['entity'],
    valueType: 'text',
    mergeStrategy: temporal ? 'temporal' : 'replace',
    temporal,
    registryMatch: false,
  };
}

export function getFieldCategory(fieldName: string): string {
  const categoryMap: Record<string, string> = {
    body: 'appearance',
    head_face: 'appearance',
    hair: 'appearance',
    clothing: 'appearance',
    posture: 'behavior',
    summary: 'identity',
    appearance: 'appearance',
    psychology: 'personality',
    tendencies: 'behavior',
    language: 'speech',
    voice_description: 'voice',
    faction_affiliation: 'affiliation',
    role: 'identity',
    race: 'identity',
    age: 'identity',
    personality: 'personality',
    skills: 'abilities',
    speech_pattern: 'speech',
    arc_start: 'arc',
    arc_end: 'arc',
    atmosphere: 'environment',
    architecture: 'environment',
    props: 'environment',
    type: 'identity',
    visual: 'appearance',
    significance: 'identity',
    uniform: 'appearance',
    insignia: 'appearance',
    equipment: 'equipment',
    hierarchy_look: 'appearance',
    color_scheme: 'appearance',
    goals_public: 'goals',
    goals_hidden: 'goals',
    structure: 'organization',
    material: 'physical',
    function: 'identity',
    era: 'world_setting',
    culture: 'world_setting',
    technology_level: 'technology',
    technology_items: 'technology',
    biome: 'environment',
    climate: 'environment',
    mood: 'world_setting',
    clothing_norms: 'appearance',
    architecture_style: 'appearance',
    color_palette: 'appearance',
    lighting_style: 'appearance',
    infrastructure: 'technology',
    flora_desc: 'environment',
    natural_mood: 'world_setting',
  };

  return categoryMap[fieldName] || 'general';
}

export function normalizeRelationshipEdgeType(edgeType: string | null | undefined): string {
  switch ((edgeType || '').toLowerCase()) {
    case 'conflict':
    case 'aversion':
      return 'CONFLICT';
    case 'dialogue':
      return 'DIALOGUE';
    case 'kinship':
      return 'KINSHIP';
    case 'alliance':
      return 'ALLY';
    case 'co-occurrence':
      return 'CO_OCCURRENCE';
    case 'containment':
      return 'CONTAINMENT';
    case 'possession':
      return 'POSSESSION';
    case 'transition':
      return 'TRANSITION';
    default:
      return 'RELATION';
  }
}

export function serializeSubEntryValue(value: unknown): string | null {
  if (value == null) return null;
  if (typeof value === 'string') {
    const trimmed = value.trim();
    return trimmed.length > 0 ? trimmed : null;
  }
  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  if (Array.isArray(value)) {
    const compact = value
      .map((item) => (typeof item === 'string' ? item.trim() : String(item)))
      .filter(Boolean);
    return compact.length > 0 ? compact.join(', ') : null;
  }

  const json = JSON.stringify(value);
  return json && json !== '{}' ? json : null;
}

export function buildWorldSubEntries(
  worldData: Record<string, unknown>,
): Array<{ fieldName: string; category: string; value: string }> {
  const entries: Array<{ fieldName: string; category: string; value: string }> = [];

  for (const definition of WORLD_SUB_ENTRY_DEFINITIONS) {
    let resolvedValue: string | null = null;

    for (const sourceKey of definition.sourceKeys) {
      resolvedValue = serializeSubEntryValue(worldData[sourceKey]);
      if (resolvedValue) break;
    }

    if (resolvedValue) {
      const normalized = normalizeNarrativeFieldInput(definition.fieldName, resolvedValue, {
        scopeHint: 'world',
        categoryHint: definition.category,
      });
      if (!normalized) continue;

      entries.push({
        fieldName: normalized.fieldName,
        category: normalized.category,
        value: normalized.value,
      });
    }
  }

  return entries;
}
