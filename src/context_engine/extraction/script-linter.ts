/**
 * Script Linter — Evolving Spellcheck for Screenplays
 * =====================================================
 * Pattern-based text normalizer that LEARNS from the script itself.
 * Not a general grammar checker — a context-tuned normalizer that
 * discovers the vocabulary of THIS script, then flags inconsistencies.
 *
 * How it works:
 *   1. Vocabulary Pass: Scan text for all proper nouns, terms, patterns
 *   2. Frequency Analysis: Find canonical forms (most frequent = correct)
 *   3. Variant Detection: Group similar terms by edit distance
 *   4. Suggestion Generation: Propose corrections with confidence scores
 *   5. Auto-fix or Interactive: Apply fixes or present for approval
 *
 * Zero API cost. Pure pattern matching + edit distance.
 * Evolves: each run refines the vocabulary from accumulated data.
 */

import { checkSceneMarkers, findSceneMarkers } from './scene-normalizer.js';
import { TITLE_PREFIXES } from './patterns.js';
import type { PipelineLogger } from '../../lib/pipeline-logger.js';
import type { BehaviorHints } from '../types.js';
export type { BehaviorHints } from '../types.js';
export type { SceneMarker } from './scene-normalizer.js';
export { findSceneMarkers } from './scene-normalizer.js';

export interface LintSuggestion {
  type: 'naming' | 'formatting' | 'consistency' | 'dialogue';
  severity: 'error' | 'warning' | 'info';
  offset: number;
  length: number;
  original: string;
  suggested: string;
  confidence: number;       // 0-1, how sure we are
  reason: string;           // human-readable explanation
  context: string;          // surrounding text for review
  autoFixable: boolean;     // safe to auto-fix without review?
}

export interface LintReport {
  totalIssues: number;
  errors: number;
  warnings: number;
  infos: number;
  suggestions: LintSuggestion[];
  vocabulary: VocabularyProfile;
}

export interface VocabularyProfile {
  properNouns: Map<string, ProperNounEntry>;
  variantGroups: VariantGroup[];
  dialoguePatterns: {
    totalLines: number;
    attributionStyle: string;  // 'post' | 'pre' | 'mixed'
    quoteStyle: string;        // 'straight' | 'curly' | 'mixed'
  };
  behaviorHints: Map<string, BehaviorHints>;
}

interface ProperNounEntry {
  canonical: string;       // most frequent form
  count: number;           // total occurrences
  variants: Array<{ form: string; count: number; offsets: number[] }>;
}

export interface VariantGroup {
  canonical: string;
  variants: string[];
  confidence: number;
  type: 'name-spelling' | 'term-variant' | 'case-variant';
}

// ─── Edit Distance ─────────────────────────────────────────
// Levenshtein distance for variant detection

function levenshtein(a: string, b: string): number {
  const m = a.length;
  const n = b.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));

  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;

  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dp[i][j] = Math.min(
        dp[i - 1][j] + 1,      // deletion
        dp[i][j - 1] + 1,      // insertion
        dp[i - 1][j - 1] + cost // substitution
      );
    }
  }

  return dp[m][n];
}

/**
 * Normalized similarity: 1.0 = identical, 0.0 = completely different
 */
function similarity(a: string, b: string): number {
  const maxLen = Math.max(a.length, b.length);
  if (maxLen === 0) return 1;
  return 1 - levenshtein(a, b) / maxLen;
}

// ─── Proper Noun Extraction ────────────────────────────────

/**
 * Extract all proper nouns from text using capitalization patterns.
 * Returns Map<lowercase_form, { canonical, count, variants }>.
 *
 * Pattern: Capitalized words that aren't at sentence starts.
 * Groups multi-word proper nouns (e.g., "Dr. Watanabe", "Saber Industries").
 */
