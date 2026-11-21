/**
 * Entity color system — deterministic color assignment based on entity tag.
 *
 * Each entity gets a unique color from its type's palette.
 * Same tag always resolves to the same color.
 */

export type EntityType = 'character' | 'location' | 'prop' | 'faction' | 'unknown';

export interface EntityColorSet {
  /** Background color at low opacity (for pill bg) */
  bg: string;
  /** Full color (for text) */
  text: string;
  /** Full color (for border) */
  border: string;
}

// Color palettes by entity type
const CHAR_PALETTE = [
  '#FF6B6B', // coral
  '#FFB347', // amber
  '#FFD700', // gold
  '#FA8072', // salmon
  '#FF69B4', // rose
  '#FF6347', // tomato
  '#FF8C00', // orange
  '#FFDAB9', // peach
];

const LOC_PALETTE = [
  '#20B2AA', // teal
  '#00CED1', // cyan
  '#87CEEB', // sky
  '#98FB98', // mint
  '#66CDAA', // aqua
  '#4682B4', // steel
];

const PROP_PALETTE = [
  '#B399D4', // lavender
  '#DDA0DD', // plum
  '#DA70D6', // orchid
  '#D8BFD8', // thistle
];

const FACTION_PALETTE = [
  '#A0522D', // sienna
  '#808000', // olive
  '#CD7F32', // bronze
];

const UNKNOWN_PALETTE = ['#9CA3AF']; // zinc-400

const PALETTES: Record<EntityType, string[]> = {
  character: CHAR_PALETTE,
  location: LOC_PALETTE,
  prop: PROP_PALETTE,
  faction: FACTION_PALETTE,
  unknown: UNKNOWN_PALETTE,
};

/** Parse entity tag prefix to determine type. */
export function getEntityType(tag: string): EntityType {
  const upper = tag.toUpperCase();
  if (upper.startsWith('CHAR_')) return 'character';
  if (upper.startsWith('LOC_')) return 'location';
  if (upper.startsWith('PROP_')) return 'prop';
  if (upper.startsWith('FACTION_')) return 'faction';
  return 'unknown';
}

/** Simple deterministic hash for a string. */
function hashString(str: string): number {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    hash = ((hash << 5) - hash + str.charCodeAt(i)) | 0;
  }
  return Math.abs(hash);
}

/** Hex color to rgba string at given opacity. */
function hexToRgba(hex: string, opacity: number): string {
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r},${g},${b},${opacity})`;
}

/**
 * Get deterministic color set for an entity tag.
 * Same tag always produces the same colors.
 */
export function getEntityColor(tag: string): EntityColorSet {
  const type = getEntityType(tag);
  const palette = PALETTES[type];
  const index = hashString(tag) % palette.length;
  const color = palette[index];

  return {
    bg: hexToRgba(color, 0.15),
    text: color,
    border: hexToRgba(color, 0.3),
  };
}

/**
 * Strip entity prefix and return a display-friendly name.
 * CHAR_MEI → Mei, LOC_DOWNTOWN → Downtown, PROP_SWORD → Sword
 */
export function getEntityDisplayName(tag: string): string {
  const upper = tag.toUpperCase();
  let name = tag;
  if (upper.startsWith('CHAR_')) name = tag.slice(5);
  else if (upper.startsWith('LOC_')) name = tag.slice(4);
  else if (upper.startsWith('PROP_')) name = tag.slice(5);
  else if (upper.startsWith('FACTION_')) name = tag.slice(8);

  // Title case: capitalize first letter of each word
  return name
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .replace(/\B\w+/g, (w) => w.toLowerCase());
}
