/**
 * Reference Resolver — LLM-Enhanced Pronoun→Entity Resolution
 * ==============================================================
 * Improves the heuristic pronoun resolution in dialogue-parser.ts
 * by using the local Qwen 0.5B model for ambiguous cases.
 *
 * When multiple entity candidates are near a pronoun, the existing
 * heuristic picks the closest match. This resolver handles cases
 * where proximity alone is insufficient (e.g., "he" with two male
 * characters nearby).
 *
 * Input: Pronoun positions + surrounding context + candidate entities
 * Output: Resolved pronoun→entity mappings in reference_chains table
 *
 * Only processes AMBIGUOUS cases — clear single-candidate resolutions
 * are handled by the heuristic and don't need LLM confirmation.
 *
 * Cost: $0.00 (local model)
 */

import type Database from 'better-sqlite3';
import { localChat, isModelReady } from '../inference/local-llm.js';
import { warmUp } from '../inference/model-manager.js';
import { insertReferenceChain } from '../context/db.js';
import { findOccurrences } from '../extraction/context-grabber.js';

// ─── Types ─────────────────────────────────────────────────

export interface PronounInstance {
  pronoun: string;
  offset: number;
  /** Surrounding context (~200 chars before and after) */
  context: string;
  /** Candidate entities that could be the referent */
  candidates: string[];
}

export interface ReferenceResolveResult {
  pronounsProcessed: number;
  pronounsResolved: number;
  pronounsAmbiguous: number;
  totalDurationMs: number;
  errors: Array<{ pronoun: string; offset: number; error: string }>;
}

export interface ReferenceResolveOptions {
  /** Model cache directory */
  cacheDir?: string;
  /** Max pronouns to resolve (default 200) */
  maxPronouns?: number;
  /** Context window size in chars (default 200) */
  contextWindow?: number;
}

// ─── Pronoun Patterns ─────────────────────────────────────

const PRONOUNS = /\b(he|she|they|him|her|them|his|their|hers|theirs)\b/gi;

// ─── Pronoun Finder ───────────────────────────────────────

/**
 * Find pronoun instances in text that have multiple nearby entity candidates.
 * Only returns AMBIGUOUS cases (2+ candidates within window).
 */
export function findAmbiguousPronouns(
  text: string,
  entityNames: string[],
  contextWindow = 200
): PronounInstance[] {
  const instances: PronounInstance[] = [];
  let match: RegExpExecArray | null;

  // Build entity offset index for fast lookup
  const entityOffsets = new Map<string, number[]>();
  for (const name of entityNames) {
    const offsets = findOccurrences(text, name);
    if (offsets.length > 0) {
      entityOffsets.set(name, offsets);
    }
  }

  // Reset regex state
  PRONOUNS.lastIndex = 0;

  while ((match = PRONOUNS.exec(text)) !== null) {
    const pronoun = match[0].toLowerCase();
    const offset = match.index;

    // Find entity candidates within the context window BEFORE the pronoun
    const windowStart = Math.max(0, offset - contextWindow);
    const candidates: string[] = [];

    for (const [name, offsets] of entityOffsets) {
      // Find the closest occurrence of this entity before the pronoun
      for (const entityOffset of offsets) {
        if (entityOffset >= windowStart && entityOffset < offset) {
          candidates.push(name);
          break; // One match per entity is enough
        }
      }
    }

    // Only keep AMBIGUOUS cases (2+ candidates)
    if (candidates.length >= 2) {
      const contextStart = Math.max(0, offset - contextWindow);
      const contextEnd = Math.min(text.length, offset + pronoun.length + contextWindow);
      const context = text.slice(contextStart, contextEnd);

      instances.push({
        pronoun,
        offset,
        context,
        candidates,
      });
    }
  }

  return instances;
}

// ─── Main Resolver ────────────────────────────────────────

/**
 * Resolve ambiguous pronoun references using the local LLM.
 *
 * @param db - SQLite database with reference_chains table
 * @param scriptText - Source text
 * @param entityNames - All known entity names
 * @param options - Resolution options
 */
