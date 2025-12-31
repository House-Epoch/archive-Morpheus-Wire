export const CATEGORY_INFO: Record<string, {
  prefix: string
  label: string
  icon: string
  tabCount: number
}> = {
  'CHAR_': { prefix: 'CHAR_', label: 'Characters', icon: '👤', tabCount: 6 },
  'LOC_': { prefix: 'LOC_', label: 'Locations', icon: '📍', tabCount: 6 },
  'PROP_': { prefix: 'PROP_', label: 'Props', icon: '🗡️', tabCount: 5 },
  'POLITICAL_': { prefix: 'POLITICAL_', label: 'Political', icon: '🏛️', tabCount: 6 },
  'SPECIES_': { prefix: 'SPECIES_', label: 'Species', icon: '🐉', tabCount: 5 },
  'BIOME_': { prefix: 'BIOME_', label: 'Biomes', icon: '🌲', tabCount: 5 },
  'CELESTIAL_': { prefix: 'CELESTIAL_', label: 'Celestial', icon: '🌙', tabCount: 4 },
  'TECH_': { prefix: 'TECH_', label: 'Tech/Magic', icon: '⚡', tabCount: 5 },
  'STYLE_': { prefix: 'STYLE_', label: 'Styles', icon: '🎨', tabCount: 4 },
  'CULTURE_': { prefix: 'CULTURE_', label: 'Cultures', icon: '🏺', tabCount: 5 }
}

export const CATEGORY_ORDER = [
  'CHAR_', 'LOC_', 'PROP_', 'POLITICAL_',
  'SPECIES_', 'BIOME_', 'CELESTIAL_',
  'TECH_', 'STYLE_', 'CULTURE_'
]

export interface TabInfo {
  number: number
  name: string
  label: string
}

const CHARACTER_TABS: TabInfo[] = [
  { number: 1, name: 'essence', label: 'Essence' },
  { number: 2, name: 'history', label: 'History' },
  { number: 3, name: 'external', label: 'External' },
  { number: 4, name: 'voice', label: 'Voice' },
  { number: 5, name: 'psyche', label: 'Psyche' },
  { number: 6, name: 'emotional', label: 'Emotional' }
]

const LOCATION_TABS: TabInfo[] = [
  { number: 1, name: 'identity', label: 'Identity' },
  { number: 2, name: 'physical', label: 'Physical' },
  { number: 3, name: 'sensory', label: 'Sensory' },
  { number: 4, name: 'atmosphere', label: 'Atmosphere' },
  { number: 5, name: 'directional', label: 'Directional' },
  { number: 6, name: 'associations', label: 'Associations' }
]

const DEFAULT_TABS: TabInfo[] = [
  { number: 1, name: 'overview', label: 'Overview' },
  { number: 2, name: 'details', label: 'Details' },
  { number: 3, name: 'relationships', label: 'Relationships' },
  { number: 4, name: 'notes', label: 'Notes' }
]

export function getTabsForCategory(prefix: string): TabInfo[] {
  switch (prefix) {
    case 'CHAR_': return CHARACTER_TABS
    case 'LOC_': return LOCATION_TABS
    default: return DEFAULT_TABS
  }
}

export function getTabCount(prefix: string): number {
  return CATEGORY_INFO[prefix]?.tabCount || 4
}

export function getCategoryLabel(prefix: string): string {
  return CATEGORY_INFO[prefix]?.label || prefix.replace('_', '')
}

export function getCategoryIcon(prefix: string): string {
  return CATEGORY_INFO[prefix]?.icon || '📦'
}

// Field definitions for each category and tab
export interface FieldDefinition {
  path: string
  label: string
  description?: string
}

