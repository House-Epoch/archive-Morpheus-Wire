/**
 * Programmatic Entity Name Deduplication
 * ========================================
 * Zero API calls. Pure string matching to merge obvious duplicates.
 *
 * Catches:
 *   - "Petey" vs "Petey Sarutobi" (substring match)
 *   - "Captain Lyron" vs "Lyron Alsire" (shared component)
 *   - "THE TUMBLER" vs "Tumbler" (case + article)
 *   - "Bruce Wayne" vs "Brce Wayne" (typo / Levenshtein)
 */

interface DeduplicatedNames {
  /** Canonical names after merging */
  canonical: string[];
  /** Map from original name → canonical name */
  mergeMap: Map<string, string>;
  /** Log of merges performed */
  mergeLog: Array<{ from: string; into: string; reason: string }>;
}

/**
 * Levenshtein distance between two strings.
 */
function levenshtein(a: string, b: string): number {
  const m = a.length;
  const n = b.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));

  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;

  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      dp[i][j] = a[i - 1] === b[j - 1]
        ? dp[i - 1][j - 1]
        : 1 + Math.min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1]);
    }
  }

  return dp[m][n];
}

/**
 * Normalize a name for comparison: lowercase, strip articles/titles, collapse whitespace.
 */
function normalize(name: string): string {
  return name
    .toLowerCase()
    .replace(/^(the|a|an)\s+/i, '')
    .replace(/[''`]/g, "'")
    .replace(/[^\w\s'-]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * Extract name components (split on spaces).
 */
function components(name: string): string[] {
  return normalize(name).split(' ').filter(Boolean);
}

/**
 * Check if name A is a substring/fragment of name B (or vice versa).
 * "Petey" is a fragment of "Petey Sarutobi".
 */
function isFragmentOf(shorter: string, longer: string): boolean {
  const s = normalize(shorter);
  const l = normalize(longer);
  if (s === l) return false;
  if (s.length >= l.length) return false;
  // Direct substring
  if (l.includes(s)) return true;
  // Component overlap: all components of shorter appear in longer
  const sc = components(shorter);
  const lc = components(longer);
  return sc.length > 0 && sc.every(c => lc.some(lp => lp === c || levenshtein(lp, c) <= 1));
}

/**
 * Generic words that should NOT trigger shared-component merges.
 * These appear in many entity names but don't indicate same entity.
 */
const STOPWORDS = new Set([
  'team', 'group', 'unit', 'squad', 'force', 'crew', 'party',
  'panel', 'display', 'control', 'board', 'screen',
  'room', 'hall', 'chamber', 'area', 'zone', 'sector', 'level',
  'city', 'town', 'village', 'port', 'station', 'base', 'camp',
  'north', 'south', 'east', 'west', 'upper', 'lower', 'inner', 'outer',
  'old', 'new', 'great', 'grand', 'dark', 'light', 'black', 'white', 'red', 'blue',
  'king', 'queen', 'lord', 'lady', 'prince', 'princess', 'captain', 'general',
  'family', 'house', 'clan', 'order', 'guild', 'council', 'league', 'alliance',
  'sword', 'shield', 'staff', 'ring', 'stone', 'crystal', 'gem',
  'river', 'mountain', 'forest', 'lake', 'sea', 'island', 'bridge',
  'war', 'battle', 'siege', 'fall', 'rise', 'quest', 'mission',
]);

/**
 * Check if two names share significant components.
 * "Captain Lyron" and "Lyron Alsire" share "Lyron".
 * Skips stopwords (generic words like "team", "panel") to prevent false merges.
 */
function sharedSignificantComponents(a: string, b: string): string[] {
  const ac = components(a);
  const bc = components(b);
  const shared: string[] = [];

  for (const ca of ac) {
    if (ca.length < 3) continue; // skip "a", "of", "the"
    if (STOPWORDS.has(ca)) continue; // skip generic words
    for (const cb of bc) {
      if (cb.length < 3) continue;
      if (STOPWORDS.has(cb)) continue;
      // Require exact match for short components (≤5 chars), allow 1 edit for longer
      const maxDist = ca.length > 5 && cb.length > 5 ? 1 : 0;
      if (ca === cb || (maxDist > 0 && levenshtein(ca, cb) <= maxDist)) {
        shared.push(ca);
        break;
      }
    }
  }

  return shared;
}

/**
 * Check if two names are likely typos of each other.
 * Uses Levenshtein distance relative to name length.
 */
function isTypo(a: string, b: string): boolean {
  const na = normalize(a);
  const nb = normalize(b);
  const dist = levenshtein(na, nb);
  const maxLen = Math.max(na.length, nb.length);
  // Allow 1 edit per 5 chars, max 2 edits total
  return dist > 0 && dist <= Math.min(2, Math.ceil(maxLen / 5));
}

/**
 * Pick the canonical (longer/more complete) name from a pair.
 */
function pickCanonical(a: string, b: string): string {
  // Prefer the longer name (more complete)
  if (a.length !== b.length) return a.length > b.length ? a : b;
  // Same length? Prefer alphabetically first for consistency
  return a < b ? a : b;
}

export interface DeduplicateOptions {
  /** Pairs that must NEVER be merged. From lint-verifier's blockList. */
  blocklist?: Array<{ termA: string; termB: string }>;
  /** Pairs that ARE confirmed same-entity. From lint-verifier's mergeList. */
  forceMerges?: Array<{ from: string; to: string }>;
}

/**
 * Check if a merge between two names is blocked.
 */
function isBlocked(
  a: string,
  b: string,
  blocklist: Array<{ termA: string; termB: string }>
): boolean {
  const aLower = a.toLowerCase();
  const bLower = b.toLowerCase();
  return blocklist.some(
    (block) =>
      (block.termA.toLowerCase() === aLower && block.termB.toLowerCase() === bLower) ||
      (block.termA.toLowerCase() === bLower && block.termB.toLowerCase() === aLower) ||
      // Also check if either term is a substring match (e.g., block "Lyra"/"Lyran" blocks "Lyra Alsire"/"Lyran team")
      (aLower.includes(block.termA.toLowerCase()) && bLower.includes(block.termB.toLowerCase())) ||
      (aLower.includes(block.termB.toLowerCase()) && bLower.includes(block.termA.toLowerCase()))
  );
}

/**
 * Deduplicate a list of entity names. Zero API cost.
 *
 * Returns canonical names and a merge map.
 * Respects blocklist (pairs that must not be merged) and forceMerges
 * (pairs confirmed as same-entity by LLM verification).
 */
export function deduplicateNames(
  names: string[],
  options: DeduplicateOptions = {}
): DeduplicatedNames {
  const { blocklist = [], forceMerges = [] } = options;
  const mergeMap = new Map<string, string>();
  const mergeLog: Array<{ from: string; into: string; reason: string }> = [];
  const remaining = new Set(names);

  // Pass 0: Apply force merges (LLM-verified same-entity pairs)
  for (const fm of forceMerges) {
    if (remaining.has(fm.from) && remaining.has(fm.to)) {
      remaining.delete(fm.from);
      mergeMap.set(fm.from, fm.to);
      mergeLog.push({ from: fm.from, into: fm.to, reason: 'LLM-verified same entity' });
    } else if (remaining.has(fm.from)) {
      // Target might already be merged into something else
      mergeMap.set(fm.from, fm.to);
      mergeLog.push({ from: fm.from, into: fm.to, reason: 'LLM-verified same entity' });
      remaining.delete(fm.from);
    }
  }

  // Pass 1: Fragment matches ("Petey" → "Petey Sarutobi")
  for (const a of names) {
    if (!remaining.has(a)) continue;
    for (const b of names) {
      if (a === b || !remaining.has(b)) continue;
      // CHECK BLOCKLIST before merging
      if (isBlocked(a, b, blocklist)) continue;
      if (isFragmentOf(a, b)) {
        // a is a fragment of b — merge a into b
        remaining.delete(a);
        mergeMap.set(a, b);
        mergeLog.push({ from: a, into: b, reason: `"${a}" is a fragment of "${b}"` });
        break;
      }
    }
  }

  // Pass 2: Shared significant components ("Captain Lyron" + "Lyron Alsire")
  const remainingArr = [...remaining];
  for (let i = 0; i < remainingArr.length; i++) {
    const a = remainingArr[i];
    if (!remaining.has(a)) continue;
    for (let j = i + 1; j < remainingArr.length; j++) {
      const b = remainingArr[j];
      if (!remaining.has(b)) continue;
      // CHECK BLOCKLIST before merging
      if (isBlocked(a, b, blocklist)) continue;

      const shared = sharedSignificantComponents(a, b);
      // For short names (≤2 components like "Lucy Saber" / "Hitoshi Saber"),
      // require ALL components to match to avoid merging people with same last name.
      // For longer names (3+ components), 50% threshold is fine.
      if (shared.length > 0) {
        const shorterComps = Math.min(components(a).length, components(b).length);
        const threshold = shorterComps <= 2 ? shorterComps : Math.ceil(shorterComps * 0.5);
        if (shared.length >= threshold) {
          const canonical = pickCanonical(a, b);
          const other = canonical === a ? b : a;
          remaining.delete(other);
          mergeMap.set(other, canonical);
          mergeLog.push({
            from: other,
            into: canonical,
            reason: `shared component(s): ${shared.join(', ')}`,
          });
        }
      }
    }
  }

  // Pass 3: Typo detection
  const remainingArr2 = [...remaining];
  for (let i = 0; i < remainingArr2.length; i++) {
    const a = remainingArr2[i];
    if (!remaining.has(a)) continue;
    for (let j = i + 1; j < remainingArr2.length; j++) {
      const b = remainingArr2[j];
      if (!remaining.has(b)) continue;
      // CHECK BLOCKLIST before merging
      if (isBlocked(a, b, blocklist)) continue;

      if (isTypo(a, b)) {
        const canonical = pickCanonical(a, b);
        const other = canonical === a ? b : a;
        remaining.delete(other);
        mergeMap.set(other, canonical);
        mergeLog.push({ from: other, into: canonical, reason: 'likely typo' });
      }
    }
  }

  // Resolve transitive merges: if A→B and B→C, then A→C
  for (const [from, to] of mergeMap) {
    let canonical = to;
    while (mergeMap.has(canonical)) {
      canonical = mergeMap.get(canonical)!;
    }
    mergeMap.set(from, canonical);
  }

  return {
    canonical: [...remaining],
    mergeMap,
    mergeLog,
  };
}