export async function resolveReferences(
  db: Database.Database,
  scriptText: string,
  entityNames: string[],
  options: ReferenceResolveOptions = {}
): Promise<ReferenceResolveResult> {
  const {
    cacheDir,
    maxPronouns = 200,
    contextWindow = 200,
  } = options;

  console.log(`\n${'─'.repeat(50)}`);
  console.log('REFERENCE RESOLVER — Pronoun→Entity Resolution');
  console.log(`${'─'.repeat(50)}\n`);

  // Warm up model if needed
  if (!isModelReady()) {
    console.log('  Loading Qwen 0.5B model...');
    await warmUp({ cacheDir });
  }

  // Find ambiguous pronouns
  console.log('  Finding ambiguous pronoun instances...');
  const allInstances = findAmbiguousPronouns(scriptText, entityNames, contextWindow);
  const instances = allInstances.slice(0, maxPronouns);

  console.log(`  Found ${allInstances.length} ambiguous pronouns (processing ${instances.length})`);

  const result: ReferenceResolveResult = {
    pronounsProcessed: 0,
    pronounsResolved: 0,
    pronounsAmbiguous: 0,
    totalDurationMs: 0,
    errors: [],
  };

  for (let i = 0; i < instances.length; i++) {
    const instance = instances[i];

    try {
      const resolved = await resolveSinglePronoun(instance);
      result.pronounsProcessed++;
      result.totalDurationMs += resolved.durationMs;

      if (resolved.entity) {
        // Store in DB
        insertReferenceChain(
          db,
          instance.pronoun,
          resolved.entity,
          instance.offset,
          resolved.confidence,
          instance.context.slice(0, 200)
        );
        result.pronounsResolved++;
      } else {
        result.pronounsAmbiguous++;
      }

      // Progress every 20
      if ((i + 1) % 20 === 0 || i === instances.length - 1) {
        console.log(`  [${i + 1}/${instances.length}] Resolved: ${result.pronounsResolved}, Ambiguous: ${result.pronounsAmbiguous}`);
      }
    } catch (error) {
      const errMsg = error instanceof Error ? error.message : String(error);
      result.errors.push({ pronoun: instance.pronoun, offset: instance.offset, error: errMsg });
    }
  }

  // Summary
  console.log(`\n  Processed: ${result.pronounsProcessed}`);
  console.log(`  Resolved: ${result.pronounsResolved}`);
  console.log(`  Still ambiguous: ${result.pronounsAmbiguous}`);
  console.log(`  Duration: ${(result.totalDurationMs / 1000).toFixed(1)}s`);
  if (result.errors.length > 0) {
    console.log(`  Errors: ${result.errors.length}`);
  }
  console.log(`${'─'.repeat(50)}\n`);

  return result;
}

// ─── Single Pronoun Resolution ────────────────────────────

async function resolveSinglePronoun(
  instance: PronounInstance
): Promise<{ entity: string | null; confidence: number; durationMs: number }> {
  const candidateList = instance.candidates.join(', ');

  const messages = [
    {
      role: 'system' as const,
      content: `You resolve pronoun references. Given context and candidates, identify who "${instance.pronoun}" refers to. Answer with ONLY the character name. If unclear, say "unclear".`,
    },
    {
      role: 'user' as const,
      content: `Context: "${instance.context.slice(0, 300)}"\n\nCandidates: ${candidateList}\n\nWho does "${instance.pronoun}" refer to?`,
    },
  ];

  const start = Date.now();
  const response = await localChat(messages, {
    maxNewTokens: 16,
    temperature: 0.1,
  });
  const durationMs = Date.now() - start;

  const answer = response.content.trim().toLowerCase();

  // Match answer to a candidate
  for (const candidate of instance.candidates) {
    if (answer.includes(candidate.toLowerCase())) {
      return {
        entity: candidate,
        confidence: 0.7, // LLM-resolved = moderate confidence
        durationMs,
      };
    }
  }

  // If answer is "unclear" or doesn't match any candidate
  if (answer === 'unclear' || answer === 'unknown') {
    return { entity: null, confidence: 0, durationMs };
  }

  // Partial match fallback
  for (const candidate of instance.candidates) {
    const words = candidate.toLowerCase().split(' ');
    if (words.some(w => answer.includes(w) && w.length > 2)) {
      return { entity: candidate, confidence: 0.5, durationMs };
    }
  }

  return { entity: null, confidence: 0, durationMs };
}
