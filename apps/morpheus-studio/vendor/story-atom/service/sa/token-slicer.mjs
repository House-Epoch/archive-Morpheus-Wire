// DETERMINISTIC 25-TOKEN SLICER (PLAN-007 Stage 0 / D-20261026-010..018)
// Splits source text into ordered 25-token sequential time points (1 beat ~ 25 tokens ~ 1 time point, zero fixed duration).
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
 * Detect protected speaker-cue spans `[cueStart, minKeepEnd]` so the slicer never splits
 * a speaker cue (`KIRYA:`, `OBE (V.O.):`, `\nKIRYA\n`, or `said, "`) from the start of its line.
 * A slice may end AT `cueStart` (right before the speaker cue) or at `>= minKeepEnd`, never in `(cueStart, minKeepEnd)`.
 */
const SCENE_HEADING_CUE = /^(?:INT|EXT|I\/E|CUT|FADE|DISSOLVE|SMASH|TITLE|SUPER|ACT|SCENE|EPISODE)$/i;
const SPEECH_VERB_CUE = /^(?:said|says|asked|asks|whispered|whispers|shouted|shouts|called|calls|replied|replies|answered|answers|murmured|murmurs|muttered|mutters|cried|cries|yelled|yells|added|adds|continued|continues|snapped|snaps|sighed|sighs|laughed|laughs|growled|growls|hissed|hisses|pleaded|pleads|demanded|demands|warned|warns)$/i;