function extractProperNouns(text: string): Map<string, ProperNounEntry> {
  const nouns = new Map<string, { forms: Map<string, number[]> }>();

  // Pattern: Capitalized word(s) not at sentence start
  // Matches: "Dr. Watanabe", "Lyra", "Saber Industries", "Jump network"
  // Build proper noun pattern dynamically from centralized title prefixes
  const titleAlts = TITLE_PREFIXES.join('|');
  let properNounPattern: RegExp;
  try {
    properNounPattern = new RegExp(
      `(?:(?:${titleAlts})\\s+)?[A-Z][a-z]+(?:\\s+(?:of|the|and|de|von|van)\\s+[A-Z][a-z]+)*(?:\\s+[A-Z][a-z]+)*`,
      'g'
    );
  } catch (err) {
    const error = err instanceof Error ? err : new Error(String(err));
    console.error('[lint:proper_nouns] ERROR: Failed to compile proper noun regex:', error.message, error.stack?.slice(0, 1500));
    return new Map();
  }

  let match: RegExpExecArray | null;
  try {
  while ((match = properNounPattern.exec(text)) !== null) {
    const form = match[0].trim();
    // Skip very short or very long matches
    if (form.length < 2 || form.length > 50) continue;
    // Skip common sentence starters that aren't proper nouns
    if (/^(The|This|That|These|Those|There|Then|Their|They|What|When|Where|Which|While|With|About|After|Before|Between|During|From|Into|Through|Under|Upon|Without|Above|Below|Beyond|Within|Along|Among|Around|Behind|Beneath|Beside|Despite|Except|Inside|Outside|Since|Until|Toward|Against|Across|Already|Also|Always|Another|Because|Both|Each|Either|Every|Here|However|Just|Like|Many|More|Most|Much|Never|Only|Other|Over|Same|Several|Some|Still|Such|Very|Even|Almost|Quite|Rather|Really|Truly|Certainly|Perhaps|Probably|Possibly|Actually|Apparently|Basically|Clearly|Eventually|Finally|Generally|Gradually|Hopefully|Indeed|Instead|Meanwhile|Moreover|Nearly|Nevertheless|Nonetheless|Obviously|Otherwise|Overall|Particularly|Recently|Similarly|Simply|Somehow|Sometimes|Somewhat|Soon|Specifically|Suddenly|Therefore|Thus|Unfortunately|Usually)$/.test(form)) {
      continue;
    }

    const key = form.toLowerCase();
    if (!nouns.has(key)) {
      nouns.set(key, { forms: new Map() });
    }
    const entry = nouns.get(key)!;
    if (!entry.forms.has(form)) {
      entry.forms.set(form, []);
    }
    entry.forms.get(form)!.push(match.index);
  }
  } catch (err) {
    const error = err instanceof Error ? err : new Error(String(err));
    console.error('[lint:proper_nouns] ERROR: Regex exec failed during noun scan:', error.message, error.stack?.slice(0, 1500));
  }

  // Convert to ProperNounEntry format
  const result = new Map<string, ProperNounEntry>();
  for (const [key, data] of nouns) {
    // Find canonical form (most frequent)
    let canonical = '';
    let maxCount = 0;
    const variants: Array<{ form: string; count: number; offsets: number[] }> = [];

    for (const [form, offsets] of data.forms) {
      variants.push({ form, count: offsets.length, offsets });
      if (offsets.length > maxCount) {
        maxCount = offsets.length;
        canonical = form;
      }
    }

    const totalCount = variants.reduce((sum, v) => sum + v.count, 0);
    // Only include nouns that appear more than once (filter noise)
    if (totalCount >= 1) {
      result.set(key, { canonical, count: totalCount, variants });
    }
  }

  return result;
}

// ─── Behavioral Signal Scanner ─────────────────────────────

/**
 * Scan a ~60-char context window around a proper noun occurrence and emit
 * cheap regex-based behavioral evidence counts.
 *
 * Returns a BehaviorHints with 0/1 increments per occurrence — callers sum
 * across all occurrences to build the full profile for each entity.
 */
