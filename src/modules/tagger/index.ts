/**
 * AUTO-TAGGER — Main Orchestrator
 *
 * Rule-based NLP engine. NOT an LLM. Zero cost per keystroke.
 * Uses fuzzy string matching, regex patterns, subject-verb clause detection,
 * and heuristic scoring. ~300ms debounce is viable and cost-free.
 *
 * LIVE WRITING ONLY. Runs real-time behind Script View.
 * NOT used for imports (imports go through Opus).
 *
 * Multi-pass lexical pipeline:
 *   Pass 1 — Fast tokenization + entity tagging (fuzzy matching)
 *   Pass 2 — POS chunking (verb/subject identification)
 *   Pass 3 — Clause splitting (compound sentence decomposition)
 *   + Pronoun resolution
 *   + Scene detection
 *   + Verb mapping to controlled vocabulary
 *   + Contextual fallbacks
 *
 * Output: TaggedProseIR[] — one record per detected beat
 */

import type { TaggedProseIR, TaggerResult } from '../../types/v2/ir.js';
import type { SceneBoundaryReason, BeatType } from '../../types/v2/beats.js';
import { makeBeatId } from '../../types/v2/beats.js';
import { buildEntityMatcher, type EntityEntry, type EntityMatcher, type TokenizedEntity } from './tokenizer.js';
import { splitClauses, type Clause } from './clause-splitter.js';
import { PronounResolver } from './pronoun-resolver.js';
import { detectSceneBoundaries, type SceneBoundary } from './scene-detector.js';
import { lookupVerbWithType } from '../compiler/verb-dictionary.js';
import { applyFallback, isAttempted } from './contextual-fallbacks.js';

// ============================================================
// TAGGER CLASS
// ============================================================

export class AutoTagger {
  private entityMatcher: EntityMatcher;
  private pronounResolver: PronounResolver;
  private currentSceneId: string;
  private beatSequence: number;
  private currentLocationId: string | null;

  constructor(
    entities: EntityEntry[],
    initialSceneId: string = 'sc001',
    initialLocationId: string | null = null,
  ) {
    this.entityMatcher = buildEntityMatcher(entities);
    this.pronounResolver = new PronounResolver();
    this.currentSceneId = initialSceneId;
    this.beatSequence = 0;
    this.currentLocationId = initialLocationId;
  }

  /**
   * Update the entity matcher when entities change.
   */
  updateEntities(entities: EntityEntry[]): void {
    this.entityMatcher = buildEntityMatcher(entities);
  }

  /**
   * Analyze a chunk of prose and return tagged IR records.
   *
   * @param text - Raw prose text to analyze
   * @param offset - Character offset of this text in the full document
   * @returns TaggerResult with IR records and scene boundaries
   */
  analyze(text: string, offset: number = 0): TaggerResult {
    const startTime = performance.now();
    const records: TaggedProseIR[] = [];
    const sceneBoundaries: Array<{ position: number; reason: SceneBoundaryReason }> = [];

    // Pass 1: Entity tokenization
    const tokenResult = this.entityMatcher.tokenize(text);

    // Detect scene boundaries
    const boundaries = detectSceneBoundaries(
      text, offset, tokenResult.entities, this.currentLocationId
    );

    // Process boundaries
    for (const boundary of boundaries) {
      sceneBoundaries.push({
        position: boundary.position,
        reason: boundary.reason,
      });
    }

    // Split text into sentences
    const sentences = splitIntoSentences(text);

    for (const sentence of sentences) {
      if (!sentence.text.trim()) continue;

      // Check if this sentence starts a new scene
      const sentenceBoundary = boundaries.find(
        b => b.position >= offset + sentence.start && b.position < offset + sentence.end
      );

      if (sentenceBoundary) {
        // New scene detected
        this.currentSceneId = generateSceneId();
        this.beatSequence = 0;
        this.pronounResolver.reset();

        if (sentenceBoundary.location_entity_id) {
          this.currentLocationId = sentenceBoundary.location_entity_id;
        }
      }

      // Get entities within this sentence
      const sentenceEntities = tokenResult.entities.filter(
        e => e.start >= offset + sentence.start && e.end <= offset + sentence.end
      );

      // Pass 3: Clause splitting
      const clauses = splitClauses(
        sentence.text, offset + sentence.start, sentenceEntities
      );

      // Process each clause into a beat IR
      for (const clause of clauses) {
        const ir = this.processClause(
          clause,
          sentenceEntities,
          sentenceBoundary,
        );
        if (ir) {
          records.push(ir);
        }
      }
    }

    const endTime = performance.now();

    return {
      records,
      scene_boundaries: sceneBoundaries,
      processing_time_ms: Math.round(endTime - startTime),
    };
  }

