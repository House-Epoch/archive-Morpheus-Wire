/**
 * TAGGED PROSE IR — Intermediate Representation
 *
 * The structured JSON record emitted per detected beat by the auto-tagger.
 * This is the handoff format from tagger → compiler.
 *
 * One IR record = one detected beat in prose.
 * The compiler validates these and emits shorthand beat lines.
 */

import type { BeatType, SceneBoundaryReason } from './beats.js';

/**
 * A single tagged prose IR record.
 * Output of auto-tagger, input to compiler.
 */
export interface TaggedProseIR {
  /** Beat identifier: b_{scene_id}_{sequence} */
  beat_id: string;
  /** Parent scene identifier */
  scene_id: string;
  /** Order within scene */
  sequence: number;
  /** Beat type / operator */
  type: BeatType;

  /** Character offsets in the source prose document */
  prose_span: {
    start: number;
    end: number;
  };

  /** Subject entity (ITEM) */
  item: {
    /** Entity ID from store (null if unresolved) */
    entity_id: string | null;
    /** Display name from store or raw text */
    name: string;
    /** Tagger confidence in this entity match (0–1) */
    confidence: number;
  };

  /** Canonical verb from controlled vocabulary (e.g., "USE", "SAY") */
  verb_hint: string;
  /** Original verb as written in prose (e.g., "draws", "whispered") */
  verb_original: string;

  /** Object / target (optional) */
  object: {
    /** Entity ID if resolved to known entity */
    entity_id?: string;
    /** Canonical entity name from store */
    entity_name?: string;
    /** Raw text from prose (e.g., "his sword") */
    text: string;
    /** Character offset start in prose */
    start?: number;
    /** Character offset end in prose */
    end?: number;
    /** Tagger confidence in this object match */
    confidence: number;
  } | null;

  /**
   * True = intent without execution ("tried to", "failed to", "attempted to").
   * Compiler suppresses state changes on target entity.
   * Graph still records the attempt for tension scoring.
   */
  attempted?: boolean;

  /** Only on first beat of a new scene — how boundary was detected */
  scene_boundary_reason?: SceneBoundaryReason;

  /** Original prose substring this beat was extracted from */
  raw_text: string;
}

/**
 * Confidence tier routing for the compiler.
 * Determines how each IR record is handled.
 */
export type ConfidenceTier = 'high' | 'low' | 'unknown';

/**
 * Compute confidence tier from a numeric confidence score.
 */
export function getConfidenceTier(confidence: number): ConfidenceTier {
  if (confidence > 0.7) return 'high';
  if (confidence > 0.5) return 'low';
  return 'unknown';
}

/**
 * Tagger debounce trigger conditions.
 * Tagger fires when ANY of these are met.
 */
export type DebounceTrigger =
  | 'char_threshold'      // 200+ characters typed since last run
  | 'idle_timeout'        // 2 seconds of no keystrokes
  | 'explicit_save'       // Ctrl+S
  | 'newline';            // Paragraph break = strong scene boundary signal

/**
 * Result from a tagger analysis pass.
 */
export interface TaggerResult {
  /** All detected IR records from this pass */
  records: TaggedProseIR[];
  /** Scene boundaries detected in this pass */
  scene_boundaries: Array<{
    position: number;
    reason: SceneBoundaryReason;
  }>;
  /** Processing time in milliseconds */
  processing_time_ms: number;
}
