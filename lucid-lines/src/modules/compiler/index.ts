/**
 * COMPILER — Main Entry Point
 *
 * Deterministic. No LLM. Real-time with ~300ms debounce.
 * Processes GP2 beats one at a time.
 *
 * Pipeline: Tagged Prose IR → Lexer → Parser → Mapper → Confidence Router
 *
 * Input: TaggedProseIR[] from auto-tagger (Section 4)
 * Output: Compiled beats for database insertion + pending/queued records
 */

import type { TaggedProseIR } from '../../types/v2/ir.js';
import type { EntityStore } from './lexer.js';
import type { EntityTypeLookup } from './mapper.js';
import type { RoutingResult } from './confidence-router.js';
import { lex } from './lexer.js';
import { parse } from './parser.js';
import { map } from './mapper.js';
import { routeByConfidence } from './confidence-router.js';

// ============================================================
// TYPES
// ============================================================

export interface CompilerResult {
  /** Full routing result with committed, pending, and queued beats */
  routing: RoutingResult;
  /** Lexer errors (entity/verb validation failures) */
  lexer_errors: Array<{ beat_id: string; message: string }>;
  /** Parser rejections (malformed ASTs) */
  parser_rejections: Array<{ beat_id: string; reason: string }>;
  /** Total IR records processed */
  input_count: number;
  /** Processing time in milliseconds */
  processing_time_ms: number;
}

/**
 * Combined entity store interface.
 * Provides both existence checks and type lookups.
 */
export interface CompilerEntityStore extends EntityStore, EntityTypeLookup {}

// ============================================================
// COMPILER
// ============================================================

/**
 * Compile an array of Tagged Prose IR records into beat database records.
 *
 * This is the main compiler entry point. It runs the full pipeline:
 * 1. Lexer — validate entities and verbs
 * 2. Parser — build AST per beat
 * 3. Mapper — emit shorthand beat lines
 * 4. Confidence Router — route by confidence tier
 *
 * @param irRecords - Tagged Prose IR from the auto-tagger
 * @param entityStore - Entity store for validation and type lookup
 * @returns CompilerResult with committed beats, pending suggestions, and queued IRs
 */
export function compile(
  irRecords: TaggedProseIR[],
  entityStore: CompilerEntityStore,
): CompilerResult {
  const startTime = performance.now();

  // Stage 1: Lexer — validate against stores
  const lexResult = lex(irRecords, entityStore);

  // Stage 2: Parser — build ASTs
  const parseResult = parse(lexResult.valid);

  // Stage 3: Mapper — emit shorthand lines
  const compiledBeats = map(parseResult.asts, entityStore);

  // Stage 4: Confidence Router — route by tier
  const routing = routeByConfidence(compiledBeats, irRecords);

  const endTime = performance.now();

  return {
    routing,
    lexer_errors: lexResult.errors.map(e => ({
      beat_id: e.ir.beat_id,
      message: e.message,
    })),
    parser_rejections: parseResult.rejected.map(r => ({
      beat_id: r.token.ir.beat_id,
      reason: r.reason,
    })),
    input_count: irRecords.length,
    processing_time_ms: Math.round(endTime - startTime),
  };
}

/**
 * Create a simple in-memory entity store for testing or lightweight use.
 * For production, inject the actual database-backed store.
 */
export function createInMemoryEntityStore(
  entities: Array<{ id: string; type: string; name: string }>,
): CompilerEntityStore {
  const byId = new Map<string, { type: string; name: string }>();
  for (const e of entities) {
    byId.set(e.id, { type: e.type, name: e.name });
  }

  return {
    exists(entityId: string): boolean {
      return byId.has(entityId);
    },
    getType(entityId: string): string | null {
      return byId.get(entityId)?.type ?? null;
    },
  };
}

// Re-export types
export type { CompiledBeat } from './mapper.js';
export type { ValidatedToken, LexerError } from './lexer.js';
export type { BeatAST, ASTEntity, ASTFreeText } from './parser.js';
export type { CommittedBeat, PendingBeat, QueuedIR } from './confidence-router.js';
