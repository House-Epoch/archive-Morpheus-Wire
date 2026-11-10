// Pure helpers for the pregraph (no network). timePointsOf is the OFFLINE measurement cut (legacy 25 words); live
// time points come from Story Atom's token slicer. The unit of Stage 1 is Story Atom's own time point, cut exactly
// as Story Atom's segmentSource cuts them (LF-normalised, trimmed, split on whitespace, 25 words joined by single
// spaces). Directive 9 asked for 25-token windows; that conflicts with Story Atom's segmentation, so Story Atom's time
// point wins (a 25-word point is about 30-40 o200k tokens). Nothing here judges model output.
import { encode } from 'gpt-tokenizer/encoding/o200k_base';

/** Story Atom's name normalisation: NFKC, trimmed, whitespace collapsed, lowercase. */
export const normName = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();

/** Token count of a text (o200k_base). Used only to estimate tokens when a provider returns no usage. */
export const countTokens = text => encode(text).length;

/**
 * The text's time points as Story Atom cuts them: CRLF/CR to LF, trimmed, split on whitespace, 25 words per point,
 * joined with single spaces. Returns [{time_point: 'time_point_0001', order: 1, text}]. Used by the offline sample measurement.
 */
export function timePointsOf(text) {
  const words = String(text ?? '').replace(/\r\n?/g, '\n').trim().split(/\s+/).filter(Boolean);
  const points = [];
  for (let i = 0; i < words.length; i += 25) {
    const order = points.length + 1;
    points.push({ time_point: 'time_point_' + String(order).padStart(4, '0'), order, text: words.slice(i, i + 25).join(' ') });
  }
  return points;
}
