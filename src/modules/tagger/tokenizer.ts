/**
 * TAGGER — PASS 1: FAST TOKENIZATION + ENTITY TAGGING
 *
 * Scans raw prose chunk. Matches nouns against pre-loaded Entity Stores.
 * Fuzzy string matching (Levenshtein distance) to catch typos.
 *
 * Output: tokens with entity_id annotations.
 */

// ============================================================
// TYPES
// ============================================================

export interface EntityEntry {
  id: string;
  name: string;
  type: string; // 'character' | 'location' | 'prop' | 'world' | 'world_detail'
  aliases: string[];
}

export interface TokenizedEntity {
  /** Entity ID from store */
  entity_id: string;
  /** Canonical name from store */
  canonical_name: string;
  /** Entity type */
  entity_type: string;
  /** How it appeared in the text */
  matched_text: string;
  /** Character offset start */
  start: number;
  /** Character offset end */
  end: number;
  /** Confidence of the match (0–1) */
  confidence: number;
}

export interface TokenizerResult {
  /** All entity matches found in the text */
  entities: TokenizedEntity[];
  /** The original text */
  text: string;
}

// ============================================================
// LEVENSHTEIN DISTANCE
// ============================================================

/**
 * Compute Levenshtein edit distance between two strings.
 * Used for fuzzy entity matching.
 */
function levenshtein(a: string, b: string): number {
  const la = a.length;
  const lb = b.length;

  if (la === 0) return lb;
  if (lb === 0) return la;

  // Optimization: single-row DP
  const prev = new Array(lb + 1);
  for (let j = 0; j <= lb; j++) prev[j] = j;

  for (let i = 1; i <= la; i++) {
    let corner = prev[0];
    prev[0] = i;
    for (let j = 1; j <= lb; j++) {
      const upper = prev[j];
      if (a[i - 1] === b[j - 1]) {
        prev[j] = corner;
      } else {
        prev[j] = Math.min(corner, upper, prev[j - 1]) + 1;
      }
      corner = upper;
    }
  }

  return prev[lb];
}

// ============================================================
// TOKENIZER
// ============================================================

/**
 * Build a pre-compiled entity matcher from the entity store.
 * Call this once when entities are loaded, then reuse for all tagger passes.
 */
export function buildEntityMatcher(entities: EntityEntry[]): EntityMatcher {
  // Build lookup tables for fast exact matching
  const exactLookup = new Map<string, EntityEntry>();
  const allNames: Array<{ name: string; entry: EntityEntry }> = [];

  for (const entity of entities) {
    // Primary name (case-insensitive)
    const lowerName = entity.name.toLowerCase();
    exactLookup.set(lowerName, entity);
    allNames.push({ name: lowerName, entry: entity });

    // Aliases
    for (const alias of entity.aliases) {
      const lowerAlias = alias.toLowerCase();
      if (!exactLookup.has(lowerAlias)) {
        exactLookup.set(lowerAlias, entity);
      }
      allNames.push({ name: lowerAlias, entry: entity });
    }
  }

  return new EntityMatcher(exactLookup, allNames);
}

export class EntityMatcher {
  private exactLookup: Map<string, EntityEntry>;
  private allNames: Array<{ name: string; entry: EntityEntry }>;

  constructor(
    exactLookup: Map<string, EntityEntry>,
    allNames: Array<{ name: string; entry: EntityEntry }>,
  ) {
    this.exactLookup = exactLookup;
    this.allNames = allNames;
  }

