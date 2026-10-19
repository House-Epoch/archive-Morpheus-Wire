/**
 * Alias Detector — Programmatic Alias Linking
 * ==============================================
 * Detects when two roster entries likely refer to the same entity.
 * Uses multiple signals:
 *   1. Shared name components ("Bruce Wayne" / "Wayne" / "Master Wayne")
 *   2. Graph neighbor overlap (same connections = likely same entity)
 *   3. Never co-present in same sentence (they alternate = alias)
 *   4. Complementary temporal patterns (one fades as other appears)
 *
 * Zero API cost. Pure computation.
 *
 * Output: alias groups + confidence scores.
 * High-confidence aliases get auto-linked.
 * Low-confidence ones get flagged for LLM audit.
 */

import { findOccurrences } from '../extraction/context-grabber.js';
import type { ScoredEntity } from './type-scorer.js';

// ─── Types ─────────────────────────────────────────────────

export interface AliasGroup {
  canonical: string;          // primary name (longest, most frequent)
  aliases: string[];          // other names that refer to same entity
  confidence: number;         // 0-1
  signals: AliasSignal[];     // evidence for the link
}

export interface AliasSignal {
  type: 'name-component' | 'graph-neighbor' | 'never-copresent' | 'temporal-complement' | 'fragment';
  strength: number;  // 0-1
  detail: string;
}

export interface AliasDetectorResult {
  confirmed: AliasGroup[];   // high confidence — auto-link
  candidates: AliasGroup[];  // lower confidence — send to LLM audit
}

// ─── Name Component Analysis ──────────────────────────────

/**
 * Extract meaningful name components (skip short words, articles, conjunctions).
 */
function nameComponents(name: string): string[] {
  return name
    .toLowerCase()
    .split(/\s+/)
    .filter(w => w.length >= 3)
    .filter(w => !['the', 'and', 'for', 'but', 'not'].includes(w));
}

/**
 * Check if one name is a fragment/subset of another.
 * "Bruce" is a fragment of "Bruce Wayne".
 * "Wayne" is a fragment of "Bruce Wayne".
 */
function isFragmentOf(shorter: string, longer: string): boolean {
  if (shorter.length >= longer.length) return false;
  const sLower = shorter.toLowerCase();
  const lLower = longer.toLowerCase();
  if (lLower.includes(sLower)) return true;

  // Component-level: all components of shorter appear in longer
  const sc = nameComponents(shorter);
  const lc = nameComponents(longer);
  return sc.length > 0 && sc.every(c => lc.includes(c));
}

/**
 * Find shared name components between two names.
 * "Captain Lyron" and "Lyron Alsire" share "lyron".
 */
function sharedComponents(a: string, b: string): string[] {
  const ac = nameComponents(a);
  const bc = nameComponents(b);
  return ac.filter(c => bc.includes(c));
}

// ─── Graph Neighbor Overlap ───────────────────────────────

/**
 * Compute Jaccard similarity of two entities' graph neighborhoods.
 * If A and B connect to the same entities, they might be aliases.
 */
function neighborOverlap(
  nameA: string,
  nameB: string,
  graphEdges: Map<string, Set<string>>
): number {
  const neighborsA = graphEdges.get(nameA) ?? new Set<string>();
  const neighborsB = graphEdges.get(nameB) ?? new Set<string>();

  // Remove each other from neighbor sets (they might be connected to each other)
  const aClean = new Set([...neighborsA].filter(n => n !== nameB));
  const bClean = new Set([...neighborsB].filter(n => n !== nameA));

  if (aClean.size === 0 && bClean.size === 0) return 0;

  let intersection = 0;
  for (const n of aClean) {
    if (bClean.has(n)) intersection++;
  }

  const union = aClean.size + bClean.size - intersection;
  return union === 0 ? 0 : intersection / union;
}

// ─── Co-Presence Analysis ─────────────────────────────────

/**
 * Check if two entities ever appear in the same sentence.
 * Aliases typically DON'T co-occur in the same sentence —
 * you say "Bruce walked in" OR "Batman walked in", rarely both.
 *
 * Returns the ratio of sentences where they co-occur.
 * Low ratio = possible alias. High ratio = probably different entities.
 */
function sentenceCopresenceRatio(
  nameA: string,
  nameB: string,
  text: string
): number {
  const offsetsA = new Set(findOccurrences(text, nameA));
  const offsetsB = new Set(findOccurrences(text, nameB));

  if (offsetsA.size === 0 || offsetsB.size === 0) return 0;

  // Find sentence boundaries (rough: split on . ! ? followed by space+capital)
  const sentenceBoundaries: number[] = [0];
  const sentencePattern = /[.!?]\s+[A-Z]/g;
  let match: RegExpExecArray | null;
  while ((match = sentencePattern.exec(text)) !== null) {
    sentenceBoundaries.push(match.index + 2); // after the punctuation + space
  }
  sentenceBoundaries.push(text.length);

  // Count sentences where both appear
  let bothPresent = 0;
  let eitherPresent = 0;

  for (let i = 0; i < sentenceBoundaries.length - 1; i++) {
    const start = sentenceBoundaries[i];
    const end = sentenceBoundaries[i + 1];

    let aInSentence = false;
    let bInSentence = false;

    for (const offset of offsetsA) {
      if (offset >= start && offset < end) { aInSentence = true; break; }
    }
    for (const offset of offsetsB) {
      if (offset >= start && offset < end) { bInSentence = true; break; }
    }

    if (aInSentence || bInSentence) {
      eitherPresent++;
      if (aInSentence && bInSentence) bothPresent++;
    }
  }

  return eitherPresent === 0 ? 0 : bothPresent / eitherPresent;
}