function scanBehaviorAtOffset(
  text: string,
  offset: number,
  length: number,
  name: string,
): BehaviorHints {
  const CTX = 60;
  const ctxStart = Math.max(0, offset - CTX);
  const ctxEnd = Math.min(text.length, offset + length + CTX);
  const ctx = text.slice(ctxStart, ctxEnd);

  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const escUpper = name.toUpperCase().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

  const hints: BehaviorHints = {
    dialogueCount: 0,
    actionSubject: 0,
    passiveContext: 0,
    possessiveLinks: 0,
    headerPresence: 0,
    possessedObjects: [],
  };

  // ── hasDialogue: speech attribution patterns ─────────────────────────────
  if (
    new RegExp(`[""].+?[""],?\\s*${esc}\\s+(?:said|asked|replied|whispered|shouted|muttered|declared|snapped|growled)`, 'i').test(ctx) ||
    new RegExp(`${esc}\\s+(?:said|asked|replied|shouted|whispered)`, 'i').test(ctx) ||
    new RegExp(`^\\s*${escUpper}\\s*(?:\\([^)]*\\))?\\s*$`, 'm').test(ctx)
  ) {
    hints.dialogueCount = 1;
  }

  // ── performsAction: 'Name verbed' pattern ────────────────────────────────
  if (
    new RegExp(`${esc}\\s+\\w*ed\\b`, 'i').test(ctx) ||
    new RegExp(`${esc}\\s+(?:walked|ran|stood|sat|grabbed|pulled|turned|looked|saw|felt|knew|thought)`, 'i').test(ctx)
  ) {
    hints.actionSubject = 1;
  }

  // ── isActedUpon: passive constructions ───────────────────────────────────
  if (new RegExp(`the\\s+${esc}\\s+(?:was|were|grew|stood|remained|loomed|stretched)`, 'i').test(ctx)) {
    hints.passiveContext = 1;
  }

  // ── hasPossessions: possessive links + capture possessed object ───────────
  const wideStart = Math.max(0, offset - 40);
  const wideEnd = Math.min(text.length, offset + length + 40);
  const wideCtx = text.slice(wideStart, wideEnd);

  // Direct possessive: "Name's object"
  const possMatch = new RegExp(`${esc}'s\\s+(\\w+)`, 'i').exec(ctx);
  if (possMatch) {
    hints.possessiveLinks = 1;
    const obj = possMatch[1].toLowerCase();
    // Filter body parts and generic words — keep only prop-like objects
    const BODY_PARTS = new Set(['eyes', 'face', 'hand', 'hands', 'head', 'heart', 'mind', 'body', 'arm', 'arms', 'leg', 'legs', 'back', 'shoulder', 'shoulders', 'chest', 'neck', 'hair', 'lips', 'mouth', 'nose', 'ear', 'ears', 'finger', 'fingers', 'foot', 'feet', 'skin', 'voice', 'breath', 'gaze', 'jaw', 'brow', 'forehead', 'cheek', 'cheeks', 'throat', 'palm', 'palms', 'wrist', 'chin', 'knee', 'knees', 'stomach', 'belly', 'tongue', 'teeth', 'elbow']);
    const ABSTRACT = new Set(['life', 'world', 'name', 'way', 'own', 'work', 'words', 'time', 'place', 'side', 'part', 'end', 'attention', 'presence', 'absence', 'moment', 'story', 'past', 'future', 'fate', 'death', 'fear', 'joy', 'love', 'anger', 'thought', 'thoughts', 'idea', 'plan', 'decision', 'role', 'tone', 'expression', 'demeanor', 'posture', 'approach', 'smile', 'focus', 'appearance', 'enthusiasm', 'proximity', 'agriculture', 'culture', 'muscles', 'thighs', 'tail', 'vision', 'nature', 'power', 'strength', 'speed', 'grace', 'beauty', 'skill', 'knowledge', 'wisdom', 'mission', 'purpose', 'goal', 'task', 'question', 'answer', 'response', 'reaction', 'movement', 'gesture', 'form', 'shape', 'size', 'color', 'scent', 'touch', 'warmth', 'silence', 'laughter', 'tears']);
    // Filter "'s" as contraction of "is"/"has" — these aren't possessives
    const CONTRACTION_FOLLOWERS = new Set(['not', 'just', 'the', 'for', 'about', 'like', 'real', 'incredible', 'been', 'got', 'going', 'being', 'only', 'still', 'already', 'always', 'never', 'also', 'more', 'what', 'how', 'why', 'when', 'where', 'who', 'that', 'this', 'all', 'too', 'very', 'really', 'actually', 'probably', 'clearly', 'right', 'fine', 'okay', 'enough', 'here', 'there', 'true', 'gone', 'done', 'dead', 'different', 'nothing', 'something', 'everything', 'anything']);
    // Filter adjectives/adverbs/verbs that aren't prop nouns
    const NON_PROP = new Set(['calm', 'luminous', 'four', 'six', 'two', 'three', 'run', 'see', 'crispy', 'chewy', 'new', 'old', 'big', 'small', 'best', 'worst', 'long', 'short', 'first', 'last', 'good', 'bad']);
    if (!BODY_PARTS.has(obj) && !ABSTRACT.has(obj) && !CONTRACTION_FOLLOWERS.has(obj) && !NON_PROP.has(obj) && obj.length >= 3) {
      hints.possessedObjects.push(obj);
    }
  } else if (/(his|her|its|their)\s+\w+/.test(wideCtx)) {
    hints.possessiveLinks = 1;
  }

  // ── headerPresence: INT./EXT. slug lines (check 2 surrounding lines) ─────
  const lineStart = text.lastIndexOf('\n', offset);
  const prevLineStart = text.lastIndexOf('\n', Math.max(0, lineStart - 1));
  const lineEnd = text.indexOf('\n', offset + length);
  const nextLineEnd = lineEnd !== -1 ? text.indexOf('\n', lineEnd + 1) : -1;
  const lineCtx = text.slice(
    Math.max(0, prevLineStart),
    nextLineEnd !== -1 ? nextLineEnd : Math.min(text.length, offset + length + 200),
  );
  if (new RegExp(`^(?:INT\\.|EXT\\.|INT\\/EXT\\.)\\s.*${esc}`, 'im').test(lineCtx)) {
    hints.headerPresence = 1;
  }

  return hints;
}

// ─── Variant Grouping ──────────────────────────────────────

