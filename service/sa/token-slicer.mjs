// DETERMINISTIC 25-TOKEN SLICER (PLAN-007 Stage 0 / D-20261026-010..018)
// Splits source text into ordered 25-token time points (1 beat ~ 25 tokens ~ 8 s ~ 1 time point).
// Preserves exact source text, token_count, sequence ordinal, and character/token spans.
import crypto from 'node:crypto';
import { timePointId } from './ids.mjs';
import { placementAnchor, insertPlan, withProjectLock } from './sources.mjs';

export const TIME_POINT_TOKENS = 25;

const TOKEN_REGEX = /[\p{L}\p{N}_]+|[^\s\p{L}\p{N}_]/gu;

/**
 * Tokenize text into deterministic word + punctuation tokens with exact character spans.
 */
export function tokenizeSource(text) {
  const normalized = String(text ?? '').replace(/\r\n?/g, '\n').trim();
  if (!normalized) return { normalized: '', tokens: [] };
  const tokens = [];
  for (const m of normalized.matchAll(TOKEN_REGEX)) {
    tokens.push({
      token: m[0],
      index: tokens.length,
      char_start: m.index,
      char_end: m.index + m[0].length
    });
  }
  return { normalized, tokens };
}

export function countTokensDeterministic(text) {
  return tokenizeSource(text).tokens.length;
}

/**
 * Split source text into ordered slices targeting 25 tokens per slice.
 * When snapToPunctuation is true and a sentence/clause punctuation token occurs within [minTokens, maxTokens],
 * the boundary snaps cleanly to that punctuation mark; otherwise it cuts at targetTokens (25).
 */
export function splitSourceInto25TokenSlices(
  sourceText,
  {
    targetTokens = TIME_POINT_TOKENS,
    minTokens = 20,
    maxTokens = 30,
    snapToPunctuation = true,
    startSequence = 1,
    source_id = 'source_0001'
  } = {}
) {
  const { normalized, tokens } = tokenizeSource(sourceText);
  if (!tokens.length) {
    throw new Error('EMPTY_SOURCE');
  }

  const slices = [];
  let cursor = 0;
  let seq = startSequence;

  while (cursor < tokens.length) {
    let endIdx = Math.min(cursor + targetTokens, tokens.length);

    if (snapToPunctuation && endIdx < tokens.length) {
      let bestBreak = -1;
      let bestScore = -Infinity;
      const searchStart = Math.min(cursor + minTokens, tokens.length - 1);
      const searchEnd = Math.min(cursor + maxTokens, tokens.length);
      for (let i = searchStart; i < searchEnd; i++) {
        const tok = tokens[i].token;
        const dist = Math.abs((i + 1) - (cursor + targetTokens));
        let score = -Infinity;
        if (/^[.!?;:—]$/.test(tok)) {
          score = 100 - dist;
        } else if (/^[,)"”’'\]]$/.test(tok)) {
          score = 40 - dist;
        }
        if (score > bestScore) {
          bestScore = score;
          let candidateEnd = i + 1;
          if (candidateEnd < searchEnd && /^["”’')\]]$/.test(tokens[candidateEnd].token)) {
            candidateEnd += 1;
          }
          bestBreak = candidateEnd;
        }
      }
      if (bestBreak !== -1) {
        endIdx = bestBreak;
      }
    }

    const firstTok = tokens[cursor];
    const lastTok = tokens[endIdx - 1];
    const span_start = firstTok.char_start;
    const span_end = lastTok.char_end;
    const sliceText = normalized.slice(span_start, span_end);
    const id = timePointId(seq);

    slices.push({
      id,
      type: 'time_point',
      level: 1,
      sequence: seq,
      order: seq,
      text: sliceText,
      token_count: endIdx - cursor,
      token_start: cursor,
      token_end: endIdx - 1,
      span_start,
      span_end,
      source_span: {
        source_id,
        token_start: cursor,
        token_end: endIdx - 1,
        word_start: cursor,
        word_end: endIdx - 1,
        char_start: span_start,
        char_end: span_end
      },
      born_from: []
    });

    cursor = endIdx;
    seq += 1;
  }

  return {
    source_hash: crypto.createHash('sha256').update(normalized).digest('hex'),
    normalized_source: normalized,
    total_tokens: tokens.length,
    slices
  };
}

/**
 * Segment an existing sa_sources row into 25-token sa_time_points rows in the store.
 */
export function segmentSourceIntoTokenSlices(
  store,
  project_id,
  source_id,
  {
    targetTokens = TIME_POINT_TOKENS,
    minTokens = 20,
    maxTokens = 30,
    snapToPunctuation = true,
    after_time_point = null
  } = {}
) {
  return withProjectLock(project_id, async () => {
    const src = await store.get('sa_sources', { project_id, id: source_id });
    if (!src) throw new Error('NO_SUCH_SOURCE');

    for (let attempt = 0; attempt < 5; attempt++) {
      const existing = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
      const mine = existing.filter(t => t.source_span?.source_id === source_id);
      if (mine.length) return mine.map(t => t.id);

      const { slices } = splitSourceInto25TokenSlices(src.text, {
        targetTokens,
        minTokens,
        maxTokens,
        snapToPunctuation,
        source_id
      });

      const startOrder = Math.floor(existing.reduce((x, t) => Math.max(x, t.order), 0));
      const plan =
        after_time_point === null
          ? slices.map((_, i) => ({ order: startOrder + i + 1, id: timePointId(startOrder + i + 1) }))
          : insertPlan(existing, await placementAnchor(store, project_id, after_time_point), slices.length);

      const rows = slices.map((s, idx) => ({
        project_id,
        id: plan[idx].id,
        order: plan[idx].order,
        text: s.text,
        token_count: s.token_count,
        source_span: { ...s.source_span, token_count: s.token_count },
        location: null,
        cast: [],
        props: [],
        action: null,
        dialogue: [],
        time_of_day: null,
        media: []
      }));

      const ids = [];
      try {
        if (typeof store.transaction === 'function' && store.commit) {
          await store.transaction(project_id, async () => {
            for (const r of rows) {
              await store.insert('sa_time_points', r);
              ids.push(r.id);
            }
          });
          return ids;
        }
        for (const r of rows) {
          await store.insert('sa_time_points', r);
          ids.push(r.id);
        }
        return ids;
      } catch (e) {
        for (const id of ids) await store.remove('sa_time_points', { project_id, id }).catch(() => {});
        if (e.message !== 'CONFLICT') throw e;
      }
    }
    throw new Error('TIME_POINT_ID_EXHAUSTED');
  });
}
