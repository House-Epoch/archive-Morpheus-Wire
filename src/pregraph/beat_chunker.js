/**
 * Step 1.1: Token slicer
 * Treats the input as one unstructured stream and cuts it into temporal points
 * of 25 tokens, with ~200 tokens of neighbour context on each side.
 * No format detection: sluglines, paragraphs, and title pages are all just text.
 */

// Same estimate the rest of the engine uses.
const CHARS_PER_TOKEN = 4;
const DEFAULT_SLICE_TOKENS = 25;
const DEFAULT_OVERLAP_TOKENS = 200;

export function chunkIntoTemporalPoints(rawText, options = {}) {
  const text = rawText ?? '';
  const sliceTokens = options.sliceTokens ?? DEFAULT_SLICE_TOKENS;
  const overlapTokens = options.overlapTokens ?? DEFAULT_OVERLAP_TOKENS;
  const sliceChars = sliceTokens * CHARS_PER_TOKEN;
  const overlapChars = overlapTokens * CHARS_PER_TOKEN;

  if (!text.length || sliceChars <= 0) return [];

  const temporalPoints = [];
  let seq = 0;
  for (let start = 0; start < text.length; start += sliceChars) {
    const end = Math.min(text.length, start + sliceChars);
    seq += 1;
    const tpId = `TP_${String(seq).padStart(4, '0')}`;
    const core = text.slice(start, end);
    const coreTokens = Math.round(core.length / CHARS_PER_TOKEN);
    const tokenStart = Math.round(start / CHARS_PER_TOKEN) + 1;
    const tokenEnd = Math.round(end / CHARS_PER_TOKEN);
    const label = `tokens ${tokenStart}-${tokenEnd}`;

    const prevText = start > 0 ? text.slice(Math.max(0, start - overlapChars), start) : '';
    const nextText = end < text.length ? text.slice(end, Math.min(text.length, end + overlapChars)) : '';

    const combinedSlice = (prevText ? `[PREV_BEAT_CONTEXT]\n${prevText}\n\n` : '') +
      `[ACTIVE_BEAT: ${tpId} | ${label}]\n${core}` +
      (nextText ? `\n\n[NEXT_BEAT_PREVIEW]\n${nextText}` : '');

    temporalPoints.push({
      tp_id: tpId,
      seq_order: seq,
      scene_slugline: label,
      source_slice: {
        text: combinedSlice,
        estimated_tokens: Math.round(combinedSlice.length / CHARS_PER_TOKEN),
        byte_start: start,
        byte_end: end,
        core_tokens: coreTokens,
        overlap_prev_tokens: Math.round(prevText.length / CHARS_PER_TOKEN),
        overlap_next_tokens: Math.round(nextText.length / CHARS_PER_TOKEN)
      }
    });
  }

  return temporalPoints;
}
