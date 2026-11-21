/**
 * COMPILER — PARSER
 *
 * Builds AST per beat from validated tokens.
 * Ensures ITEM + VERB + optional OBJECT structure.
 * Rejects malformed beats.
 *
 * Input: ValidatedToken[] from Lexer
 * Output: BeatAST[] ready for the Mapper
 */

import type { ValidatedToken } from './lexer.js';
import type { BeatType, ControlledVerb } from '../../types/v2/beats.js';

// ============================================================
// AST TYPES
// ============================================================

/**
 * Abstract Syntax Tree node for a single beat.
 * The normalized, validated representation ready for emission.
 */
export interface BeatAST {
  /** Beat identifier: b_{scene_id}_{sequence} */
  beat_id: string;
  /** Parent scene ID */
  scene_id: string;
  /** Sequence within scene */
  sequence: number;

  /** Beat type / operator */
  type: BeatType;

  /** ITEM — the subject entity */
  item: ASTEntity;

  /** VERB — canonical controlled verb */
  verb: ControlledVerb;
  /** Original verb from prose (preserved for display) */
  verb_original: string;

  /** OBJECT — optional target entity or free text */
  object: ASTEntity | ASTFreeText | null;

  /** Prose span (character offsets) */
  prose_span: { start: number; end: number };
  /** Raw prose text */
  raw_text: string;

  /** Confidence from tagger */
  confidence: number;

  /** Attempted action flag (intent without execution) */
  attempted: boolean;

  /** Scene boundary reason (only on first beat of a new scene) */
  scene_boundary_reason?: string;
}

/** Entity reference in the AST */
export interface ASTEntity {
  kind: 'entity';
  /** Entity ID from store (null if unresolved) */
  entity_id: string | null;
  /** Entity type (character, location, prop, etc.) */
  entity_type?: string;
  /** Display name */
  name: string;
  /** Whether entity was resolved to a known store entry */
  resolved: boolean;
}

/** Free text (not an entity) in the AST */
export interface ASTFreeText {
  kind: 'free_text';
  text: string;
}

export interface ParserResult {
  /** Successfully parsed ASTs */
  asts: BeatAST[];
  /** Rejected tokens with reasons */
  rejected: Array<{ token: ValidatedToken; reason: string }>;
}

// ============================================================
// PARSER
// ============================================================

/**
 * Parse validated tokens into BeatAST nodes.
 * Ensures each beat has the required structure.
 */
export function parse(tokens: ValidatedToken[]): ParserResult {
  const asts: BeatAST[] = [];
  const rejected: Array<{ token: ValidatedToken; reason: string }> = [];

  for (const token of tokens) {
    const result = parseSingle(token);
    if ('reason' in result) {
      rejected.push({ token, reason: result.reason });
    } else {
      asts.push(result);
    }
  }

  return { asts, rejected };
}

function parseSingle(token: ValidatedToken): BeatAST | { reason: string } {
  const { ir, canonical_verb, resolved_type } = token;

  // Build ITEM node
  const item: ASTEntity = {
    kind: 'entity',
    entity_id: ir.item.entity_id,
    name: ir.item.name,
    resolved: token.item_entity_resolved,
  };

  // Validate: ITEM must have a name
  if (!item.name.trim()) {
    return { reason: `Beat ${ir.beat_id}: Item has no name.` };
  }

  // Build OBJECT node (optional)
  let object: ASTEntity | ASTFreeText | null = null;
  if (ir.object) {
    if (ir.object.entity_id) {
      object = {
        kind: 'entity',
        entity_id: ir.object.entity_id,
        entity_type: undefined, // Filled by mapper from store
        name: ir.object.entity_name || ir.object.text,
        resolved: token.object_entity_resolved,
      };
    } else if (ir.object.text.trim()) {
      object = {
        kind: 'free_text',
        text: ir.object.text,
      };
    }
  }

  // Type-specific validation
  switch (resolved_type) {
    case 'dialogue':
      // Dialogue beats should ideally have content (object)
      // But not strictly required — a bare "Marcus SAY" is valid
      // (the dialogue content may come from GP3 attachment)
      break;

    case 'setting':
      // Setting beats: item should be a location
      // Soft validation — tagger may have misclassified
      break;

    case 'relation':
      // Relation beats should have an object (the other entity)
      // But not a hard requirement — "Marcus TRUST" is valid
      // (the target may be implicit from context)
      break;

    case 'state':
      // State beats: object is free text content
      // "Elena FEEL fear" — "fear" is free text
      break;

    default:
      // Action: any structure is valid
      break;
  }

  // Compute overall confidence
  const confidence = ir.item.confidence;

  return {
    beat_id: ir.beat_id,
    scene_id: ir.scene_id,
    sequence: ir.sequence,
    type: resolved_type,
    item,
    verb: canonical_verb,
    verb_original: ir.verb_original,
    object,
    prose_span: ir.prose_span,
    raw_text: ir.raw_text,
    confidence,
    attempted: ir.attempted ?? false,
    scene_boundary_reason: ir.scene_boundary_reason,
  };
}
