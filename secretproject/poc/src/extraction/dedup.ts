/**
 * Entity deduplication — exact and fuzzy matching.
 */

interface HasIdAndName {
  id: string;
  identity?: { name: string };
  name?: string;
}

/** Normalize a name for comparison. */
function normalize(name: string | undefined): string {
  if (!name) return '';
  return name.toLowerCase().replace(/[^a-z0-9]/g, '');
}

/** Get the display name from an entity. */
function getName(entity: unknown): string {
  if (!entity || typeof entity !== 'object') return '';
  const e = entity as Record<string, unknown>;
  if (e.identity && typeof e.identity === 'object' && 'name' in (e.identity as object)) {
    return String((e.identity as Record<string, unknown>).name ?? '');
  }
  if (e.name) return String(e.name);
  if (e.id) return String(e.id);
  return '';
}

/**
 * Deduplicate entities by name (exact match after normalization).
 * Keeps the first occurrence, merges non-empty fields from duplicates.
 * Filters out non-object entries (strings, nulls, etc from malformed API output).
 */
export function dedup<T extends HasIdAndName>(entities: T[]): T[] {
  const seen = new Map<string, T>();

  for (const entity of entities) {
    // Skip non-object entries (malformed API output)
    if (!entity || typeof entity !== 'object') continue;

    const name = normalize(getName(entity));
    if (!name) continue;

    if (seen.has(name)) {
      // Merge: keep existing, fill in any empty fields from duplicate
      const existing = seen.get(name)!;
      seen.set(name, mergeEntities(existing, entity));
    } else {
      seen.set(name, entity);
    }
  }

  return Array.from(seen.values());
}

/** Shallow merge: fill empty fields in target from source. */
function mergeEntities<T extends HasIdAndName>(target: T, source: T): T {
  const result = { ...target } as Record<string, unknown>;
  for (const [key, value] of Object.entries(source as Record<string, unknown>)) {
    if (result[key] === undefined || result[key] === null || result[key] === '') {
      result[key] = value;
    }
  }
  return result as T;
}

/**
 * Find potential duplicates using fuzzy matching (Levenshtein distance).
 */
export function findFuzzyDuplicates<T extends HasIdAndName>(
  entities: T[],
  threshold = 0.8
): Array<{ a: T; b: T; similarity: number }> {
  const dupes: Array<{ a: T; b: T; similarity: number }> = [];

  for (let i = 0; i < entities.length; i++) {
    for (let j = i + 1; j < entities.length; j++) {
      const nameA = normalize(getName(entities[i]));
      const nameB = normalize(getName(entities[j]));
      const sim = similarity(nameA, nameB);
      if (sim >= threshold && sim < 1.0) {
        dupes.push({ a: entities[i], b: entities[j], similarity: sim });
      }
    }
  }

  return dupes;
}

/** Simple similarity based on longest common subsequence ratio. */
function similarity(a: string, b: string): number {
  if (a === b) return 1;
  if (!a || !b) return 0;
  const longer = a.length > b.length ? a : b;
  const shorter = a.length > b.length ? b : a;
  if (longer.includes(shorter)) return shorter.length / longer.length;

  // Levenshtein distance
  const matrix: number[][] = [];
  for (let i = 0; i <= shorter.length; i++) {
    matrix[i] = [i];
  }
  for (let j = 0; j <= longer.length; j++) {
    matrix[0][j] = j;
  }
  for (let i = 1; i <= shorter.length; i++) {
    for (let j = 1; j <= longer.length; j++) {
      const cost = shorter[i - 1] === longer[j - 1] ? 0 : 1;
      matrix[i][j] = Math.min(
        matrix[i - 1][j] + 1,
        matrix[i][j - 1] + 1,
        matrix[i - 1][j - 1] + cost
      );
    }
  }
  const distance = matrix[shorter.length][longer.length];
  return 1 - distance / longer.length;
}
