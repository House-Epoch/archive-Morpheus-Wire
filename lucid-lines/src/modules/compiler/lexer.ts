/**
 * COMPILER — LEXER
 *
 * Validates IR records against entity stores and controlled vocabulary.
 * First stage of the compiler pipeline: IR → validated tokens.
 *
 * Responsibilities:
 * - Validate entity IDs exist in stores
 * - Confirm beat type is valid
 * - Check verb hint is in controlled vocabulary
 * - Reject malformed records
 */

import type { TaggedProseIR } from '../../types/v2/ir.js';
import type { ControlledVerb, BeatType } from '../../types/v2/beats.js';
import { ALL_VERBS, VERB_TO_TYPE } from '../../types/v2/beats.js';
import { lookupVerb } from './verb-dictionary.js';

// ============================================================
// TYPES
// ============================================================

export interface LexerResult {
  /** Successfully validated tokens */
  valid: ValidatedToken[];
  /** Records that failed validation */
  errors: LexerError[];
}

export interface ValidatedToken {
  /** Original IR record */
  ir: TaggedProseIR;
  /** Resolved canonical verb (may differ from ir.verb_hint if re-mapped) */
  canonical_verb: ControlledVerb;
  /** Resolved beat type from verb */
  resolved_type: BeatType;
  /** Whether the item entity was found in stores */
  item_entity_resolved: boolean;
  /** Whether the object entity was found in stores */
  object_entity_resolved: boolean;
}

export interface LexerError {
  /** Original IR record */
  ir: TaggedProseIR;
  /** Error type */
  error_type: 'invalid_entity' | 'invalid_verb' | 'invalid_type' | 'missing_item' | 'impossible_state';
  /** Human-readable error message */
  message: string;
}

/** Entity store lookup interface — injected dependency */
export interface EntityStore {
  /** Check if an entity ID exists in the store */
  exists(entityId: string): boolean;
  /** Get entity type by ID */
  getType(entityId: string): string | null;
}

// ============================================================
// LEXER
// ============================================================

const VALID_VERBS = new Set<string>(ALL_VERBS);
const VALID_BEAT_TYPES = new Set<string>(['action', 'dialogue', 'setting', 'relation', 'state']);

/**
 * Validate an array of IR records against entity stores and vocabulary.
 */
export function lex(records: TaggedProseIR[], entityStore: EntityStore): LexerResult {
  const valid: ValidatedToken[] = [];
  const errors: LexerError[] = [];

  for (const ir of records) {
    const result = lexSingle(ir, entityStore);
    if ('error_type' in result) {
      errors.push(result);
    } else {
      valid.push(result);
    }
  }

  return { valid, errors };
}

/**
 * Validate a single IR record.
 */
function lexSingle(ir: TaggedProseIR, entityStore: EntityStore): ValidatedToken | LexerError {
  // 1. Validate beat type
  if (!VALID_BEAT_TYPES.has(ir.type)) {
    return {
      ir,
      error_type: 'invalid_type',
      message: `Invalid beat type: "${ir.type}". Must be one of: action, dialogue, setting, relation, state.`,
    };
  }

  // 2. Validate item (subject) exists
  if (!ir.item.name && !ir.item.entity_id) {
    return {
      ir,
      error_type: 'missing_item',
      message: `Beat ${ir.beat_id}: Missing item (subject). Every beat needs ITEM + ACTION.`,
    };
  }

  // 3. Check item entity resolution
  let itemEntityResolved = false;
  if (ir.item.entity_id) {
    if (entityStore.exists(ir.item.entity_id)) {
      itemEntityResolved = true;
    } else {
      // IMPOSSIBLE STATE: entity_id present but not in store
      // Should never happen (tagger reads from store)
      return {
        ir,
        error_type: 'impossible_state',
        message: `Beat ${ir.beat_id}: Item entity ${ir.item.entity_id} not found in store. This should not happen — tagger reads from store.`,
      };
    }
  }

  // 4. Resolve verb
  let canonicalVerb: ControlledVerb;

  if (ir.verb_hint && VALID_VERBS.has(ir.verb_hint)) {
    // verb_hint is already a canonical verb
    canonicalVerb = ir.verb_hint as ControlledVerb;
  } else if (ir.verb_original) {
    // Try to map original verb to canonical
    const mapped = lookupVerb(ir.verb_original);
    if (mapped) {
      canonicalVerb = mapped;
    } else if (ir.verb_hint) {
      // verb_hint was provided but not valid — try mapping it too
      const hintMapped = lookupVerb(ir.verb_hint);
      if (hintMapped) {
        canonicalVerb = hintMapped;
      } else {
        return {
          ir,
          error_type: 'invalid_verb',
          message: `Beat ${ir.beat_id}: Verb "${ir.verb_original}" (hint: "${ir.verb_hint}") not found in controlled vocabulary.`,
        };
      }
    } else {
      return {
        ir,
        error_type: 'invalid_verb',
        message: `Beat ${ir.beat_id}: Verb "${ir.verb_original}" not found in controlled vocabulary and no verb_hint provided.`,
      };
    }
  } else {
    return {
      ir,
      error_type: 'invalid_verb',
      message: `Beat ${ir.beat_id}: No verb provided (both verb_hint and verb_original are empty).`,
    };
  }

  // 5. Resolve beat type from verb (may override tagger's type assignment)
  const resolvedType = VERB_TO_TYPE[canonicalVerb];

  // 6. Check object entity resolution (if present)
  let objectEntityResolved = false;
  if (ir.object?.entity_id) {
    if (entityStore.exists(ir.object.entity_id)) {
      objectEntityResolved = true;
    }
    // Object entity not found is NOT an error — could be a new/unnamed entity
    // The compiler will handle it downstream
  }

  return {
    ir,
    canonical_verb: canonicalVerb,
    resolved_type: resolvedType,
    item_entity_resolved: itemEntityResolved,
    object_entity_resolved: objectEntityResolved,
  };
}