function detectSpeakerCueSpans(tokens, normalized) {
  const spans = [];
  const hasNewlineBetween = (aIdx, bIdx) => {
    if (aIdx < 0 || bIdx >= tokens.length) return true;
    return normalized.slice(tokens[aIdx].char_end, tokens[bIdx].char_start).includes('\n');
  };
  const isWordToken = t => /^[\p{L}\p{N}_]+$/u.test(t);
  const isAllCapsWord = t => /^[\p{Lu}\p{N}_]+$/u.test(t) && /\p{Lu}/u.test(t);

  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i].token;

    // 1. Colon cue: `KIRYA: "Line..."`, `KIRYA (V.O.): Line...`, `Lyra's mother: "Line..."`
    if (tok === ':' && i > 0 && i + 1 < tokens.length) {
      let nameEnd = i - 1;
      // Skip optional parenthetical `(V.O.)` / `(CONT'D)` on the same line
      if (tokens[nameEnd]?.token === ')') {
        let p = nameEnd - 1;
        while (p >= Math.max(0, nameEnd - 8) && !hasNewlineBetween(p, p + 1) && tokens[p].token !== '(') {
          p--;
        }
        if (p >= 0 && tokens[p]?.token === '(' && p > 0) {
          nameEnd = p - 1;
        }
      }

      let cueStart = nameEnd;
      let wordCount = 0;
      while (cueStart >= 0 && wordCount < 5) {
        const cur = tokens[cueStart].token;
        if (isWordToken(cur)) {
          wordCount++;
        } else if (/^['’\-]$/.test(cur)) {
          // allow apostrophe/hyphen inside names like `Lyra's mother`
        } else {
          break;
        }
        if (cueStart === 0 || hasNewlineBetween(cueStart - 1, cueStart)) break;
        const prev = tokens[cueStart - 1].token;
        if (!isWordToken(prev) && !/^['’\-]$/.test(prev)) break;
        if (wordCount >= 4 && !/^['’\-]$/.test(prev)) break;
        cueStart--;
      }

      if (wordCount >= 1 && wordCount <= 4 && isWordToken(tokens[cueStart]?.token)) {
        const words = [];
        for (let k = cueStart; k <= nameEnd; k++) {
          if (isWordToken(tokens[k].token)) words.push(tokens[k].token);
        }
        const firstWord = words[0] || '';
        const allCaps = words.length > 0 && words.every(isAllCapsWord);
        const startsAtBoundary =
          cueStart === 0 ||
          hasNewlineBetween(cueStart - 1, cueStart) ||
          /^[.!?;—"”’')\]]$/.test(tokens[cueStart - 1].token);
        const startsUpper = /^[\p{Lu}]/u.test(firstWord);
        if (!SCENE_HEADING_CUE.test(firstWord) && (allCaps || (startsAtBoundary && startsUpper))) {
          const minKeepEnd = Math.min(tokens.length, i + 4);
          spans.push({ cueStart, colonIdx: i, minKeepEnd });
          continue;
        }
      }
    }

    // 2. Standalone screenplay speaker line: `\nKIRYA\n"Line..."`
    if (
      (i === 0 || hasNewlineBetween(i - 1, i)) &&
      isAllCapsWord(tok) &&
      !SCENE_HEADING_CUE.test(tok)
    ) {
      let lineEnd = i;
      let wordCount = 1;
      while (lineEnd + 1 < tokens.length && !hasNewlineBetween(lineEnd, lineEnd + 1) && (lineEnd - i) < 8) {
        const nxt = tokens[lineEnd + 1].token;
        if (isAllCapsWord(nxt)) {
          wordCount++;
          lineEnd++;
        } else if (/^[().'’\-]$/.test(nxt)) {
          lineEnd++;
        } else {
          lineEnd = -1;
          break;
        }
      }
      if (lineEnd >= i && wordCount <= 4 && lineEnd + 1 < tokens.length && hasNewlineBetween(lineEnd, lineEnd + 1)) {
        spans.push({ cueStart: i, colonIdx: lineEnd, minKeepEnd: Math.min(tokens.length, lineEnd + 4) });
      }
    }

    // 3. Prose speech attribution before an opening quote: `Kirya said, "Wait..."`
    if ((tok === ',' || tok === ':') && i > 0 && i + 1 < tokens.length) {
      const nextTok = tokens[i + 1];
      const isOpeningQuote = /^["“‘']$/.test(nextTok.token) && nextTok.char_start > tokens[i].char_end;
      if (isOpeningQuote) {
        let attrStart = i;
        if (SPEECH_VERB_CUE.test(tokens[i - 1].token)) {
          attrStart = i - 1;
          if (i >= 2 && /^[\p{Lu}]/u.test(tokens[i - 2].token) && !hasNewlineBetween(i - 2, i - 1)) {
            attrStart = i - 2;
          }
        }
        spans.push({ cueStart: attrStart, colonIdx: i, minKeepEnd: Math.min(tokens.length, i + 4) });
      }
    }
  }
  return spans;
}

/**
 * Split source text into ordered slices targeting 25 tokens per slice.
 * When snapToPunctuation is true and a sentence/clause punctuation token occurs within [minTokens, maxTokens],
 * the boundary snaps cleanly to that punctuation mark; otherwise it cuts at targetTokens (25).
 * Never cuts between a speaker cue (`KIRYA:`) and its line/quote.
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

  const speakerSpans = detectSpeakerCueSpans(tokens, normalized);
  const findViolatedSpan = breakIdx =>
    speakerSpans.find(s => breakIdx > s.cueStart && breakIdx < s.minKeepEnd) || null;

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

      // Score speaker-cue pre-breaks (`cueStart`) inside the window so a slice cleanly ends right before `SPEAKER:`
      for (const sp of speakerSpans) {
        if (sp.cueStart >= searchStart && sp.cueStart <= searchEnd && sp.cueStart > cursor) {
          const dist = Math.abs(sp.cueStart - (cursor + targetTokens));
          const score = 95 - dist;
          if (score > bestScore && !findViolatedSpan(sp.cueStart)) {
            bestScore = score;
            bestBreak = sp.cueStart;
          }
        }
      }

      for (let i = searchStart; i < searchEnd; i++) {
        const tok = tokens[i].token;
        const dist = Math.abs((i + 1) - (cursor + targetTokens));
        let score = -Infinity;
        // Note: colon `:` is intentionally excluded from post-break punctuation because it introduces speaker lines / clauses.
        if (/^[.!?;—]$/.test(tok)) {
          score = 100 - dist;
        } else if (/^[,)"”’'\]]$/.test(tok)) {
          // Do not score an opening quote (`"` / `'`) preceded by whitespace as a closing punctuation break
          const isOpeningStraightQuote = /^["']$/.test(tok) && i > 0 && tokens[i].char_start > tokens[i - 1].char_end;
          if (!isOpeningStraightQuote) {
            score = 40 - dist;
          }
        }
        if (score > -Infinity) {
          let candidateEnd = i + 1;
          // Only attach a trailing quote/bracket if it is immediately adjacent to `tok` (a closing quote, not the next sentence's opening quote)
          if (
            candidateEnd < tokens.length &&
            /^["”’')\]]$/.test(tokens[candidateEnd].token) &&
            tokens[candidateEnd].char_start === tokens[i].char_end
          ) {
            candidateEnd += 1;
          }
          if (findViolatedSpan(candidateEnd)) continue;
          if (score > bestScore) {
            bestScore = score;
            bestBreak = candidateEnd;
          }
        }
      }
      if (bestBreak !== -1) {
        endIdx = bestBreak;
      }
    }

    // Final safety guard: never allow `endIdx` (even on fallback cuts) to land between a speaker cue and its line
    if (endIdx < tokens.length) {
      const violated = findViolatedSpan(endIdx);
      if (violated) {
        if (violated.cueStart > cursor) {
          endIdx = violated.cueStart;
        } else {
          endIdx = Math.min(tokens.length, violated.minKeepEnd);
        }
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
