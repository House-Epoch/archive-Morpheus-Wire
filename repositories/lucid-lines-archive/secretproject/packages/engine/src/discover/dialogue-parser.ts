/**
 * Dialogue Parser — Who speaks to whom?
 * =======================================
 * Pattern-based extraction of dialogue from ANY prose/screenplay format.
 * Zero API cost. Creates dialogue adjacency edges.
 *
 * Universal quote handling — works with:
 *   - Straight quotes: "text"
 *   - Curly quotes: \u201Ctext\u201D
 *   - Single quotes: 'text' / \u2018text\u2019
 *   - Any mixture
 *
 * Attribution patterns (all pattern-based, not content-specific):
 *   - Post-attribution: "text," Speaker verb
 *   - Pre-attribution:  Speaker verb, "text"
 *   - Pronoun attribution: "text," she said  (resolved via context)
 *   - Screenplay format: CHARACTER: text
 */

import type { DialogueStat, DialogueEdge } from '../graph/types.js';

export interface DialogueLine {
  speaker: string;
  text: string;
  offset: number;
}

// Universal quote character class — matches any style of quotation mark
// This is pattern-based: we match the STRUCTURE of quotes, not specific characters
const Q = `["""\u201C\u201D\u2018\u2019\u0022\u0027]`; // any quote char
const NQ = `[^"""\u201C\u201D\u2018\u2019\u0022\u0027]`; // non-quote char

// Speech verbs — the universal pattern for dialogue attribution
// These are linguistic constants, not content-specific
const SPEECH_VERBS = [
  'said', 'asked', 'replied', 'whispered', 'shouted', 'murmured',
  'muttered', 'exclaimed', 'called', 'yelled', 'cried', 'sighed',
  'laughed', 'snapped', 'demanded', 'insisted', 'suggested', 'offered',
  'warned', 'promised', 'admitted', 'confessed', 'explained', 'announced',
  'declared', 'noted', 'added', 'continued', 'began', 'finished',
  'interrupted', 'groaned', 'screamed', 'hissed', 'growled', 'pleaded',
  'begged', 'confirmed', 'argued', 'responded', 'answered', 'stated',
  'observed', 'remarked', 'repeated', 'urged', 'conceded', 'protested',
].join('|');

/**
 * Extract dialogue lines from script text.
 * Uses multiple pattern layers — each catches different attribution styles.
 */
