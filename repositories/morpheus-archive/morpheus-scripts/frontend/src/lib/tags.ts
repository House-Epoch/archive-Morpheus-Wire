/**
 * Canonical tag utilities for Morpheus Script v2
 */

export type EntityCategory =
  | "CHAR_"
  | "LOC_"
  | "PROP_"
  | "POLITICAL_"
  | "SPECIES_"
  | "BIOME_"
  | "CELESTIAL_"
  | "TECH_"
  | "STYLE_"
  | "CULTURE_";

export const VALID_PREFIXES: EntityCategory[] = [
  "CHAR_",
  "LOC_",
  "PROP_",
  "POLITICAL_",
  "SPECIES_",
  "BIOME_",
  "CELESTIAL_",
  "TECH_",
  "STYLE_",
  "CULTURE_",
];

export const CATEGORY_COLORS: Record<EntityCategory, string> = {
  CHAR_: "#4A90D9",
  LOC_: "#7CB342",
  PROP_: "#FFB300",
  POLITICAL_: "#E53935",
  SPECIES_: "#8E24AA",
  BIOME_: "#00897B",
  CELESTIAL_: "#3949AB",
  TECH_: "#F4511E",
  STYLE_: "#D81B60",
  CULTURE_: "#6D4C41",
};

export const CATEGORY_NAMES: Record<EntityCategory, string> = {
  CHAR_: "Character",
  LOC_: "Location",
  PROP_: "Prop",
  POLITICAL_: "Political",
  SPECIES_: "Species",
  BIOME_: "Biome",
  CELESTIAL_: "Celestial",
  TECH_: "Tech/Magic",
  STYLE_: "Style",
  CULTURE_: "Culture",
};

const TAG_PATTERN = /^\[([A-Z]+)_([A-Z0-9_]+)\]$/;
const TAG_EXTRACT_PATTERN = /\[([A-Z]+_[A-Z0-9_]+)\]/g;

export function validateTag(tag: string): { valid: boolean; error?: string } {
  if (!tag) return { valid: false, error: "Tag is empty" };
  if (!tag.startsWith("[") || !tag.endsWith("]")) {
    return { valid: false, error: "Tag must be wrapped in square brackets" };
  }

  const match = TAG_PATTERN.exec(tag);
  if (!match) {
    return { valid: false, error: "Invalid tag format" };
  }

  const prefix = (match[1] + "_") as EntityCategory;
  if (!VALID_PREFIXES.includes(prefix)) {
    return { valid: false, error: `Invalid prefix: ${prefix}` };
  }

  const name = match[2];
  if (name.startsWith("_") || name.endsWith("_")) {
    return { valid: false, error: "Name cannot start or end with underscore" };
  }
  if (name.includes("__")) {
    return { valid: false, error: "Name cannot contain double underscores" };
  }

  return { valid: true };
}

export function parseTag(tag: string) {
  const { valid } = validateTag(tag);
  if (!valid) return null;

  const inner = tag.slice(1, -1);
  const [prefixPart, ...nameParts] = inner.split("_");
  const prefix = (prefixPart + "_") as EntityCategory;
  const name = nameParts.join("_");

  return {
    tag,
    prefix,
    category: CATEGORY_NAMES[prefix],
    name,
    displayName: name.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
    color: CATEGORY_COLORS[prefix],
  };
}

export function extractTagsFromText(text: string): string[] {
  const matches = text.matchAll(TAG_EXTRACT_PATTERN);
  return Array.from(matches, (m) => `[${m[1]}]`);
}

export function generateTag(name: string, category: EntityCategory): string {
  let cleaned = name.replace(/^(the|a|an)\s+/i, "");
  cleaned = cleaned.replace(/[^a-zA-Z0-9]+/g, "_");
  cleaned = cleaned.toUpperCase().replace(/^_+|_+$/g, "");
  cleaned = cleaned.replace(/_+/g, "_");
  return `[${category}${cleaned}]`;
}

