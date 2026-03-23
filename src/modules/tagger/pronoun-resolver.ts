/**
 * TAGGER — PRONOUN RESOLUTION ("The Pronoun Problem")
 *
 * "Marcus hit the guard. He fell."
 * Track "Active Subject" in local memory during scene span.
 *
 * If pronoun encountered:
 *   → Assign to most recently acting Character entity in current paragraph.
 * If ambiguous (multiple candidates): emit with low confidence.
 *
 * This is heuristic, not LLM. Will sometimes be wrong — the confidence
 * gate handles it.
 */

import type { TokenizedEntity } from './tokenizer.js';

// ============================================================
// TYPES
// ============================================================

export interface PronounResolution {
  /** The pronoun that was resolved */
  pronoun: string;
  /** Character offset start of the pronoun */
  start: number;
  /** Character offset end of the pronoun */
  end: number;
  /** Resolved entity (the most recent active character) */
  resolved_entity: TokenizedEntity | null;
  /** Confidence of the resolution (lower when ambiguous) */
  confidence: number;
  /** Whether multiple candidates were found (ambiguous) */
  ambiguous: boolean;
}

// ============================================================
// PRONOUN PATTERNS
// ============================================================

/** Pronouns that map to character entities */
const SUBJECT_PRONOUNS: Record<string, string> = {
  'he': 'male',
  'she': 'female',
  'they': 'neutral',
  'it': 'object',
};

const OBJECT_PRONOUNS: Record<string, string> = {
  'him': 'male',
  'her': 'female',
  'them': 'neutral',
  'it': 'object',
};

const POSSESSIVE_PRONOUNS: Record<string, string> = {
  'his': 'male',
  'her': 'female',
  'their': 'neutral',
  'its': 'object',
};

const ALL_PRONOUNS = new Set([
  ...Object.keys(SUBJECT_PRONOUNS),
  ...Object.keys(OBJECT_PRONOUNS),
  ...Object.keys(POSSESSIVE_PRONOUNS),
]);

// ============================================================
// PRONOUN RESOLVER
// ============================================================

/**
 * Track active subjects across a scene and resolve pronouns.
 */
export class PronounResolver {
  /**
   * Stack of recently active character entities.
   * Most recent first. Only characters (not locations/props).
   */
  private activeSubjects: TokenizedEntity[] = [];

  /**
   * Record an entity as the active subject.
   * Call this when an entity appears as the subject of a clause.
   */
  registerSubject(entity: TokenizedEntity): void {
    if (entity.entity_type !== 'character') return;

    // Move to front of active subjects (most recent)
    this.activeSubjects = [
      entity,
      ...this.activeSubjects.filter(e => e.entity_id !== entity.entity_id),
    ].slice(0, 5); // Keep last 5 active characters
  }

  /**
   * Reset the resolver (new scene / paragraph break).
   */
  reset(): void {
    this.activeSubjects = [];
  }

  /**
   * Find all pronouns in text and resolve them to entities.
   *
   * @param text - The prose text to scan
   * @param offset - Character offset of this text in the full document
   * @param knownEntities - Entity matches already found in this text
   */
  resolvePronouns(
    text: string,
    offset: number,
    knownEntities: TokenizedEntity[],
  ): PronounResolution[] {
    const resolutions: PronounResolution[] = [];
    const words = text.split(/\b/);

    let currentOffset = 0;
    for (const word of words) {
      const lowerWord = word.toLowerCase().trim();
      const wordStart = offset + currentOffset;
      const wordEnd = wordStart + word.length;

      if (ALL_PRONOUNS.has(lowerWord)) {
        // Check if this position is already covered by a known entity match
        const alreadyMatched = knownEntities.some(
          e => wordStart >= e.start && wordEnd <= e.end
        );

        if (!alreadyMatched) {
          const resolution = this.resolveSinglePronoun(lowerWord, wordStart, wordEnd);
          resolutions.push(resolution);
        }
      }

      currentOffset += word.length;
    }

    return resolutions;
  }

  /**
   * Resolve a single pronoun to an entity.
   */
  private resolveSinglePronoun(
    pronoun: string,
    start: number,
    end: number,
  ): PronounResolution {
    // Get the gender hint for this pronoun
    const gender = SUBJECT_PRONOUNS[pronoun]
      || OBJECT_PRONOUNS[pronoun]
      || POSSESSIVE_PRONOUNS[pronoun]
      || 'neutral';

    if (this.activeSubjects.length === 0) {
      return {
        pronoun,
        start,
        end,
        resolved_entity: null,
        confidence: 0,
        ambiguous: false,
      };
    }

    // If only one active subject, assign with high confidence
    if (this.activeSubjects.length === 1) {
      return {
        pronoun,
        start,
        end,
        resolved_entity: this.activeSubjects[0],
        confidence: 0.8,
        ambiguous: false,
      };
    }

    // Multiple candidates — assign to most recent, but mark as low confidence
    // In a more sophisticated version, we could use gender matching
    const mostRecent = this.activeSubjects[0];

    return {
      pronoun,
      start,
      end,
      resolved_entity: mostRecent,
      confidence: 0.5, // Ambiguous — goes to pending review
      ambiguous: true,
    };
  }
}
