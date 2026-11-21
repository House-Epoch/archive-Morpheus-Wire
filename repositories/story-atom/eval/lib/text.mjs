// Text normalisation shared by the snapshot adapters and the scorer. Pure, no dependencies.

const ARTICLES = new Set(['the', 'a', 'an']);
const fold = s => String(s ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** Name key: case, punctuation and article insensitive ("The Lamplighter" = "lamplighter", "Evan's" = "evans"). */
export function normName(s) {
  return fold(s).replace(/['‘’`]/g, '').replace(/[^a-z0-9]+/g, ' ').trim().split(' ').filter(w => w && !ARTICLES.has(w)).join(' ');
}

/** Every name key a written name answers to: as written, and without its parentheticals ("Tess (V.O.)" -> "tess"). */
export function nameKeys(s) {
  const raw = String(s ?? '');
  return [...new Set([normName(raw), normName(raw.replace(/\([^)]*\)/g, ' '))])].filter(Boolean);
}

/** Free text for term search: lower case, punctuation to spaces, grey = gray. Terms are matched as substrings of this. */
export function normText(s) {
  return fold(s).replace(/['‘’`]/g, '').replace(/[^a-z0-9]+/g, ' ').replace(/\bgray\b/g, 'grey').trim();
}

/** Quote search key: whitespace collapsed, case folded, curly quotes and long dashes made plain. */
export function normQuote(s) {
  return fold(s).replace(/[‘’`]/g, "'").replace(/[“”]/g, '"').replace(/[‒-―]/g, '-').replace(/\s+/g, ' ').trim();
}

/** Loose quote key (second try only): letters and digits, so page furniture and punctuation drift do not hide a quote. */
export const looseQuote = s => fold(s).replace(/[^a-z0-9]+/g, '');

/** Every string inside a stored value (strings, arrays, {v} cells, nested objects), skipping the given keys. */
export function stringsIn(value, skip = new Set(), out = []) {
  if (typeof value === 'string') { if (value.trim()) out.push(value); }
  else if (typeof value === 'number') out.push(String(value));
  else if (Array.isArray(value)) for (const v of value) stringsIn(v, skip, out);
  else if (value && typeof value === 'object') for (const [k, v] of Object.entries(value)) if (!skip.has(k) && !k.startsWith('_')) stringsIn(v, skip, out);
  return out;
}

/** "0500,0505-0512" (the build's span notation) -> does it cover time_point_0507? */
export function spanCovers(spans, timePointId) {
  const n = Number(String(timePointId ?? '').match(/(\d+)\s*$/)?.[1]);
  if (!Number.isFinite(n) || typeof spans !== 'string') return false;
  return spans.split(',').some(part => {
    const m = part.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
    return m && n >= Number(m[1]) && n <= Number(m[2] ?? m[1]);
  });
}
