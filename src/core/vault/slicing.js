// Deterministic 25-token temporal slicing (Story Atom v2.0 Ingestion Engine)
// Divides text deterministically into uniform 25-token spans (T1, T2, ...),
// producing simple, canonical time points (time_1, time_2, ...) with exact offsets.
// Time is predetermined by spacing and token count — never guessed by the LLM.

export const SLICE_CORE_TOKENS = 25;
export const SLICE_WARMUP_TOKENS = 10;
export const SLICE_COOLDOWN_TOKENS = 10;

/**
 * Tokenize text into words/tokens with exact character offsets.
 * Preserves unicode code unit coordinates.
 */
export function tokenizeText(text) {
  const tokens = [];
  const regex = /\S+/g;
  let match;
  let id = 0;
  while ((match = regex.exec(text)) !== null) {
    tokens.push({
      id: id++,
      start: match.index,
      end: match.index + match[0].length,
      text: match[0],
    });
  }
  return tokens;
}

/**
 * Slice source text into deterministic 25-token spans (T1, T2, T3...).
 * Returns an array of slice objects with slice_id, time point id (time_1, time_2...),
 * exact token and char boundaries, and raw text.
 */
export function sliceSourceText(text, { sourceId = 'source', coreTokens = SLICE_CORE_TOKENS } = {}) {
  const tokens = tokenizeText(text);
  const n = tokens.length;
  const slices = [];
  let ordinal = 1;

  for (let start = 0; start < n; start += coreTokens) {
    const end = Math.min(n, start + coreTokens);
    const charStart = tokens[start].start;
    const charEnd = tokens[end - 1].end;
    const rawText = text.slice(charStart, charEnd);
    const sliceId = `T${ordinal}`;
    const pointId = `time_${ordinal}`;

    slices.push({
      slice_id: sliceId,
      point_id: pointId,
      ordinal,
      token_start: start,
      token_end: end,
      char_start: charStart,
      char_end: charEnd,
      raw_text: rawText,
    });
    ordinal++;
  }
  return { token_count: n, slice_count: slices.length, slices };
}

/**
 * Build Level 1 time point nodes and root time spine from deterministic slices.
 * Output nodes can be passed directly to run_graph_batch / vault storage.
 */
export function buildDeterministicTimeNodes(text, { spanId = 'span_main', sourceId = 'source', coreTokens = SLICE_CORE_TOKENS } = {}) {
  const { slices } = sliceSourceText(text, { sourceId, coreTokens });
  const timePointNotes = slices.map(s => ({
    id: s.point_id,
    level: 1,
    kind: 'point',
    title: `Time ${s.ordinal} (${s.slice_id})`,
    body: s.raw_text,
    during: [spanId],
    fields: {
      slice_id: s.slice_id,
      chronology: {
        story_order: s.ordinal,
        source_order: s.ordinal,
        delivery_order: s.ordinal,
        token_start: s.token_start,
        token_end: s.token_end,
        char_start: s.char_start,
        char_end: s.char_end,
        evidence: [{ source_id: sourceId, start: s.char_start, end: s.char_end, mode: 'verbatim' }],
      },
    },
  }));

  const timeSpineNote = {
    id: 'time_root',
    level: 1,
    kind: 'time',
    title: 'Deterministic Time Spine',
    body: `Master chronological time spine covering ${slices.length} contiguous 25-token slices.`,
    fields: {
      root_span: spanId,
      slices: slices.map(s => ({
        id: s.slice_id,
        point_id: s.point_id,
        token_start: s.token_start,
        token_end: s.token_end,
      })),
      chronological_order: slices.map(s => s.point_id),
    },
  };

  return { timeSpineNote, timePointNotes, allTimeNotes: [timeSpineNote, ...timePointNotes] };
}