/**
 * Check if two words are just morphological variants (not misspellings).
 * e.g., "Lyra" → "Lyran" (adjective suffix), "Saber" → "Sabers" (plural)
 */
function isMorphologicalVariant(a: string, b: string): boolean {
  const [shorter, longer] = a.length <= b.length ? [a, b] : [b, a];
  const shorterLower = shorter.toLowerCase();
  const longerLower = longer.toLowerCase();

  // Check if longer is just shorter + common suffix
  if (longerLower.startsWith(shorterLower)) {
    const suffix = longerLower.slice(shorterLower.length);
    // Common English suffixes that create different words, NOT misspellings
    const morphSuffixes = ['s', 'es', 'ed', 'ing', 'er', 'est', 'ly', 'ness',
      'ment', 'tion', 'sion', 'ous', 'ive', 'al', 'ful', 'less', 'able',
      'ible', 'ize', 'ise', 'fy', 'an', 'ian', 'ean', 'n', 'ish', "'s"];
    if (morphSuffixes.includes(suffix)) return true;
  }

  // Check if one is a "The X" form
  if (longerLower.startsWith('the ') && longerLower.slice(4) === shorterLower) return true;

  return false;
}

/**
 * Common English words that should never be treated as name variants.
 */
const COMMON_WORDS = new Set([
  'how', 'show', 'now', 'all', 'tall', 'mall', 'ball', 'call', 'fall', 'hall',
  'wall', 'are', 'dare', 'care', 'bare', 'fare', 'hare', 'mare', 'rare',
  'you', 'your', 'our', 'one', 'tone', 'bone', 'cone', 'done', 'gone', 'none',
  'come', 'core', 'more', 'bore', 'fore', 'gore', 'lore', 'pore', 'sore', 'tore', 'wore',
  'wait', 'waist', 'rest', 'best', 'test', 'west', 'nest', 'vest', 'pest',
  'light', 'eight', 'might', 'night', 'right', 'sight', 'tight', 'fight',
  'fear', 'ears', 'hear', 'near', 'rear', 'tear', 'year', 'dear', 'gear',
  'slow', 'low', 'bow', 'cow', 'flow', 'grow', 'know', 'row', 'snow',
  'love', 'move', 'dove', 'fire', 'hire', 'tire', 'wire',
  'need', 'feed', 'seed', 'weed', 'deed', 'lead', 'read',
  'nothing', 'noticing', 'landing', 'blinding', 'finding', 'binding', 'winding',
  'patience', 'patient', 'ancient', 'skirts', 'shirts', 'starts',
  'police', 'polite', 'eco', 'echo',
  'wealthy', 'healthy', 'stealthy',
  'characters', 'character', 'hired', 'fired', 'tired',
  'phrasebook', 'phrasebank',
  'major', 'minor', 'male', 'female',
]);

/**
 * Group similar proper nouns that are likely variants of the same entity.
 * Uses edit distance + frequency to determine canonical form.
 *
 * Smart filtering:
 * - Skips short common English words
 * - Skips morphological variants (plural, adjective forms)
 * - Requires minimum word length for grouping
 * - Higher similarity threshold for shorter words
 */
function findVariantGroups(
  nouns: Map<string, ProperNounEntry>,
  threshold = 0.75
): VariantGroup[] {
  const keys = Array.from(nouns.keys());
  const used = new Set<string>();
  const groups: VariantGroup[] = [];

  for (let i = 0; i < keys.length; i++) {
    if (used.has(keys[i])) continue;
    // Skip common English words
    if (COMMON_WORDS.has(keys[i])) { used.add(keys[i]); continue; }
    // Skip single-word nouns shorter than 4 chars (too many false positives)
    if (keys[i].length < 4 && !keys[i].includes(' ')) { used.add(keys[i]); continue; }

    const entry = nouns.get(keys[i])!;
    const group: string[] = [entry.canonical];
    used.add(keys[i]);

    for (let j = i + 1; j < keys.length; j++) {
      if (used.has(keys[j])) continue;
      if (COMMON_WORDS.has(keys[j])) continue;
      if (keys[j].length < 4 && !keys[j].includes(' ')) continue;

      const other = nouns.get(keys[j])!;

      // Skip morphological variants (plural, adjective, possessive)
      if (isMorphologicalVariant(keys[i], keys[j])) continue;

      const sim = similarity(keys[i], keys[j]);

      // Dynamic threshold: shorter words need higher similarity
      const minLen = Math.min(keys[i].length, keys[j].length);
      const dynamicThreshold = minLen <= 5 ? Math.max(threshold, 0.85)
        : minLen <= 8 ? Math.max(threshold, 0.80)
        : threshold;

      if (sim >= dynamicThreshold && sim < 1.0) {
        group.push(other.canonical);
        used.add(keys[j]);
      }
    }

    if (group.length > 1) {
      // Canonical = most frequent form
      const sorted = group.sort((a, b) => {
        const countA = nouns.get(a.toLowerCase())?.count ?? 0;
        const countB = nouns.get(b.toLowerCase())?.count ?? 0;
        return countB - countA;
      });

      // Calculate actual confidence based on similarity
      const canonical = sorted[0].toLowerCase();
      const worstSim = Math.min(...sorted.slice(1).map(v => similarity(canonical, v.toLowerCase())));

      groups.push({
        canonical: sorted[0],
        variants: sorted.slice(1),
        confidence: Math.round(worstSim * 100) / 100,
        type: 'name-spelling',
      });
    }
  }

  return groups;
}

