export const WORLD_ENTITY_NAME = 'World';

export interface WorldSubEntryDefinition {
  fieldName: string;
  category: string;
  sourceKeys: string[];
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
      entries.push({
        fieldName: definition.fieldName,
        category: definition.category,
        value: resolvedValue,
      });
    }
  }

  return entries;
}
