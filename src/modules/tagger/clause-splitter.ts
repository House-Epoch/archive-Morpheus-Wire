/**
 * TAGGER — PASS 3: CLAUSE SPLITTING
 *
 * Splits compound sentences at conjunctions when a new subject
 * or independent action is introduced.
 *
 * "Marcus drew his sword and yelled at Elena" → two clauses
 * "Marcus drew his sword and shield" → one clause (same action)
 *
 * Output: individual clauses ready for beat mapping.
 */

import type { TokenizedEntity } from './tokenizer.js';

// ============================================================
// TYPES
// ============================================================

export interface Clause {
  /** The clause text */
  text: string;
  /** Character offset start in the original text */
  start: number;
  /** Character offset end in the original text */
  end: number;
  /** Subject entity for this clause (may be inherited from previous) */
  subject: TokenizedEntity | null;
  /** Verb found in this clause */
  verb: string | null;
  /** Whether this clause has its own explicit subject */
  has_own_subject: boolean;
  /** Whether this clause contains dialogue (quoted text) */
  is_dialogue: boolean;
}

// ============================================================
// CONJUNCTION PATTERNS
// ============================================================

const SPLITTING_CONJUNCTIONS = /\b(and then|and|but|then|however|while|as|before|after|when|until)\b/gi;

/**
 * Verbs that indicate a new independent action (not a shared object).
 * If the text after a conjunction starts with a verb, it's a new clause.
 */
const VERB_STARTERS = /^\s*(he|she|they|it|who|which)\s+\w+/i;

// ============================================================
// CLAUSE SPLITTER
// ============================================================

/**
 * Split a sentence into individual clauses.
 * Each clause should map to one beat.
 *
 * @param sentence - A single sentence from the prose
 * @param offset - Character offset of this sentence in the full document
 * @param entities - Entity matches within this sentence
 */
export function splitClauses(
  sentence: string,
  offset: number,
  entities: TokenizedEntity[],
): Clause[] {
  // First, extract and isolate dialogue (quoted text)
  const { dialogueClauses, remainingText, dialogueRanges } = extractDialogue(sentence, offset);

  if (!remainingText.trim()) {
    return dialogueClauses;
  }

  // Split remaining text at conjunctions
  const clauses: Clause[] = [];

  // Find all conjunction positions
  const conjunctionPositions: Array<{ index: number; length: number; word: string }> = [];
  let match: RegExpExecArray | null;
  const conjRegex = new RegExp(SPLITTING_CONJUNCTIONS.source, 'gi');

  while ((match = conjRegex.exec(remainingText)) !== null) {
    // Don't split if the conjunction is inside a quote
    const isInDialogue = dialogueRanges.some(
      r => match!.index + offset >= r.start && match!.index + offset < r.end
    );
    if (!isInDialogue) {
      conjunctionPositions.push({
        index: match.index,
        length: match[0].length,
        word: match[0].toLowerCase(),
      });
    }
  }

  if (conjunctionPositions.length === 0) {
    // No conjunctions — whole remaining text is one clause
    const subject = findSubjectEntity(remainingText, 0, entities, offset);
    clauses.push({
      text: remainingText.trim(),
      start: offset,
      end: offset + remainingText.length,
      subject,
      verb: null, // Filled later by POS chunker
      has_own_subject: subject !== null,
      is_dialogue: false,
    });
  } else {
    // Split at conjunctions
    let prevEnd = 0;

    for (let i = 0; i <= conjunctionPositions.length; i++) {
      const start = prevEnd;
      const end = i < conjunctionPositions.length
        ? conjunctionPositions[i].index
        : remainingText.length;

      const clauseText = remainingText.slice(start, end).trim();
      if (!clauseText) {
        if (i < conjunctionPositions.length) {
          prevEnd = conjunctionPositions[i].index + conjunctionPositions[i].length;
        }
        continue;
      }

      // Determine if this clause has its own subject
      const subject = findSubjectEntity(clauseText, start, entities, offset);
      const hasNewSubject = subject !== null && i > 0;

      // Check if what follows the conjunction introduces a new action
      const afterConj = remainingText.slice(
        i < conjunctionPositions.length
          ? conjunctionPositions[i].index + conjunctionPositions[i].length
          : end
      ).trim();
      const hasNewVerb = VERB_STARTERS.test(afterConj);

      // Only create a separate clause if there's a new subject or new verb
      if (i === 0 || hasNewSubject || hasNewVerb || isIndependentClause(clauseText)) {
        clauses.push({
          text: clauseText,
          start: offset + start,
          end: offset + end,
          subject,
          verb: null,
          has_own_subject: subject !== null,
          is_dialogue: false,
        });
      } else if (clauses.length > 0) {
        // Merge with previous clause (shared subject, compound object)
        const prev = clauses[clauses.length - 1];
        const conjText = i > 0 ? conjunctionPositions[i - 1].word : '';
        prev.text = `${prev.text} ${conjText} ${clauseText}`.trim();
        prev.end = offset + end;
      }

      if (i < conjunctionPositions.length) {
        prevEnd = conjunctionPositions[i].index + conjunctionPositions[i].length;
      }
    }
  }

  // Merge dialogue clauses back in, sorted by position
  const allClauses = [...clauses, ...dialogueClauses];
  allClauses.sort((a, b) => a.start - b.start);

  return allClauses;
}