// ─── Formatting Checks ────────────────────────────────────

/**
 * Check for formatting inconsistencies in the text.
 */
function checkFormatting(text: string): LintSuggestion[] {
  const suggestions: LintSuggestion[] = [];

  // ── Ellipsis normalization ──
  // Find "..." (three dots) that should be "…" (unicode ellipsis)
  const threeDots = /\.{3}(?!\.)/g;
  let match: RegExpExecArray | null;
  while ((match = threeDots.exec(text)) !== null) {
    const start = Math.max(0, match.index - 20);
    const end = Math.min(text.length, match.index + match[0].length + 20);
    suggestions.push({
      type: 'formatting',
      severity: 'info',
      offset: match.index,
      length: 3,
      original: '...',
      suggested: '…',
      confidence: 0.9,
      reason: 'Three dots → unicode ellipsis for consistency',
      context: text.slice(start, end),
      autoFixable: true,
    });
  }

  // ── Curly quote normalization ──
  // Find curly quotes and suggest straight quotes for consistency
  const curlyQuotes = /[\u201C\u201D\u2018\u2019]/g;
  while ((match = curlyQuotes.exec(text)) !== null) {
    const char = match[0];
    const replacement = (char === '\u201C' || char === '\u201D') ? '"' : "'";
    const start = Math.max(0, match.index - 20);
    const end = Math.min(text.length, match.index + 1 + 20);
    suggestions.push({
      type: 'formatting',
      severity: 'info',
      offset: match.index,
      length: 1,
      original: char,
      suggested: replacement,
      confidence: 0.95,
      reason: 'Normalize curly quote to straight quote for consistent parsing',
      context: text.slice(start, end),
      autoFixable: true,
    });
  }

  // ── Inconsistent spacing around em-dashes ──
  // Some texts use "word—word", others "word — word"
  const emDashSpaced = / — /g;
  const emDashUnspaced = /\w—\w/g;
  const spacedCount = (text.match(emDashSpaced) ?? []).length;
  const unspacedCount = (text.match(emDashUnspaced) ?? []).length;

  if (spacedCount > 0 && unspacedCount > 0) {
    // There's a mix — flag the minority form
    const preferSpaced = spacedCount >= unspacedCount;
    const pattern = preferSpaced ? emDashUnspaced : emDashSpaced;

    while ((match = pattern.exec(text)) !== null) {
      const start = Math.max(0, match.index - 15);
      const end = Math.min(text.length, match.index + match[0].length + 15);
      suggestions.push({
        type: 'formatting',
        severity: 'info',
        offset: match.index,
        length: match[0].length,
        original: match[0],
        suggested: preferSpaced
          ? match[0].replace('—', ' — ')
          : match[0].replace(' — ', '—'),
        confidence: 0.7,
        reason: `Em-dash spacing inconsistency (${preferSpaced ? 'spaced' : 'unspaced'} is dominant)`,
        context: text.slice(start, end),
        autoFixable: false,  // needs human review
      });
    }
  }

  // ── Inconsistent chapter header formatting ──
  const chapterHeaders = /^(\s*)Chapter\s+\d+/gm;
  const headerIndents: Array<{ indent: string; offset: number }> = [];
  while ((match = chapterHeaders.exec(text)) !== null) {
    headerIndents.push({ indent: match[1], offset: match.index });
  }

  if (headerIndents.length > 1) {
    // Find majority indent
    const indentCounts = new Map<string, number>();
    for (const h of headerIndents) {
      indentCounts.set(h.indent, (indentCounts.get(h.indent) ?? 0) + 1);
    }
    let majorityIndent = '';
    let majorityCount = 0;
    for (const [indent, count] of indentCounts) {
      if (count > majorityCount) {
        majorityIndent = indent;
        majorityCount = count;
      }
    }

    // Flag headers with non-majority indent
    for (const h of headerIndents) {
      if (h.indent !== majorityIndent) {
        const lineEnd = text.indexOf('\n', h.offset);
        const lineText = text.slice(h.offset, lineEnd > 0 ? lineEnd : h.offset + 40);
        suggestions.push({
          type: 'formatting',
          severity: 'warning',
          offset: h.offset,
          length: h.indent.length,
          original: `"${h.indent}"(${h.indent.length} chars indent)`,
          suggested: `"${majorityIndent}"(${majorityIndent.length} chars indent)`,
          confidence: 0.85,
          reason: 'Chapter header indentation differs from majority',
          context: lineText,
          autoFixable: true,
        });
      }
    }
  }

  return suggestions;
}

