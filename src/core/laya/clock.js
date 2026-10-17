import { createHash } from 'node:crypto';

// Exposure coordinates are source positions, NOT fictional chronology.
// Version the tokenizer before changing its behavior.
export const TOKENIZER_VERSION = 'whitespace-v1';
export const EXPOSURE_TOKENS = 15;
export const RECONCILE_TOKENS = 1000;

// Single authoritative tokenizer for all experimental source-exposure units.
export function tokenizeSource(text) {
  if (typeof text !== 'string') throw Error('invalid_source_text');
  return [...text.matchAll(/\S+/g)].map((m, index) =>
    Object.freeze({ index, text: m[0], start: m.index, end: m.index + m[0].length }));
}

export function exposurePoints({ sourceId, revision, text, width = EXPOSURE_TOKENS }) {
  if (!sourceId || !revision || typeof text !== 'string' || !Number.isSafeInteger(width) || width < 1) throw Error('invalid_source');
  const tokens = tokenizeSource(text);
  const points = [];
  for (let i = 0; i < tokens.length; i += width) {
    const slice = tokens.slice(i, i + width);
    const n = Math.floor(i / width);
    points.push(Object.freeze({
      id: createHash('sha256').update(JSON.stringify([TOKENIZER_VERSION, sourceId, revision, width, n])).digest('hex').slice(0, 24),
      source_id: sourceId, source_revision: revision, tokenizer: TOKENIZER_VERSION,
      ordinal: n, token_start: i, token_end: i + slice.length,
      char_start: slice[0].start, char_end: slice.at(-1).end,
      excerpt: text.slice(slice[0].start, slice.at(-1).end),
    }));
  }
  return Object.freeze(points);
}

export function reconciliationWindows(points, every = RECONCILE_TOKENS) {
  if (!Number.isSafeInteger(every) || every < 1) throw Error('invalid_window');
  const windows = [];
  let current = [], nextBoundary = every;
  for (const point of points) {
    current.push(point);
    if (point.token_end >= nextBoundary) {
      windows.push({ points: current, through_token: point.token_end });
      current = [];
      while (nextBoundary <= point.token_end) nextBoundary += every;
    }
  }
  if (current.length) windows.push({ points: current, through_token: current.at(-1).token_end });
  return windows;
}
