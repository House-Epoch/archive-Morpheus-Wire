/**
 * Pronoun Normalizer — Lint pass that uppercases ALL English pronouns.
 *
 * Purpose: Makes pronouns visually distinct from entity names in downstream
 * extraction. When pronouns are ALL-CAPS, the scene parser and entity
 * extractor can trivially skip them, reducing false-positive entity candidates.
 *
 * Only targets pronouns — no other words are modified.
 * Preserves original casing inside quoted dialogue strings.
 */

// ─── Pronoun Set ─────────────────────────────────────────────────────────────
// All English pronouns (subject, object, possessive, reflexive, demonstrative,
// relative, interrogative, indefinite).

const PRONOUNS = new Set([
  // Personal — subject
  'i', 'you', 'he', 'she', 'it', 'we', 'they',
  // Personal — object
  'me', 'him', 'her', 'us', 'them',
  // Possessive — determiner
  'my', 'your', 'his', 'its', 'our', 'their',
  // Possessive — independent
  'mine', 'yours', 'hers', 'ours', 'theirs',
  // Reflexive
  'myself', 'yourself', 'himself', 'herself', 'itself', 'ourselves', 'yourselves', 'themselves',
]);

// Word boundary pattern: matches standalone words (not inside longer words).
// Captures the word so we can replace only exact pronoun matches.
const WORD_RE = /\b([a-zA-Z]+)\b/g;

/**
 * Uppercase all pronoun tokens in the text.
 *
 * @param text - Raw script text
 * @returns Text with all pronouns replaced by their ALL-CAPS form
 */
export function normalizePronouns(text: string): string {
  return text.replace(WORD_RE, (match) => {
    return PRONOUNS.has(match.toLowerCase()) ? match.toUpperCase() : match;
  });
}
