/**
 * Behavior Graph — Typed edge builder from linter behavioral signals
 *
 * Converts BehaviorHints + ProperNounEntry data into typed graph edges:
 *   - 'possession' : character → prop   (Name's sword)
 *   - 'contains'   : location → character  (INT. LOCATION — character present)
 *   - 'action'     : character → character  (co-occurrence in action sentences)
 *
 * Pure TypeScript — no LLM calls. All evidence from regex context windows.
 */

import type { BehaviorHints, BehaviorEdge } from '../types.js';
import type { PipelineLogger } from '../../lib/pipeline-logger.js';

// Re-export for convenience
export type { BehaviorEdge } from '../types.js';

// ─── Internal helpers ──────────────────────────────────────────────────────────

/** Escape special regex chars in a name. */
function esc(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** Collect up to `max` text snippets matching a pattern in the full script. */
function collectEvidence(text: string, pattern: RegExp, max = 3): string[] {
  const snippets: string[] = [];
  let m: RegExpExecArray | null;
  const re = new RegExp(pattern.source, pattern.flags.includes('g') ? pattern.flags : pattern.flags + 'g');
  while ((m = re.exec(text)) !== null && snippets.length < max) {
    const start = Math.max(0, m.index - 20);
    const end = Math.min(text.length, m.index + m[0].length + 20);
    snippets.push(`...${text.slice(start, end).trim()}...`);
  }
  return snippets;
}

// ─── Edge builders ────────────────────────────────────────────────────────────

/**
 * Build 'possession' edges: character → prop.
 * Evidence pattern: "Name's <thing>"
 */
function buildPossessionEdges(
  text: string,
  names: string[],
  behaviorHints: Map<string, BehaviorHints>,
): BehaviorEdge[] {
  const edges: BehaviorEdge[] = [];

  for (const name of names) {
    const hints = behaviorHints.get(name);
    if (!hints || hints.possessiveLinks === 0) continue;

    // Find "Name's <word>" and extract the prop name
    const possRe = new RegExp(`${esc(name)}'s\\s+(\\w+(?:\\s+\\w+)?)`, 'gi');
    const propCounts = new Map<string, number>();
    const propEvidence = new Map<string, string[]>();

    let m: RegExpExecArray | null;
    while ((m = possRe.exec(text)) !== null) {
      const prop = m[1].trim();
      if (prop.length < 2) continue;
      propCounts.set(prop, (propCounts.get(prop) ?? 0) + 1);
      if (!propEvidence.has(prop)) propEvidence.set(prop, []);
      const ev = propEvidence.get(prop)!;
      if (ev.length < 3) {
        const s = Math.max(0, m.index - 10);
        const e = Math.min(text.length, m.index + m[0].length + 10);
        ev.push(`...${text.slice(s, e).trim()}...`);
      }
    }

    for (const [prop, weight] of propCounts) {
      edges.push({
        source: name,
        target: prop,
        edgeType: 'possession',
        weight,
        evidence: propEvidence.get(prop) ?? [],
      });
    }
  }

  return edges;
}

/**
 * Build 'contains' edges: location → character.
 * Evidence: character name appears in an INT./EXT. slug line that also has a
 * known location name, OR the character has headerPresence > 0 and the
 * location has headerPresence > 0, and they share a slug line.
 */
function buildContainsEdges(
  text: string,
  names: string[],
  behaviorHints: Map<string, BehaviorHints>,
): BehaviorEdge[] {
  const edges: BehaviorEdge[] = [];

  // Collect all slug lines
  const slugRe = /^(?:INT\.|EXT\.|INT\/EXT\.)\s+(.+?)(?:\s*[-—]\s*.+)?$/gim;
  interface SlugLine { location: string; raw: string; offset: number }
  const slugLines: SlugLine[] = [];

  let m: RegExpExecArray | null;
  while ((m = slugRe.exec(text)) !== null) {
    slugLines.push({ location: m[1].trim(), raw: m[0], offset: m.index });
  }

  if (slugLines.length === 0) return edges;

  // For each character with headerPresence, find which slug lines mention them
  const charNames = names.filter((n) => {
    const h = behaviorHints.get(n);
    return h && h.headerPresence > 0;
  });

  const locNames = names.filter((n) => {
    const h = behaviorHints.get(n);
    return h && h.headerPresence > 0 && (h.dialogueCount === 0);
  });

  // For each slug line, check if a known location name matches and a known char name appears nearby
  for (const slug of slugLines) {
    // Find which location name this slug is for
    const matchedLoc = locNames.find((ln) =>
      slug.location.toLowerCase().includes(ln.toLowerCase())
    );
    if (!matchedLoc) continue;

    // Look in the scene body (next 500 chars) for character names
    const sceneBody = text.slice(slug.offset + slug.raw.length, slug.offset + slug.raw.length + 500);

    for (const charName of charNames) {
      if (charName === matchedLoc) continue;
      if (!new RegExp(`\\b${esc(charName)}\\b`, 'i').test(sceneBody)) continue;

      const evidence = collectEvidence(
        sceneBody,
        new RegExp(`\\b${esc(charName)}\\b`, 'i'),
        2,
      );

      edges.push({
        source: matchedLoc,
        target: charName,
        edgeType: 'contains',
        weight: 1,
        evidence: [`${slug.raw.trim()} → ...${evidence.join(', ')}...`],
      });
    }
  }

  // Deduplicate by source+target (sum weights)
  const edgeMap = new Map<string, BehaviorEdge>();
  for (const edge of edges) {
    const key = `${edge.source}|||${edge.target}`;
    if (edgeMap.has(key)) {
      edgeMap.get(key)!.weight += 1;
    } else {
      edgeMap.set(key, { ...edge });
    }
  }

  return Array.from(edgeMap.values());
}

/**
 * Build 'action' edges: character → character.
 * Evidence: two known character names co-occur in the same action sentence
 * (sentence ending with period/newline, containing at least one action verb).
 */
function buildActionEdges(
  text: string,
  names: string[],
  behaviorHints: Map<string, BehaviorHints>,
): BehaviorEdge[] {
  const edges: BehaviorEdge[] = [];

  // Only characters (those with actionSubject or dialogueCount signals)
  const charNames = names.filter((n) => {
    const h = behaviorHints.get(n);
    return h && (h.actionSubject > 0 || h.dialogueCount > 0);
  });

  if (charNames.length < 2) return edges;

  // Split into sentences (rough — split on sentence-ending punctuation or double-newline)
  const sentences = text.split(/(?:[.!?]\s+|\n{2,})/);

  const actionVerbRe = /\b(?:grabbed|pulled|turned|looked|ran|walked|struck|fought|spoke|told|asked|pushed|threw|caught|stepped|crossed|approached|followed|led|chased)\b/i;

  const pairCounts = new Map<string, number>();
  const pairEvidence = new Map<string, string[]>();

  for (const sentence of sentences) {
    if (!actionVerbRe.test(sentence)) continue;

    const present = charNames.filter((n) =>
      new RegExp(`\\b${esc(n)}\\b`, 'i').test(sentence)
    );

    for (let i = 0; i < present.length; i++) {
      for (let j = i + 1; j < present.length; j++) {
        const key = [present[i], present[j]].sort().join('|||');
        pairCounts.set(key, (pairCounts.get(key) ?? 0) + 1);
        if (!pairEvidence.has(key)) pairEvidence.set(key, []);
        const ev = pairEvidence.get(key)!;
        if (ev.length < 3) ev.push(`...${sentence.trim().slice(0, 80)}...`);
      }
    }
  }

  for (const [key, weight] of pairCounts) {
    const [a, b] = key.split('|||');
    edges.push({
      source: a,
      target: b,
      edgeType: 'action',
      weight,
      evidence: pairEvidence.get(key) ?? [],
    });
  }

  return edges;
}

// ─── Public API ────────────────────────────────────────────────────────────────

/**
 * Build typed behavior edges from linter behavioral hints.
 *
 * @param properNouns  Map of canonical noun name → entry (from VocabularyProfile)
 * @param behaviorHints  Map of canonical name → BehaviorHints (from VocabularyProfile)
 * @param text  Full script text (for evidence extraction)
 * @param logger  Optional pipeline logger
 */
export function buildBehaviorEdges(
  properNouns: Map<string, { canonical: string; count: number }>,
  behaviorHints: Map<string, BehaviorHints>,
  text: string,
  logger?: PipelineLogger,
): BehaviorEdge[] {
  // Collect all canonical names that have any behavior signal
  const names: string[] = [];
  for (const [, entry] of properNouns) {
    if (behaviorHints.has(entry.canonical)) {
      names.push(entry.canonical);
    }
  }

  let possessionEdges: BehaviorEdge[] = [];
  let containsEdges: BehaviorEdge[] = [];
  let actionEdges: BehaviorEdge[] = [];

  try {
    possessionEdges = buildPossessionEdges(text, names, behaviorHints);
    logger?.debug('behavior-graph', 'possession edges built', { count: possessionEdges.length });
  } catch (err) {
    logger?.error('behavior-graph', 'buildPossessionEdges failed', err instanceof Error ? err : undefined);
  }

  try {
    containsEdges = buildContainsEdges(text, names, behaviorHints);
    logger?.debug('behavior-graph', 'contains edges built', { count: containsEdges.length });
  } catch (err) {
    logger?.error('behavior-graph', 'buildContainsEdges failed', err instanceof Error ? err : undefined);
  }

  try {
    actionEdges = buildActionEdges(text, names, behaviorHints);
    logger?.debug('behavior-graph', 'action edges built', { count: actionEdges.length });
  } catch (err) {
    logger?.error('behavior-graph', 'buildActionEdges failed', err instanceof Error ? err : undefined);
  }

  const edges: BehaviorEdge[] = [...possessionEdges, ...containsEdges, ...actionEdges];
  logger?.debug('behavior-graph', 'buildBehaviorEdges complete', { total: edges.length });
  return edges;
}
