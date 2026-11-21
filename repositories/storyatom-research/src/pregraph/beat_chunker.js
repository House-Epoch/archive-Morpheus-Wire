/**
 * Tier A slicer (seed spec v2, section 2): the input is one unstructured stream cut into
 * 25-token time points, each with a 10-token warm-up before and a 10-token cool-down after.
 * No format detection and no labels injected into the text LAYA reads.
 */
const CHARS_PER_TOKEN = 4;
export const SLICE_TOKENS = 25, WARMUP_TOKENS = 10, COOLDOWN_TOKENS = 10;

export function chunkIntoTemporalPoints(rawText, options = {}) {
  const text = rawText ?? '';
  const slice = (options.sliceTokens ?? SLICE_TOKENS) * CHARS_PER_TOKEN;
  const warm = (options.warmupTokens ?? WARMUP_TOKENS) * CHARS_PER_TOKEN;
  const cool = (options.cooldownTokens ?? COOLDOWN_TOKENS) * CHARS_PER_TOKEN;
  if (!text.length || slice <= 0) return [];
  const out = [];
  for (let start = 0, seq = 1; start < text.length; start += slice, seq++) {
    const end = Math.min(text.length, start + slice);
    const ws = Math.max(0, start - warm), ce = Math.min(text.length, end + cool);
    const tpId = `TP_${String(seq).padStart(4, '0')}`;
    out.push({
      tp_id: tpId, seq_order: seq,
      scene_slugline: `tokens ${Math.round(start / CHARS_PER_TOKEN) + 1}-${Math.round(end / CHARS_PER_TOKEN)}`,
      source_slice: {
        text: text.slice(ws, ce),                 // exactly what LAYA reads: warm-up + core + cool-down, nothing added
        estimated_tokens: Math.round((ce - ws) / CHARS_PER_TOKEN),
        byte_start: start, byte_end: end, warmup_start: ws, cooldown_end: ce,
        core_tokens: Math.round((end - start) / CHARS_PER_TOKEN),
        overlap_prev_tokens: Math.round((start - ws) / CHARS_PER_TOKEN),
        overlap_next_tokens: Math.round((ce - end) / CHARS_PER_TOKEN),
      },
    });
  }
  return out;
}
