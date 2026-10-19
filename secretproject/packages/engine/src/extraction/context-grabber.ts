/**
 * Context Grabber — Inspired by Entity_Agent
 * =============================================
 * For each entity name, searches the script text for occurrences
 * and pulls 50-token windows before + after each mention.
 *
 * Zero API cost. Pure programmatic text search.
 *
 * Returns a compact "evidence block" per entity that replaces
 * sending the full 16K+ token script on every field-fill call.
 */

const GRAB_TOKENS = 50;
const GRAB_CHARS = GRAB_TOKENS * 4; // ~4 chars per token
const MAX_GRABS_PER_ENTITY = 8;     // Cap to keep context window manageable

export interface ContextGrab {
  before: string;
  mention: string;
  after: string;
}

export interface EntityContext {
  name: string;
  /** All aliases (merged names that point to this entity) */
  aliases: string[];
  /** Number of mentions found in script */
  mentionCount: number;
  /** Context windows around mentions */
  grabs: ContextGrab[];
  /** Assembled evidence block for LLM consumption */
  evidenceBlock: string;
  /** Estimated token count of the evidence block */
  estimatedTokens: number;
}

/**
 * Find all occurrences of a search term in text (case-insensitive).
 * Returns character offsets.
 */
export function findOccurrences(text: string, searchTerm: string): number[] {
  const offsets: number[] = [];
  const lowerText = text.toLowerCase();
  const lowerTerm = searchTerm.toLowerCase();

  if (lowerTerm.length === 0) return offsets;

  let pos = 0;
  while (pos < lowerText.length) {
    const idx = lowerText.indexOf(lowerTerm, pos);
    if (idx === -1) break;
    offsets.push(idx);
    pos = idx + 1;
  }

  return offsets;
}

/**
 * Extract a context window around a character offset.
 */
function extractWindow(
  text: string,
  offset: number,
  mentionLength: number
): ContextGrab {
  const beforeStart = Math.max(0, offset - GRAB_CHARS);
  const afterEnd = Math.min(text.length, offset + mentionLength + GRAB_CHARS);

  return {
    before: text.slice(beforeStart, offset),
    mention: text.slice(offset, offset + mentionLength),
    after: text.slice(offset + mentionLength, afterEnd),
  };
}

/**
 * Deduplicate overlapping grabs (when two mentions are close together).
 */
function deduplicateGrabs(grabs: ContextGrab[]): ContextGrab[] {
  if (grabs.length <= 1) return grabs;

  const unique: ContextGrab[] = [grabs[0]];

  for (let i = 1; i < grabs.length; i++) {
    const prev = unique[unique.length - 1];
    const curr = grabs[i];

    // If this grab overlaps significantly with the previous one, skip it
    const prevEnd = prev.before + prev.mention + prev.after;
    const currStart = curr.before + curr.mention;
    if (prevEnd.includes(currStart.slice(0, 20))) continue;

    unique.push(curr);
  }

  return unique;
}

/**
 * Build evidence block from grabs — a compact text block for LLM consumption.
 */
function buildEvidenceBlock(name: string, grabs: ContextGrab[]): string {
  if (grabs.length === 0) return `No mentions of "${name}" found in the script.`;

  const snippets = grabs.map((g, i) =>
    `[${i + 1}] ...${g.before.trim()} **${g.mention}** ${g.after.trim()}...`
  );

  return `EVIDENCE FOR "${name}" (${grabs.length} excerpts):\n${snippets.join('\n\n')}`;
}

/**
 * Grab context for a single entity from the script.
 * Searches for the entity name and all aliases.
 */
export function grabEntityContext(
  scriptText: string,
  name: string,
  aliases: string[] = []
): EntityContext {
  const allTerms = [name, ...aliases];
  const allGrabs: ContextGrab[] = [];

  for (const term of allTerms) {
    const offsets = findOccurrences(scriptText, term);
    for (const offset of offsets) {
      allGrabs.push(extractWindow(scriptText, offset, term.length));
    }
  }

  // Sort by position in script (by before text length as proxy)
  allGrabs.sort((a, b) => {
    const posA = scriptText.indexOf(a.mention, Math.max(0, scriptText.indexOf(a.before)));
    const posB = scriptText.indexOf(b.mention, Math.max(0, scriptText.indexOf(b.before)));
    return posA - posB;
  });

  // Deduplicate overlapping grabs
  const unique = deduplicateGrabs(allGrabs);

  // Cap to MAX_GRABS — pick evenly spaced ones for coverage
  let selected: ContextGrab[];
  if (unique.length <= MAX_GRABS_PER_ENTITY) {
    selected = unique;
  } else {
    selected = [];
    const step = unique.length / MAX_GRABS_PER_ENTITY;
    for (let i = 0; i < MAX_GRABS_PER_ENTITY; i++) {
      selected.push(unique[Math.floor(i * step)]);
    }
  }

  const evidenceBlock = buildEvidenceBlock(name, selected);
  const estimatedTokens = Math.ceil(evidenceBlock.length / 4);

  return {
    name,
    aliases,
    mentionCount: allGrabs.length,
    grabs: selected,
    evidenceBlock,
    estimatedTokens,
  };
}

/**
 * Grab context for all entities in a list.
 * Returns a map from entity name → EntityContext.
 */
export function grabAllEntityContexts(
  scriptText: string,
  names: string[],
  aliasMap?: Map<string, string[]>
): Map<string, EntityContext> {
  const result = new Map<string, EntityContext>();

  for (const name of names) {
    const aliases = aliasMap?.get(name) ?? [];
    result.set(name, grabEntityContext(scriptText, name, aliases));
  }

  return result;
}

/**
 * Get context summary stats.
 */
export function contextSummary(contexts: Map<string, EntityContext>): string {
  let totalGrabs = 0;
  let totalTokens = 0;
  let minMentions = Infinity;
  let maxMentions = 0;

  for (const ctx of contexts.values()) {
    totalGrabs += ctx.grabs.length;
    totalTokens += ctx.estimatedTokens;
    minMentions = Math.min(minMentions, ctx.mentionCount);
    maxMentions = Math.max(maxMentions, ctx.mentionCount);
  }

  return `Context grabs: ${contexts.size} entities | ${totalGrabs} grabs | ~${totalTokens} tokens total | mentions: ${minMentions}-${maxMentions}`;
}