  /**
   * Tokenize text and find all entity mentions.
   */
  tokenize(text: string): TokenizerResult {
    const entities: TokenizedEntity[] = [];
    const lowerText = text.toLowerCase();

    // Strategy: scan for each known entity name in the text
    // This is more reliable than tokenizing into words first
    for (const { name, entry } of this.allNames) {
      if (name.length < 2) continue; // Skip single-char names

      let searchFrom = 0;
      while (searchFrom < lowerText.length) {
        const idx = lowerText.indexOf(name, searchFrom);
        if (idx === -1) break;

        // Verify word boundary (not part of a larger word)
        const before = idx > 0 ? lowerText[idx - 1] : ' ';
        const after = idx + name.length < lowerText.length
          ? lowerText[idx + name.length]
          : ' ';

        if (isWordBoundary(before) && isWordBoundary(after)) {
          // Check for overlapping matches — keep highest confidence
          const overlapping = entities.find(
            e => (idx >= e.start && idx < e.end) || (idx + name.length > e.start && idx + name.length <= e.end)
          );

          if (!overlapping || name.length > (overlapping.end - overlapping.start)) {
            // Remove shorter overlapping match
            if (overlapping) {
              const overlapIdx = entities.indexOf(overlapping);
              entities.splice(overlapIdx, 1);
            }

            entities.push({
              entity_id: entry.id,
              canonical_name: entry.name,
              entity_type: entry.type,
              matched_text: text.slice(idx, idx + name.length),
              start: idx,
              end: idx + name.length,
              confidence: 1.0, // Exact match
            });
          }
        }

        searchFrom = idx + 1;
      }
    }

    // Fuzzy matching pass: scan for capitalized words not yet matched
    const capitalizedWords = extractCapitalizedWords(text);
    for (const word of capitalizedWords) {
      // Skip if already matched
      const alreadyMatched = entities.some(
        e => word.start >= e.start && word.end <= e.end
      );
      if (alreadyMatched) continue;

      // Try fuzzy match against all known names
      const fuzzyMatch = this.fuzzyMatch(word.text);
      if (fuzzyMatch) {
        entities.push({
          entity_id: fuzzyMatch.entry.id,
          canonical_name: fuzzyMatch.entry.name,
          entity_type: fuzzyMatch.entry.type,
          matched_text: word.text,
          start: word.start,
          end: word.end,
          confidence: fuzzyMatch.confidence,
        });
      }
    }

    // Sort by position
    entities.sort((a, b) => a.start - b.start);

    return { entities, text };
  }

  /**
   * Fuzzy match a word against all known entity names.
   * Returns the best match if confidence is above threshold.
   */
  private fuzzyMatch(word: string): { entry: EntityEntry; confidence: number } | null {
    const lowerWord = word.toLowerCase();
    let bestMatch: { entry: EntityEntry; confidence: number } | null = null;

    for (const { name, entry } of this.allNames) {
      if (name.length < 3) continue; // Skip very short names for fuzzy

      const distance = levenshtein(lowerWord, name);
      const maxLen = Math.max(lowerWord.length, name.length);
      const similarity = 1 - distance / maxLen;

      // Require high similarity for fuzzy matches (>= 0.8)
      // e.g., "Elana" → "Elena" (distance 1, similarity ~0.8)
      if (similarity >= 0.8 && (!bestMatch || similarity > bestMatch.confidence)) {
        bestMatch = { entry, confidence: similarity };
      }
    }

    return bestMatch;
  }
}

// ============================================================
// HELPERS
// ============================================================

function isWordBoundary(char: string): boolean {
  return /[\s.,;:!?"'\-—–()[\]{}<>\/\\]/.test(char) || char === '';
}

interface CapitalizedWord {
  text: string;
  start: number;
  end: number;
}

/**
 * Extract capitalized words from text (potential entity names).
 * Handles multi-word capitalized names (e.g., "King Marcus").
 */
function extractCapitalizedWords(text: string): CapitalizedWord[] {
  const results: CapitalizedWord[] = [];
  const regex = /\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*/g;
  let match: RegExpExecArray | null;

  while ((match = regex.exec(text)) !== null) {
    // Skip if it's the start of a sentence (preceded by . or newline)
    const beforeIdx = match.index - 1;
    if (beforeIdx >= 0) {
      const charBefore = text[beforeIdx];
      const charBeforeBefore = beforeIdx > 0 ? text[beforeIdx - 1] : '';
      // If preceded by ". " or is at the very start, might be sentence-start capitalization
      // But we still include it — the fuzzy matcher will filter non-entities
      if (charBefore === '.' || charBeforeBefore === '.') {
        // Could be sentence start — lower confidence
      }
    }

    results.push({
      text: match[0],
      start: match.index,
      end: match.index + match[0].length,
    });
  }

  return results;
}
