/**
 * SpatialLangPRNG-0.1.1 — stable deterministic RNG (ND-007).
 * Identical seeds MUST produce identical sequences across platforms.
 */

export function hash32(value) {
  let hash = 2166136261;
  for (const char of String(value)) {
    hash ^= char.codePointAt(0);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

/** Mulberry-style 32-bit generator returning [0,1). */
export function seeded(seed) {
  let next = (Number(seed) >>> 0) || 1;
  return () => {
    next = Math.imul(next ^ (next >>> 15), next | 1);
    next ^= next + Math.imul(next ^ (next >>> 7), next | 61);
    return ((next ^ (next >>> 14)) >>> 0) / 4294967296;
  };
}

/** Derive a child seed from parent seed + deterministic salt string. */
export function deriveSeed(parentSeed, ...salts) {
  let h = hash32(String(parentSeed));
  for (const salt of salts) h = hash32(String(h) + '|' + String(salt));
  return h;
}

export const PRNG_ID = 'SpatialLangPRNG-0.1.1';
