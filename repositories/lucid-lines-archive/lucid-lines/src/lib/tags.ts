/**
 * Entity Tag Utilities — generates and parses structured entity tags.
 *
 * Tag format: PREFIX_NAME (e.g., CHAR_MEI, LOC_FOREST_TEMPLE, PROP_SWORD)
 * Prefixes map to entity types: character→CHAR, location→LOC, prop→PROP, faction→FACTION
 *
 * Adapted from Project Greenlight's tags.py into TypeScript idioms.
 */

/** Maps entity type strings to their tag prefix. */
const TYPE_PREFIX_MAP: Record<string, string> = {
  character: 'CHAR',
  location: 'LOC',
  prop: 'PROP',
  faction: 'FACTION',
  world: 'WORLD',
};

/** All recognized prefixes for extraction. */
const ALL_PREFIXES = ['CHAR', 'LOC', 'PROP', 'FACTION', 'WORLD'] as const;

/**
 * Generate a structured tag from an entity type and name.
 *
 * @example createTag('character', 'Mei Lin') → 'CHAR_MEI_LIN'
 * @example createTag('location', 'Forest Temple') → 'LOC_FOREST_TEMPLE'
 */
export function createTag(entityType: string, name: string): string {
  const prefix = TYPE_PREFIX_MAP[entityType] ?? entityType.toUpperCase();
  const cleanName = name
    .replace(/[^a-zA-Z0-9\s]/g, '')
    .trim()
    .toUpperCase()
    .replace(/\s+/g, '_');
  if (!cleanName) {
    throw new Error(`createTag: name "${name}" produces an empty tag suffix after cleaning`);
  }
  return `${prefix}_${cleanName}`;
}

/**
 * Extract all entity tags from a block of text.
 *
 * Matches both `[CHAR_MEI]` bracketed and bare `CHAR_MEI` formats.
 * Returns deduplicated arrays grouped by entity category.
 */
export function extractTags(text: string): {
  characters: string[];
  locations: string[];
  props: string[];
  factions: string[];
} {
  const result = {
    characters: [] as string[],
    locations: [] as string[],
    props: [] as string[],
    factions: [] as string[],
  };

  const pattern = /\[?(CHAR_[A-Z0-9_]+|LOC_[A-Z0-9_]+|PROP_[A-Z0-9_]+|FACTION_[A-Z0-9_]+|WORLD_[A-Z0-9_]+)\]?/gi;
  const matches = text.matchAll(pattern);

  for (const match of matches) {
    const tag = match[1].toUpperCase();
    if (tag.startsWith('CHAR_') && !result.characters.includes(tag)) {
      result.characters.push(tag);
    } else if (tag.startsWith('LOC_') && !result.locations.includes(tag)) {
      result.locations.push(tag);
    } else if (tag.startsWith('PROP_') && !result.props.includes(tag)) {
      result.props.push(tag);
    } else if (tag.startsWith('FACTION_') && !result.factions.includes(tag)) {
      result.factions.push(tag);
    }
  }

  return result;
}

/**
 * Convert a tag back to a human-readable display name.
 *
 * @example getTagDisplayName('CHAR_MEI_LIN') → 'Mei Lin'
 * @example getTagDisplayName('LOC_FOREST_TEMPLE') → 'Forest Temple'
 */
export function getTagDisplayName(tag: string): string {
  let stripped = tag;
  for (const prefix of ALL_PREFIXES) {
    if (stripped.startsWith(`${prefix}_`)) {
      stripped = stripped.slice(prefix.length + 1);
      break;
    }
  }

  return stripped
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
    .join(' ');
}