// ─── Naming Consistency Checks ─────────────────────────────

/**
 * Generate suggestions for naming inconsistencies.
 * Uses the vocabulary profile to find variants that should be unified.
 */
function checkNamingConsistency(
  text: string,
  nouns: Map<string, ProperNounEntry>,
  variantGroups: VariantGroup[],
  knownEntities?: string[]
): LintSuggestion[] {
  const suggestions: LintSuggestion[] = [];

  // ── Variant group suggestions ──
  for (const group of variantGroups) {
    for (const variant of group.variants) {
      const variantLower = variant.toLowerCase();
      const entry = nouns.get(variantLower);
      if (!entry) continue;

      for (const v of entry.variants) {
        if (v.form !== group.canonical) {
          for (const offset of v.offsets) {
            const start = Math.max(0, offset - 30);
            const end = Math.min(text.length, offset + v.form.length + 30);
            suggestions.push({
              type: 'naming',
              severity: 'warning',
              offset,
              length: v.form.length,
              original: v.form,
              suggested: group.canonical,
              confidence: group.confidence,
              reason: `Variant of "${group.canonical}" (appears ${nouns.get(group.canonical.toLowerCase())?.count ?? '?'}× vs ${v.count}×)`,
              context: text.slice(start, end),
              autoFixable: group.confidence >= 0.85,
            });
          }
        }
      }
    }
  }

  // ── Known entity name matching ──
  if (knownEntities) {
    for (const entity of knownEntities) {
      const entityLower = entity.toLowerCase();
      // Check for case variants in the text
      const casePattern = new RegExp(`\\b${escapeRegex(entity)}\\b`, 'gi');
      let match: RegExpExecArray | null;
      while ((match = casePattern.exec(text)) !== null) {
        if (match[0] !== entity && match[0].toLowerCase() === entityLower) {
          const start = Math.max(0, match.index - 20);
          const end = Math.min(text.length, match.index + match[0].length + 20);
          suggestions.push({
            type: 'naming',
            severity: 'info',
            offset: match.index,
            length: match[0].length,
            original: match[0],
            suggested: entity,
            confidence: 0.8,
            reason: `Case variant of known entity "${entity}"`,
            context: text.slice(start, end),
            autoFixable: false,
          });
        }
      }
    }
  }

  return suggestions;
}

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// ─── Dialogue Consistency Checks ───────────────────────────

/**
 * Check dialogue formatting for consistency.
 */