const CHARACTER_FIELDS: Record<number, FieldDefinition[]> = {
  1: [ // Essence
    { path: 'concept', label: 'Concept', description: 'Core character concept' },
    { path: 'archetype', label: 'Archetype', description: 'Character archetype' },
    { path: 'core_trait', label: 'Core Trait', description: 'Defining personality trait' },
    { path: 'role', label: 'Role', description: 'Role in the story' },
    { path: 'motivation', label: 'Motivation', description: 'What drives this character' }
  ],
  2: [ // History
    { path: 'backstory', label: 'Backstory', description: 'Character history and background' },
    { path: 'origin', label: 'Origin', description: 'Where they come from' },
    { path: 'key_events', label: 'Key Events', description: 'Formative life events' },
    { path: 'relationships', label: 'Relationships', description: 'Important relationships' }
  ],
  3: [ // External
    { path: 'physical_description', label: 'Physical Description', description: 'Appearance and physical traits' },
    { path: 'clothing_style', label: 'Clothing Style', description: 'How they dress' },
    { path: 'distinguishing_features', label: 'Distinguishing Features', description: 'Unique physical traits' },
    { path: 'mannerisms', label: 'Mannerisms', description: 'Physical habits and gestures' }
  ],
  4: [ // Voice
    { path: 'speech_patterns', label: 'Speech Patterns', description: 'How they speak' },
    { path: 'vocabulary', label: 'Vocabulary', description: 'Word choices and language' },
    { path: 'tone', label: 'Tone', description: 'General tone of voice' },
    { path: 'catchphrases', label: 'Catchphrases', description: 'Signature phrases' }
  ],
  5: [ // Psyche
    { path: 'fears', label: 'Fears', description: 'What they fear' },
    { path: 'desires', label: 'Desires', description: 'What they want' },
    { path: 'internal_conflict', label: 'Internal Conflict', description: 'Inner struggles' },
    { path: 'worldview', label: 'Worldview', description: 'How they see the world' }
  ],
  6: [ // Emotional
    { path: 'emotional_range', label: 'Emotional Range', description: 'Emotional expression' },
    { path: 'triggers', label: 'Triggers', description: 'What sets them off' },
    { path: 'coping_mechanisms', label: 'Coping Mechanisms', description: 'How they handle stress' },
    { path: 'growth_areas', label: 'Growth Areas', description: 'Areas for development' }
  ]
}

const LOCATION_FIELDS: Record<number, FieldDefinition[]> = {
  1: [ // Identity
    { path: 'concept', label: 'Concept', description: 'Core location concept' },
    { path: 'type', label: 'Type', description: 'Type of location' },
    { path: 'significance', label: 'Significance', description: 'Narrative importance' },
    { path: 'atmosphere', label: 'Atmosphere', description: 'Overall feel' }
  ],
  2: [ // Physical
    { path: 'geography', label: 'Geography', description: 'Physical layout' },
    { path: 'climate', label: 'Climate', description: 'Weather and climate' },
    { path: 'landmarks', label: 'Landmarks', description: 'Notable features' },
    { path: 'resources', label: 'Resources', description: 'Available resources' }
  ],
  3: [ // Sensory
    { path: 'sights', label: 'Sights', description: 'Visual elements' },
    { path: 'sounds', label: 'Sounds', description: 'Audio elements' },
    { path: 'smells', label: 'Smells', description: 'Olfactory elements' },
    { path: 'textures', label: 'Textures', description: 'Tactile elements' }
  ],
  4: [ // Atmosphere
    { path: 'mood', label: 'Mood', description: 'Emotional atmosphere' },
    { path: 'lighting', label: 'Lighting', description: 'Light conditions' },
    { path: 'time_of_day', label: 'Time of Day', description: 'Typical time setting' },
    { path: 'weather', label: 'Weather', description: 'Weather conditions' }
  ],
  5: [ // Directional
    { path: 'entrances', label: 'Entrances', description: 'Ways in' },
    { path: 'exits', label: 'Exits', description: 'Ways out' },
    { path: 'connections', label: 'Connections', description: 'Connected locations' },
    { path: 'hidden_areas', label: 'Hidden Areas', description: 'Secret spaces' }
  ],
  6: [ // Associations
    { path: 'inhabitants', label: 'Inhabitants', description: 'Who lives here' },
    { path: 'history', label: 'History', description: 'Location history' },
    { path: 'events', label: 'Events', description: 'Notable events' },
    { path: 'secrets', label: 'Secrets', description: 'Hidden information' }
  ]
}

const DEFAULT_FIELDS: Record<number, FieldDefinition[]> = {
  1: [
    { path: 'concept', label: 'Concept', description: 'Core concept' },
    { path: 'type', label: 'Type', description: 'Category type' },
    { path: 'significance', label: 'Significance', description: 'Importance' }
  ],
  2: [
    { path: 'details', label: 'Details', description: 'Detailed information' },
    { path: 'properties', label: 'Properties', description: 'Key properties' }
  ],
  3: [
    { path: 'relationships', label: 'Relationships', description: 'Connections' },
    { path: 'associations', label: 'Associations', description: 'Related elements' }
  ],
  4: [
    { path: 'notes', label: 'Notes', description: 'Additional notes' },
    { path: 'references', label: 'References', description: 'Reference materials' }
  ]
}

export function getFieldsForTab(prefix: string, tabNumber: number): FieldDefinition[] {
  switch (prefix) {
    case 'CHAR_': return CHARACTER_FIELDS[tabNumber] || []
    case 'LOC_': return LOCATION_FIELDS[tabNumber] || []
    default: return DEFAULT_FIELDS[tabNumber] || []
  }
}

