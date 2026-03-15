/**
 * Context Grabber — Token-efficient entity evidence extraction
 * =============================================================
 * For each entity name, searches the script text for occurrences
 * and pulls 200-char windows before + after each mention.
 *
 * Zero API cost. Pure programmatic text search.
 *
 * Returns a compact "evidence block" per entity that replaces
 * sending the full 16K+ token script on every Grok enrichment call.
 * Typical output: 500-2K tokens vs 16K+ for full script (~30x reduction).
 */

const GRAB_CHARS = 200; // ~50 tokens (4 chars/token)
const DEFAULT_MAX_WINDOWS = 8;
const DEDUP_DISTANCE = 100; // offsets within this range = overlapping, keep earlier

export interface ContextGrab {
  before: string;
  mention: string;
  after: string;
  offset: number;
}

export interface EntityContext {
  name: string;
  /** All aliases searched (merged names that point to this entity) */
  aliases: string[];
  /** Total raw mention count found before dedup/cap */
  mentionCount: number;
  /** Selected context windows around mentions */
  grabs: ContextGrab[];
  /** Assembled evidence block for LLM consumption */
  evidenceBlock: string;
  /** Estimated token count of the evidence block (length / 4) */
  estimatedTokens: number;
}

/** Find all case-insensitive occurrences of a term in text. Returns character offsets. */
function findOccurrences(text: string, term: string): number[] {
  const offsets: number[] = [];
  if (!term) return offsets;
  const lowerText = text.toLowerCase();
  const lowerTerm = term.toLowerCase();
  let pos = 0;
  while (pos < lowerText.length) {
    const idx = lowerText.indexOf(lowerTerm, pos);
    if (idx === -1) break;
    offsets.push(idx);
    pos = idx + 1;
  }
  return offsets;
}

/** Extract a 200-char context window around a character offset. */
function extractWindow(text: string, offset: number, mentionLength: number): ContextGrab {
  const beforeStart = Math.max(0, offset - GRAB_CHARS);
  const afterEnd = Math.min(text.length, offset + mentionLength + GRAB_CHARS);
  return {
    before: text.slice(beforeStart, offset),
    mention: text.slice(offset, offset + mentionLength),
    after: text.slice(offset + mentionLength, afterEnd),
    offset,
  };
}

/** Deduplicate grabs where two offsets are within DEDUP_DISTANCE chars — keep the earlier one. */
function deduplicateGrabs(grabs: ContextGrab[]): ContextGrab[] {
  if (grabs.length <= 1) return grabs;
  const unique: ContextGrab[] = [grabs[0]];
  for (let i = 1; i < grabs.length; i++) {
    const prev = unique[unique.length - 1];
    if (grabs[i].offset - prev.offset > DEDUP_DISTANCE) {
      unique.push(grabs[i]);
    }
    // else: within 100 chars of previous — skip (keep earlier)
  }
  return unique;
}

/** Build numbered evidence block for LLM consumption. */
function buildEvidenceBlock(name: string, grabs: ContextGrab[]): string {
  if (grabs.length === 0) return `No mentions of "${name}" found in the script.`;
  const snippets = grabs.map(
    (g, i) => `[${i + 1}] ...${g.before.trim()} **${g.mention}** ${g.after.trim()}...`,
  );
  return `EVIDENCE FOR "${name}" (${grabs.length} excerpts):\n${snippets.join('\n\n')}`;
}

/**
 * Grab context for a single entity from script text.
 * Searches for entity name and all aliases, extracts 200-char windows,
 * deduplicates overlapping mentions, caps at maxWindows (evenly spaced).
 */
export function grabEntityContext(
  scriptText: string,
  entityName: string,
  aliases: string[] = [],
  maxWindows: number = DEFAULT_MAX_WINDOWS,
): EntityContext {
  const allTerms = [entityName, ...aliases];
  const rawGrabs: ContextGrab[] = [];

  for (const term of allTerms) {
    const offsets = findOccurrences(scriptText, term);
    for (const offset of offsets) {
      rawGrabs.push(extractWindow(scriptText, offset, term.length));
    }
  }

  const mentionCount = rawGrabs.length;

  // Sort by offset ascending
  rawGrabs.sort((a, b) => a.offset - b.offset);

  // Deduplicate overlapping windows (within DEDUP_DISTANCE chars, keep earlier)
  const unique = deduplicateGrabs(rawGrabs);

  // Cap at maxWindows — pick evenly spaced for coverage across the script
  let selected: ContextGrab[];
  if (unique.length <= maxWindows) {
    selected = unique;
  } else {
    selected = [];
    const step = unique.length / maxWindows;
    for (let i = 0; i < maxWindows; i++) {
      selected.push(unique[Math.floor(i * step)]);
    }
  }

  const evidenceBlock = buildEvidenceBlock(entityName, selected);
  const estimatedTokens = Math.ceil(evidenceBlock.length / 4);

  return {
    name: entityName,
    aliases,
    mentionCount,
    grabs: selected,
    evidenceBlock,
    estimatedTokens,
  };
}
