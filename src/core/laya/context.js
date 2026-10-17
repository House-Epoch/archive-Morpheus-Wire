import { exposurePoints, TOKENIZER_VERSION, tokenizeSource } from './clock.js';

// Warmup and cooldown provide model evidence; they do NOT redefine the point.
// Tokenization is whitespace-v1, identical to the immutable exposure clock.
export function sourceTokenIndex(text) {
  return tokenizeSource(text);
}

export function sourceSlice(sourceText, tokens, from, to) {
  if (!Number.isSafeInteger(from) || !Number.isSafeInteger(to) ||
      from < 0 || to > tokens.length || from >= to) throw Error('source_slice_invalid');
  return Object.freeze({ token_start: from, token_end: to,
    char_start: tokens[from].start, char_end: tokens[to - 1].end,
    text: sourceText.slice(tokens[from].start, tokens[to - 1].end) });
}

export function exposureEvidence(source, {
  width = 15, warmupTokens = 0, cooldownTokens = 0,
} = {}) {
  if (!source || !source.sourceId || !source.revision ||
      typeof source.text !== 'string') throw Error('source_invalid');
  if (![warmupTokens, cooldownTokens].every(v => Number.isSafeInteger(v) && v >= 0 && v <= 100))
    throw Error('context_overlap_invalid');
  const tokens = sourceTokenIndex(source.text);
  const points = exposurePoints({ ...source, width });
  return Object.freeze(points.map(point => {
    const start = Math.max(0, point.token_start - warmupTokens);
    const end = Math.min(tokens.length, point.token_end + cooldownTokens);
    const context = sourceSlice(source.text, tokens, start, end);
    return Object.freeze({
      point, tokenizer: TOKENIZER_VERSION,
      evidence: sourceSlice(source.text, tokens, point.token_start, point.token_end),
      context, warmup_token_count: point.token_start - start,
      cooldown_token_count: end - point.token_end,
    });
  }));
}

export function investigatorWindows(points, {
  checkpointTokens = 750, spanTokens = 250,
} = {}) {
  if (!Array.isArray(points) ||
      !Number.isSafeInteger(checkpointTokens) || checkpointTokens < 1 ||
      !Number.isSafeInteger(spanTokens) || spanTokens < 1 ||
      spanTokens > checkpointTokens) throw Error('investigator_config_invalid');
  if (!points.length) return Object.freeze([]);
  for (let i = 0; i < points.length; i++) {
    const p = points[i], prev = points[i - 1];
    if (!p || !Number.isSafeInteger(p.token_start) || !Number.isSafeInteger(p.token_end) ||
        p.token_end <= p.token_start ||
        (prev && (p.token_start !== prev.token_end ||
          p.source_id !== prev.source_id || p.source_revision !== prev.source_revision)))
      throw Error('investigator_points_invalid');
  }
  const total = points.at(-1).token_end;
  const result = [];
  for (let target = checkpointTokens; target <= total + checkpointTokens - 1; target += checkpointTokens) {
    const p = points.find(p => p.token_end >= Math.min(target, total));
    const through = p.token_end;
    if (result.length && result.at(-1).through_token === through) break;
    const start = Math.max(0, through - spanTokens);
    result.push(Object.freeze({
      checkpoint_token: target, token_start: start,
      token_end: through, through_token: through,
      source_id: p.source_id, source_revision: p.source_revision,
      point_ids: points.filter(x => x.token_start < through && x.token_end > start).map(x => x.id),
      status: 'review_window_only',
    }));
    if (through === total) break;
  }
  return Object.freeze(result);
}
