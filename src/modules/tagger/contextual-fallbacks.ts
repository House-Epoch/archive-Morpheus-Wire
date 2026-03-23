/**
 * TAGGER — CONTEXTUAL FALLBACKS
 *
 * When a verb is not found in the controlled vocabulary dictionary,
 * these rules provide fallback beat type assignments:
 *
 * 1. Has quotes? → default ◈ DIALOGUE SAY
 * 2. Object is Location entity? → default ◆ SETTING DESCRIBE
 * 3. Passive/internal phrasing? → default ∅ STATE FEEL
 * 4. Entity acts on entity, unknown verb? → default → ACTION USE (low confidence)
 *
 * All fallbacks emit with LOW confidence to flag for review.
 */

import type { BeatType, ControlledVerb } from '../../types/v2/beats.js';
import type { TokenizedEntity } from './tokenizer.js';

// ============================================================
// TYPES
// ============================================================

export interface FallbackResult {
  type: BeatType;
  verb: ControlledVerb;
  confidence: number;
  reason: string;
}

// ============================================================
// PASSIVE/INTERNAL PATTERNS
// ============================================================

/**
 * Patterns that indicate internal state (passive voice, introspection).
 * These aggressively trigger ∅ STATE operator.
 */
const PASSIVE_INTERNAL_PATTERNS = [
  /\b(?:felt|seemed|appeared|looked|sounded)\b/i,
  /\b(?:wondered|thought|considered|pondered|reflected|mused)\b/i,
  /\b(?:was\s+(?:afraid|scared|happy|sad|angry|confused|lost|tired|hurt))\b/i,
  /\b(?:couldn't\s+(?:help|stop|believe|understand|bear))\b/i,
  /\b(?:something\s+(?:inside|within)\s+(?:him|her|them))\b/i,
  /\b(?:a\s+(?:wave|pang|surge|rush|twinge)\s+of)\b/i,
  /\b(?:heart\s+(?:sank|raced|pounded|ached|fluttered))\b/i,
];

/**
 * Patterns that indicate attempted actions.
 * Detected via "tried to", "failed to", "attempted to".
 */
const ATTEMPTED_PATTERNS = [
  /\b(?:tried\s+to|attempted\s+to|failed\s+to|struggled\s+to|couldn't)\b/i,
  /\b(?:in\s+vain|without\s+success|unsuccessfully)\b/i,
];

// ============================================================
// FALLBACK LOGIC
// ============================================================

/**
 * Apply contextual fallback rules to determine beat type.
 *
 * @param clauseText - The text of the clause
 * @param isDialogue - Whether this clause contains quoted text
 * @param subjectEntity - The subject entity (if any)
 * @param objectEntity - The object entity (if any)
 */
export function applyFallback(
  clauseText: string,
  isDialogue: boolean,
  subjectEntity: TokenizedEntity | null,
  objectEntity: TokenizedEntity | null,
): FallbackResult {
  // Rule 1: Has quotes → DIALOGUE SAY
  if (isDialogue || hasQuotes(clauseText)) {
    return {
      type: 'dialogue',
      verb: 'SAY',
      confidence: 0.6,
      reason: 'Quoted text detected → defaulting to DIALOGUE SAY',
    };
  }

  // Rule 2: Object is a Location entity → SETTING DESCRIBE
  if (objectEntity && objectEntity.entity_type === 'location') {
    return {
      type: 'setting',
      verb: 'DESCRIBE',
      confidence: 0.5,
      reason: 'Object is a location entity → defaulting to SETTING DESCRIBE',
    };
  }

  // Also check if subject is a location (no character subject)
  if (subjectEntity && subjectEntity.entity_type === 'location') {
    return {
      type: 'setting',
      verb: 'DESCRIBE',
      confidence: 0.5,
      reason: 'Subject is a location entity → defaulting to SETTING DESCRIBE',
    };
  }

  // Rule 3: Passive/internal phrasing → STATE FEEL
  for (const pattern of PASSIVE_INTERNAL_PATTERNS) {
    if (pattern.test(clauseText)) {
      return {
        type: 'state',
        verb: 'FEEL',
        confidence: 0.5,
        reason: 'Passive/internal phrasing detected → defaulting to STATE FEEL',
      };
    }
  }

  // Rule 4: Entity acts on entity, unknown verb → ACTION USE
  if (subjectEntity && subjectEntity.entity_type === 'character') {
    return {
      type: 'action',
      verb: 'USE',
      confidence: 0.4,
      reason: 'Character entity with unknown verb → defaulting to ACTION USE',
    };
  }

  // Final fallback: ACTION USE with very low confidence
  return {
    type: 'action',
    verb: 'USE',
    confidence: 0.3,
    reason: 'No contextual match → lowest-confidence ACTION USE fallback',
  };
}

/**
 * Check if a clause is an attempted (failed) action.
 */
export function isAttempted(clauseText: string): boolean {
  return ATTEMPTED_PATTERNS.some(pattern => pattern.test(clauseText));
}

// ============================================================
// HELPERS
// ============================================================

function hasQuotes(text: string): boolean {
  return /[""\u201C\u201D]/.test(text);
}
