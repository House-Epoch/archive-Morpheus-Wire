// TOKENS - DECIDED WITH NIK (client): a time point is an exact 25-TOKEN window of the extracted plain text, not 25 words.
// Tokenizer: js-tiktoken, encoding o200k_base (pure JS, offline, lossless byte-level BPE).
// HARD INVARIANT: the windows concatenate back to the source text byte-for-byte.
// Special-token strings in the source (e.g. "<|endoftext|>") are encoded as ordinary text.
import { getEncoding } from 'js-tiktoken';

export const TIME_POINT_TOKENS = 25;
let enc = null;
const encoder = () => enc ||= getEncoding('o200k_base');
const encode = text => encoder().encode(text, [], []);

export const countTokens = text => encode(String(text ?? '')).length;

/**
 * Cut text into consecutive windows of TIME_POINT_TOKENS tokens (the last may be shorter).
 * Returns [{ text, token_start, token_end, tokens }] with token_end exclusive; tokens === token_end - token_start.
 * o200k_base is byte-level, so a 25-token boundary can fall inside a multi-byte character (emoji, accents, CJK).
 * Decoding such a half character would yield U+FFFD and break the invariant, so the boundary is moved FORWARD by the
 * minimum number of tokens until the window decodes to exactly the next slice of the source. Such a window holds
 * 26 or more tokens (a character is at most 4 bytes, so at most 3 extra); the next window then starts on the boundary.
 */
export function cutTokens(text, size = TIME_POINT_TOKENS) {
  const src = String(text ?? ''), ids = encode(src), e = encoder(), out = [];
  let pos = 0;
  for (let s = 0; s < ids.length;) {
    let t = Math.min(s + size, ids.length), piece = e.decode(ids.slice(s, t));
    while (t < ids.length && !src.startsWith(piece, pos)) piece = e.decode(ids.slice(s, ++t));
    out.push({ text: piece, token_start: s, token_end: t, tokens: t - s });
    pos += piece.length; s = t;
  }
  if (pos !== src.length) throw new Error('TOKEN_CUT_NOT_LOSSLESS');
  return out;
}