// ─── Main Alias Detection ─────────────────────────────────

/**
 * Detect alias groups among scored entities.
 *
 * @param entities - Scored entities from type-scorer (characters/uncertain only)
 * @param scriptText - The corrected script text
 * @param graphEdges - Graph adjacency (optional)
 * @param blocklist - Pairs that must NOT be merged (from wash verification)
 * @param confirmThreshold - Confidence above this = auto-confirmed (default 0.7)
 */
export function detectAliases(
  entities: ScoredEntity[],
  scriptText: string,
  graphEdges?: Map<string, Set<string>>,
  blocklist: Array<{ termA: string; termB: string }> = [],
  confirmThreshold = 0.7
): AliasDetectorResult {
  const confirmed: AliasGroup[] = [];
  const candidates: AliasGroup[] = [];
  const merged = new Set<string>(); // track entities already grouped

  // Build block set for fast lookup
  const blockSet = new Set<string>();
  for (const b of blocklist) {
    blockSet.add(`${b.termA.toLowerCase()}|||${b.termB.toLowerCase()}`);
    blockSet.add(`${b.termB.toLowerCase()}|||${b.termA.toLowerCase()}`);
  }

  function isBlocked(a: string, b: string): boolean {
    return blockSet.has(`${a.toLowerCase()}|||${b.toLowerCase()}`);
  }

  // Sort by mention count descending (canonical = most mentioned)
  const sorted = [...entities].sort((a, b) => b.mentionCount - a.mentionCount);

  for (let i = 0; i < sorted.length; i++) {
    const a = sorted[i];
    if (merged.has(a.name)) continue;

    const group: { name: string; signals: AliasSignal[] }[] = [];

    for (let j = i + 1; j < sorted.length; j++) {
      const b = sorted[j];
      if (merged.has(b.name)) continue;
      if (isBlocked(a.name, b.name)) continue;

      const signals: AliasSignal[] = [];

      // ── Signal 1: Fragment match ──
      if (isFragmentOf(b.name, a.name)) {
        signals.push({
          type: 'fragment',
          strength: 0.6,
          detail: `"${b.name}" is a fragment of "${a.name}"`,
        });
      }

      // ── Signal 2: Shared name components ──
      const shared = sharedComponents(a.name, b.name);
      if (shared.length > 0 && !isFragmentOf(b.name, a.name)) {
        const shorterComps = Math.min(
          nameComponents(a.name).length,
          nameComponents(b.name).length
        );
        const shareRatio = shared.length / Math.max(1, shorterComps);
        if (shareRatio >= 0.5) {
          signals.push({
            type: 'name-component',
            strength: shareRatio * 0.7,
            detail: `Shared components: ${shared.join(', ')}`,
          });
        }
      }

      // ── Signal 3: Graph neighbor overlap ──
      if (graphEdges) {
        const overlap = neighborOverlap(a.name, b.name, graphEdges);
        if (overlap >= 0.3) {
          signals.push({
            type: 'graph-neighbor',
            strength: overlap,
            detail: `${(overlap * 100).toFixed(0)}% neighbor overlap`,
          });
        }
      }

      // ── Signal 4: Never co-present in same sentence ──
      if (signals.length > 0) {
        // Only check this for pairs that already have some signal
        const copresence = sentenceCopresenceRatio(a.name, b.name, scriptText);
        if (copresence < 0.05 && a.mentionCount >= 5 && b.mentionCount >= 5) {
          signals.push({
            type: 'never-copresent',
            strength: 0.4,
            detail: `Co-present in only ${(copresence * 100).toFixed(1)}% of sentences`,
          });
        }
      }

      // If we have signals, add to group
      if (signals.length > 0) {
        group.push({ name: b.name, signals });
      }
    }

    if (group.length > 0) {
      // Compute overall confidence for this alias group
      for (const member of group) {
        const maxSignal = Math.max(...member.signals.map(s => s.strength));
        const avgSignal = member.signals.reduce((sum, s) => sum + s.strength, 0) / member.signals.length;
        const multiSignalBonus = member.signals.length >= 2 ? 0.15 : 0;
        const confidence = Math.min(1.0, (maxSignal * 0.6 + avgSignal * 0.4) + multiSignalBonus);

        const aliasGroup: AliasGroup = {
          canonical: a.name,
          aliases: [member.name],
          confidence,
          signals: member.signals,
        };

        if (confidence >= confirmThreshold) {
          confirmed.push(aliasGroup);
          merged.add(member.name);
        } else if (confidence >= 0.3) {
          candidates.push(aliasGroup);
        }
      }
    }
  }

  // Consolidate: merge alias groups that share a canonical
  const consolidatedConfirmed = consolidateGroups(confirmed);
  const consolidatedCandidates = consolidateGroups(candidates);

  return {
    confirmed: consolidatedConfirmed,
    candidates: consolidatedCandidates,
  };
}

/**
 * Merge alias groups that share the same canonical name.
 */
function consolidateGroups(groups: AliasGroup[]): AliasGroup[] {
  const byCanonical = new Map<string, AliasGroup>();

  for (const group of groups) {
    if (byCanonical.has(group.canonical)) {
      const existing = byCanonical.get(group.canonical)!;
      existing.aliases.push(...group.aliases);
      existing.signals.push(...group.signals);
      existing.confidence = Math.max(existing.confidence, group.confidence);
    } else {
      byCanonical.set(group.canonical, { ...group, aliases: [...group.aliases] });
    }
  }

  return [...byCanonical.values()];
}
