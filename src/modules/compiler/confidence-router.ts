/**
 * COMPILER — CONFIDENCE ROUTER
 *
 * Routes compiled beats through confidence tiers:
 *
 * TIER 1 — HIGH (>0.7): Compile normally, emit beat line, show visual feedback
 * TIER 2 — LOW (>0.5): Surface to user "Is this correct?", PENDING state
 * TIER 3 — UNKNOWN (<0.5): Skip, queue in pendingIRRecords for review
 *
 * Never guess — better to skip than to pollute the graph.
 */

import type { CompiledBeat } from './mapper.js';
import type { TaggedProseIR, ConfidenceTier } from '../../types/v2/ir.js';
import { getConfidenceTier } from '../../types/v2/ir.js';

// ============================================================
// TYPES
// ============================================================

export interface RoutingResult {
  /** Beats ready for immediate insertion into the database */
  committed: CommittedBeat[];
  /** Beats that need user confirmation before committing */
  pending: PendingBeat[];
  /** IR records that were too low confidence to compile */
  queued: QueuedIR[];
}

export interface CommittedBeat {
  beat: CompiledBeat;
  tier: 'high';
  is_confirmed: boolean;
}

export interface PendingBeat {
  beat: CompiledBeat;
  tier: 'low';
  /** Suggested entity match for user confirmation */
  suggestion_message: string;
}

export interface QueuedIR {
  ir: TaggedProseIR;
  tier: 'unknown';
  /** Hash of the prose text for staleness detection */
  prose_hash: string;
}

// ============================================================
// ROUTER
// ============================================================

/**
 * Route compiled beats through confidence tiers.
 *
 * @param beats - Compiled beats from mapper
 * @param originalIRs - Original IR records (for queuing low-confidence)
 */
export function routeByConfidence(
  beats: CompiledBeat[],
  originalIRs: TaggedProseIR[],
): RoutingResult {
  const committed: CommittedBeat[] = [];
  const pending: PendingBeat[] = [];
  const queued: QueuedIR[] = [];

  // Build IR lookup by beat_id for fast access
  const irByBeatId = new Map<string, TaggedProseIR>();
  for (const ir of originalIRs) {
    irByBeatId.set(ir.beat_id, ir);
  }

  for (const beat of beats) {
    const tier = getConfidenceTier(beat.confidence);

    switch (tier) {
      case 'high':
        committed.push({
          beat,
          tier: 'high',
          is_confirmed: true,
        });
        break;

      case 'low':
        pending.push({
          beat,
          tier: 'low',
          suggestion_message: buildSuggestionMessage(beat),
        });
        break;

      case 'unknown': {
        const ir = irByBeatId.get(beat.beat_id);
        if (ir) {
          queued.push({
            ir,
            tier: 'unknown',
            prose_hash: hashProse(ir.raw_text),
          });
        }
        break;
      }
    }
  }

  // Also route any original IRs that didn't produce compiled beats
  // (e.g., those rejected by the lexer/parser)
  const compiledBeatIds = new Set(beats.map(b => b.beat_id));
  for (const ir of originalIRs) {
    if (!compiledBeatIds.has(ir.beat_id)) {
      const tier = getConfidenceTier(ir.item.confidence);
      if (tier === 'unknown') {
        queued.push({
          ir,
          tier: 'unknown',
          prose_hash: hashProse(ir.raw_text),
        });
      }
    }
  }

  return { committed, pending, queued };
}

/**
 * Build a human-readable suggestion message for user confirmation.
 */
function buildSuggestionMessage(beat: CompiledBeat): string {
  const parts: string[] = [];

  if (!beat.item_entity_id) {
    parts.push(`Is "${beat.item_text}" a known entity?`);
  } else {
    parts.push(`"${beat.item_text}" → ${beat.verb_canonical}`);
  }

  if (beat.object_text && !beat.object_entity_id) {
    parts.push(`Object "${beat.object_text}" — is this a known entity?`);
  }

  return parts.join(' | ');
}

/**
 * Simple hash of prose text for staleness detection.
 * When the prose changes, the hash changes, and the pending record is invalidated.
 */
export function hashProse(text: string): string {
  // Simple FNV-1a 32-bit hash — fast and sufficient for change detection
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16).padStart(8, '0');
}