export function parseDialogue(
  scriptText: string,
  knownCharacters: string[]
): DialogueLine[] {
  const lines: DialogueLine[] = [];

  // ─── Pattern 1: Post-attribution ─────────────────────────────
  // "dialogue text," Speaker verb   OR   "text," verb Speaker
  // e.g. "I can't believe you," Lyra whispered
  const postAttr = new RegExp(
    `${Q}(${NQ}{3,})${Q}[,.]?\\s+(?:(\\w[\\w\\s'./-]*?)\\s+)?(?:${SPEECH_VERBS})(?:\\s+(\\w[\\w\\s'./-]*?))?[,.]?`,
    'gi'
  );

  let match: RegExpExecArray | null;
  while ((match = postAttr.exec(scriptText)) !== null) {
    // Speaker is either before or after the verb
    const speaker = (match[2] ?? match[3] ?? '').trim();
    if (speaker.length > 0 && speaker.length < 40) {
      lines.push({ speaker, text: match[1], offset: match.index });
    }
  }

  // ─── Pattern 2: Pre-attribution ──────────────────────────────
  // Speaker verb, "dialogue text"  OR  Speaker verb: "dialogue text"
  // e.g. Lyron replied, "The council meeting was eventful"
  const preAttr = new RegExp(
    `(\\w[\\w\\s'./-]*?)\\s+(?:${SPEECH_VERBS})[,:]?\\s*${Q}(${NQ}{3,})${Q}`,
    'gi'
  );

  while ((match = preAttr.exec(scriptText)) !== null) {
    const speaker = match[1].trim();
    // Avoid matching overly long "speakers" (which are actually sentence fragments)
    if (speaker.length > 0 && speaker.length < 40 && !speaker.includes('\n')) {
      lines.push({ speaker, text: match[2], offset: match.index });
    }
  }

  // ─── Pattern 3: Screenplay format ────────────────────────────
  // CHARACTER NAME: dialogue text
  // CHARACTER NAME: "dialogue text"
  const screenplay = /^([A-Z][A-Z\s'.\-]+)\s*[:]\s*(.+)/gm;

  while ((match = screenplay.exec(scriptText)) !== null) {
    const speaker = match[1].trim();
    if (speaker.length > 1 && speaker.length < 40) {
      // Strip surrounding quotes from dialogue text if present
      const text = match[2].trim().replace(/^[""\u201C\u201D]+|[""\u201C\u201D]+$/g, '');
      lines.push({ speaker, text, offset: match.index });
    }
  }

  // ─── Normalize + Resolve ─────────────────────────────────────

  // Resolve pronouns to characters using proximity context
  const resolvedLines = lines.map((line) => {
    let speaker = line.speaker;

    // If speaker is a pronoun, try to resolve from nearby context
    const lowerSpeaker = speaker.toLowerCase();
    if (['he', 'she', 'they', 'it', 'her', 'his'].includes(lowerSpeaker)) {
      const resolved = resolvePronoumFromContext(scriptText, line.offset, knownCharacters);
      if (resolved) speaker = resolved;
    }

    // Match to known character (handles partial names, first/last name)
    const matched = matchToKnownCharacter(speaker, knownCharacters);
    return { ...line, speaker: matched ?? speaker };
  });

  // Deduplicate by offset (same dialogue could match multiple patterns)
  const seen = new Set<number>();
  return resolvedLines.filter((line) => {
    const nearby = Array.from(seen).some((o) => Math.abs(o - line.offset) < 10);
    if (nearby) return false;
    seen.add(line.offset);
    return true;
  });
}

/**
 * Resolve a pronoun to a character by looking at nearby text.
 * Finds the nearest known character name before the pronoun in the text.
 * Pattern-based: works on any text, any characters.
 */
function resolvePronoumFromContext(
  scriptText: string,
  offset: number,
  knownCharacters: string[]
): string | null {
  // Look backwards ~500 chars for the nearest known character name
  const lookback = scriptText.slice(Math.max(0, offset - 500), offset);
  let bestMatch: { name: string; pos: number } | null = null;

  for (const char of knownCharacters) {
    const pos = lookback.lastIndexOf(char);
    if (pos >= 0 && (bestMatch === null || pos > bestMatch.pos)) {
      bestMatch = { name: char, pos };
    }
  }

  return bestMatch?.name ?? null;
}

/**
 * Match a speaker name to a known character.
 * Handles partial matches: "Petey" matches "Petey",
 * "Watanabe" matches "Dr. Watanabe", etc.
 */
function matchToKnownCharacter(speaker: string, knownCharacters: string[]): string | null {
  const speakerLower = speaker.toLowerCase().trim();

  // Exact match
  for (const char of knownCharacters) {
    if (char.toLowerCase() === speakerLower) return char;
  }

  // First name match
  for (const char of knownCharacters) {
    const firstName = char.split(' ')[0].toLowerCase();
    if (firstName.length > 2 && firstName === speakerLower) return char;
  }

  // Last name match
  for (const char of knownCharacters) {
    const parts = char.split(' ');
    if (parts.length > 1 && parts[parts.length - 1].toLowerCase() === speakerLower) return char;
  }

  // Contains match
  for (const char of knownCharacters) {
    if (char.toLowerCase().includes(speakerLower) || speakerLower.includes(char.toLowerCase())) {
      return char;
    }
  }

  return null;
}

/**
 * Build dialogue edges: consecutive speakers are talking to each other.
 */
export function buildDialogueEdges(lines: DialogueLine[]): DialogueEdge[] {
  if (lines.length < 2) return [];

  const sorted = [...lines].sort((a, b) => a.offset - b.offset);
  const EXCHANGE_WINDOW = 1000; // chars between consecutive dialogue lines
  const edgeMap = new Map<string, { count: number; sample: string }>();

  for (let i = 0; i < sorted.length - 1; i++) {
    const a = sorted[i];
    const b = sorted[i + 1];

    if (a.speaker === b.speaker) continue;
    if (b.offset - a.offset > EXCHANGE_WINDOW) continue;

    const key = [a.speaker, b.speaker].sort().join('|||');
    const existing = edgeMap.get(key);
    if (existing) {
      existing.count++;
    } else {
      edgeMap.set(key, {
        count: 1,
        sample: `${a.speaker}: "${a.text.slice(0, 60)}..."`,
      });
    }
  }

  return Array.from(edgeMap.entries()).map(([key, data]) => {
    const [speaker, addressee] = key.split('|||');
    return { speaker, addressee, exchangeCount: data.count, sampleContext: data.sample };
  }).sort((a, b) => b.exchangeCount - a.exchangeCount);
}

/**
 * Compute dialogue stats per character.
 */
export function buildDialogueStats(
  lines: DialogueLine[],
  edges: DialogueEdge[]
): DialogueStat[] {
  const stats = new Map<string, { lines: number; words: number; addressees: Set<string> }>();

  for (const line of lines) {
    if (!stats.has(line.speaker)) {
      stats.set(line.speaker, { lines: 0, words: 0, addressees: new Set() });
    }
    const s = stats.get(line.speaker)!;
    s.lines++;
    s.words += line.text.split(/\s+/).length;
  }

  for (const edge of edges) {
    stats.get(edge.speaker)?.addressees.add(edge.addressee);
    stats.get(edge.addressee)?.addressees.add(edge.speaker);
  }

  return Array.from(stats.entries())
    .map(([name, data]) => ({
      entityName: name,
      lineCount: data.lines,
      wordCount: data.words,
      uniqueAddressees: data.addressees.size,
      addresseeList: Array.from(data.addressees).join(', '),
    }))
    .sort((a, b) => b.lineCount - a.lineCount);
}