function checkDialogueConsistency(text: string): LintSuggestion[] {
  const suggestions: LintSuggestion[] = [];

  // ── Unclosed quotes ──
  // Find opening quotes without matching closing quotes on the same line
  const lines = text.split('\n');
  let lineOffset = 0;

  for (const line of lines) {
    const quoteCount = (line.match(/"/g) ?? []).length;
    if (quoteCount % 2 !== 0 && quoteCount > 0) {
      // Odd number of quotes — likely unclosed
      // But skip lines that are continuation of multi-line dialogue
      const trimmed = line.trim();
      if (trimmed.length > 10 && !trimmed.startsWith('*') && !trimmed.startsWith('#')) {
        suggestions.push({
          type: 'dialogue',
          severity: 'warning',
          offset: lineOffset,
          length: line.length,
          original: line.trim().slice(0, 60) + (line.length > 60 ? '…' : ''),
          suggested: '(check for unclosed or missing quote)',
          confidence: 0.6,
          reason: 'Odd number of quotation marks — possible unclosed dialogue',
          context: line.trim().slice(0, 80),
          autoFixable: false,
        });
      }
    }
    lineOffset += line.length + 1; // +1 for newline
  }

  // ── Double-space after period in dialogue ──
  const doubleSpace = /[.!?]  +[A-Z]/g;
  let match: RegExpExecArray | null;
  while ((match = doubleSpace.exec(text)) !== null) {
    const spaces = match[0].match(/  +/)![0].length;
    if (spaces > 1) {
      const start = Math.max(0, match.index - 10);
      const end = Math.min(text.length, match.index + match[0].length + 10);
      suggestions.push({
        type: 'formatting',
        severity: 'info',
        offset: match.index + 1,
        length: spaces,
        original: ' '.repeat(spaces),
        suggested: ' ',
        confidence: 0.9,
        reason: 'Multiple spaces after punctuation',
        context: text.slice(start, end),
        autoFixable: true,
      });
    }
  }

  return suggestions;
}

// ─── Public API ────────────────────────────────────────────

/**
 * Run the full script linter.
 * Returns a report with all suggestions and vocabulary profile.
 *
 * @param text - The raw script text
 * @param knownEntities - Optional list of known entity names (from previous extraction)
 * @param options - Configuration options
 */
export function lintScript(
  text: string,
  knownEntities?: string[],
  options: {
    checkFormatting?: boolean;
    checkNaming?: boolean;
    checkDialogue?: boolean;
    variantThreshold?: number;  // edit distance threshold for grouping (default 0.75)
  } = {},
  logger?: PipelineLogger
): LintReport {
  const {
    checkFormatting: doFormatting = true,
    checkNaming: doNaming = true,
    checkDialogue: doDialogue = true,
    variantThreshold = 0.75,
  } = options;

  // Step 1: Build vocabulary
  const properNouns = extractProperNouns(text);
  logger?.debug('lint', 'Proper nouns extracted', { properNounCount: properNouns.size });

  // Step 2: Find variant groups
  const variantGroups = findVariantGroups(properNouns, variantThreshold);
  logger?.debug('lint', 'Variant groups found', { variantGroupCount: variantGroups.length });

  // Step 3: Analyze dialogue patterns
  const straightQuotes = (text.match(/"/g) ?? []).length;
  const curlyQuotes = (text.match(/[\u201C\u201D]/g) ?? []).length;
  const quoteStyle = curlyQuotes === 0 ? 'straight'
    : straightQuotes === 0 ? 'curly'
    : 'mixed';

  // Count dialogue lines (rough estimate)
  const dialogueLines = (text.match(/"[^"]{3,}"/g) ?? []).length;

  // Determine attribution style
  const postAttr = (text.match(/"[^"]+[,.]"\s+\w+\s+(?:said|asked|replied|whispered)/gi) ?? []).length;
  const preAttr = (text.match(/\w+\s+(?:said|asked|replied|whispered)[,:]\s*"/gi) ?? []).length;
  const attributionStyle = preAttr === 0 ? 'post'
    : postAttr === 0 ? 'pre'
    : 'mixed';

  // Step 3b: Build behavioral hints map (cheap regex scans per occurrence)
  const behaviorHints = new Map<string, BehaviorHints>();
  for (const [, entry] of properNouns) {
    const hints: BehaviorHints = {
      dialogueCount: 0,
      actionSubject: 0,
      passiveContext: 0,
      possessiveLinks: 0,
      headerPresence: 0,
      possessedObjects: [],
    };
    for (const variant of entry.variants) {
      for (const offset of variant.offsets) {
        const partial = scanBehaviorAtOffset(text, offset, variant.form.length, variant.form);
        hints.dialogueCount += partial.dialogueCount;
        hints.actionSubject += partial.actionSubject;
        hints.passiveContext += partial.passiveContext;
        hints.possessiveLinks += partial.possessiveLinks;
        hints.headerPresence += partial.headerPresence;
        hints.possessedObjects.push(...partial.possessedObjects);
      }
    }
    behaviorHints.set(entry.canonical, hints);
  }

  const vocabulary: VocabularyProfile = {
    properNouns,
    variantGroups,
    dialoguePatterns: {
      totalLines: dialogueLines,
      attributionStyle,
      quoteStyle,
    },
    behaviorHints,
  };

  // Step 4: Collect all suggestions
  const suggestions: LintSuggestion[] = [];

  if (doFormatting) {
    suggestions.push(...checkFormatting(text));
    suggestions.push(...checkSceneMarkers(text));
  }

  if (doNaming) {
    suggestions.push(...checkNamingConsistency(text, properNouns, variantGroups, knownEntities));
  }

  if (doDialogue) {
    suggestions.push(...checkDialogueConsistency(text));
  }

  // Sort by offset
  suggestions.sort((a, b) => a.offset - b.offset);

  // Count by severity
  const errors = suggestions.filter((s) => s.severity === 'error').length;
  const warnings = suggestions.filter((s) => s.severity === 'warning').length;
  const infos = suggestions.filter((s) => s.severity === 'info').length;
  const autoFixed = suggestions.filter((s) => s.autoFixable).length;

  logger?.info('lint', 'Lint complete', {
    totalIssues: suggestions.length,
    errors,
    warnings,
    infos,
    autoFixed,
  });

  return {
    totalIssues: suggestions.length,
    errors,
    warnings,
    infos,
    suggestions,
    vocabulary,
  };
}

/**
 * Apply auto-fixable suggestions to text.
 * Returns the corrected text and a list of applied fixes.
 * Only applies fixes with autoFixable=true.
 */
export function applyAutoFixes(
  text: string,
  suggestions: LintSuggestion[]
): { text: string; applied: LintSuggestion[] } {
  const autoFixes = suggestions
    .filter((s) => s.autoFixable)
    .sort((a, b) => b.offset - a.offset); // reverse order to preserve offsets

  let result = text;
  const applied: LintSuggestion[] = [];

  for (const fix of autoFixes) {
    const before = result.slice(fix.offset, fix.offset + fix.length);
    // Verify the text at this offset still matches what we expect
    if (before === fix.original || before.toLowerCase() === fix.original.toLowerCase()) {
      result = result.slice(0, fix.offset) + fix.suggested + result.slice(fix.offset + fix.length);
      applied.push(fix);
    }
  }

  return { text: result, applied };
}

/**
 * Format a lint report for display.
 */
export function formatLintReport(report: LintReport): string {
  const lines: string[] = [];

  lines.push('SCRIPT LINT REPORT');
  lines.push('=' .repeat(60));
  lines.push('');

  // Vocabulary summary
  lines.push(`VOCABULARY PROFILE`);
  lines.push(`  Proper nouns discovered: ${report.vocabulary.properNouns.size}`);
  lines.push(`  Variant groups (possible misspellings): ${report.vocabulary.variantGroups.length}`);
  lines.push(`  Dialogue lines: ~${report.vocabulary.dialoguePatterns.totalLines}`);
  lines.push(`  Quote style: ${report.vocabulary.dialoguePatterns.quoteStyle}`);
  lines.push(`  Attribution style: ${report.vocabulary.dialoguePatterns.attributionStyle}`);
  lines.push('');

  // Variant groups
  if (report.vocabulary.variantGroups.length > 0) {
    lines.push('DETECTED VARIANTS (possible misspellings)');
    lines.push('-'.repeat(40));
    for (const group of report.vocabulary.variantGroups) {
      const canonical = group.canonical;
      const canonCount = report.vocabulary.properNouns.get(canonical.toLowerCase())?.count ?? 0;
      lines.push(`  ✓ "${canonical}" (${canonCount}×) — canonical`);
      for (const variant of group.variants) {
        const varCount = report.vocabulary.properNouns.get(variant.toLowerCase())?.count ?? 0;
        lines.push(`  ✗ "${variant}" (${varCount}×) — variant [${group.type}]`);
      }
      lines.push('');
    }
  }

  // Issue summary
  lines.push(`ISSUES: ${report.totalIssues} total`);
  if (report.errors > 0) lines.push(`  🔴 Errors: ${report.errors}`);
  if (report.warnings > 0) lines.push(`  🟡 Warnings: ${report.warnings}`);
  if (report.infos > 0) lines.push(`  🔵 Info: ${report.infos}`);
  lines.push('');

  // Auto-fixable count
  const autoFixable = report.suggestions.filter((s) => s.autoFixable).length;
  const needsReview = report.totalIssues - autoFixable;
  lines.push(`  Auto-fixable: ${autoFixable}`);
  lines.push(`  Needs review: ${needsReview}`);
  lines.push('');

  // Detailed suggestions (grouped by type)
  const byType = new Map<string, LintSuggestion[]>();
  for (const s of report.suggestions) {
    if (!byType.has(s.type)) byType.set(s.type, []);
    byType.get(s.type)!.push(s);
  }

  for (const [type, items] of byType) {
    lines.push(`${type.toUpperCase()} (${items.length})`);
    lines.push('-'.repeat(40));

    // Show first 10 per type to avoid overwhelming output
    const shown = items.slice(0, 10);
    for (const s of shown) {
      const icon = s.severity === 'error' ? '🔴'
        : s.severity === 'warning' ? '🟡'
        : '🔵';
      const fix = s.autoFixable ? ' [auto-fix]' : ' [review]';
      lines.push(`  ${icon} "${s.original}" → "${s.suggested}"${fix}`);
      lines.push(`     ${s.reason}`);
      lines.push(`     ...${s.context}...`);
      lines.push('');
    }

    if (items.length > 10) {
      lines.push(`  ... and ${items.length - 10} more ${type} issues`);
      lines.push('');
    }
  }

  lines.push('=' .repeat(60));
  return lines.join('\n');
}

/**
 * Run linter and apply all auto-fixable suggestions in one pass.
 * Returns the normalized text and a summary report.
 * Raw text is NOT modified — caller receives the cleaned version.
 */
export function normalizeSourceText(rawText: string): { text: string; report: LintReport } {
  const report = lintScript(rawText);
  const { text } = applyAutoFixes(rawText, report.suggestions);
  return { text, report };
}
