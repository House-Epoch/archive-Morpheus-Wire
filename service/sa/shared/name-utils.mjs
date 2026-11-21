// Shared name utilities for the live service, ported verbatim from the retired legacy engine tree in Phase 3 of the
// Morpheus Wire Simplification Plan (2026-11-10): mentionClass from pregraph/skill/mentions.mjs, wordsOf + placeKey
// from pregraph/skill/merge-rules.mjs. Pure functions, no I/O. The legacy originals are preserved as documentation
// under docs/legacy-pregraph/.
import { PRONOUNS, personalName } from './schema.mjs';

const ARTICLES = new Set(['the', 'a', 'an']);
const OWNER = new Set(['my', 'his', 'her', 'their', 'our', 'your', 'its']);

export const wordsOf = name => String(name ?? '').normalize('NFKC').replace(/[‘’]/g, "'").replace(/\([^)]*\)/g, ' ')
  .toLowerCase().split(/[^\p{L}\p{N}']+/u).map(w => w.replace(/^'+|'+$/g, '')).filter(Boolean);

export const placeKey = name => { const w = wordsOf(name).filter(x => !['int', 'ext', 'i/e'].includes(x)); while (w.length > 1 && (ARTICLES.has(w[0]) || OWNER.has(w[0]))) w.shift(); return w.join(' '); };

const PLACE_POINTERS = ['here', 'there', 'inside', 'outside', 'upstairs', 'downstairs', 'this', 'that', 'everywhere', 'somewhere', 'nowhere'];
const POINTER_WORDS = new Set([...PRONOUNS, ...PLACE_POINTERS]);
const DETERMINERS = new Set(['a', 'an', 'the', 'this', 'that', 'these', 'those', 'some', 'another', 'one', 'every', 'each', 'all', 'any', 'his', 'her', 'their', 'my', 'your', 'our', 'its', 'no', 'other']);
// Descriptors that are not names even when capitalised in ALL CAPS ('An older MAN'): 'man', 'woman' and the like.
const BARE_TITLES = new Set(['man', 'men', 'woman', 'women', 'boy', 'girl', 'guy', 'kid', 'child', 'commander', 'master', 'madame', 'madam', 'mistress', 'merchant', 'officer', 'captain', 'general', 'marshal', 'magistrate', 'lord', 'lady', 'sir',
  'doctor', 'dr', 'mr', 'mrs', 'ms', 'miss', 'elder', 'sister', 'brother', 'aunt', 'auntie', 'uncle', 'father', 'mother', 'teacher', 'boss', 'chief', 'young', 'old']);

/** 'pronoun' | 'vague' | null (a name). See the DETECTOR note above. */
export function mentionClass(name) {
  const words = String(name ?? '').normalize('NFKC').trim().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  if (!words.length) return 'vague';
  const low = words.map(w => w.toLowerCase());
  if (low.every(w => POINTER_WORDS.has(w))) return 'pronoun';
  if (words.some(w => /\p{Ll}/u.test(w)) === false && words.join('').length > 1) {   // ALL CAPS: judged by its words after a determiner
    const rest = DETERMINERS.has(low[0]) ? words.slice(1) : words;
    return rest.length && !personalName(rest.join(' ')).descriptor ? null : 'vague';
  }
  const rest = DETERMINERS.has(low[0]) ? words.slice(1) : words;
  const named = rest.some(w => /^\p{Lu}/u.test(w) && !BARE_TITLES.has(w.toLowerCase()));
  return named ? null : 'vague';
}