  /**
   * Process a single clause into a TaggedProseIR record.
   */
  private processClause(
    clause: Clause,
    sentenceEntities: TokenizedEntity[],
    boundary: SceneBoundary | undefined,
  ): TaggedProseIR | null {
    // Skip very short clauses (likely fragments)
    if (clause.text.trim().length < 3) return null;

    // Determine subject entity
    let subject = clause.subject;

    // If no subject found, try pronoun resolution
    if (!subject) {
      const pronounResolutions = this.pronounResolver.resolvePronouns(
        clause.text, clause.start, sentenceEntities
      );
      if (pronounResolutions.length > 0 && pronounResolutions[0].resolved_entity) {
        subject = pronounResolutions[0].resolved_entity;
        // Adjust confidence based on pronoun resolution confidence
      }
    }

    // If still no subject, skip (can't create a beat without a subject)
    if (!subject && !clause.is_dialogue) return null;

    // Register subject for pronoun resolution tracking
    if (subject) {
      this.pronounResolver.registerSubject(subject);
    }

    // Find verb in the clause
    const verbResult = findVerbInClause(clause.text);
    let beatType = verbResult?.type;
    let canonicalVerb = verbResult?.verb;
    let verbOriginal = verbResult?.original || '';
    let confidence = subject?.confidence ?? 0.5;

    // Handle dialogue clauses
    if (clause.is_dialogue) {
      beatType = 'dialogue';
      canonicalVerb = 'SAY';
      confidence = 0.8;
    }

    // Apply contextual fallbacks if no verb found
    if (!canonicalVerb || !beatType) {
      const objectEntity = findObjectEntity(clause, sentenceEntities);
      const fallback = applyFallback(
        clause.text,
        clause.is_dialogue,
        subject ?? null,
        objectEntity,
      );
      beatType = fallback.type;
      canonicalVerb = fallback.verb;
      confidence = Math.min(confidence, fallback.confidence);
    }

    // Check for attempted action
    const attempted = isAttempted(clause.text);

    // Find object entity
    const objectEntity = findObjectEntity(clause, sentenceEntities);

    // Build the IR record
    this.beatSequence++;
    const beatId = makeBeatId(this.currentSceneId, this.beatSequence);

    const ir: TaggedProseIR = {
      beat_id: beatId,
      scene_id: this.currentSceneId,
      sequence: this.beatSequence,
      type: beatType as BeatType,
      prose_span: {
        start: clause.start,
        end: clause.end,
      },
      item: {
        entity_id: subject?.entity_id ?? null,
        name: subject?.canonical_name ?? extractSubjectName(clause.text),
        confidence: subject?.confidence ?? 0.3,
      },
      verb_hint: canonicalVerb,
      verb_original: verbOriginal,
      object: objectEntity ? {
        entity_id: objectEntity.entity_id,
        entity_name: objectEntity.canonical_name,
        text: objectEntity.matched_text,
        start: objectEntity.start,
        end: objectEntity.end,
        confidence: objectEntity.confidence,
      } : null,
      attempted,
      scene_boundary_reason: boundary?.reason,
      raw_text: clause.text,
    };

    return ir;
  }
}

// ============================================================
// HELPERS
// ============================================================

interface Sentence {
  text: string;
  start: number;
  end: number;
}

function splitIntoSentences(text: string): Sentence[] {
  const sentences: Sentence[] = [];
  // Split on sentence-ending punctuation followed by space or newline
  const regex = /[^.!?\n]+[.!?]*(?:\s+|$)/g;
  let match: RegExpExecArray | null;

  while ((match = regex.exec(text)) !== null) {
    sentences.push({
      text: match[0],
      start: match.index,
      end: match.index + match[0].length,
    });
  }

  // Handle text that doesn't end with punctuation
  if (sentences.length === 0 && text.trim()) {
    sentences.push({ text, start: 0, end: text.length });
  }

  return sentences;
}

/**
 * Simple verb extraction from clause text.
 * Extracts the main verb and maps to controlled vocabulary.
 */
function findVerbInClause(text: string): { verb: string; type: string; original: string } | null {
  // Extract words and find verb candidates
  const words = text.split(/\s+/);

  for (const word of words) {
    // Strip punctuation
    const clean = word.replace(/[^a-zA-Z'-]/g, '').toLowerCase();
    if (!clean || clean.length < 2) continue;

    // Try mapping to controlled vocabulary
    const result = lookupVerbWithType(clean);
    if (result) {
      return {
        verb: result.verb,
        type: result.type,
        original: clean,
      };
    }
  }

  return null;
}

/**
 * Find an object entity in the clause (entity that isn't the subject).
 */
function findObjectEntity(
  clause: Clause,
  entities: TokenizedEntity[],
): TokenizedEntity | null {
  const clauseEntities = entities.filter(
    e => e.start >= clause.start && e.end <= clause.end
  );

  // Object is any entity that isn't the subject
  for (const entity of clauseEntities) {
    if (clause.subject && entity.entity_id === clause.subject.entity_id) continue;
    return entity;
  }

  return null;
}

/**
 * Extract a subject name from clause text when no entity matched.
 */
function extractSubjectName(text: string): string {
  // Find the first capitalized word
  const match = text.match(/\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b/);
  if (match) return match[1];

  // Fallback: first word
  const firstWord = text.trim().split(/\s+/)[0];
  return firstWord || 'Unknown';
}

let _sceneCounter = 0;
function generateSceneId(): string {
  _sceneCounter++;
  return `sc${String(_sceneCounter).padStart(3, '0')}`;
}

// Re-export sub-modules
export { buildEntityMatcher, type EntityEntry, type TokenizedEntity } from './tokenizer.js';
export { PronounResolver } from './pronoun-resolver.js';
export { detectSceneBoundaries } from './scene-detector.js';
export { splitClauses } from './clause-splitter.js';
