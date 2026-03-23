/**
 * COMPILER — MAPPER
 *
 * Emits final shorthand beat lines from parsed ASTs.
 * One beat line per GP2 beat.
 *
 * Output format: Op [type:id]Name VERB [type:id]Obj
 * See Section 19 of the spec for full grammar.
 *
 * The mapper also produces the database-ready beat record
 * for insertion into the `beats` table.
 */

import type { BeatAST, ASTEntity, ASTFreeText } from './parser.js';
import type { BeatType, ControlledVerb } from '../../types/v2/beats.js';
import { BEAT_OPERATORS, ENTITY_TYPE_PREFIXES, formatBeatLine, formatEntityRef } from '../../types/v2/beats.js';

// ============================================================
// TYPES
// ============================================================

/**
 * The final compiled beat, ready for database insertion.
 */
export interface CompiledBeat {
  /** Beat identifier */
  beat_id: string;
  /** Parent scene (GP1) point ID */
  scene_id: string;
  /** Sequence within scene */
  ordinal: number;

  /** Beat type */
  beat_type: BeatType;

  /** Item entity ID (null if unresolved) */
  item_entity_id: string | null;
  /** Item raw text */
  item_text: string;

  /** Canonical verb */
  verb_canonical: ControlledVerb;
  /** Original verb from prose */
  verb_original: string;

  /** Object entity ID (null if unresolved or free text) */
  object_entity_id: string | null;
  /** Object raw text */
  object_text: string | null;

  /** Prose span text */
  prose_span: string;
  /** Character offset start */
  prose_offset_start: number;
  /** Character offset end */
  prose_offset_end: number;

  /** Confidence score */
  confidence: number;

  /**
   * The compiled shorthand beat line.
   * e.g., "→ [chr:42]Marcus USE [prp:15]sword"
   * INVISIBLE to user — backend format only.
   */
  shorthand_line: string;

  /** Whether this is an attempted (failed) action */
  is_attempted: boolean;

  /** Scene boundary reason (first beat of scene only) */
  scene_boundary_reason?: string;
}

// ============================================================
// ENTITY TYPE LOOKUP
// ============================================================

/** Interface for looking up entity type from store */
export interface EntityTypeLookup {
  getType(entityId: string): string | null;
}

// ============================================================
// MAPPER
// ============================================================

/**
 * Map parsed ASTs to compiled beats with shorthand lines.
 */
export function map(asts: BeatAST[], entityTypeLookup: EntityTypeLookup): CompiledBeat[] {
  return asts.map(ast => mapSingle(ast, entityTypeLookup));
}

function mapSingle(ast: BeatAST, lookup: EntityTypeLookup): CompiledBeat {
  // Build item entity reference
  const itemType = ast.item.entity_id
    ? (lookup.getType(ast.item.entity_id) || 'chr')
    : 'chr'; // Default to character if unresolved
  const itemRef = ast.item.entity_id
    ? formatEntityRef(itemType, ast.item.entity_id, ast.item.name)
    : ast.item.name;

  // Build object reference
  let objectRef: string | undefined;
  let objectEntityId: string | null = null;
  let objectText: string | null = null;

  if (ast.object) {
    if (ast.object.kind === 'entity') {
      const objEntity = ast.object as ASTEntity;
      objectEntityId = objEntity.entity_id;
      objectText = objEntity.name;

      if (objEntity.entity_id) {
        const objType = lookup.getType(objEntity.entity_id) || 'prp';
        objectRef = formatEntityRef(objType, objEntity.entity_id, objEntity.name);
      } else {
        objectRef = objEntity.name;
      }
    } else {
      const objText = ast.object as ASTFreeText;
      objectText = objText.text;
      objectRef = objText.text;
    }
  }

  // Build the shorthand line
  const shorthandLine = formatBeatLine(
    ast.type,
    itemRef,
    ast.verb,
    objectRef,
    ast.attempted,
  );

  return {
    beat_id: ast.beat_id,
    scene_id: ast.scene_id,
    ordinal: ast.sequence,
    beat_type: ast.type,
    item_entity_id: ast.item.entity_id,
    item_text: ast.item.name,
    verb_canonical: ast.verb,
    verb_original: ast.verb_original,
    object_entity_id: objectEntityId,
    object_text: objectText,
    prose_span: ast.raw_text,
    prose_offset_start: ast.prose_span.start,
    prose_offset_end: ast.prose_span.end,
    confidence: ast.confidence,
    shorthand_line: shorthandLine,
    is_attempted: ast.attempted,
    scene_boundary_reason: ast.scene_boundary_reason,
  };
}