// ============================================================
// DIALOGUE EXTRACTION
// ============================================================

interface DialogueRange {
  start: number;
  end: number;
}

function extractDialogue(
  text: string,
  offset: number,
): {
  dialogueClauses: Clause[];
  remainingText: string;
  dialogueRanges: DialogueRange[];
} {
  const dialogueClauses: Clause[] = [];
  const dialogueRanges: DialogueRange[] = [];

  // Match quoted text: "..." or '...' or "..." (smart quotes)
  const quoteRegex = /(?:"|"|'|`)([^"""'`]+)(?:"|"|'|`)/g;
  let match: RegExpExecArray | null;
  let remainingText = text;
  const replacements: Array<{ start: number; end: number }> = [];

  while ((match = quoteRegex.exec(text)) !== null) {
    const quoteStart = match.index;
    const quoteEnd = match.index + match[0].length;

    dialogueClauses.push({
      text: match[0],
      start: offset + quoteStart,
      end: offset + quoteEnd,
      subject: null, // Speaker determined by dialogue attribution
      verb: null,
      has_own_subject: false,
      is_dialogue: true,
    });

    dialogueRanges.push({
      start: offset + quoteStart,
      end: offset + quoteEnd,
    });

    replacements.push({ start: quoteStart, end: quoteEnd });
  }

  // Remove dialogue from the remaining text (replace with spaces to preserve offsets)
  if (replacements.length > 0) {
    const chars = remainingText.split('');
    for (const r of replacements) {
      for (let i = r.start; i < r.end && i < chars.length; i++) {
        chars[i] = ' ';
      }
    }
    remainingText = chars.join('');
  }

  return { dialogueClauses, remainingText, dialogueRanges };
}

// ============================================================
// HELPERS
// ============================================================

/**
 * Find the subject entity in a clause text.
 */
function findSubjectEntity(
  clauseText: string,
  clauseStart: number,
  entities: TokenizedEntity[],
  docOffset: number,
): TokenizedEntity | null {
  // Find the first entity that appears in this clause's text range
  const clauseAbsStart = docOffset + clauseStart;
  const clauseAbsEnd = clauseAbsStart + clauseText.length;

  for (const entity of entities) {
    if (entity.start >= clauseAbsStart && entity.end <= clauseAbsEnd) {
      return entity;
    }
  }

  return null;
}

/**
 * Check if a clause text looks like an independent action
 * (has its own subject-verb structure).
 */
function isIndependentClause(text: string): boolean {
  // Simple heuristic: contains a verb-like word after a noun-like word
  // More sophisticated analysis happens in the POS chunker
  const words = text.trim().split(/\s+/);
  return words.length >= 2;
}
